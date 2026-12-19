"""v3 integration and policy contracts; only synthetic fixtures or a new demo cluster."""

import os
import secrets
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.contracts import Record
from app.main import app
from app.routes import workspace
from core import flow

live = pytest.mark.skipif(
    os.getenv("ERP_TEST_DATABASE") != "1", reason="Run scripts/demo.py --test for isolated PostgreSQL"
)


@pytest.fixture
def api(monkeypatch):
    # A new middleware instance per test; production still limits 60 writes/minute.
    monkeypatch.setattr(app, "middleware_stack", None)
    for name in ("ERP_KB_DIR", "ERP_KB_OWNER_FILE", "ERP_AI_ENABLED", "ERP_AI_CONFIG"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(
        app, base_url="http://127.0.0.1:8097", headers={"origin": "http://127.0.0.1:8097"}
    ) as client:
        yield client


def ask(api, text, sid=None):
    r = api.post("/api/v3/chat", json={"message": text, "session_id": sid, "request_id": str(uuid4())})
    assert r.status_code == 200, (text, r.status_code, r.json().get("detail"))
    answer = r.json()
    assert answer["latency_ms"] >= 0 and "source" in answer
    return answer


@live
@pytest.mark.parametrize(
    "text,route,count,expected",
    [
        ("Покажи заказы клиента Аврора", "orders", 3, 26100),
        ("Продажи Авроры за последний квартал", "sales", 2, 22500),
        ("Продажи за март 2026 по клиентам", "sales", 3, 30600),
        ("Все заказы", "orders", 8, 40100),
        ("Все продажи", "sales", 4, 30600),
        ("Продажи за март 2026 по дням", "sales", 4, 30600),
        ("Список клиентов", "customers", 5, 5),
        ("Остатки CAB-01", "stock", 2, 150),
        ("Покажи движения товара Кабель", "moves", 4, 4),
        ("Почему сумма заказов отличается от объёма продаж?", "combined", 7, 9500),
    ],
)
def test_local_source_numeric_grounding(api, text, route, count, expected):
    a = ask(api, text)
    assert a["route"] == route and a["status"] == "ok"
    assert not a["generated"] and not a["explanation"] and not a["model"]
    section = a["analysis"]
    assert a["source"] == "postgres" and section and not section["records"] and not section["truncated"]
    assert len(a["rows"]) == len(section["values"]) == len(section["row_sources"]) == count
    assert expected in [item["value"] for item in section["kpis"]]
    if route == "sales":
        assert sum(p["value"] for p in section["chart"]["points"]) == expected
        rank = 2 if " по " in text else -1
        assert sum(row[rank] for row in section["values"]) == expected
        assert all(p["unit"] == "₽" for p in section["chart"]["points"])
    elif route == "combined":
        assert sum(row[4] for row in section["values"]) == expected
        assert a["citations"][0]["section"] == "orders-vs-sales"


@live
def test_context_separate_and_reset(api):
    first = ask(api, "Заказы клиента Аврора")
    empty = ask(api, "Заказы клиента Маяк")
    assert empty["status"] == "empty" and not empty["analysis"]["kpis"]
    assert ask(api, "А продажи?", empty["session_id"])["status"] == "empty"
    second = ask(api, "А продажи?", first["session_id"])
    assert second["analysis"]["kpis"][0]["value"] == 22500
    assert second["session_id"] == first["session_id"]
    assert "Аврора" in str(second["analysis"]["filters"])
    assert ask(api, "А за предыдущий?")["route"] == "clarify"
    assert (
        api.request("DELETE", "/api/v3/chat", json={"session_id": first["session_id"]}).status_code == 204
    )
    assert (
        api.post(
            "/api/v3/chat", json={"message": "Все заказы", "session_id": first["session_id"]}
        ).status_code
        == 404
    )


def test_visibility_and_citation_integrity(api):
    state = api.get("/api/v3/status").json()
    assert not state["manage_knowledge"] and state["ai"]["state"] == "off"
    assert not state["ai"]["models"] and not state["ai"]["active"]
    assert api.post("/api/v3/model", json={"profile": "auto"}).status_code == 422
    assert api.post("/api/v3/model", json={"profile": "manual"}).status_code == 422
    assert api.post("/api/v3/model", json={"profile": "off"}).json()["state"] == "off"
    answer = ask(api, "Как оформить возврат товара?")
    assert answer["route"] == "docs" and answer["status"] == "ok" and not answer["analysis"]
    citation = answer["citations"][0]
    doc = api.get("/api/v3/knowledge/" + citation["id"]).json()
    assert citation["version"] == doc["version"] and doc["id"] == "returns"
    section = next(s for s in doc["sections"] if s["id"] == citation["section"])
    assert section["text"] == citation["quote"] == answer["response"]
    assert api.get("/api/v3/knowledge/unknown-document").status_code == 404
    assert ask(api, "Как заказать билеты на самолёт?")["status"] == "empty"


def test_owner_actions_have_separate_capability_and_cleanup(api, tmp_path, monkeypatch):
    folder = (tmp_path / "articles").resolve()
    folder.mkdir(mode=0o700)
    key = (tmp_path / "owner.key").resolve()
    key.write_text(secrets.token_urlsafe(32))
    key.chmod(0o600)
    monkeypatch.setenv("ERP_KB_DIR", str(folder))
    monkeypatch.setenv("ERP_KB_OWNER_FILE", str(key))
    header = {"X-ERP-Owner": key.read_text()}
    data = dict(
        title="Контрольный образец", category="Приёмка", text="Локальная проверка целостности пломбы."
    )
    url = "/api/v3/knowledge"
    assert api.get("/api/v3/status").json()["manage_knowledge"]
    assert api.post(url, json=data).status_code == 403
    assert api.request("DELETE", url + "/metrics", json={}, headers=header).status_code == 403
    created = api.post(url, json=data, headers=header)
    assert created.status_code == 200
    own = url + "/" + created.json()["id"]
    assert api.get(own).json()["text"] == data["text"]
    assert api.post(own + "/edit", json=data).status_code == 403
    assert api.request("DELETE", own, json={}).status_code == 403
    data["text"] = "Обновлённая проверка маркировки."
    edited = api.post(own + "/edit", json=data, headers=header)
    assert edited.status_code == 200 and edited.json()["version"] != created.json()["version"]
    assert api.get(own).json()["text"] == data["text"]
    assert api.post("/api/v3/reindex", json={}).status_code == 403
    assert api.post("/api/v3/reindex", json={}, headers=header).status_code == 204
    assert api.request("DELETE", own, json={}, headers=header).status_code == 204
    assert api.get(own).status_code == 404
    key.chmod(0o644)
    assert not api.get("/api/v3/status").json()["manage_knowledge"]
    assert api.post(url, json=data, headers=header).status_code == 403


@pytest.mark.parametrize("text", ["", "  ", "a" * 1001])
def test_bounded_request(api, text):
    assert api.post("/api/v3/chat", json={"message": text}).status_code == 422


def test_cancel_is_scoped(api):
    first, second = str(uuid4()), str(uuid4())
    with workspace.registered(first) as one, workspace.registered(second) as two:
        assert api.post("/api/v3/cancel", json={"request_id": first}).status_code == 204
        assert one.is_set() and not two.is_set()
        with pytest.raises(flow.Interrupted):
            flow.pipeline.run("Продажи", [], one)
    assert first not in workspace.running and second not in workspace.running


@pytest.mark.parametrize("state", ["loading", "busy", "offline"])
def test_honest_degradation(api, state):
    with (
        patch("core.gateway.status", return_value={"state": state, "active": None}),
        patch("core.gateway.generate") as call,
    ):
        a = ask(api, "Как оформить возврат товара?")
        assert a["notice"] and not a["generated"] and a["response"] == a["citations"][0]["quote"]
        call.assert_not_called()


def test_index_failure_is_not_an_empty_answer(api):
    with patch("rag.library.search", side_effect=RuntimeError):
        assert api.post("/api/v3/chat", json={"message": "Как оформить возврат товара?"}).status_code == 503


def test_untrusted_notes_do_not_enter_generation(api):
    citation = dict(
        id="local-draft",
        title="Локальный регламент",
        section="check",
        heading="Контроль",
        quote="Выполните сверку.",
        version="1",
    )
    with (
        patch("core.gateway.status", return_value={"state": "ready", "active": "test"}),
        patch("core.gateway.generate") as call,
        patch("rag.library.search", return_value=[citation]),
    ):
        a = ask(api, "Как проверить тару?")
        assert not a["generated"] and a["response"] == citation["quote"]
        call.assert_not_called()


def test_record_identity():
    record = dict(
        model="sale.order", id=25, name="Заказ", url="http://127.0.0.1:18069/odoo/erp-demo-orders/25"
    )
    assert Record(**record).id == 25
    with pytest.raises(ValidationError):
        Record(**{**record, "id": 26})


@pytest.mark.parametrize(
    "opening,forbidden,allowed",
    [
        ("Топ-2 клиентов по сумме заказов", "А по дням?", "А за последний квартал?"),
        ("Средний чек по дням", "Открой самый крупный заказ", "А по клиентам?"),
        ("Количество продаж по дням", "Открой самый крупный заказ", "А по клиентам?"),
        ("Список клиентов без заказов", "А продажи?", None),
        ("Заказы дороже 2000 рублей", "А по товарам?", "А по дням?"),
        ("Продажи по месяцам", "А по месяцам?", "А по дням?"),
    ],
)
def test_refinements_offer_only_compatible_followups(opening, forbidden, allowed):
    from core.metrics_query import normalize_message, plan_query

    state = plan_query(normalize_message(opening), [], "odoo").state("odoo")
    choices, buttons = flow.refinements(
        state, ["А по дням?", "А продажи?", "Открой самый крупный заказ", "А по клиентам?"]
    )
    messages = [text for group in choices for text, _label in group["options"]] + buttons
    assert forbidden not in messages
    if allowed:
        assert allowed in messages
    for text in messages:
        resolved = plan_query(normalize_message(text), [state], "odoo")
        assert not (resolved.top and resolved.group == "detail" and resolved.metric != "amount")
        assert resolved.state("odoo") != state


def test_single_verifiable_claim_is_not_a_model_decision(api):
    assertion = "Сначала проверьте документ."
    with (
        patch("core.gateway.status", return_value={"state": "ready", "active": "test"}),
        patch("core.flow.facts", side_effect=lambda r: [r.response, assertion]),
        patch("core.gateway.generate") as generate,
    ):
        result = ask(api, "Как оформить возврат товара?")
    assert result["notice"] == "Без генерации: " + assertion
    assert not result["generated"] and not result["model"] and not result["explanation"]
    generate.assert_not_called()
