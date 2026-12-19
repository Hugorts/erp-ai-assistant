"""Verify every model-composed explanation through the live Full Local HTTP API.

Requires this project's isolated seeded Odoo and a single ready local model.
Never switches profiles; deletes only the temporary test conversations.
"""

import argparse
import http.client
import json
from itertools import permutations

from app.contracts import Answer
from core.flow import facts

CONVERSATIONS = [
    [
        ("Продажи Авроры за последний квартал", "sales", 105300),
        ("А за предыдущий?", "sales", 62300),
        ("Сравни эти периоды", "compare", 62300),
        ("Какие заказы повлияли на изменение показателя?", "compare", 62300),
        ("Открой самый крупный заказ", "compare", 46500),
    ],
    [("Какие остатки товара Кабель?", "stock", 960)],
    [("Как оформить возврат товара?", "docs", None)],
    [("Почему сумма заказов отличается от объёма продаж?", "combined", 317900)],
    [("Список клиентов", "customers", 5)],
    [("Движения товара Кабель", "moves", 17)],
]


def call(port, method, route, data=None):
    if not 1024 <= port <= 65535 or port in (18069, 18088):
        raise ValueError("Invalid app port")
    conn = http.client.HTTPConnection("127.0.0.1", port=port, timeout=22)
    try:
        conn.request(
            method,
            "/api/v3/" + route,
            json.dumps(data).encode() if data is not None else None,
            {"Content-Type": "application/json"},
        )
        response = conn.getresponse()
        assert response.status == (204 if method == "DELETE" else 200)
        return None if response.status == 204 else json.loads(response.read(4 * 1024 * 1024))
    finally:
        conn.close()


def check_insight(answer, model, light):
    approved = facts(answer)
    assert approved[0] == answer.response
    choices = [s for s in approved[1:] if s not in answer.response]
    if len(choices) < 2:
        if choices:
            assert answer.notice == "Без генерации: " + choices[0]
        assert not answer.generated and not answer.explanation
        return 0
    assert answer.generated and answer.model == model
    pairs = {" ".join(pair) for pair in permutations(choices, 2)} if not light else set()
    assert answer.explanation in set(choices) | pairs
    assert not answer.explanation.startswith("Показатель ")
    return 1 if answer.explanation in choices else 2


def exercise(port):
    if not __debug__:
        raise RuntimeError("Run acceptance checks without -O")
    state = call(port, "GET", "status")
    assert state["source"] == "odoo" and state["profile"] == "full"
    assert state["database"] and state["knowledge"] and state["ai"]["state"] == "ready"
    model = state["ai"]["active"]
    light = state["ai"]["profile"] == "light"
    results = []
    for turns in CONVERSATIONS:
        sid = None
        try:
            for question, route, value in turns:
                result = Answer.model_validate(
                    call(port, "POST", "chat", {"message": question, "session_id": sid})
                )
                sid = result.session_id
                assert (result.source, result.status, result.route) == ("odoo", "ok", route)
                if route in ("docs", "combined"):
                    assert result.citations
                if route != "docs":
                    assert result.analysis and result.analysis.records and not result.analysis.truncated
                if value is not None:
                    assert result.analysis.kpis[0].value == value
                results.append(
                    {"route": route, "facts": check_insight(result, model, light), "ms": result.latency_ms}
                )
        finally:
            if sid:
                call(port, "DELETE", "chat", {"session_id": sid})
    assert sum(row["facts"] > 0 for row in results) >= 8
    print(json.dumps({"profile": state["ai"]["profile"], "model": model, "checks": results}))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", default=8098, type=int)
    exercise(cli.parse_args().port)
