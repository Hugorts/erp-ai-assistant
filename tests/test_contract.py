"""Acceptance checks that use no external systems."""

from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from core.dialog_history import DialogHistory
from core.orchestrator import route


@pytest.mark.parametrize(
    "question,expected,term",
    [
        ("Покажи заказы клиента Аврора", "orders", "Аврора"),
        ("Покажи заказы клиента «Незнакомый склад»", "orders", "Незнакомый склад"),
        ("Заказ SO-1001", "orders", "SO-1001"),
        ("Остатки CAB-01", "stock", "CAB-01"),
        ("Остатки Бумага", "stock", "Бумага"),
        ("Движения товара SKT-04", "moves", "SKT-04"),
        ("Продажи CU-02", "sales", "CU-02"),
        ("Клиент CU-01", "customers", "CU-01"),
        ("Клиент Неизвестный", "customers", "Неизвестный"),
        ("Заказчик Маяк", "customers", "Маяк"),
        ("Заказы клиента Луна", "orders", "Луна"),
        ("Список клиентов", "customers", None),
        ("Какие остатки на складе?", "stock", None),
        ("Покажи движения товара Кабель", "moves", "Кабель"),
        ("Покажи продажи по клиентам", "sales", None),
        ("Как оформить возврат товара?", "docs", None),
        ("Что такое доступный остаток?", "docs", None),
        ("Товары или клиенты?", "clarify", None),
        ("Заказы и остатки", "clarify", None),
        ("Отмени заказ SO-1001", "unsupported", None),
        ("Какая погода?", "unsupported", None),
        ("А у него?", "clarify", None),
        ("Продажи за 2021 год", "clarify", None),
        ("Заказы фирмы Кварц", "clarify", None),
        ("Заказы Кварц Лайт", "clarify", None),
        ("Какие продажи у Луна?", "clarify", None),
        ("Заказы клиента", "clarify", None),
        ("Покажи все продажи в Казани", "clarify", None),
        ("Покажи заказы за вторник", "clarify", None),
        ("Нужны заказы за три дня", "clarify", None),
        ("Все продажи начиная с 15.03", "clarify", None),
        ("Сколько продали по клиенту Аврора?", "sales", "Аврора"),
        ("Сколько продали товаров?", "clarify", None),
        ("Какие заказы у Кварца?", "clarify", None),
        ("Продажи за период с 01.03 по 12.03", "clarify", None),
        ("Заказы со статусом готов", "clarify", None),
        ("Продажи по региону", "clarify", None),
        ("Заказы Аврора и Луна", "clarify", None),
        ("Клиенты в Казани", "clarify", None),
        ("Заказы клиента «" + "а" * 81 + "»", "clarify", None),
        ("Сколько кабелей осталось?", "stock", "Кабель"),
        ("Сколько заказов у клиента Аврора?", "orders", "Аврора"),
        ("Сколько всего продаж?", "sales", None),
        ("Какие остатки на складе по товару CAB-01", "stock", "CAB-01"),
        ("Все заказы клиента «Синий берег»", "orders", "Синий берег"),
    ],
)
def test_intent(question, expected, term):
    assert route(question, []) == (expected, term)


def test_followup():
    prior = [
        {"role": "user", "content": "Покажи заказы клиента Аврора", "route": "orders", "term": "Аврора"}
    ]
    assert route("А продажи?", prior) == ("sales", "Аврора")
    assert route("Все продажи", prior) == ("sales", None)
    assert route("А продажи клиента Спектр?", prior) == ("sales", "Спектр")
    assert route("А остатки?", prior) == ("stock", None)


def test_ttl():
    now = [0.0]
    h = DialogHistory(ttl=4, clock=lambda: now[0])
    h.add_message("a", "user", "событие")
    now[0] = 5
    assert h.get_history("a") == []
    assert h.session_count() == 0


@pytest.fixture
def client():
    with TestClient(app, base_url="http://localhost") as session:
        yield session


def ask(client, question, **kwargs):
    return client.post("/api/chat", json={"message": question, **kwargs})


def test_dialog_reset(client):
    first = ask(client, "Какая погода?")
    assert first.status_code == 200
    sid = first.json()["session_id"]
    assert first.json()["status"] == "unsupported"
    second = ask(client, "А у него?", session_id=sid)
    assert second.json()["session_id"] == sid
    assert ask(client, "Справка").json()["session_id"] != sid
    assert client.request("DELETE", "/api/chat", json={"session_id": sid}).status_code == 204
    assert ask(client, "А у него?", session_id=sid).status_code == 404


def test_transport(client):
    assert client.get("/api/providers").json()["default"] == "mock"
    assert client.get("/api/providers").headers["content-security-policy"].startswith("default-src 'self'")
    assert client.post("/api/chat", content="plain text").status_code == 415
    assert ask(client, "а" * 9000).status_code == 413
    assert ask(client, " ").status_code == 422
    assert ask(client, "а" * 1001).status_code == 422
    assert ask(client, "Список клиентов", provider="unknown").status_code == 422
    assert ask(client, "Список клиентов", unexpected_field="sentinel").status_code == 422
    assert (
        client.post("/api/chat", json={}, headers={"origin": "https://example.invalid"}).status_code == 403
    )


def test_no_error_details(client):
    import database

    with patch("database.query", side_effect=database.DataUnavailable("unit-test-detail")):
        result = ask(client, "Все заказы")
    assert result.status_code == 503
    assert "unit-test-detail" not in result.text
    assert ask(client, "Погода").status_code == 200


def test_docs_no_remote(client):
    with patch("http.client.HTTPConnection.request", side_effect=AssertionError):
        data = ask(client, "Как оформить возврат товара?").json()
    assert data["sources"] and data["generated"] is False
    assert data["route"] == "docs"
