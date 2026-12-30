"""Unit tests for deterministic compliance checking tools."""

from __future__ import annotations

import inspect

from src.tools import compliance_tools
from src.tools.compliance_tools import (
    check_vat_applicability,
    check_waqf_status,
    run_all_compliance_checks,
)


def test_check_waqf_true_returns_critical() -> None:
    flag = check_waqf_status("L001", True)
    assert flag is not None
    assert flag["severity"] == "critical"
    assert flag["flag_type"] == "waqf_property"


def test_check_waqf_false_returns_none() -> None:
    assert check_waqf_status("L001", False) is None


def test_vat_only_for_commercial() -> None:
    assert check_vat_applicability("L001", "villa") is None
    flag = check_vat_applicability("L001", "commercial")
    assert flag is not None and flag["severity"] == "low"


def test_run_all_compliance_checks_clean_listing() -> None:
    assert run_all_compliance_checks("L001", False, "apartment") == []


def test_run_all_compliance_checks_waqf_listing() -> None:
    flags = run_all_compliance_checks("L001", True, "villa")
    assert [f["flag_type"] for f in flags] == ["waqf_property"]


def test_no_rera_or_zone_checks_remain() -> None:
    """RERA is Dubai's regulator, and zone status is never claimed per listing."""
    source = inspect.getsource(compliance_tools).lower()
    assert "rera" not in source
    assert "approved_zones" not in source and "foreign_ownership" not in source
    assert not hasattr(compliance_tools, "check_rera_compliance")
    assert not hasattr(compliance_tools, "check_foreign_ownership")
