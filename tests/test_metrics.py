"""Independent expectations for the semantic layer and its isolation boundary."""

import json
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from database import DataUnavailable


def test_snapshot_is_single_read_only_transaction(monkeypatch):
    from database import snapshot

    monkeypatch.delenv("ERP_SOURCE", raising=False)
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchall.side_effect = [[], [], [], [], []]
    with patch.object(snapshot, "_connect", return_value=connection) as opened:
        data = snapshot.read_snapshot()
    opened.assert_called_once_with()
    connection.set_session.assert_called_once_with(readonly=True, isolation_level="REPEATABLE READ")
    assert set(data) == {"customers", "orders", "sales", "stock", "moves"}
    assert cursor.execute.call_count == len(data)
    for statement in cursor.execute.call_args_list:
        sql, params = statement.args
        assert sql.strip().startswith("SELECT ") and " FROM erp_api." in sql and ";" not in sql
        assert 25 < params[0] <= 5001
    connection.close.assert_called_once()


def test_excess_or_unknown_source_fails_closed(monkeypatch):
    from database import snapshot

    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = [{}] * 5001
    with patch.object(snapshot, "_connect", return_value=connection) as opened:
        monkeypatch.setenv("ERP_SOURCE", "other")
        with pytest.raises(DataUnavailable):
            snapshot.read_snapshot()
        opened.assert_not_called()
        monkeypatch.setenv("ERP_SOURCE", "postgres")
        with pytest.raises(DataUnavailable):
            snapshot.read_snapshot()
    connection.close.assert_called_once()


@pytest.fixture
def sample():
    orders, sales = [], []
    for i, (created, shipped, amount, state) in enumerate(
        [
            ("2026-02-28", "2026-03-01", "200.00", "completed"),
            ("2026-03-04", "2026-03-05", "230.00", "completed"),
            ("2026-03-12", None, "50.50", "confirmed"),
            ("2026-03-13", None, "800.00", "cancelled"),
            ("2026-02-17", "2026-02-18", "400.00", "completed"),
        ]
    ):
        common = dict(
            order_no=f"SO-100{i}", customer_code="CU-01", customer="Аврора", amount=Decimal(amount)
        )
        orders.append(dict(**common, ordered_on=created, state=state))
        if shipped:
            sales.append(dict(**common, sold_on=shipped))
    return dict(
        orders=orders,
        sales=sales,
        moves=[],
        customers=[
            dict(
                customer_code="CU-01",
                customer="Аврора",
                city="Казань",
                sales_amount=Decimal("830"),
                order_count=5,
            )
        ],
        stock=[
            dict(sku="CAB-01", product="Кабель", warehouse="Основной", unit="м", on_hand=7, reserved=3),
            dict(sku="PLG-02", product="Штекер", warehouse="Основной", unit="шт", on_hand=4, reserved=4),
        ],
    )


@pytest.fixture
def turn(sample, monkeypatch):
    from core import metrics

    monkeypatch.setenv("ERP_SOURCE", "postgres")
    monkeypatch.setattr(metrics, "read_snapshot", lambda: sample)
    history = []

    def next_turn(text):
        result, ctx = metrics.answer(text, history)
        history.append(json.loads(json.dumps(ctx, allow_nan=False)))
        return json.loads(json.dumps(result, allow_nan=False))

    return next_turn


def test_reconciliation_two_date_anchors_and_cancelled_order(turn):
    result = turn("Почему сумма заказов отличается от объёма продаж за март 2026?")
    assert result["route"] == "combined"
    assert [item["value"] for item in result["analysis"]["kpis"]] == [280.5, 430, -149.5]
    assert "SO-1003" not in str(result["rows"])
    assert "SO-1000" in str(result["rows"])


def test_reference_across_turns_and_comparison_sign(turn):
    assert turn("Покажи продажи компании «Аврора» за март 2026")["analysis"]["kpis"][0]["value"] == 430
    assert turn("А за предыдущий?")["analysis"]["kpis"][0]["value"] == 400
    result = turn("Сравни эти периоды.")
    assert result["route"] == "compare"
    assert [p["value"] for p in result["analysis"]["chart"]["points"]] == [400, 430]
    assert [r["value"] for r in result["analysis"]["kpis"]][2] == 30
    drill = turn("Какие заказы повлияли на изменение показателя?")
    assert "SO-1004" in str(drill["rows"])
    largest = turn("Открой самый крупный заказ.")
    assert len(largest["rows"]) == 1 and "SO-1004" in str(largest["rows"])


def test_stock_by_unit(turn):
    result = turn("Доступный остаток по товарам")
    assert result["route"] == "stock"
    assert result["analysis"]["unit"] is None
    assert result["analysis"]["chart"] is None
    result = turn("А для Кабеля?")
    assert result["analysis"]["unit"] == "м"
    assert result["analysis"]["kpis"][0]["value"] == 4


def test_no_hidden_filter_loss(turn):
    result = turn("Продажи Авроры за март 2026 с доставкой из Москвы")
    assert result["route"] == "clarify" and result["analysis"] is None
    result = turn("Продажи за 2024")
    assert result["status"] == "empty" and result["analysis"]["kpis"] == [] and not result["rows"]


@pytest.mark.parametrize(
    "query",
    [
        "Покажи остатки и движения кабеля",
        "Число клиентов по продажам",
        "Продажи за 2026 из магазина на Ленина",
        'Покажи продажи клиента ""',
        "Заказы за предыдущий месяц с 12.02.2026",
        "Продажи с 30.02.2026 по 02.03.2026",
        "Продажи с марта",
        "Остатки за март по складам",
        "Заказы в валюте USD",
        "Заказы Авроры или заказчика Спектр",
        "Покажи продажи за II квартал и остатки",
        "Сравни выручку за 2026-Q2 и 2026",
        "Перемещения по складам",
        "Сравни выручку за май и июнь по клиентам",
        "Покажи продажи клиента CU-01 без скидок",
        "Заказы по товарам с суммой > 100",
        "Покажи выручку за 2026 год за исключением дней без отгрузки",
        "Покажи продажи по товарам без группировки",
    ],
)
def test_unresolved_constraints_never_fall_back_to_all(query, turn):
    result = turn(query)
    assert result["route"] in {"clarify", "unsupported"}
    assert result["analysis"] is None and not result["rows"]


@pytest.mark.parametrize(
    "query,topic,metric,group",
    [
        ("Продажи в разрезе клиентов", "sales", "amount", "customer"),
        ("Заказы в разрезе статусов", "orders", "amount", "state"),
        ("How many orders were cancelled?", "orders", "count", "detail"),
        ("What is the total revenue for March?", "sales", "amount", "detail"),
        ("Сравни продажи в марте 2026 с февралем 2026", "sales", "amount", "detail"),
        ("Compare sales Q2 vs Q3 2026", "sales", "amount", "detail"),
        ("Сколько продано кабеля?", "moves", "qty", "detail"),
        ("Клиенты без заказов", "customers", "count", "detail"),
        ("Остатки с резервом", "stock", "reserved", "detail"),
        ("Покажи отгрузки за март по складам", "moves", "documents", "warehouse"),
        ("Движения MAIN/INT/00002", "moves", "documents", "detail"),
        ("Чем сумма заказов отличается от объёма продаж?", "combined", "amount", "detail"),
    ],
)
def test_multilingual_plans(query, topic, metric, group):
    from core.metrics_query import normalize_message, plan_query, preliminary

    text = normalize_message(query)
    assert not preliminary(text)
    plan = plan_query(text, [], "odoo")
    assert (plan.topic, plan.metric, plan.group) == (topic, metric, group)


def test_customer_activity_and_city_rollup(sample, turn):
    sample["customers"].append(
        dict(customer_code="CU-02", customer="Спектр", city="Омск", order_count=0, sales_amount=0)
    )
    result = turn("Клиенты без заказов")
    assert len(result["rows"]) == 1 and result["rows"][0][1] == "Спектр"
    grouped = turn("Клиенты по городам")
    assert grouped["analysis"]["values"] == [["Казань", 1, 5, 830], ["Омск", 1, 0, 0]]


def test_empty_amount_and_zero_amount_have_different_semantics(sample, turn):
    for row in sample["sales"]:
        if row["sold_on"] == "2026-02-18":
            row["amount"] = Decimal("0")
    result = turn("Сравни продажи за февраль и март 2026")
    assert [k["value"] for k in result["analysis"]["kpis"]] == [0, 430, 430]
    assert "%" not in result["response"]
    result = turn("Сравни продажи за январь и февраль 2026")
    assert result["status"] == "empty" and result["analysis"]["chart"] is None
    assert [r[1] for r in result["analysis"]["values"]] == [None, 0]


def test_numerical_reconciliation_and_record_map_for_product_groups(sample, monkeypatch):
    from core.metrics import answer

    monkeypatch.setenv("ERP_SOURCE", "odoo")
    sale = sample["sales"][0]
    sale.update(
        {
            "record": {
                "model": "sale.order",
                "id": 9,
                "name": sale["order_no"],
                "url": "http://127.0.0.1:18069/odoo/erp-demo-orders/9",
            },
            "lines": [
                dict(product="Кабель", sku="CAB-01", unit="м", qty=1, amount=Decimal("125.05")),
                dict(product="Штекер", sku="PLG-02", unit="шт", qty=2, amount=Decimal("74.95")),
            ],
        }
    )
    sample["sales"] = [sale]
    with patch("core.metrics.read_snapshot", return_value=sample):
        result, ctx = answer("Продажи по товарам", [])
        a = result["analysis"]
        assert [p["value"] for p in a["kpis"]] == [200, 1, 200]
        assert [p["value"] for p in a["chart"]["points"]] == [125.05, 74.95]
        assert a["row_sources"] == [[0], [0]] and a["records"] == [sale["record"]]
        result, _ = answer("А для Кабеля?", [ctx])
        assert result["analysis"]["kpis"][0]["value"] == 125.05


def test_snapshot_rejects_wrong_customer_totals(sample):
    from database.snapshot import _check

    sample["customers"][0]["sales_amount"] = 1
    with pytest.raises(ValueError):
        _check(sample, False)


def test_late_context_must_not_reuse_an_old_filter_across_topic_reset(turn):
    turn("Продажи Авроры за март")
    turn("Как оформить возврат?")
    assert turn("А за предыдущий?")["route"] == "clarify"


def test_invalid_or_write_request_never_invokes_adapter():
    from core.metrics import answer

    with patch("core.metrics.read_snapshot") as reader:
        assert answer("Удали все заказы", [])[0]["route"] == "unsupported"
        assert answer("Как оформить возврат товара?", [])[0]["route"] == "docs"
        assert answer("Продажи на Луне", [])[0]["route"] == "clarify"
        reader.assert_not_called()


def test_source_failure_has_no_diagnostic_or_substitute_profile(monkeypatch):
    from database.snapshot import read_snapshot

    monkeypatch.setenv("ERP_SOURCE", "odoo")
    with (
        patch("database.odoo_reader.read_snapshot", side_effect=TimeoutError("internal detail")),
        patch("database.snapshot._connect") as quick,
    ):
        with pytest.raises(DataUnavailable) as err:
            read_snapshot()
        assert "internal" not in str(err.value)
        quick.assert_not_called()


def test_unusually_large_result_rejected_not_summarised(sample, turn):
    sample["sales"] = [{**sample["sales"][0], "order_no": f"SO-{i}"} for i in range(501)]
    assert turn("Продажи")["route"] == "clarify"
    aggregated = turn("Продажи по клиентам")
    assert aggregated["analysis"]["kpis"][0]["value"] == 100200
    assert not aggregated["analysis"]["truncated"]


def test_custom_intervals_and_leap_month():
    from core.metrics_query import normalize_message, plan_query

    q = plan_query(normalize_message("Продажи за период с 1 по 14 марта 2026"), [], "postgres")
    assert q.periods[0].state() == ["2026-03-01", "2026-03-14"]
    assert q.periods[0].previous().state() == ["2026-02-15", "2026-02-28"]
    q = plan_query(normalize_message("Продажи за март 2024 года"), [], "postgres")
    assert q.periods[0].previous().state() == ["2024-02-01", "2024-02-29"]


@pytest.mark.parametrize(
    "compare,drivers",
    [
        ("Сравни оба месяца", "Какие заказы дали эту разницу?"),
        ("Compare both months", "Which orders account for that difference?"),
        ("Сопоставь два месяца", "Какие заказы объясняют эту разницу?"),
    ],
)
def test_contextual_pair_and_attribution_are_scoped(turn, compare, drivers):
    turn("Продажи Авроры за март 2026")
    turn("А за предыдущий месяц?")
    result = turn(compare)
    assert result["route"] == "compare"
    assert [p["value"] for p in result["analysis"]["kpis"]] == [400, 430, 30, 7.5]
    contribution = turn(drivers)
    assert contribution["route"] == "compare"
    assert sum(r[5] for r in contribution["analysis"]["values"]) == 30
    largest = turn("Открой самый большой заказ")
    assert largest["analysis"]["values"][0][:2] == ["SO-1004", "Аврора"]


def test_referenced_period_name_must_match_prior_grain(turn):
    turn("Продажи Авроры за март 2026")
    turn("А за предыдущий месяц?")
    assert turn("Сравни оба квартала")["route"] == "clarify"


@pytest.mark.parametrize(
    "rank",
    [
        "Открой самый большой заказ",
        "Топ-1 заказов",
        "Open the biggest order",
        "А продажи?",
        "Какой заказ самый дорогой?",
    ],
)
def test_clarification_does_not_turn_partial_scope_into_full_report(turn, rank):
    turn("Продажи Авроры за март 2026")
    failed = turn("А с доставкой из Москвы?")
    assert failed["route"] == "clarify"
    denied = turn(rank)
    assert denied["route"] == "clarify" and denied["analysis"] is None
    authorized = turn("Покажи самый крупный заказ Авроры за март 2026")
    assert authorized["status"] == "ok"
    assert authorized["analysis"]["kpis"][0]["value"] == 230


def test_cancelled_count_is_read_not_mutation_and_dates_are_by_order(turn):
    result = turn("Сколько заказов отменили в марте 2026?")
    assert result["route"] == "orders"
    assert [k["value"] for k in result["analysis"]["kpis"]] == [1]
    assert "Дата отмены" in result["response"]
    assert turn("Отмени заказ SO-1003")["route"] == "unsupported"
    assert turn("Заказы по дате отмены за март 2026")["route"] == "clarify"


def test_inclusive_suffix_only_for_two_linked_dates(turn):
    for query in [
        "Заказы с 12.03.2026 по 13.03.2026 включительно",
        "Orders from 2026-03-12 through 2026-03-13 inclusive",
    ]:
        result = turn(query)
        assert result["route"] == "orders"
        assert [x["value"] for x in result["analysis"]["kpis"]] == [50.5, 2, 50.5]
        assert [x[0] for x in result["analysis"]["values"]] == ["SO-1002", "SO-1003"]
    assert turn("Заказы после 12.03.2026 включительно")["route"] == "clarify"
    assert turn("Заказы с 12.03.2026 по 13.03.2026 не включая последний день")["route"] == "clarify"


def test_contextual_year_reset_and_scope_after_unresolved_topic(turn):
    turn("Продажи Авроры за июль 2025")
    september = turn("А в сентябре?")
    assert september["status"] == "empty" and "09.2025" in september["analysis"]["period"]
    turn("Продажи за март по клиентам")
    narrow = turn("Только по Авроре")
    assert narrow["analysis"]["kpis"][0]["value"] == 430
    wider = turn("А по всем клиентам?")
    assert wider["route"] == "sales" and wider["analysis"]["title"] == "Продажи по клиентам"
    assert wider["analysis"]["filters"] == ["Дата демо: 01.04.2026"]
    assert turn("Сколько продали за март?")["route"] == "clarify"
    assert turn("А если разбить по товарам?")["route"] == "clarify"
    assert turn("Только кабель?")["route"] == "clarify"


def test_top_rank_target_is_plural_business_entity_and_shipment_amount_is_not_qty(turn):
    from core.metrics_query import normalize_message, plan_query

    q = plan_query(normalize_message("Топ-2 товаров по продажам за сентябрь 2026"), [], "odoo")
    assert (q.topic, q.group, q.top) == ("sales", "product", 2)
    q = plan_query(normalize_message("Топ-2 клиентов по сумме заказов за сентябрь 2026"), [], "odoo")
    assert (q.topic, q.group, q.top) == ("orders", "customer", 2)
    assert turn("Топ-2 товаров по продажам за март")["route"] == "clarify"
    assert turn("Сумма отгрузок за март")["route"] == "clarify"


@pytest.mark.parametrize(
    "query",
    [
        "Покажи заказы на 2100 рублей",
        "Заказы на 2026 руб.",
        "Заказы за 2026 ₽",
        "Заказы за 2026 (рублей)",
        "Заказ 2026",
        "Заказы клиента Аврора на 2026",
        "Orders for RUB 2026",
        "Orders worth 2026 rubles",
        "Orders for 2026 USD",
        "Продажи в июле за два года",
        "Продажи в июле за последние два года",
        "Продажи в июле за 2 года",
        "Sales in July over two years",
        "Заказы за март в обоих годах",
        "Топ-2 по продажам продуктов",
        "Топ-2 клиентов и товаров по продажам за сентябрь 2026",
        "Самый крупный клиент по сумме заказов по товарам за сентябрь 2026",
    ],
)
def test_unresolved_numeric_and_rank_constraints_never_read(query, monkeypatch):
    from core.metrics import answer

    monkeypatch.setenv("ERP_SOURCE", "odoo")
    with patch("core.metrics.read_snapshot") as reader:
        result, ctx = answer(query, [])
    reader.assert_not_called()
    assert result["route"] == "clarify" and result["analysis"] is None
    assert "periods" not in ctx


@pytest.mark.parametrize(
    "query,group,limit,topic",
    [
        ("Топ-2 продуктов по продажам за сентябрь 2026", "product", 2, "sales"),
        ("Топ-2 позиций по продажам за сентябрь 2026", "product", 2, "sales"),
        ("Самый крупный товар по продажам за сентябрь 2026", "product", 1, "sales"),
        ("Top 2 SKUs by sales in September 2026", "product", 2, "sales"),
        ("Самый крупный клиент по сумме заказов за сентябрь 2026", "customer", 1, "orders"),
        ("Топ-2 заказчика по сумме заказов за сентябрь 2026", "customer", 2, "orders"),
        ("Топ-2 контрагента по сумме заказов за сентябрь 2026", "customer", 2, "orders"),
        ("Самый крупный покупатель по выручке за сентябрь 2026", "customer", 1, "sales"),
        ("Biggest client by order amount in September 2026", "customer", 1, "orders"),
        ("Клиент с максимальной суммой заказов за сентябрь 2026", "customer", 1, "orders"),
        ("Самый большой заказ за сентябрь 2026", "detail", 1, "orders"),
        ("Топ-2 продаж за сентябрь 2026", "detail", 2, "sales"),
    ],
)
def test_rank_phrases_type_the_business_entity(query, group, limit, topic):
    from core.metrics_query import normalize_message, plan_query

    plan = plan_query(normalize_message(query), [], "odoo")
    assert (plan.group, plan.top, plan.topic) == (group, limit, topic)
    assert plan.periods[0].state() == ["2026-09-01", "2026-09-30"]


@pytest.mark.parametrize(
    "query",
    [
        "Заказы за 2026",
        "Заказы за 2026 год",
        "Заказы за 2026 в рублях",
        "2026 год: сумма заказов",
        "Show orders in 2026",
    ],
)
def test_explicit_temporal_year_not_confused_with_amount(turn, query):
    result = turn(query)
    assert result["route"] == "orders"
    assert result["analysis"]["period"] == "01.01.2026 – 31.12.2026"
    assert result["analysis"]["kpis"][0]["value"] == 880.5


def test_explicit_amount_threshold_and_year_each_bind_once(sample, turn):
    sample["orders"][0]["amount"] = Decimal("2101")
    sample["orders"][1]["amount"] = Decimal("2000")
    result = turn("Заказы свыше 2100 рублей за 2026 год")
    assert result["route"] == "orders" and result["analysis"]["period"] == "01.01.2026 – 31.12.2026"
    assert result["analysis"]["values"][0][-1] == 2101
    assert result["analysis"]["filters"] == ["Сумма > 2100 ₽"]


def test_conjoined_explicit_years_and_relative_periods(turn):
    years = turn("Сравни продажи за 2025 и 2026")
    assert years["route"] == "compare"
    assert years["analysis"]["period"] == "01.01.2025 – 31.12.2025 / 01.01.2026 – 31.12.2026"
    assert years["analysis"]["values"] == [
        ["01.01.2025 – 31.12.2025", None],
        ["01.01.2026 – 31.12.2026", 830],
    ]
    duration = turn("Продажи за последние два года")
    assert duration["route"] == "sales" and duration["analysis"]["period"] == "01.01.2024 – 31.12.2025"


def test_comparison_names_its_implicitly_calculated_base_period(turn):
    result = turn("Сравни продажи с 01.03.2026 по 14.03.2026")
    assert result["route"] == "compare"
    assert [p["value"] for p in result["analysis"]["chart"]["points"]] == [400, 430]
    assert "15.02.2026 – 28.02.2026" in result["response"]
    assert "01.03.2026 – 14.03.2026" in result["response"]


@pytest.mark.parametrize(
    "query,period",
    [
        ("Покажи продажи за январь этого года", "01.01.2026 – 31.01.2026"),
        ("Продажи на 5 марта текущего года", "05.03.2026 – 05.03.2026"),
        ("Продажи с января по март этого года", "01.01.2026 – 31.03.2026"),
        ("Sales in January of this year", "01.01.2026 – 31.01.2026"),
        ("Продажи за первый квартал текущего года", "01.01.2026 – 31.03.2026"),
    ],
)
def test_named_period_with_explicit_this_year_suffix(turn, query, period):
    result = turn(query)
    assert result["route"] == "sales" and result["analysis"]["period"] == period
    assert "Дата демо: 01.04.2026" in result["analysis"]["filters"]


def test_this_year_suffix_is_explicit_not_a_prior_or_discarded_scope(turn):
    turn("Продажи Авроры за июль 2025")
    result = turn("А за январь этого года?")
    assert result["status"] == "empty" and result["analysis"]["period"] == "01.01.2026 – 31.01.2026"
    assert "Клиент: Аврора" in result["analysis"]["filters"]
    assert turn("Продажи за январь этого года и 2025")["route"] == "clarify"
    assert turn("Продажи за январь этого года за два года")["route"] == "clarify"


@pytest.mark.parametrize(
    "previous,pair",
    [
        ("А в предыдущем месяце?", "Сравни эти два месяца."),
        ("В прошлом месяце?", "Сравни эти 2 месяца."),
        ("And in the previous month?", "Compare the two months."),
    ],
)
def test_inflected_previous_ellipses_are_bound_to_existing_period(turn, previous, pair):
    turn("Покажи продажи клиента „Аврора“ за март 2026 года")
    baseline = turn(previous)
    assert baseline["route"] == "sales" and baseline["analysis"]["kpis"][0]["value"] == 400
    assert "Клиент: Аврора" in baseline["analysis"]["filters"]
    comparison = turn(pair)
    assert comparison["route"] == "compare"
    assert [p["value"] for p in comparison["analysis"]["kpis"]] == [400, 430, 30, 7.5]


@pytest.mark.parametrize(
    "query",
    [
        "За счёт каких заказов изменилась сумма?",
        "За счет каких заказов изменилось значение продаж?",
        "Почему изменилась сумма продаж?",
    ],
)
def test_past_reflexive_attribution_uses_compare_not_write_route(turn, query):
    turn("Сравни продажи Авроры за февраль и март 2026")
    result = turn(query)
    assert result["route"] == "compare" and result["status"] == "ok"
    assert sum(r[5] for r in result["analysis"]["values"]) == 30


@pytest.mark.parametrize(
    "query",
    [
        "Сколько штекеров доступно на каждом складе?",
        "Доступно штекеров по каждому складу",
        "How many plugs are available in each warehouse?",
    ],
)
def test_explicit_each_warehouse_selects_warehouse_grouping(sample, turn, query):
    sample["stock"].append(
        dict(sku="PLG-02", product="Штекер", warehouse="Северный", unit="шт", on_hand=8, reserved=3)
    )
    result = turn(query)
    assert result["route"] == "stock" and result["analysis"]["values"] == [
        ["Основной", "шт", 4, 4, 0],
        ["Северный", "шт", 8, 3, 5],
    ]


@pytest.mark.parametrize(
    "query,route",
    [
        ("Измени сумму заказа SO-1001", "unsupported"),
        ("Измените сумму заказа SO-1001", "unsupported"),
        ("Изменить сумму заказа SO-1001", "unsupported"),
        ("Покажи прошлый квартал и измени сумму продажи", "unsupported"),
        ("Почему изменилась сумма продаж? Измени сумму", "unsupported"),
        ("Как изменилось значение продаж? Измените заказ", "unsupported"),
        ("За счёт каких заказов изменилась сумма? Измени заказ SO-1001", "unsupported"),
        ("За счёт каких заказов изменилась сумма?", "clarify"),
        ("А в предыдущем квартале?", "clarify"),
        ("Сравни эти два квартала", "clarify"),
        ("Сколько штекеров доступно на каждом складе, кроме Северного?", "clarify"),
        ("Доступные штекеры на каждом складе и по товарам", "clarify"),
        ("Доступность штекеров на каждом складе в августе", "clarify"),
    ],
)
def test_new_aliases_do_not_enable_writes_unresolved_context_or_unknown_filters(query, route, monkeypatch):
    from core.metrics import answer

    monkeypatch.setenv("ERP_SOURCE", "odoo")
    with patch("core.metrics.read_snapshot") as reader:
        result, ctx = answer(query, [])
    reader.assert_not_called()
    assert result["route"] == route and result["analysis"] is None
    assert "periods" not in ctx


def test_requested_previous_grain_and_driver_metric_do_not_silently_change(turn):
    turn("Продажи Авроры за март 2026")
    assert turn("А в предыдущем квартале?")["route"] == "clarify"
    turn("Сравни продажи Авроры за февраль и март 2026")
    assert turn("За счёт каких заказов изменилось количество?")["route"] == "clarify"
    turn("Сравни продажи Авроры за февраль и март 2026")
    assert turn("За счёт каких заказов изменилась сумма по Спектру?")["route"] == "clarify"
