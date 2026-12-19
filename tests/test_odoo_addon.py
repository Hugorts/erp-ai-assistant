"""Offline regression for the addon access gates; does not need Odoo or Docker."""

import runpy
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

ADDON = Path(__file__).resolve().parents[1] / "odoo_demo/addons/erp_analyst_reader/reader.py"


@pytest.fixture
def gates(monkeypatch):
    class Forbidden(Exception):
        pass

    # Load the actual addon functions without importing Odoo in the app environment.
    for name in ("odoo", "odoo.http", "werkzeug", "werkzeug.exceptions"):
        monkeypatch.setitem(sys.modules, name, ModuleType(name))
    sys.modules["odoo"].api = object()
    sys.modules["odoo"].http = sys.modules["odoo.http"]
    sys.modules["odoo.http"].Controller = object
    sys.modules["odoo.http"].request = object()
    sys.modules["odoo.http"].route = lambda *a, **k: lambda function: function
    sys.modules["werkzeug.exceptions"].Forbidden = Forbidden
    sys.modules["werkzeug.exceptions"].ServiceUnavailable = type("ServiceUnavailable", (Exception,), {})
    return runpy.run_path(str(ADDON))


def reader_env(*, su=False, admin=False, system=False, active=True, group=True):
    return SimpleNamespace(
        su=su,
        is_admin=lambda: admin,
        is_system=lambda: system,
        user=SimpleNamespace(active=active, has_group=lambda _: group),
    )


@pytest.mark.parametrize(
    "role", [{"su": True}, {"admin": True}, {"system": True}, {"active": False}, {"group": False}]
)
@pytest.mark.parametrize("actor", ["service", "viewer"])
def test_snapshot_refuses_wrong_reader_before_business_data(gates, role, actor):
    service = reader_env(**(role if actor == "service" else {}))
    viewer_env = reader_env(**(role if actor == "viewer" else {}))
    viewer = Mock()
    viewer.with_user.return_value.env = viewer_env
    service.ref = Mock(return_value=viewer)
    with pytest.raises(gates["Forbidden"]):
        gates["snapshot"](service)
    if actor == "service":
        service.ref.assert_not_called()
    else:
        service.ref.assert_called_once_with("erp_analyst_reader.analyst_user")
        viewer.with_user.assert_called_once_with(viewer)


def test_dual_acl_checks_the_same_scoped_rows(gates):
    rows = MagicMock()
    rows.__len__.return_value = 2
    viewer = object()
    assert gates["_readable_for_both"](rows, viewer) is rows
    rows.check_access.assert_called_once_with("read")
    rows.with_user.assert_called_once_with(viewer)
    rows.with_user.return_value.check_access.assert_called_once_with("read")


@pytest.mark.parametrize("actor", ["service", "viewer"])
def test_dual_acl_does_not_skip_or_mask_either_access_denial(gates, actor):
    rows = MagicMock()
    rows.__len__.return_value = 1
    denial = PermissionError("fixture")
    source = rows if actor == "service" else rows.with_user.return_value
    source.check_access.side_effect = denial
    with pytest.raises(PermissionError) as raised:
        gates["_readable_for_both"](rows, object())
    assert raised.value is denial
    if actor == "service":
        rows.with_user.assert_not_called()


def test_dual_acl_caps_recordsets_before_orm_access(gates):
    rows = MagicMock()
    rows.__len__.return_value = 501
    with pytest.raises(ValueError):
        gates["_readable_for_both"](rows, object(), limit=500)
    rows.check_access.assert_not_called()
    rows.with_user.assert_not_called()
