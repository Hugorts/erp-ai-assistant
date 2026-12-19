"""Fixed signed localhost transport. No ERP login or database credential."""

import hmac
import json
import math
import os
import re
import secrets
import stat
import time
from datetime import date
from http.client import HTTPConnection, HTTPException
from pathlib import Path

from .postgres_client import DataUnavailable

_PRIVATE = Path(__file__).resolve().parents[2] / "internal" / "odoo19" / "reader.key"
_ENDPOINT = "/erp-demo/snapshot-v1"
_MAX = 1_000_000
_LINKS = {
    "customers": ("res.partner", "customers"),
    "orders": ("sale.order", "orders"),
    "sales": ("sale.order", "orders"),
    "stock": ("stock.quant", "stock"),
    "moves": ("stock.picking", "moves"),
}
_FIELDS = {
    "customers": "customer_code customer city order_count sales_amount",
    "orders": "order_no ordered_on customer_code customer state amount lines",
    "sales": "sold_on order_no customer_code customer amount lines",
    "stock": "sku product warehouse unit on_hand reserved",
    "moves": "moved_on kind sku product qty unit origin destination document order_no",
    "line": "sku product unit qty amount",
}
_OPTIONS = {
    "state": {"confirmed", "completed", "cancelled"},
    "unit": {"шт", "м"},
    "kind": {"receipt", "shipment", "transfer", "return"},
}


def _key():
    directory = _PRIVATE.parent.stat()
    if _PRIVATE.resolve() != _PRIVATE or directory.st_mode & 0o077 or directory.st_uid != os.getuid():
        raise ValueError
    with os.fdopen(os.open(_PRIVATE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        s = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(s.st_mode)
            or s.st_mode & 0o077
            or s.st_nlink != 1
            or s.st_uid != os.getuid()
            or s.st_size != 64
        ):
            raise ValueError
        key = stream.read(65)
    if not re.fullmatch(b"[a-f0-9]{64}", key):
        raise ValueError
    return key


def _fetch():
    key = _key()
    tag = f"{int(time.time())}:{secrets.token_hex(16)}"
    proof = hmac.new(key, f"GET {_ENDPOINT}\n{tag}".encode(), "sha256").hexdigest()
    # HTTPConnection ignores environment proxies and never follows redirects.
    conn = HTTPConnection("127.0.0.1", 18069, timeout=4)
    try:
        conn.request("GET", _ENDPOINT, headers={"X-ERP-Challenge": tag, "X-ERP-Proof": proof})
        response = conn.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError
        body = response.read(_MAX + 1)
        if len(body) > _MAX:
            raise ValueError
        received = response.getheader("X-ERP-Response", "")
        expected = hmac.new(key, b"RESPONSE\n" + tag.encode() + b"\n" + body, "sha256").hexdigest()
        if not hmac.compare_digest(received, expected):
            raise ValueError
        return json.loads(body)
    finally:
        conn.close()


def _text(value):
    return isinstance(value, str) and 0 < len(value) <= 120 and value.isprintable()


def _validate_row(kind, row):
    required = set(_FIELDS[kind].split())
    if kind != "line":
        required.add("record")
    if not isinstance(row, dict) or set(row) != required:
        raise ValueError
    for field, value in row.items():
        if field == "record":
            model, path = _LINKS[kind]
            if (
                not isinstance(value, dict)
                or set(value) != {"model", "id", "name"}
                or value["model"] != model
                or type(value["id"]) is not int
                or not 1 <= value["id"] <= 2_147_483_647
                or not _text(value["name"])
            ):
                raise ValueError
            # Construct canonical web links locally; never trust a returned URL.
            value["url"] = f"http://127.0.0.1:18069/odoo/erp-demo-{path}/{value['id']}"
        elif field == "lines":
            if not isinstance(value, list) or not 1 <= len(value) <= 100:
                raise ValueError
            for line in value:
                _validate_row("line", line)
        elif field in {"amount", "qty", "order_count", "sales_amount", "on_hand", "reserved"}:
            if type(value) not in (int, float) or not 0 <= value <= 1e12 or not math.isfinite(value):
                raise ValueError
        elif field in {"ordered_on", "sold_on", "moved_on"}:
            if not _text(value) or date.fromisoformat(value).isoformat() != value:
                raise ValueError
        elif kind == "moves" and field in {"order_no", "origin", "destination"} and value is None:
            continue
        elif not _text(value) or (field in _OPTIONS and value not in _OPTIONS[field]):
            raise ValueError


def read_snapshot() -> dict[str, list[dict]]:
    """One current, complete, access-checked snapshot. Never fall back to demo.sql."""
    try:
        data = _fetch()
        if not isinstance(data, dict) or data.keys() != _LINKS.keys():
            raise ValueError
        for kind, rows in data.items():
            if not isinstance(rows, list) or not 1 <= len(rows) <= 2000:
                raise ValueError
            for row in rows:
                _validate_row(kind, row)
        return data
    except (OSError, HTTPException, ValueError, TypeError, RecursionError, ArithmeticError, KeyError):
        raise DataUnavailable("Демонстрационная Odoo недоступна или вернула неполные данные.") from None


def check() -> bool:
    """Check the authenticated contract, not just the Odoo web listener."""
    try:
        read_snapshot()
        return True
    except DataUnavailable:
        return False
