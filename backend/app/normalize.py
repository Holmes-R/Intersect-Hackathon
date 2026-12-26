"""Explicit normalisers for the supplied CSV files.

No normaliser relies on locale or dateutil guessing. Unknown or invalid
non-blank values are reported back to the importer so it can flag them instead
of silently inventing a value.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Optional

# All 40 raw spellings in the supplied outlets file, plus common variants used
# by BDM territories. Keys are collapsed, case-folded values.
TOWN_ALIASES: dict[str, str] = {
    "chennai": "Chennai",
    "madras": "Chennai",
    "coimbatore": "Coimbatore",
    "cbe": "Coimbatore",
    "dindigul": "Dindigul",
    "erode": "Erode",
    "karur": "Karur",
    "madurai": "Madurai",
    "mdu": "Madurai",
    "salem": "Salem",
    "thanjavur": "Thanjavur",
    "tanjore": "Thanjavur",
    "tiruchirappalli": "Tiruchirappalli",
    "trichy": "Tiruchirappalli",
    "tirunelveli": "Tirunelveli",
    "nellai": "Tirunelveli",
    "tiruppur": "Tiruppur",
    "tirupur": "Tiruppur",
    "vellore": "Vellore",
}

STATUS_ALIASES = {
    "active": "Active",
    "dormant": "Dormant",
    "hold": "Hold",
    "inactive": "Inactive",
}

OUTLET_TYPE_ALIASES = {
    "general trade": "General Trade",
    "mobile specialist": "Mobile Specialist",
    "premium reseller": "Premium Reseller",
    "multi-yard": "Multi-Yard",
}

PURPOSE_ALIASES = {
    "routine visit": "Routine visit",
    "routine": "Routine visit",
    "new onboarding": "New onboarding",
    "followup": "Follow-up",
    "follow up": "Follow-up",
    "follow-up": "Follow-up",
    "collection": "Collection",
    "order": "Order",
    "complaint": "Complaint",
    "stock check": "Stock check",
}

MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}


def collapse_ws(value: Optional[str]) -> str:
    """Trim and collapse all internal whitespace to single spaces."""
    return " ".join((value or "").split())


def normalize_key(value: Optional[str]) -> str:
    return collapse_ws(value).casefold()


def normalize_town(raw: Optional[str]) -> Optional[str]:
    """Map a town variant to one of the canonical cities, or None if unknown."""
    key = normalize_key(raw)
    if not key:
        return None
    return TOWN_ALIASES.get(key)


def normalize_outlet_type(raw: Optional[str]) -> tuple[str, str]:
    """Return (display value, status). status is valid | missing | unknown."""
    cleaned = collapse_ws(raw)
    if not cleaned:
        return "", "missing"
    mapped = OUTLET_TYPE_ALIASES.get(cleaned.casefold())
    if mapped:
        return mapped, "valid"
    return cleaned, "unknown"


def normalize_status(raw: Optional[str]) -> tuple[Optional[str], str]:
    """Return (canonical status, status). blank -> (None, missing)."""
    key = normalize_key(raw)
    if not key:
        return None, "missing"
    mapped = STATUS_ALIASES.get(key)
    if mapped:
        return mapped, "valid"
    return None, "unknown"


def normalize_credit_terms(raw: Optional[str]) -> dict[str, object]:
    """Normalise credit terms without treating them as receivables data."""
    cleaned = collapse_ws(raw)
    if not cleaned:
        return {
            "normalized": None,
            "days": None,
            "kind": "unknown",
            "status": "missing",
        }
    if cleaned.casefold() == "cod":
        return {"normalized": "COD", "days": None, "kind": "cod", "status": "valid"}
    match = re.fullmatch(r"(\d+)\s*(?:days?)?", cleaned, flags=re.IGNORECASE)
    if match:
        days = int(match.group(1))
        return {
            "normalized": f"{days} days",
            "days": days,
            "kind": "days",
            "status": "valid",
        }
    return {
        "normalized": None,
        "days": None,
        "kind": "unknown",
        "status": "invalid",
    }


def normalize_phone(raw: Optional[str]) -> tuple[Optional[str], str]:
    """Return (+91XXXXXXXXXX, status) where status is valid|missing|placeholder|invalid.

    Phone numbers are always kept and handled as strings, never as integers.
    """
    cleaned = collapse_ws(raw)
    if not cleaned:
        return None, "missing"
    if cleaned == "0":
        return None, "placeholder"
    if re.search(r"[A-Za-z]", cleaned):
        return None, "invalid"
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10 and digits[0] in "6789":
        return f"+91{digits}", "valid"
    return None, "invalid"


def parse_date_supported(
    raw: Optional[str], *, allow_dd_mon_yy: bool
) -> tuple[Optional[str], Optional[str], str]:
    """Parse an explicit set of supported date formats.

    Returns (iso_date, format_label, status) with status valid|missing|invalid.
    Numeric dates are always interpreted day-first.
    """
    cleaned = collapse_ws(raw)
    if not cleaned:
        return None, None, "missing"

    # ISO YYYY-MM-DD
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", cleaned)
    if m:
        try:
            parsed = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return parsed.isoformat(), "YYYY-MM-DD", "valid"
        except ValueError:
            return None, None, "invalid"

    # Day-first numeric DD/MM/YYYY (or D/M/YYYY explicitly treated as day-first)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", cleaned)
    if m:
        try:
            parsed = date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            return parsed.isoformat(), "DD/MM/YYYY", "valid"
        except ValueError:
            return None, None, "invalid"

    # DD-Mon-YY / DD-Mon-YYYY, e.g. 14-Mar-20
    if allow_dd_mon_yy:
        m = re.fullmatch(r"(\d{1,2})-([A-Za-z]{3})-(\d{2}|\d{4})", cleaned)
        if m:
            month = MONTHS.get(m.group(2).casefold())
            if month is None:
                return None, None, "invalid"
            year_text = m.group(3)
            if len(year_text) == 2:
                yy = int(year_text)
                year = 2000 + yy if yy <= 68 else 1900 + yy
                label = "DD-Mon-YY"
            else:
                year = int(year_text)
                label = "DD-Mon-YYYY"
            try:
                parsed = date(year, month, int(m.group(1)))
                return parsed.isoformat(), label, "valid"
            except ValueError:
                return None, None, "invalid"

    return None, None, "invalid"


def parse_month(raw: Optional[str]) -> tuple[Optional[str], str]:
    cleaned = collapse_ws(raw)
    if not cleaned:
        return None, "missing"
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", cleaned):
        return None, "invalid"
    return cleaned, "valid"


def parse_non_negative_int(raw: Optional[str]) -> tuple[Optional[int], str]:
    cleaned = collapse_ws(raw)
    if not cleaned:
        return None, "missing"
    if not re.fullmatch(r"\d+", cleaned):
        return None, "invalid"
    return int(cleaned), "valid"


def parse_check_in(raw: Optional[str]) -> tuple[Optional[int], str]:
    """Return minutes after midnight for HH:MM, or None."""
    cleaned = collapse_ws(raw)
    if not cleaned:
        return None, "missing"
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", cleaned)
    if not m:
        return None, "invalid"
    hour, minute = int(m.group(1)), int(m.group(2))
    if hour > 23 or minute > 59:
        return None, "invalid"
    return hour * 60 + minute, "valid"


def minutes_to_hhmm(minutes: Optional[int]) -> Optional[str]:
    if minutes is None:
        return None
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def normalize_purpose(raw: Optional[str]) -> tuple[Optional[str], str]:
    cleaned = collapse_ws(raw)
    if not cleaned:
        return None, "missing"
    mapped = PURPOSE_ALIASES.get(cleaned.casefold())
    if mapped:
        return mapped, "valid"
    return cleaned, "unknown"


def normalize_coordinates(
    lat_raw: Optional[str], lon_raw: Optional[str]
) -> tuple[Optional[float], Optional[float], str]:
    """Return (lat, lon, status) with status present|missing|invalid."""
    lat_text = collapse_ws(lat_raw)
    lon_text = collapse_ws(lon_raw)
    if not lat_text and not lon_text:
        return None, None, "missing"
    if not lat_text or not lon_text:
        return None, None, "invalid"
    try:
        lat = float(lat_text)
        lon = float(lon_text)
    except ValueError:
        return None, None, "invalid"
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None, None, "invalid"
    return lat, lon, "present"


@dataclass(frozen=True)
class DuplicateEvidence:
    code_a: str
    code_b: str
    evidence: tuple[str, ...]


def base_outlet_name(raw: Optional[str]) -> str:
    """Normalised business name with a trailing '- Branch' marker removed."""
    cleaned = collapse_ws(raw)
    return re.sub(r"\s*-\s*branch$", "", cleaned, flags=re.IGNORECASE).strip()


def base_outlet_name_key(raw: Optional[str]) -> str:
    return base_outlet_name(raw).casefold()
