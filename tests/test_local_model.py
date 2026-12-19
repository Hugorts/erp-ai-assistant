"""In-process synthetic HTTP fixture. Never contact an actual model."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from core.llm_provider import local_config


@pytest.mark.parametrize("status,generated", [(200, True), (429, False), (503, False)])
def test_connected_docs_only(monkeypatch, status, generated):
    captured = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            captured.append((self.path, json.loads(self.rfile.read(int(self.headers["content-length"])))))
            result = json.dumps(
                {
                    "choices": [
                        {"message": {"content": "Ответ тестового обработчика."}, "finish_reason": "stop"}
                    ]
                }
            ).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(result)))
            self.end_headers()
            self.wfile.write(result)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    bg = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    bg.start()
    try:
        monkeypatch.setenv("ERP_MODE", "connected")
        monkeypatch.setenv("ERP_LOCAL_PORT", str(server.server_port))
        monkeypatch.setenv("ERP_LOCAL_MODEL", "fixture")
        with TestClient(app, base_url="http://localhost") as client:
            response = client.post(
                "/api/chat", json={"message": "Как оформить возврат товара?", "provider": "local"}
            ).json()
            assert response["status"] == "ok" and response["sources"]
            assert response["generated"] is generated
            if generated:
                assert response["response"] == "Ответ тестового обработчика."
            else:
                assert "Модель недоступна" in response["response"]
            with patch(
                "database.query",
                return_value={
                    "response": "ERP-ONLY",
                    "rows": [],
                    "columns": [],
                    "sources": [],
                    "status": "empty",
                },
            ):
                second = client.post("/api/chat", json={"message": "Заказы", "provider": "local"}).json()
                assert second["response"] == "ERP-ONLY" and not second["generated"]
        assert len(captured) == 1 and captured[0][0] == "/v1/chat/completions"
        payload = captured[0][1]
        assert set(payload) == {"model", "max_tokens", "temperature", "stream", "messages"}
        assert set(json.loads(payload["messages"][1]["content"])) == {"question", "excerpt"}
    finally:
        server.shutdown()
        server.server_close()
        bg.join(timeout=3)


def test_llm_settings_fail_closed(monkeypatch):
    monkeypatch.setenv("ERP_MODE", "demo")
    monkeypatch.setenv("ERP_LOCAL_MODEL", "fixture")
    assert local_config() is None
    monkeypatch.setenv("ERP_MODE", "connected")
    monkeypatch.setenv("ERP_LOCAL_PORT", "invalid")
    with pytest.raises(ValueError):
        local_config()
