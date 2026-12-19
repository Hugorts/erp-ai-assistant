"""Opt in with ERP_TEST_DATABASE=1 and a dedicated database seeded by demo.sql."""

import os
import unittest

from database import check, query


@unittest.skipUnless(os.getenv("ERP_TEST_DATABASE") == "1", "requires the isolated demo seed")
class SeedReports(unittest.TestCase):
    def test_access_and_all_five_reports(self):
        self.assertTrue(check())
        expected = {"customers": 5, "orders": 8, "sales": 4, "stock": 5, "moves": 12}
        for intent, total in expected.items():
            with self.subTest(intent=intent):
                report = query(intent)
                self.assertEqual(set(report), {"status", "columns", "rows", "response", "sources"})
                self.assertEqual(report["status"], "ok")
                self.assertEqual(len(report["rows"]), total)
                self.assertEqual(set(report["sources"][0]), {"title", "detail"})
                for row in report["rows"]:
                    self.assertEqual(len(row), len(report["columns"]))
                    self.assertTrue(all(isinstance(field, str) for field in row))

    def test_customers_include_zero_activity(self):
        self.assertEqual(query("customers", "Маяк")["rows"], [["CU-05", "Маяк", "Москва", "0", "0 ₽"]])
        self.assertEqual(
            query("customers", "cu-01")["rows"], [["CU-01", "Аврора", "Казань", "3", "22 500 ₽"]]
        )
        for intent, term in [("orders", "Маяк"), ("stock", "Бумага"), ("sales", "SO-1003")]:
            result = query(intent, term)
            self.assertEqual(result["status"], "empty")
            self.assertEqual(result["rows"], [])
            self.assertTrue(result["sources"])

    def test_orders_and_sales_use_different_populations(self):
        self.assertIn("40 100 ₽", query("orders")["response"])
        self.assertIn("30 600 ₽", query("sales")["response"])
        orders = query("orders", "аврора")
        self.assertEqual(orders["response"], "Аврора: 3 заказа на 26 100 ₽.")
        self.assertEqual([row[0] for row in orders["rows"]], ["SO-1006", "SO-1004", "SO-1001"])
        sales = query("sales", "Аврора")
        self.assertEqual(sales["response"], "Аврора: 2 продажи на 22 500 ₽.")
        self.assertEqual(
            sales["rows"],
            [
                ["10.03.2026", "SO-1004", "Аврора", "9 900 ₽"],
                ["04.03.2026", "SO-1001", "Аврора", "12 600 ₽"],
            ],
        )
        self.assertEqual(query("sales", "CU-01"), sales)

    def test_order_lookup_and_cancellation(self):
        self.assertEqual(
            query("orders", "so-1001")["rows"],
            [["SO-1001", "02.03.2026", "Аврора", "Выполнен", "12 600 ₽"]],
        )
        self.assertEqual(query("orders", "SO-1003")["rows"][0][3], "Отменён")
        self.assertEqual(query("sales", "SO-1006")["status"], "empty")
        self.assertNotIn("30 000 ₽", query("orders", "Орбита")["response"])

    def test_cable_stock_and_transfer(self):
        stock = query("stock", "КАБЕЛЬ")
        self.assertEqual(stock, query("stock", "CAB-01"))
        self.assertEqual(
            stock["rows"],
            [
                ["CAB-01", "Кабель", "Основной", "120 м", "30 м", "90 м"],
                ["CAB-01", "Кабель", "Северный", "60 м", "0 м", "60 м"],
            ],
        )
        for value in ("180 м", "30 м", "150 м"):
            self.assertIn(value, stock["response"])
        movements = query("moves", "Кабель")
        self.assertEqual(len(movements["rows"]), 4)
        self.assertEqual(
            movements["rows"][1],
            ["06.03.2026", "Перемещение", "Кабель", "80 м", "Основной", "Северный", "TR-001"],
        )

    def test_reconcile_physical_counts_to_moves_without_mixing_units(self):
        balances = {}
        for _, _, product, amount, origin, destination, _ in query("moves")["rows"]:
            quantity, unit = amount.split()
            for sign, site in [(-1, origin), (1, destination)]:
                if site in {"Основной", "Северный"}:
                    key = (product, site, unit)
                    balances[key] = balances.get(key, 0) + sign * int(quantity)
        for _, product, site, on_hand, reserved, available in query("stock")["rows"]:
            quantity, unit = on_hand.split()
            self.assertEqual(balances.pop((product, site, unit)), int(quantity))
            self.assertEqual(int(quantity) - int(reserved.split()[0]), int(available.split()[0]))
        self.assertEqual(balances, {})
