"""Opt-in live Full Local checks against the isolated, synthetic Odoo demo only.

Run ERP_TEST_METRICS_ODOO=1 ERP_SOURCE=odoo ERP_AI_ENABLED=0 python -m pytest -q tests/test_metrics_odoo.py
The HTTP layer and the actual ORM reader run; the held-out product evaluation is separate.
"""

import os

import pytest

pytestmark = pytest.mark.skipif(
    os.getenv("ERP_SOURCE") != "odoo" or os.getenv("ERP_TEST_METRICS_ODOO") != "1",
    reason="requires the isolated Odoo demo and explicit opt-in",
)


@pytest.fixture
def ask():
    from fastapi.testclient import TestClient

    from app.main import app

    assert os.getenv("ERP_AI_ENABLED") != "1"
    with TestClient(app, base_url="http://127.0.0.1:8097") as client:
        sid = None

        def turn(question, route, *, status="ok"):
            nonlocal sid
            payload = {"message": question}
            if sid:
                payload["session_id"] = sid
            response = client.post("/api/v3/chat", json=payload)
            assert response.status_code == 200
            data = response.json()
            assert data["source"] == "odoo" and data["route"] == route
            sid = data["session_id"]
            if route == "clarify":
                assert data["status"] == "clarify" and not data["analysis"] and not data["rows"]
                return data
            assert data["status"] == status
            a = data["analysis"]
            assert not a["truncated"] and not data["generated"]
            assert len(a["row_sources"]) == len(data["rows"]) == len(a["values"])
            assert all(a["row_sources"])
            assert set(i for group in a["row_sources"] for i in group) == set(range(len(a["records"])))
            return data

        yield turn


def test_sales_by_day_month_and_line_reconcile_to_seed(ask):
    out = ask("Продажи по месяцам", "sales")["analysis"]
    assert [p["value"] for p in out["kpis"]] == [302640, 23, 13158.26]
    assert [p["value"] for p in out["chart"]["points"]] == [
        16490,
        34800,
        21400,
        36350,
        23150,
        78950,
        21900,
        69600,
    ]
    assert [p["value"] for p in out["chart"]["points"]] == [r[2] for r in out["values"]]
    assert len(out["records"]) == 23
    by_product = ask("А по товарам?", "sales")["analysis"]
    assert {r[0]: r[2] for r in by_product["values"]} == {
        "Светильник": 123000,
        "Кабель": 111000,
        "Розетка": 46200,
        "Штекер": 22440,
    }
    assert len(by_product["records"]) == 23 and sum(map(len, by_product["row_sources"])) == 41
    assert sum(r[2] for r in by_product["values"]) == 302640
    detail = ask("А для кабеля?", "sales")["analysis"]
    assert detail["kpis"][0]["value"] == 111000
    daily = ask("А по дням?", "sales")["analysis"]
    assert sum(p["value"] for p in daily["chart"]["points"]) == 111000


def test_relative_quarter_drill_to_largest_actual_record(ask):
    current = ask("Покажи продажи компании «Аврора» за последний квартал", "sales")["analysis"]
    assert current["kpis"][0]["value"] == 105300
    assert len(current["records"]) == 4
    previous = ask("А за предыдущий?", "sales")["analysis"]
    assert previous["kpis"][0]["value"] == 62300
    comparison = ask("Сравни эти периоды", "compare")["analysis"]
    assert [p["value"] for p in comparison["kpis"]] == [62300, 105300, 43000, 69.02]
    assert list(map(len, comparison["row_sources"])) == [4, 4]
    drivers = ask("Какие заказы повлияли на изменение показателя?", "compare")["analysis"]
    assert sum(r[-1] for r in drivers["values"]) == 43000
    largest = ask("Открой самый крупный заказ", "compare")["analysis"]
    (record,) = largest["records"]
    assert record["model"] == "sale.order" and record["name"] == "SO-1026"
    assert record["url"] == f"http://127.0.0.1:18069/odoo/erp-demo-orders/{record['id']}"
    assert largest["kpis"][0]["value"] == 46500


def test_stock_by_location_returns_and_gross_shipments(ask):
    stock = ask("Доступный остаток по товарам", "stock")["analysis"]
    assert stock["chart"] is None and stock["unit"] is None
    assert len(stock["records"]) == 8 and {r["model"] for r in stock["records"]} == {"stock.quant"}
    cable = ask("Доступный остаток Кабеля по складам", "stock")["analysis"]
    assert cable["values"] == [["Основной", "м", 785, 30, 755], ["Северный", "м", 250, 45, 205]]
    assert [p["value"] for p in cable["chart"]["points"]] == [755, 205]
    shipments = ask("Количество отгрузок", "moves")["analysis"]
    assert len(shipments["records"]) == shipments["kpis"][0]["value"] == 23
    assert len(shipments["values"]) == 41
    returns = ask("Объём возвратов", "moves")["analysis"]
    assert {(p["value"], p["unit"]) for p in returns["kpis"]} == {(10, "м"), (3, "шт"), (2, "шт")}
    assert {r["model"] for r in returns["records"]} == {"stock.picking"}


def test_order_gap_and_month_boundary(ask):
    report = ask("Почему сумма заказов отличается от объёма продаж?", "combined")
    assert report["citations"] and len(report["rows"]) == 27
    assert [p["value"] for p in report["analysis"]["kpis"]] == [317900, 302640, 15260]
    july = ask("А за июль 2026?", "combined")["analysis"]
    assert [p["value"] for p in july["kpis"]] == [57950, 78950, -21000]
    assert [(r[0], r[4]) for r in july["values"] if r[4]] == [("SO-1018", -21000)]
    customers = ask("Список клиентов", "customers")["analysis"]
    assert len(customers["records"]) == 5
    assert [p["value"] for p in customers["kpis"]] == [5, 31, 302640]


def test_spectrum_context_variants_and_recovery(ask):
    current = ask("Продажи Спектра за третий квартал 2026 года", "sales")
    assert current["analysis"]["kpis"][0]["value"] == 28800
    previous = ask("А за предыдущий квартал?", "sales")
    assert previous["analysis"]["kpis"][0]["value"] == 7000
    comparison = ask("Сравни оба квартала", "compare")["analysis"]
    assert [item["value"] for item in comparison["kpis"]] == [7000, 28800, 21800, 311.43]
    drivers = ask("Какие заказы дали эту разницу?", "compare")["analysis"]
    assert sum(row[-1] for row in drivers["values"]) == 21800
    largest = ask("Открой самый большой заказ", "compare")["analysis"]
    (order,) = largest["records"]
    assert order["name"] == "SO-1018" and largest["kpis"][0]["value"] == 21000


def test_cancellations_and_inclusive_range(ask):
    cancelled = ask("Сколько заказов отменили в августе 2026?", "orders")
    assert [item["value"] for item in cancelled["analysis"]["kpis"]] == [1]
    assert cancelled["analysis"]["records"][0]["name"] == "SO-1024"
    assert "Дата отмены" in cancelled["response"]
    ranged = ask("Заказы с 25.09.2026 по 30.09.2026 включительно", "orders")["analysis"]
    assert [item["value"] for item in ranged["kpis"]] == [15260, 4, 3815]
    assert [r["name"] for r in ranged["records"]] == [f"SO-{n}" for n in range(1028, 1032)]


def test_unknown_filter_never_broadens_ranking_over_api(ask):
    ask("Продажи Спектра за третий квартал 2026 года", "sales")
    rejected = ask("А только со скидкой?", "clarify")
    assert rejected["analysis"] is None
    blocked = ask("Открой самый большой заказ", "clarify")
    assert blocked["analysis"] is None and not blocked["rows"]
    retained = ask("Открой самый большой заказ Спектра за третий квартал 2026", "orders")
    assert retained["analysis"]["records"][0]["name"] == "SO-1025"
    assert retained["analysis"]["kpis"][0]["value"] == 7800


def test_top_targets_and_scope_after_clarify(ask):
    products = ask("Топ-2 товаров по продажам за сентябрь 2026", "sales")["analysis"]
    assert [r[:3] for r in products["values"]] == [["Светильник", 2, 39000], ["Кабель", 2, 24600]]
    assert products["kpis"][0]["value"] == 63600
    clients = ask("Топ-2 клиентов по сумме заказов за сентябрь 2026", "orders")["analysis"]
    assert [r[:3] for r in clients["values"]] == [["Аврора", 3, 55860], ["Контур", 1, 15300]]
    assert clients["kpis"][0]["value"] == 71160
    assert ask("Сумма отгрузок за сентябрь 2026", "clarify")["analysis"] is None
    assert ask("Сколько продали в августе 2026 года?", "clarify")["analysis"] is None
    assert ask("А если разбить по товарам?", "clarify")["analysis"] is None
    assert ask("А только кабель?", "clarify")["analysis"] is None


def test_heldout_currency_duration_and_rank_synonyms(ask):
    assert not ask("Покажи заказы на 2100 рублей", "clarify")["analysis"]
    assert not ask("Заказы на 2026 рублей", "clarify")["analysis"]
    assert not ask("Продажи в июле за два года", "clarify")["analysis"]
    # New fully specified grouped ranking after a clarification is allowed.
    products = ask("Топ-2 продуктов по продажам за сентябрь 2026", "sales")["analysis"]
    assert [r[:3] for r in products["values"]] == [["Светильник", 2, 39000], ["Кабель", 2, 24600]]
    clients = ask("Самый крупный клиент по сумме заказов за сентябрь 2026", "orders")["analysis"]
    assert [r[:3] for r in clients["values"]] == [["Аврора", 3, 55860]]


def test_january_of_demo_year_is_empty_not_a_global_sum(ask):
    out = ask("Покажи продажи за январь этого года", "sales", status="empty")["analysis"]
    assert out["period"] == "01.01.2026 – 31.01.2026"
    assert out["kpis"] == [] and out["records"] == [] and out["values"] == []
    assert out["filters"] == ["Дата демо: 01.10.2026"]


def test_natural_inflections_and_each_warehouse_over_readonly_orm(ask):
    current = ask("Покажи продажи клиента „Контур“ за 3 квартал 2026 года", "sales")["analysis"]
    assert current["kpis"][0]["value"] == 26750
    base = ask("А в предыдущем квартале?", "sales")["analysis"]
    assert base["kpis"][0]["value"] == 3650 and "Клиент: Контур" in base["filters"]
    both = ask("Сравни эти два квартала.", "compare")["analysis"]
    assert [p["value"] for p in both["kpis"]] == [3650, 26750, 23100, 632.88]
    attribution = ask("За счёт каких заказов изменилась сумма?", "compare")["analysis"]
    assert sum(row[-1] for row in attribution["values"]) == 23100
    assert {row[1] for row in attribution["values"]} == {"Контур"}
    stock = ask("Сколько светильников доступно на каждом складе?", "stock")["analysis"]
    assert stock["values"] == [["Основной", "шт", 82, 3, 79], ["Северный", "шт", 16, 0, 16]]
    assert list(map(len, stock["row_sources"])) == [1, 1]
