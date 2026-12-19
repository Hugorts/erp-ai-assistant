"""Contract tests for the documentation path. No network or database required."""

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from rag import check, search


class DemoSearchTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, ERP_MODE="demo", ERP_DOCS_DIR="not-an-import")
        env.start()
        self.addCleanup(env.stop)

    def test_examples_are_grounded_in_the_right_section(self):
        self.assertTrue(check())
        docs = [
            (Path(__file__).parents[1] / "knowledge_base" / name).read_text(encoding="utf-8")
            for name in ("customers.md", "sales.md", "inventory.md")
        ]
        cases = (
            ("Как создать заказ?", "создать заказ", "клиента"),
            ("Как подтвердить заказ?", "подтвердить заказ", "подтверждён"),
            ("Как отменить заказ?", "отменить заказ", "резерв"),
            ("Как оформить возврат товара?", "возврат товара", "отгрузк"),
            ("Как оформить перемещение?", "перемещение", "назначения"),
            ("Что такое доступный остаток?", "доступный остаток", "150 м"),
            ("Что такое резерв?", "резерв", "подтверждён"),
            ("Как рассчитываются продажи?", "продажи", "выполнен"),
            ("Как создать карточку клиента?", "карточку клиента", "дубл"),
            ("Как проверить остатки на складе?", "проверить остатки", "склад"),
        )
        for question, heading, evidence in cases:
            with self.subTest(question=question):
                result = search(question)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["columns"], [])
                self.assertEqual(result["rows"], [])
                self.assertEqual(len(result["sources"]), 1)
                source = result["sources"][0]
                self.assertEqual(set(source), {"title", "detail"})
                self.assertIn("Демо", source["title"])
                self.assertIn(heading, source["title"].lower())
                self.assertIn(evidence, result["response"].lower())
                self.assertIn(source["detail"], result["response"])
                self.assertLessEqual(len(source["detail"]), 360)
                self.assertTrue(any(source["detail"] in text for text in docs))

    def test_concept_aliases_not_just_exact_queries(self):
        cases = (
            ("Как ВЕРНУТЬ товар?", "возврат товара"),
            ("Как завести новый заказ на продажу в ERP?", "создать заказ"),
            ("Как аннулировать заказ?", "отменить заказ"),
            ("Как переместить товар между складами?", "перемещение"),
            ("Что такое свободный запас?", "доступный остаток"),
            ("Что означает бронь?", "резерв"),
            ("Как посчитать выручку?", "продажи"),
            ("Где найти историю заказов покупателя?", "историю заказов"),
            ("Как завести покупателя?", "карточку клиента"),
            ("Как добавить товар?", "карточку товара"),
            ("Зачем нужен резерв?", "резерв"),
            ("Подскажи, как оформить возврат?", "возврат товара"),
            ("Что такое физический остаток?", "физический остаток"),
            ("Как вернуть отгруженный товар?", "возврат товара"),
            ("Где находятся остатки на складе?", "проверить остатки"),
        )
        for question, heading in cases:
            with self.subTest(question=question):
                result = search(question)
                self.assertEqual(result["status"], "ok")
                self.assertIn(heading, result["sources"][0]["title"].lower())

    def test_insufficient_evidence_is_not_a_nearest_neighbour_answer(self):
        for question in (
            "Как настроить отпуск сотрудника?",
            "Как оформить командировку?",
            "Как отменить подписку?",
            "Как оформить возврат денег?",
            "Как вернуть товар поставщику?",
            "Как создать заказ на закупку?",
            "Как изменить валюту заказа?",
            "Как настроить автоматическую рассылку клиентам?",
            "Как оформить?",
            "Что такое?",
            "",
            "?!",
            "заказ " * 300,
        ):
            with self.subTest(question=question[:50]):
                result = search(question)
                self.assertEqual(result["status"], "empty")
                self.assertEqual(result["sources"], [])
                self.assertTrue(result["response"])

    def test_connected_without_custom_documents_labels_the_fixture(self):
        with patch.dict(os.environ, ERP_MODE="connected", ERP_DOCS_DIR=""):
            result = search("Как создать заказ?")
        self.assertEqual(result["status"], "ok")
        self.assertIn("демо", result["response"].lower())
        self.assertIn("Демо", result["sources"][0]["title"])
