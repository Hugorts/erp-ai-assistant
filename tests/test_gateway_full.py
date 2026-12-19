"""Verify that the live acceptance oracle rejects ungrounded or stale text."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from scripts import model_workspace as probe

APPROVED = ["Продажи: 80 000 ₽.", "Период: март.", "Один заказ на 44 000 ₽."]


@pytest.mark.parametrize(
    "text,light,expected",
    [
        (APPROVED[1], False, 1),
        (APPROVED[2], True, 1),
        (" ".join(APPROVED[1:]), False, 2),
        (" ".join(APPROVED[1:]), True, None),
        ("Один заказ на 44 001 ₽.", False, None),
        (APPROVED[1] + " " + APPROVED[1], False, None),
        (APPROVED[1] + " Не было спроса.", False, None),
        (APPROVED[0], False, None),
    ],
)
def test_oracle(text, light, expected):
    answer = SimpleNamespace(response=APPROVED[0], model="test", generated=True, explanation=text)
    with patch.object(probe, "facts", return_value=APPROVED):
        if expected is None:
            with pytest.raises(AssertionError):
                probe.check_insight(answer, "test", light)
        else:
            assert probe.check_insight(answer, "test", light) == expected


def test_turn_without_extra_facts():
    answer = SimpleNamespace(response=APPROVED[0], model=None, generated=False, explanation=None)
    with patch.object(probe, "facts", return_value=APPROVED[:1]):
        assert probe.check_insight(answer, "test", True) == 0
