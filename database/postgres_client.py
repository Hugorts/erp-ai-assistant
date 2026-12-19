"""One read-only connection per report. Neither caller nor model supplies SQL."""

import os
import re
import stat
from contextlib import closing
from pathlib import Path
from types import MappingProxyType
from typing import NamedTuple
from unicodedata import normalize

import psycopg2
from psycopg2.extras import RealDictCursor

from .result_formatter import render


class DataUnavailable(Exception):
    """The service could not safely read the configured reporting source."""


class Report(NamedTuple):
    title: str
    detail: str
    columns: tuple[str, ...]
    sql: str


LIMIT = 25
REPORTS = MappingProxyType(
    {
        "customers": Report(
            "Клиенты",
            "Заказы всех статусов. Продажи только по выполненным заказам.",
            ("Код", "Клиент", "Город", "Заказов", "Продажи"),
            """
        SELECT customer_code, customer, city, order_count, sales_amount
        FROM erp_api.customers
        WHERE %(term)s::text IS NULL
           OR lower(customer COLLATE "pg_unicode_fast") = %(term)s
           OR lower(customer_code) = %(term)s
        ORDER BY customer_code
        LIMIT %(limit)s
        """,
        ),
        "orders": Report(
            "Заказы",
            "Все статусы. Отменённые заказы не входят в итоговую сумму.",
            ("Заказ", "Дата", "Клиент", "Статус", "Сумма"),
            """
        SELECT order_no, ordered_on, customer, state, amount
        FROM erp_api.orders
        WHERE %(term)s::text IS NULL
           OR lower(customer COLLATE "pg_unicode_fast") = %(term)s
           OR lower(customer_code) = %(term)s OR lower(order_no) = %(term)s
        ORDER BY ordered_on DESC, order_no
        LIMIT %(limit)s
        """,
        ),
        "sales": Report(
            "Продажи",
            "Выполненные заказы по дате отгрузки. Не поступления денег.",
            ("Дата продажи", "Заказ", "Клиент", "Сумма"),
            """
        SELECT sold_on, order_no, customer, amount
        FROM erp_api.sales
        WHERE %(term)s::text IS NULL
           OR lower(customer COLLATE "pg_unicode_fast") = %(term)s
           OR lower(customer_code) = %(term)s OR lower(order_no) = %(term)s
        ORDER BY sold_on DESC, order_no
        LIMIT %(limit)s
        """,
        ),
        "stock": Report(
            "Остатки",
            "Свободный остаток равен количеству на складе за вычетом резерва.",
            ("Артикул", "Товар", "Склад", "На складе", "Резерв", "Свободно"),
            """
        SELECT sku, product, warehouse, unit, on_hand, reserved
        FROM erp_api.stock
        WHERE %(term)s::text IS NULL
           OR lower(product COLLATE "pg_unicode_fast") = %(term)s
           OR lower(sku) = %(term)s
        ORDER BY sku, warehouse COLLATE "C"
        LIMIT %(limit)s
        """,
        ),
        "moves": Report(
            "Движения",
            "Каждое перемещение между складами показано одной строкой.",
            ("Дата", "Операция", "Товар", "Количество", "Откуда", "Куда", "Документ"),
            """
        SELECT moved_on, kind, sku, product, qty, unit, origin, destination, document
        FROM erp_api.moves
        WHERE %(term)s::text IS NULL
           OR lower(product COLLATE "pg_unicode_fast") = %(term)s
           OR lower(sku) = %(term)s
        ORDER BY moved_on DESC, document, sku
        LIMIT %(limit)s
        """,
        ),
    }
)

# Validate the five projections and SELECT access without reading business rows.
_CHECK = """
    SELECT customer_code FROM erp_api.customers
    UNION ALL SELECT order_no FROM erp_api.orders
    UNION ALL SELECT order_no FROM erp_api.sales
    UNION ALL SELECT sku FROM erp_api.stock
    UNION ALL SELECT sku FROM erp_api.moves
    LIMIT 0
"""


def _connection_options() -> dict:
    mode = os.getenv("ERP_MODE", "demo")
    host = os.getenv("ERP_DB_HOST", "127.0.0.1")
    port = int(os.getenv("ERP_DB_PORT", "5432"))
    name = os.getenv("ERP_DB_NAME", "erp_demo")
    user = os.getenv("ERP_DB_USER", "erp_reader")
    socket = os.path.isabs(host)
    local = socket or host in {"127.0.0.1", "::1", "localhost"}
    sslmode = os.getenv("ERP_DB_SSLMODE", "disable" if local else "verify-full")
    if (
        mode not in {"demo", "connected"}
        or (mode == "demo" and (not socket or name != "erp_demo" or os.getenv("ERP_DB_PASSWORD_FILE")))
        or not host
        or "," in host
        or not host.isprintable()
        or not 1 <= port <= 65535
        or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", name)
        or user != "erp_reader"
        or os.getenv("PGHOSTADDR")
        or os.getenv("PGSERVICE")
        or sslmode not in {"disable", "verify-full"}
        or (not local and sslmode != "verify-full")
    ):
        raise ValueError("Invalid reporting configuration")

    options = {
        "host": host,
        "port": port,
        "dbname": name,
        "user": user,
        "sslmode": sslmode,
        "connect_timeout": 3,
        "client_encoding": "UTF8",
        "gssencmode": "disable",
        "options": (
            "-c search_path=pg_catalog -c default_transaction_read_only=on "
            "-c statement_timeout=2000 -c lock_timeout=500 -c idle_in_transaction_session_timeout=5000"
        ),
    }
    source = os.getenv("ERP_DB_PASSWORD_FILE")
    if source:
        path = Path(source)
        meta = path.lstat()
        if (
            not path.is_absolute()
            or not stat.S_ISREG(meta.st_mode)
            or meta.st_size > 4096
            or meta.st_mode & 0o077
            or meta.st_nlink != 1
            or path.resolve().is_relative_to(Path(__file__).resolve().parents[1])
            or path.resolve() != path
        ):
            raise ValueError("Invalid secret file")
        secret = path.read_text(encoding="utf-8").rstrip("\r\n")
        if not secret or not secret.isprintable():
            raise ValueError("Invalid secret")
        options["password"] = secret
    elif not socket or os.getenv("PGPASSWORD"):
        raise ValueError("A password file is required for TCP")
    else:
        # Never load the operator’s home passfile in an isolated socket test.
        options["passfile"] = os.path.join(host, ".erp-no-passfile")
    return options


def _connect():
    return psycopg2.connect(cursor_factory=RealDictCursor, **_connection_options())


def _fetch(intent: str | None, term: str | None) -> list:
    with closing(_connect()) as conn:
        conn.set_session(readonly=True)
        with conn.cursor() as cursor:
            if intent is None:
                cursor.execute(_CHECK)
                return []
            # One extra row is a truncation flag, never part of the displayed totals.
            cursor.execute(REPORTS[intent].sql, {"term": term, "limit": LIMIT + 1})
            return cursor.fetchall()


def check() -> bool:
    """Check that the configured reader can access the reporting views."""
    try:
        _fetch(None, None)
    except (OSError, ValueError, psycopg2.Error):
        return False
    return True


def query(intent: str, term: str | None = None) -> dict:
    """Read one report, optionally filtered by an exact name or code."""
    if (
        not isinstance(intent, str)
        or intent not in REPORTS
        or (
            term is not None
            and (not isinstance(term, str) or not term.strip() or len(term) > 80 or not term.isprintable())
        )
    ):
        return {
            "status": "clarify",
            "response": "Уточните раздел и полное название или код.",
            "columns": [],
            "rows": [],
            "sources": [],
        }

    term = normalize("NFC", term.strip()).lower() if term is not None else None
    report = REPORTS[intent]
    try:
        data = _fetch(intent, term)
        summary, rows = render(intent, data[:LIMIT], len(data) > LIMIT)
    except (OSError, ValueError, KeyError, AttributeError, TypeError, ArithmeticError, psycopg2.Error):
        raise DataUnavailable("Данные ERP временно недоступны.") from None
    return {
        "status": "ok" if rows else "empty",
        "response": summary,
        "columns": list(report.columns),
        "rows": rows,
        "sources": [{"title": f"ERP · {report.title}", "detail": report.detail}],
    }
