"""Fixed signed transport + optional real Odoo 19 contract tests."""

import os
import secrets
import stat
import tempfile
import unittest
from collections import Counter
from copy import deepcopy
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from database import DataUnavailable
from database import odoo_reader as reader
from odoo_demo import manage


class Transport(unittest.TestCase):
    def test_links_canonical_and_no_untrusted_fields(self):
        raw = {
            "customer": "Аврора",
            "customer_code": "CU-01",
            "city": "Казань",
            "order_count": 1,
            "sales_amount": 20,
            "record": {"model": "res.partner", "id": 13, "name": "Аврора"},
        }
        for change in ({"model": "res.users"}, {"id": True}, {"id": 0}, {"url": "untrusted"}):
            row = deepcopy(raw)
            row["record"].update(change)
            with self.assertRaises(ValueError):
                reader._validate_row("customers", row)
        reader._validate_row("customers", raw)
        self.assertEqual(raw["record"]["url"], "http://127.0.0.1:18069/odoo/erp-demo-customers/13")

    def test_numbers_and_units_are_not_guessable(self):
        valid = dict(sku="CAB-01", product="Кабель", qty=10.0, amount=50, unit="м")
        reader._validate_row("line", valid)
        for change in ({"qty": False}, {"amount": float("nan")}, {"unit": "кг"}, {"unit": None}):
            with self.assertRaises(ValueError):
                reader._validate_row("line", {**valid, **change})

    def test_partial_or_malformed_snapshot_fails_closed(self):
        for result in (None, [], {"orders": []}, {k: [] for k in reader._LINKS}):
            with patch.object(reader, "_fetch", return_value=result):
                self.assertFalse(reader.check())
                with self.assertRaises(DataUnavailable):
                    reader.read_snapshot()

    def test_missing_private_key_does_not_make_request(self):
        with (
            patch.object(reader, "_key", side_effect=OSError),
            patch.object(reader, "HTTPConnection") as conn,
        ):
            self.assertFalse(reader.check())
            conn.assert_not_called()

    def test_transport_timeout_is_not_returned_to_users(self):
        with patch.object(reader, "_fetch", side_effect=TimeoutError("fixture")):
            with self.assertRaises(DataUnavailable) as ex:
                reader.read_snapshot()
            self.assertNotIn("fixture", str(ex.exception))

    def test_private_material_is_outside_the_repo_and_owner_only(self):
        self.assertEqual(reader._PRIVATE, manage.STATE / "reader.key")
        self.assertNotIn(manage.HERE.parent, reader._PRIVATE.parents)
        with tempfile.TemporaryDirectory() as directory:
            key = Path(directory).resolve() / "reader.key"
            key.write_text(secrets.token_hex(32))
            with patch.object(reader, "_PRIVATE", key):
                key.chmod(stat.S_IRUSR)
                self.assertEqual(len(reader._key()), 64)
                key.chmod(stat.S_IRUSR | stat.S_IROTH)
                with self.assertRaises(ValueError):
                    reader._key()

    @patch.object(reader, "_key")
    @patch.object(reader, "HTTPConnection")
    def test_no_redirect_or_unverified_data(self, http, key):
        key.return_value = secrets.token_hex(32).encode()
        response = http.return_value.getresponse.return_value
        response.status = 302
        self.assertFalse(reader.check())
        response.read.assert_not_called()
        response.status = 200
        response.headers.get_content_type.return_value = "application/json"
        response.read.return_value = b"{}"
        response.getheader.return_value = ""
        with self.assertRaises(ValueError):
            reader._fetch()
        response.read.return_value = b"x" * (reader._MAX + 1)
        with self.assertRaises(ValueError):
            reader._fetch()
        self.assertTrue(all(call.args == ("127.0.0.1", 18069) for call in http.call_args_list))
        self.assertEqual(http.return_value.close.call_count, 3)

    def test_checkout_conflicts_fail_before_lifecycle_actions(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(
                manage,
                "docker",
                side_effect=["unix:///private/test", "erp_analyst19-web-1|another-checkout"],
            ),
        ):
            with self.assertRaises(SystemExit):
                manage.guard()
        with patch.dict(os.environ, {"DOCKER_HOST": "not-local"}), patch.object(manage, "docker") as daemon:
            with self.assertRaises(SystemExit):
                manage.guard()
            daemon.assert_not_called()

    def test_conflicting_port_does_not_start_or_mutate_anything(self):
        with (
            patch("sys.argv", ["manage.py", "start"]),
            patch.object(manage, "guard", return_value=set()),
            patch("socket.socket") as sock,
            patch.object(manage, "compose") as compose,
            patch.object(manage, "credentials") as credentials,
        ):
            sock.return_value.__enter__.return_value.bind.side_effect = OSError
            with self.assertRaisesRegex(SystemExit, "Port 18069"):
                manage.run()
            compose.assert_not_called()
            credentials.assert_not_called()

    def test_subnet_overlap_stops_before_bootstrap(self):
        fake_config = (
            '{"services": {}, "networks":{"isolated":{"ipam":{"config":[{"subnet":"10.0.0.0/28"}]}}}}'
        )
        with patch.object(
            manage, "docker", side_effect=[fake_config, "another-network", '[{"Subnet":"10.0.0.0/16"}]']
        ):
            with self.assertRaisesRegex(SystemExit, "overlaps"):
                manage.preflight()

    def test_health_is_not_any_successful_response(self):
        with patch.object(manage, "HTTPConnection") as conn:
            reply = conn.return_value.getresponse.return_value
            reply.status = 200
            for body in (b"[]", b"unrelated", b'{"status":"fail"}'):
                reply.read.return_value = body
                self.assertFalse(manage.healthy())
            reply.read.return_value = b'{"status":"pass"}'
            self.assertTrue(manage.healthy())

    def test_demo_start_rejects_bad_key_format(self):
        with tempfile.TemporaryDirectory() as root:
            with patch.object(manage, "STATE", Path(root).resolve()):
                manage.credentials(True)
                (manage.STATE / "reader.key").write_text("!" * 64)
                with self.assertRaisesRegex(SystemExit, "file invalid"):
                    manage.credentials(False)

    def test_reset_requires_explicit_confirmation(self):
        with (
            patch("sys.argv", ["manage.py", "reset"]),
            patch.object(manage, "guard", return_value={"erp_analyst19-web-1"}),
            patch.object(manage, "compose") as compose,
        ):
            with self.assertRaises(SystemExit):
                manage.run()
            compose.assert_not_called()


@unittest.skipUnless(os.getenv("ERP_ODOO_LIVE") == "1", "Set ERP_ODOO_LIVE=1 for the isolated Odoo profile")
class LiveOdoo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = reader.read_snapshot()

    def test_full_scope_and_customers(self):
        self.assertEqual(
            {k: len(v) for k, v in self.data.items()},
            {"orders": 31, "sales": 23, "customers": 5, "moves": 58, "stock": 8},
        )
        customers = {c["customer"]: c for c in self.data["customers"]}
        self.assertEqual(customers["Маяк"]["order_count"], 0)
        self.assertEqual(customers["Аврора"]["sales_amount"], 198550)
        self.assertEqual(len({r["record"]["url"] for rows in self.data.values() for r in rows}), 74)

    def test_order_lines_reconcile_with_invoice_controls(self):
        totals, counts = Counter(), Counter()
        for order in self.data["orders"]:
            amount = sum(line["amount"] for line in order["lines"])
            self.assertEqual(amount, order["amount"])
            totals[order["state"]] += amount
            counts[order["state"]] += 1
        self.assertEqual(totals, {"completed": 302640, "cancelled": 52500, "confirmed": 15260})
        self.assertEqual(counts, {"completed": 23, "cancelled": 4, "confirmed": 4})

    def test_sales_and_period_boundaries(self):
        client = [r for r in self.data["sales"] if r["customer"] == "Аврора"]
        quarters = Counter()
        for r in client:
            quarters[(int(r["sold_on"][5:7]) - 1) // 3 + 1] += r["amount"]
        self.assertEqual(quarters, {1: 30950, 2: 62300, 3: 105300})
        self.assertEqual(max(client, key=lambda r: r["amount"])["order_no"], "SO-1026")
        self.assertEqual(
            next(r for r in self.data["sales"] if r["order_no"] == "SO-1018")["sold_on"], "2026-07-02"
        )

    def test_independent_stock_controls(self):
        actual = {(r["warehouse"], r["sku"]): (r["on_hand"], r["reserved"]) for r in self.data["stock"]}
        self.assertEqual(
            actual,
            {
                ("Основной", "CAB-01"): (785, 30),
                ("Основной", "PLG-02"): (76, 6),
                ("Основной", "LMP-03"): (82, 3),
                ("Основной", "SKT-04"): (187, 0),
                ("Северный", "CAB-01"): (250, 45),
                ("Северный", "PLG-02"): (90, 0),
                ("Северный", "LMP-03"): (16, 0),
                ("Северный", "SKT-04"): (39, 4),
            },
        )

    def test_document_grain_and_returns(self):
        by_document = {r["document"]: r["kind"] for r in self.data["moves"]}
        self.assertEqual(
            Counter(by_document.values()), {"receipt": 3, "transfer": 2, "shipment": 23, "return": 2}
        )
        self.assertEqual(
            {(r["order_no"], r["sku"], r["qty"]) for r in self.data["moves"] if r["kind"] == "return"},
            {("SO-1010", "CAB-01", 10), ("SO-1023", "SKT-04", 3)},
        )

    def test_unsigned_requests_are_rejected(self):
        client = HTTPConnection("127.0.0.1", 18069, timeout=5)
        try:
            client.request("GET", reader._ENDPOINT)
            self.assertEqual(client.getresponse().status, 403)
        finally:
            client.close()
