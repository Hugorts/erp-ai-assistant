"""Contract tests. No database or external service is contacted."""

import os
import secrets
import unittest
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import database
from database import postgres_client as pg


class DatabaseContract(unittest.TestCase):
    def test_known_reports_only(self):
        self.assertEqual(set(pg.REPORTS), {"customers", "orders", "sales", "stock", "moves"})
        for report in pg.REPORTS.values():
            self.assertIn("%(term)s", report.sql)
            self.assertIn("LIMIT %(limit)s", report.sql)
            self.assertIn("FROM erp_api.", report.sql)
            self.assertNotIn(";", report.sql)
            self.assertTrue(report.sql.strip().startswith("SELECT "))

    @patch.object(pg, "_connect")
    def test_unknown_intent_and_invalid_filters_do_not_query(self, connect):
        for intent, term in [("payments", None), ("sales", "  "), ("orders", "я" * 81)]:
            answer = database.query(intent, term)
            self.assertEqual(answer["status"], "clarify")
            self.assertEqual(answer["rows"], [])
            self.assertEqual(answer["sources"], [])
        connect.assert_not_called()

    @patch.object(pg, "_connect")
    def test_typed_parameters_and_decimal_format(self, connect):
        conn = connect.return_value
        cursor = conn.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = [
            {
                "sold_on": date(2026, 3, 5),
                "order_no": "SO-1002",
                "customer": "Спектр",
                "amount": Decimal("1234567.89"),
            }
        ]
        answer = database.query("sales", "  СПЕКТР ")
        self.assertEqual(answer["rows"], [["05.03.2026", "SO-1002", "Спектр", "1 234 567,89 ₽"]])
        self.assertIn("1 234 567,89 ₽", answer["response"])
        cursor.execute.assert_called_once_with(
            pg.REPORTS["sales"].sql, {"term": "спектр", "limit": pg.LIMIT + 1}
        )
        conn.set_session.assert_called_once_with(readonly=True)
        conn.close.assert_called_once()

    @patch.object(pg, "_connect")
    def test_truncation_does_not_imply_a_grand_total(self, connect):
        cursor = connect.return_value.cursor.return_value.__enter__.return_value
        cursor.fetchall.return_value = [
            {
                "sold_on": date(2026, 3, 4),
                "order_no": f"SO-{1000 + n}",
                "customer": "Аврора",
                "amount": Decimal("100.00"),
            }
            for n in range(pg.LIMIT + 1)
        ]
        answer = database.query("sales")
        self.assertEqual(len(answer["rows"]), pg.LIMIT)
        self.assertIn(f"первые {pg.LIMIT}", answer["response"])
        self.assertNotIn("₽", answer["response"])

    @patch.object(pg, "_connect", side_effect=OSError("internal diagnostics"))
    def test_unavailable_is_not_an_empty_report(self, connect):
        self.assertFalse(database.check())
        with self.assertRaises(database.DataUnavailable) as caught:
            database.query("stock")
        self.assertNotIn("diagnostics", str(caught.exception))

    @patch.object(pg, "_connect")
    def test_query_error_also_closes_connection(self, connect):
        cursor = connect.return_value.cursor.return_value.__enter__.return_value
        cursor.execute.side_effect = OSError("unavailable")
        with self.assertRaises(database.DataUnavailable):
            database.query("sales")
        connect.return_value.close.assert_called_once()

    @patch.dict(os.environ, {}, clear=True)
    def test_tcp_requires_secret_file(self):
        with patch("psycopg2.connect") as connect:
            self.assertFalse(database.check())
            connect.assert_not_called()

    @patch.dict(
        os.environ,
        {"ERP_MODE": "connected", "ERP_DB_HOST": "reporting.example", "ERP_DB_SSLMODE": "disable"},
        clear=True,
    )
    def test_remote_mode_requires_verified_tls(self):
        with self.assertRaisesRegex(ValueError, "Invalid reporting configuration"):
            pg._connection_options()

    @patch.dict(os.environ, {"ERP_DB_HOST": "reporting.example"}, clear=True)
    def test_demo_cannot_target_remote_reporting(self):
        with self.assertRaisesRegex(ValueError, "Invalid reporting configuration"):
            pg._connection_options()

    @patch.dict(
        os.environ,
        {"ERP_MODE": "connected", "ERP_DB_HOST": "reporting.example", "ERP_DB_PASSWORD_FILE": "fixture"},
        clear=True,
    )
    @patch.object(pg, "Path")
    def test_connected_defaults_use_verify_full_and_timeouts(self, path):
        # No file is read and no connection is opened.
        import stat

        path.return_value.lstat.return_value.st_size = 24
        path.return_value.lstat.return_value.st_mode = stat.S_IFREG | 0o600
        path.return_value.lstat.return_value.st_nlink = 1
        path.return_value.resolve.return_value.is_relative_to.return_value = False
        path.return_value.resolve.return_value.__ne__.return_value = False
        path.return_value.read_text.return_value = secrets.token_urlsafe(16) + "\n"
        options = pg._connection_options()
        self.assertEqual(options["sslmode"], "verify-full")
        self.assertEqual(options["user"], "erp_reader")
        self.assertEqual(options["connect_timeout"], 3)
        self.assertIn("statement_timeout=2000", options["options"])
        self.assertIn("default_transaction_read_only=on", options["options"])

    @patch.dict(os.environ, {"ERP_DB_USER": "analyst"}, clear=True)
    def test_only_dedicated_reader_is_supported(self):
        with self.assertRaises(ValueError):
            pg._connection_options()
