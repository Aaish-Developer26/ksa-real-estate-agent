"""Unit tests for deterministic compliance checking tools."""

from __future__ import annotations

from src.tools.compliance_tools import (
    check_foreign_ownership,
    check_rera_compliance,
    check_waqf_status,
    run_all_compliance_checks,
)


def test_check_rera_missing_returns_flag() -> None:
    flag = check_rera_compliance("L001", None)
    assert flag is not None
    assert flag["flag_type"] == "missing_rera"
    assert flag["severity"] == "high"


def test_check_rera_present_returns_none() -> None:
    assert check_rera_compliance("L001", "1234567890") is None


def test_check_waqf_true_returns_critical() -> None:
    flag = check_waqf_status("L001", True)
    assert flag is not None
    assert flag["severity"] == "critical"


def test_check_waqf_false_returns_none() -> None:
    assert check_waqf_status("L001", False) is None


def test_check_foreign_ownership_approved_zone() -> None:
    assert check_foreign_ownership("L001", "KAFD", True) is None


def test_check_foreign_ownership_restricted_zone() -> None:
    flag = check_foreign_ownership("L001", "Olaya", True)
    assert flag is not None
    assert flag["flag_type"] == "foreign_ownership_restricted"


def test_run_all_compliance_checks_clean_listing() -> None:
    flags = run_all_compliance_checks(
        "L001", "1234567890", False, "KAFD", "apartment", False
    )
    assert flags == []


def test_run_all_compliance_checks_waqf_listing() -> None:
    flags = run_all_compliance_checks("L001", None, True, "Olaya", "villa", False)
    flag_types = [f["flag_type"] for f in flags]
    assert "waqf_property" in flag_types
    assert "missing_rera" in flag_types
