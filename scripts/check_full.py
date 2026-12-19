"""Verify Full Local via its public loopback API, with an optional inference gate.

Use a running demo seeded by this checkout. Only the script's own sessions are
cleared. It never requests model switching, external links or owner privileges.
"""

import argparse
import json
from http.client import HTTPConnection
from time import perf_counter


def execute(port, require_generation=False):
    if not 1024 <= port <= 65535:
        raise ValueError("Invalid app port")
    results = []

    def request(method, path, body=None):
        conn = HTTPConnection("127.0.0.1", port, timeout=24)
        try:
            conn.request(
                method,
                "/api/v3/" + path,
                None if body is None else json.dumps(body).encode(),
                {"Content-Type": "application/json"},
            )
            res = conn.getresponse()
            data = res.read()
            if res.status != (204 if method == "DELETE" else 200):
                raise RuntimeError(f"Unexpected {res.status} for {method} {path}")
            return json.loads(data) if data else None
        finally:
            conn.close()

    state = request("GET", "status")
    assert (
        state["source"] == "odoo"
        and state["profile"] == "full"
        and state["database"]
        and state["knowledge"]
    )
    if require_generation:
        assert state["ai"]["state"] == "ready", "Wait for the local model to be ready"
    sessions = set()

    def ask(question, route, previous=None, amounts=None):
        start = perf_counter()
        data = request(
            "POST", "chat", {"message": question, "session_id": previous and previous["session_id"]}
        )
        sessions.add(data["session_id"])
        assert data["source"] == "odoo" and data["status"] == "ok" and data["route"] == route
        if data["generated"]:
            assert data["model"] and data["explanation"]
        else:
            assert not data["model"] and not data["explanation"]
        a = data["analysis"]
        if a:
            assert a["records"] and all(a["row_sources"])
            assert len(a["values"]) == len(a["row_sources"]) == len(data["rows"])
            assert all(
                r["url"].startswith("http://127.0.0.1:18069/odoo/erp-demo-")
                and r["url"].endswith("/" + str(r["id"]))
                for r in a["records"]
            )
            if amounts:
                assert [v["value"] for v in a["kpis"]] == amounts
        if route in {"docs", "combined"}:
            assert data["citations"]
            for cite in data["citations"]:
                article = request("GET", "knowledge/" + cite["id"])
                assert cite["version"] == article["version"]
                assert any(
                    s["id"] == cite["section"] and cite["quote"] in s["text"] for s in article["sections"]
                )
        results.append(
            {
                "route": route,
                "generated": data["generated"],
                "ms": round((perf_counter() - start) * 1000, 1),
            }
        )
        return data

    try:
        sale = ask("Продажи Авроры за последний квартал", "sales", amounts=[105300, 4, 26325])
        assert sum(p["value"] for p in sale["analysis"]["chart"]["points"]) == 105300
        older = ask("А за предыдущий?", "sales", sale, [62300, 4, 15575])
        both = ask("Сравни эти периоды", "compare", older, [62300, 105300, 43000, 69.02])
        contributions = ask("Какие заказы повлияли на изменение показателя?", "compare", both)
        assert sum(r[-1] for r in contributions["analysis"]["values"]) == 43000
        largest = ask("Открой самый крупный заказ", "compare", contributions, [46500])
        assert largest["analysis"]["records"][0]["name"] == "SO-1026"
        stock = ask("Доступный остаток Кабеля по складам", "stock")["analysis"]
        assert (
            [p["value"] for p in stock["chart"]["points"]]
            == [755, 205]
            == [r[-3] - r[-2] for r in stock["values"]]
        )
        ask("Как оформить возврат товара?", "docs")
        why = ask(
            "Почему сумма заказов отличается от объёма продаж?", "combined", amounts=[317900, 302640, 15260]
        )
        assert sum(r[4] for r in why["analysis"]["values"]) == 15260
        ask("А за июль 2026?", "combined", why, [57950, 78950, -21000])
        ask("Список клиентов", "customers", amounts=[5, 31, 302640])
        assert len(ask("Количество отгрузок", "moves")["analysis"]["values"]) == 41
        ask("Заказы клиента Аврора", "orders")
        if require_generation:
            assert sale["generated"] and sum(int(row["generated"]) for row in results) >= 8
    finally:
        for sid in sessions:
            request("DELETE", "chat", {"session_id": sid})
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", default=8098, type=int)
    cli.add_argument("--require-generation", action="store_true")
    args = cli.parse_args()
    execute(args.port, args.require_generation)
