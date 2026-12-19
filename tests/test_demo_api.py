"""True endpoint → route → data access → isolated PostgreSQL coverage."""

import os

import pytest
from fastapi.testclient import TestClient

from app.main import app

pytestmark = pytest.mark.skipif(os.getenv("ERP_TEST_DATABASE") != "1", reason="use scripts/demo.py --test")


def interact(client, message, sid=None):
    result = client.post("/api/chat", json={"message": message, "session_id": sid})
    assert result.status_code == 200
    return result.json()


def test_presets_and_sources():
    with TestClient(app, base_url="http://localhost") as client:
        assert client.get("/health").json()["status"] == "ok"
        assert client.get("/").status_code == 200
        presets = client.get("/api/providers").json()["examples"]
        routes = set()
        for preset in presets:
            result = interact(client, preset)
            assert result["status"] == "ok" and result["sources"] and not result["generated"]
            routes.add(result["route"])
        assert routes == {"orders", "customers", "sales", "stock", "moves", "docs"}


def test_sales_continuity_and_no_data():
    with TestClient(app, base_url="http://localhost") as client:
        first = interact(client, "Покажи заказы клиента Аврора")
        assert "26 100 ₽" in first["response"]
        other = interact(client, "Заказы клиента Маяк")
        assert other["status"] == "empty"
        assert "22 500 ₽" in interact(client, "А продажи?", first["session_id"])["response"]
        assert interact(client, "А продажи?", other["session_id"])["status"] == "empty"
        assert "30 600 ₽" in interact(client, "Все продажи", first["session_id"])["response"]
        assert interact(client, "А продажи?")["status"] == "clarify"
        assert interact(client, "Заказ SO-9998")["status"] == "empty"
        assert interact(client, "Клиент Неизвестный")["status"] == "empty"
        assert len(interact(client, "Клиент CU-01")["rows"]) == 1
        assert len(interact(client, "Остатки CAB-01")["rows"]) == 2


def test_warehouse_continuity():
    with TestClient(app, base_url="http://localhost") as client:
        first = interact(client, "Какие остатки товара Кабель?")
        assert "150 м" in first["response"]
        assert len(interact(client, "А движения?", first["session_id"])["rows"]) == 4
        assert interact(client, "Остатки товара Бумага")["status"] == "empty"


def test_read_only_server_policy():
    from contextlib import closing

    from database.postgres_client import _connect

    with closing(_connect()) as conn, conn.cursor() as c:
        c.execute("""
           SELECT current_user = 'erp_reader' AS reader,
               current_setting('transaction_read_only') = 'on' AS readonly,
               current_setting('statement_timeout') <> '0' AS bounded,
               has_schema_privilege('erp_api','usage') AS visible,
               NOT has_schema_privilege('erp_core','usage') AS private,
               NOT has_database_privilege(current_database(),'create') AS cannot_create,
               NOT has_database_privilege(current_database(),'temp') AS no_temp,
               has_table_privilege('erp_api.orders','select') AS can_read,
               NOT has_table_privilege('erp_api.orders','insert,update,delete') AS cannot_write
        """)
        assert all(c.fetchone().values())
