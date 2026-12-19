"""Model candidates refer to the displayed synthetic rows, not generated arithmetic."""

import os

import pytest

from app.contracts import Result
from core.flow import evidence, facts

pytestmark = pytest.mark.skipif(os.getenv("ERP_TEST_DATABASE") != "1", reason="Disposable demo only")


@pytest.mark.parametrize(
    "query,clue",
    [
        ("Покажи заказы клиента Аврора", "26 100 ₽"),
        ("Заказы", "отменённые"),
        ("Какие остатки товара Кабель?", "вычитаем резерв"),
        ("Движения товара Кабель", "уникальных номеров"),
        ("Список клиентов", "всех статусов"),
        ("Почему сумма заказов отличается от объёма продаж?", "Ненулевой вклад"),
        ("Продажи по дням", "Максимум на графике"),
    ],
)
def test_candidate_insights(query, clue):
    data, _ = evidence(query, [])
    result = Result.model_validate(data)
    candidates = facts(result)
    assert candidates[0] == result.response
    assert clue in " ".join(candidates[1:])
    assert not any(line.startswith("Показатель ") or "http://" in line for line in candidates[1:])
