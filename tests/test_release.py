"""Verify the documented contract, visible bounds and local-only defaults."""

import json
import os
import secrets
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import app
from app.transport import LocalOnly
from database.postgres_client import _connection_options

ROOT = Path(__file__).resolve().parents[1]


def test_documentation_matches_runtime():
    spec = json.loads((ROOT / "docs/openapi.json").read_text())
    assert spec == app.openapi()
    collection = json.loads((ROOT / "docs/postman.json").read_text())
    for item in collection["item"]:
        request = item["request"]
        assert request["method"].lower() in spec["paths"][request["url"].removeprefix("{{base}}")]
    assert not collection["variable"][1]["value"]


def test_budget_renews():
    local = FastAPI()
    local.add_middleware(LocalOnly)

    @local.post("/turn")
    def turn():
        return {"ok": True}

    with (
        TestClient(local, base_url="http://localhost") as client,
        patch("app.transport.monotonic") as clock,
    ):
        clock.return_value = 10
        assert all(client.post("/turn", json={}).status_code == 200 for _ in range(60))
        assert client.post("/turn", json={}).status_code == 429
        clock.return_value = 70
        assert client.post("/turn", json={}).status_code == 200


def test_ui_and_architecture_are_self_contained():
    with TestClient(app, base_url="http://localhost") as client:
        for path in ("/", "/static/architecture.html"):
            page = client.get(path)
            assert page.status_code == 200
            html = page.text.replace('xmlns="http://www.w3.org/2000/svg"', "")
            assert "http://" not in html and "https://" not in html
            assert page.headers["cache-control"] == "no-store"
            assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
            assert "access-control-allow-origin" not in page.headers
        script = client.get("/static/script.js").text
        assert "textContent" in script
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write(", "eval("):
            assert sink not in script


def test_same_origin_browser_can_post_and_clear():
    origin = "http://127.0.0.1:8097"
    headers = {"origin": origin, "referer": origin + "/", "sec-fetch-site": "same-origin"}
    with TestClient(app, base_url=origin, headers=headers) as client:
        assert client.get("/").headers["referrer-policy"] == "no-referrer"
        res = client.post("/api/chat", json={"message": "Как оформить возврат товара?"})
        assert res.status_code == 200 and res.json()["route"] == "docs"
        sid = res.json()["session_id"]
        cleared = client.request("DELETE", "/api/chat", json={"session_id": sid})
        assert cleared.status_code == 204


@pytest.mark.parametrize("origin", ["null", "http://localhost:8097"])
def test_origin_check_is_not_bypassed_by_local_fetch_metadata(origin):
    with TestClient(app, base_url="http://127.0.0.1:8097") as client:
        headers = {"origin": origin, "sec-fetch-site": "same-origin"}
        res = client.post("/api/chat", json={"message": "Как оформить возврат товара?"}, headers=headers)
        assert res.status_code == 403
        assert "access-control-allow-origin" not in res.headers


def test_demo_ignores_model_selection(monkeypatch):
    monkeypatch.setenv("ERP_MODE", "demo")
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.post("/api/chat", json={"message": "Справка", "provider": "local"}).status_code == 422
        assert client.get("/api/providers").json()["providers"] == [{"id": "mock", "name": "Без генерации"}]


def test_degraded_health_does_not_expose_details():
    with (
        patch("database.check", return_value=False),
        TestClient(app, base_url="http://localhost") as client,
    ):
        health = client.get("/health").json()
        assert health["status"] == "degraded" and not health["database"]
        assert set(health) == {"status", "mode", "version", "database", "knowledge"}
        res = client.post("/api/chat", json={"message": "Как оформить возврат?"})
        assert res.status_code == 200


@pytest.mark.skipif(os.name != "posix", reason="POSIX file mode")
def test_reader_file_permissions(tmp_path):
    path = (tmp_path / "reader").resolve()
    path.write_text(secrets.token_urlsafe(16))
    with patch.dict(
        os.environ,
        {"ERP_MODE": "connected", "ERP_DB_HOST": "127.0.0.1", "ERP_DB_PASSWORD_FILE": str(path)},
        clear=True,
    ):
        path.chmod(0o600)
        assert _connection_options()["user"] == "erp_reader"
        path.chmod(0o640)
        with pytest.raises(ValueError):
            _connection_options()
        os.environ["ERP_MODE"] = "demo"
        with pytest.raises(ValueError):
            _connection_options()
