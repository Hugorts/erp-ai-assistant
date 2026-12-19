"""Verify the documented loopback demo. No real data or model calls."""

import argparse
import json
from http.client import HTTPConnection


def exercise(port: int):
    def call(method, path, body=None):
        conn = HTTPConnection("127.0.0.1", port=port, timeout=8)
        try:
            payload = None if body is None else json.dumps(body).encode()
            conn.request(method, path, payload, headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            assert response.status == (204 if method == "DELETE" else 200), response.status
            raw = response.read(32768)
            return json.loads(raw) if raw else {}
        finally:
            conn.close()

    health = call("GET", "/health")
    assert health["mode"] == "demo" and health["status"] == "ok"
    first = call("POST", "/api/chat", {"message": "Покажи заказы клиента Аврора"})
    assert len(first["rows"]) == 3 and "26 100 ₽" in first["response"]
    other = call("POST", "/api/chat", {"message": "А продажи?", "session_id": first["session_id"]})
    assert other["route"] == "sales" and "22 500 ₽" in other["response"]
    for prompt, route, expected in [
        ("Список клиентов", "customers", "Клиентов: 5"),
        ("Движения товара Кабель", "moves", "Кабель"),
        ("Остатки CAB-01", "stock", "150 м"),
        ("Как оформить возврат товара?", "docs", "Возврат"),
    ]:
        answer = call("POST", "/api/chat", {"message": prompt})
        assert answer["route"] == route and expected in answer["response"] and answer["sources"]
        assert not answer["generated"]
        call("DELETE", "/api/chat", {"session_id": answer["session_id"]})
    call("DELETE", "/api/chat", {"session_id": first["session_id"]})
    state = call("GET", "/api/v3/status")
    assert state["source"] == "postgres" and state["profile"] in {"quick", "portable"}
    assert state["database"] and state["knowledge"] and state["ai"]["state"] == "off"

    def ask(message, sid=None):
        data = call("POST", "/api/v3/chat", {"message": message, "session_id": sid})
        assert data["status"] == "ok" and not data["generated"] and data["source"] == "postgres"
        if data["analysis"]:
            assert not data["analysis"]["records"], "A SQL fixture cannot provide Odoo links"
        return data

    order = ask("Покажи заказы клиента Аврора")
    sold = ask("А продажи?", order["session_id"])
    both = ask("Почему сумма заказов отличается от объёма продаж?")
    docs = ask("Как оформить возврат товара?")
    assert order["route"] == "orders" and order["analysis"]["kpis"][0]["value"] == 26100
    assert sold["route"] == "sales" and sold["analysis"]["kpis"][0]["value"] == 22500
    assert both["route"] == "combined" and [v["value"] for v in both["analysis"]["kpis"]] == [
        40100,
        30600,
        9500,
    ]
    assert both["citations"][0]["section"] == "orders-vs-sales"
    cite = docs["citations"][0]
    article = call("GET", "/api/v3/knowledge/" + cite["id"])
    assert any(s["id"] == cite["section"] and cite["quote"] in s["text"] for s in article["sections"])
    for item in (order, both, docs):
        call("DELETE", "/api/v3/chat", {"session_id": item["session_id"]})
    print("Demo OK: six compatibility routes, v3 readiness, math, citations, follow-up, reset.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8097)
    exercise(parser.parse_args().port)
