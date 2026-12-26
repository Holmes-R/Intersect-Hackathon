"""Unit tests for explicit normalisers and supported date formats."""
from __future__ import annotations

import pytest

from app.normalize import (
    base_outlet_name_key,
    minutes_to_hhmm,
    normalize_coordinates,
    normalize_credit_terms,
    normalize_outlet_type,
    normalize_phone,
    normalize_purpose,
    normalize_status,
    normalize_town,
    parse_check_in,
    parse_date_supported,
    parse_month,
    parse_non_negative_int,
)


@pytest.mark.parametrize(
    ("raw", "expected", "fmt"),
    [
        ("2025-06-09", "2025-06-09", "YYYY-MM-DD"),
        ("09/06/2025", "2025-06-09", "DD/MM/YYYY"),
        ("9/6/2025", "2025-06-09", "DD/MM/YYYY"),
        ("01/02/2024", "2024-02-01", "DD/MM/YYYY"),  # day-first, never US style
        ("22-Jul-21", "2021-07-22", "DD-Mon-YY"),
        ("14-Mar-2020", "2020-03-14", "DD-Mon-YYYY"),
        ("  09/06/2025  ", "2025-06-09", "DD/MM/YYYY"),
    ],
)
def test_supported_dates_parse(raw: str, expected: str, fmt: str) -> None:
    parsed, parsed_fmt, status = parse_date_supported(raw, allow_dd_mon_yy=True)
    assert (parsed, parsed_fmt, status) == (expected, fmt, "valid")


@pytest.mark.parametrize(
    "raw",
    ["31/02/2026", "2026-02-30", "06/09/2025-extra", "Jun 9 2025", "2026-13-01", "not-a-date"],
)
def test_invalid_dates_are_flagged_not_guessed(raw: str) -> None:
    parsed, fmt, status = parse_date_supported(raw, allow_dd_mon_yy=True)
    assert parsed is None and fmt is None and status == "invalid"


def test_day_mon_yy_rules() -> None:
    # DD-Mon-YY is only enabled where the source uses it (Outlets Onboarded).
    assert parse_date_supported("22-Jul-21", allow_dd_mon_yy=False) == (
        None,
        None,
        "invalid",
    )
    assert parse_date_supported("", allow_dd_mon_yy=True) == (None, None, "missing")
    # Unknown month abbreviation is rejected, not guessed.
    assert parse_date_supported("22-Foo-21", allow_dd_mon_yy=True) == (
        None,
        None,
        "invalid",
    )


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("chennai", "Chennai"),
        ("MADRAS", "Chennai"),
        ("Cbe", "Coimbatore"),
        ("  coimbatore ", "Coimbatore"),
        ("Trichy", "Tiruchirappalli"),
        ("TIRUCHIRAPPALLI", "Tiruchirappalli"),
        ("trichy", "Tiruchirappalli"),
        ("Tirupur", "Tiruppur"),
        ("Tiruppur", "Tiruppur"),
        ("Nellai", "Tirunelveli"),
        ("Mdu", "Madurai"),
        ("Tanjore", "Thanjavur"),
    ],
)
def test_town_aliases_map_to_canonical_city(raw: str, expected: str) -> None:
    assert normalize_town(raw) == expected


def test_unmatched_town_returns_none() -> None:
    assert normalize_town("Atlantis") is None
    assert normalize_town("") is None
    assert normalize_town("   ") is None


@pytest.mark.parametrize(
    ("raw", "expected", "status"),
    [
        ("9000000001", "+919000000001", "valid"),
        ("+91 90000 00001", "+919000000001", "valid"),
        ("919000000001", "+919000000001", "valid"),
        ("09000000001", "+919000000001", "valid"),
        ("0", None, "placeholder"),
        ("", None, "missing"),
        ("   ", None, "missing"),
        ("ABC123", None, "invalid"),
        ("12345", None, "invalid"),
        ("12345678901", None, "invalid"),
    ],
)
def test_phone_is_string_normalised_and_flagged(
    raw: str, expected: str | None, status: str
) -> None:
    normalized, parsed_status = normalize_phone(raw)
    assert normalized == expected
    assert parsed_status == status
    assert normalized is None or isinstance(normalized, str)


def test_credit_terms_are_normalised_without_debt_math() -> None:
    assert normalize_credit_terms("30")["days"] == 30
    assert normalize_credit_terms("30 days")["normalized"] == "30 days"
    assert normalize_credit_terms("COD") == {
        "normalized": "COD",
        "days": None,
        "kind": "cod",
        "status": "valid",
    }
    assert normalize_credit_terms("")["status"] == "missing"
    assert normalize_credit_terms("weekly")["status"] == "invalid"


def test_status_and_type_normalisation() -> None:
    assert normalize_status("ACTIVE") == ("Active", "valid")
    assert normalize_status(" active ") == ("Active", "valid")
    assert normalize_status("Paused") == (None, "unknown")
    assert normalize_status("") == (None, "missing")
    assert normalize_outlet_type("multi-yard") == ("Multi-Yard", "valid")
    assert normalize_outlet_type("Kiosk") == ("Kiosk", "unknown")


def test_check_in_duration_and_coordinates() -> None:
    assert parse_check_in("01:10") == (70, "valid")
    assert parse_check_in("23:56") == (1436, "valid")
    assert parse_check_in("25:00") == (None, "invalid")
    assert minutes_to_hhmm(70) == "01:10"
    assert parse_non_negative_int("45") == (45, "valid")
    assert parse_non_negative_int("-1") == (None, "invalid")
    assert parse_non_negative_int("") == (None, "missing")
    assert normalize_coordinates("13.0", "80.2") == (13.0, 80.2, "present")
    assert normalize_coordinates("", "") == (None, None, "missing")
    assert normalize_coordinates("13.0", "") == (None, None, "invalid")
    assert normalize_coordinates("abc", "80.2") == (None, None, "invalid")
    assert normalize_coordinates("91.0", "80.2") == (None, None, "invalid")


def test_month_and_purpose_and_duplicate_name_base() -> None:
    assert parse_month("2026-07") == ("2026-07", "valid")
    assert parse_month("2026-13") == (None, "invalid")
    assert normalize_purpose(" Follow-Up ") == ("Follow-up", "valid")
    assert normalize_purpose("Routine visit") == ("Routine visit", "valid")
    assert normalize_purpose("") == (None, "missing")
    assert normalize_purpose("Demo") == ("Demo", "unknown")
    assert base_outlet_name_key("Muthu Digital - Branch") == "muthu digital"
    assert base_outlet_name_key("  alpha   mobile ") == "alpha mobile"
