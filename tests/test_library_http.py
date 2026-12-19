"""Test through the v3 HTTP boundary with synthetic, single-use owner access."""

import os
import secrets

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.skipif(os.name != "posix", reason="POSIX owner store")
BASE = "/api/v3"
DOCS = BASE + "/knowledge"


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    folder = (tmp_path / "articles").resolve()
    folder.mkdir(mode=0o700)
    owner = secrets.token_urlsafe(32)
    code_file = folder.parent / "temporary-code"
    code_file.write_text(owner, encoding="ascii")
    code_file.chmod(0o600)
    monkeypatch.setenv("ERP_KB_OWNER_FILE", str(code_file))
    monkeypatch.setenv("ERP_KB_DIR", str(folder))
    monkeypatch.setenv("ERP_AI_ENABLED", "0")
    from app.main import app

    # Start with a fresh request budget; no network client or ERP connection needed.
    monkeypatch.setattr(app, "middleware_stack", None)
    with TestClient(app, base_url="http://127.0.0.1") as client:
        yield client, {"X-ERP-Owner": owner}, folder


def ask(client, question):
    response = client.post(BASE + "/chat", json={"message": question})
    assert response.status_code == 200
    data = response.json()
    assert data["route"] == "docs" and not data["generated"]
    return data


def test_open_every_bundled_article_and_check_return_instructions(workspace):
    client, _, _ = workspace
    items = client.get(DOCS).json()
    assert len(items) >= 12
    for item in items:
        detail = client.get(DOCS + "/" + item["id"])
        assert detail.status_code == 200
        assert detail.json()["version"] == item["version"]
        assert detail.json()["sections"]
    data = ask(client, "Как оформить возврат товара?")
    source = data["citations"][0]
    assert source["id"] == "returns" and source["section"] == "customer"
    document = client.get(DOCS + "/" + source["id"]).json()
    origin = next(s for s in document["sections"] if s["id"] == source["section"])
    assert origin["text"] == data["response"] == source["quote"]
    assert origin["title"] == source["heading"]
    absent = ask(client, "Как оформить командировку?")
    assert absent["status"] == "empty" and not absent["citations"]


def test_manage_with_owner_only_and_no_stale_citations(workspace):
    client, owner, _ = workspace
    draft = {"title": "Проверка пломбы", "category": "Контроль", "text": "Осмотрите голограмму."}
    assert client.post(DOCS, json=draft).status_code == 403
    assert client.post(BASE + "/reindex", json={}).status_code == 403
    assert client.post(DOCS, json={**draft, "text": "<b>Отчёт</b>"}, headers=owner).status_code == 422
    assert client.post(DOCS + "/metrics/edit", json=draft, headers=owner).status_code == 403
    assert client.request("DELETE", DOCS + "/metrics", json={}, headers=owner).status_code == 403
    created = client.post(DOCS, json=draft, headers=owner)
    assert created.status_code == 200
    item = created.json()
    url = DOCS + "/" + item["id"]
    assert client.get(url).json()["text"] == draft["text"]
    assert client.post(url + "/edit", json=draft).status_code == 403
    assert client.request("DELETE", url, json={}).status_code == 403
    turn = ask(client, "Где найти голограмму?")
    assert turn["citations"][0]["id"] == item["id"]
    assert turn["citations"][0]["quote"] == draft["text"]
    changed = {**draft, "text": "Осмотрите упаковку и клеймо."}
    edited = client.post(url + "/edit", json=changed, headers=owner)
    assert edited.status_code == 200
    assert edited.json()["version"] != item["version"]
    assert client.post(BASE + "/reindex", json={}, headers=owner).status_code == 204
    assert ask(client, "Где найти голограмму?")["status"] == "empty"
    current = ask(client, "Где найти клеймо?")["citations"][0]
    assert current["version"] == edited.json()["version"]
    assert client.request("DELETE", url, json={}, headers=owner).status_code == 204
    assert client.get(url).status_code == 404
    assert ask(client, "Где найти клеймо?")["status"] == "empty"


def test_invalid_store_fails_with_safe_response(workspace):
    client, _, folder = workspace
    assert client.get(DOCS).status_code == 200
    (folder / "unknown.txt").write_text("Не индексировать", encoding="utf-8")
    response = client.get(DOCS)
    assert response.status_code == 503
    assert str(folder) not in response.text and "Не индексировать" not in response.text
    failed = client.post(BASE + "/chat", json={"message": "Что такое резерв?"})
    assert failed.status_code == 503 and "citations" not in failed.json()


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Как снять резерв с товара?", "reservations/release"),
        ("Как оформить частичную отгрузку товара?", "shipments/partial"),
        ("Что делать, если поставщик привёз меньше товара?", "purchase/short"),
        ("Как возврат влияет на объём продаж в отчёте?", "returns/gross"),
        ("Как узнать историю заказов покупателя?", "customers/history"),
    ],
)
def test_article_from_realistic_paraphrase(workspace, question, expected):
    client, _, _ = workspace
    reply = ask(client, question)
    assert reply["status"] == "ok" and reply["citations"]
    first = reply["citations"][0]
    assert first["id"] + "/" + first["section"] == expected
    article = client.get(DOCS + "/" + first["id"]).json()
    origin = next(s for s in article["sections"] if s["id"] == first["section"])
    assert origin["text"] == reply["response"] == first["quote"]
    if expected == "reservations/release":
        assert all(c["id"] != "orders" for c in reply["citations"])
