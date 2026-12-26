"""My Day planning, transparent rule engine and enriched Outlet Briefing tests."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.db import connect
from app.importer import import_dataset
from tests.conftest import auth

DEFAULT_RULES = {
    "follow_up_window_days": 7,
    "recent_months": 3,
    "decline_threshold_pct": 25,
    "visit_gap_days": 30,
    "valuable_top_pct": 25,
}
RULE_CODES = [
    "follow_up_due",
    "billing_lapsed",
    "unit_decline",
    "valuable_visit_gap",
    "no_billing_history",
]


def _codes(items: list[dict]) -> list[str]:
    return [item["outlet"]["outlet_code"] for item in items]


def _my_day(client: TestClient, bdm_code: str = "BDM012") -> dict:
    response = client.get("/api/my-day", headers=auth(bdm_code))
    assert response.status_code == 200, response.text
    return response.json()


def _brief(client: TestClient, outlet_code: str, bdm_code: str = "BDM012") -> dict:
    response = client.get(f"/api/outlets/{outlet_code}", headers=auth(bdm_code))
    assert response.status_code == 200, response.text
    return response.json()


def _reason(item: dict, rule_code: str) -> dict:
    return next(reason for reason in item["reasons"] if reason["rule_code"] == rule_code)


def _supporting(reason: dict) -> dict[str, str]:
    return {item["label"]: item["value"] for item in reason["supporting_values"]}


def test_my_day_endpoints_require_demo_identity(client: TestClient) -> None:
    assert client.get("/api/my-day").status_code == 401
    assert client.get("/api/my-day", headers=auth("BDM999")).status_code == 401
    assert client.post("/api/my-day/plan", json={"outlet_code": "OA0008"}).status_code == 401
    assert client.put("/api/my-day/plan/order", json={"outlet_codes": []}).status_code == 401
    assert client.delete("/api/my-day/plan/OA0008").status_code == 401
    assert client.post("/api/my-day/rules", json=DEFAULT_RULES).status_code == 405
    assert client.put("/api/my-day/rules", json=DEFAULT_RULES).status_code == 401
    assert client.post("/api/my-day/suggestions/OA0008/dismiss", json={}).status_code == 401
    assert client.delete("/api/my-day/suggestions/OA0008/dismiss").status_code == 401


def test_my_day_scope_reporting_period_and_explainable_suggestions(
    client: TestClient,
) -> None:
    body = _my_day(client, "BDM012")
    assert body["bdm"]["bdm_code"] == "BDM012"
    assert body["bdm"]["territory"] == "Salem"
    assert body["business_date"] == "2026-08-01"
    assert body["latest_reporting_month"] == "2026-07"
    assert body["reporting_months"] == [
        "2026-02",
        "2026-03",
        "2026-04",
        "2026-05",
        "2026-06",
        "2026-07",
    ]
    assert "6 reporting months" in body["reporting_period_label"]
    assert "February 2026" in body["reporting_period_label"]
    assert "Demo business date" in body["business_date_notice"]
    assert "not machine learning" in body["planning_notice"].lower()
    assert body["plan"] == []
    assert body["rule_info"]["settings"] == DEFAULT_RULES
    assert body["rule_info"]["defaults"] == DEFAULT_RULES
    assert body["rule_info"]["recent_window_months"] == ["2026-05", "2026-06", "2026-07"]
    assert [item["code"] for item in body["rule_info"]["definitions"]] == RULE_CODES
    for definition in body["rule_info"]["definitions"]:
        assert definition["summary"] and definition["effective_rule"] and definition["data_note"]
    assert "not machine learning" in body["rule_info"]["settings_note"].lower()

    conn = connect()
    try:
        territory = {
            row["outlet_code"]
            for row in conn.execute(
                "SELECT outlet_code FROM outlets WHERE assigned_bdm_code = 'BDM012'"
            )
        }
        linked = {
            row["outlet_code"]
            for row in conn.execute(
                "SELECT DISTINCT outlet_code FROM historical_visits WHERE bdm_code = 'BDM012'"
            )
        } - territory
    finally:
        conn.close()
    accessible = territory | linked
    assert body["counts"]["territory_outlets"] == len(territory) == 67
    assert body["counts"]["accessible_outlets"] == len(accessible) == 72
    assert body["counts"]["linked_outlets"] == len(linked) == 5
    assert {item["outlet_code"] for item in body["available_outlets"]} == accessible
    assert body["counts"]["suggestion_count"] == len(body["suggestions"])

    # Every suggestion is explained with values and totals exactly from its points.
    for item in body["suggestions"]:
        assert item["reasons"], item["outlet"]["outlet_code"]
        assert item["priority_score"] == sum(reason["points"] for reason in item["reasons"])
        assert item["is_reactivation"] or item["has_follow_up"]
        for reason in item["reasons"]:
            assert reason["rule_code"] in RULE_CODES
            assert reason["rule_label"] and reason["explanation"]
            assert reason["supporting_values"]
            assert all(entry["label"] and entry["value"] for entry in reason["supporting_values"])

    # Reactivation opportunities come before follow-up-only outlets.
    seen_follow_up_only = False
    for item in body["suggestions"]:
        if item["is_reactivation"]:
            assert not seen_follow_up_only
        else:
            seen_follow_up_only = True
    assert body["counts"]["reactivation_suggestion_count"] > 0

    # OA0008 regression: June 51 -> July 33 units is a 35.3% decline.
    oa0008 = next(
        item for item in body["suggestions"] if item["outlet"]["outlet_code"] == "OA0008"
    )
    decline = _reason(oa0008, "unit_decline")
    supporting = _supporting(decline)
    assert decline["points"] == 75
    assert decline["category"] == "reactivation"
    assert "51" in supporting["Earlier month"] and "June 2026" in supporting["Earlier month"]
    assert "33" in supporting["Latest month"] and "July 2026" in supporting["Latest month"]
    assert supporting["Unit change"] == "-18 units"
    assert supporting["Unit decline"] == "35.3%"
    assert "down 18 units (35.3%)" in decline["explanation"]
    assert "30 days" not in supporting.get("Visit-gap threshold", "")

    # No billing history is surfaced as an investigation opportunity, never as zero.
    no_billing = [
        item
        for item in body["suggestions"]
        if any(reason["rule_code"] == "no_billing_history" for reason in item["reasons"])
    ]
    assert no_billing
    no_billing_reason = _reason(no_billing[0], "no_billing_history")
    no_billing_values = _supporting(no_billing_reason)
    assert no_billing_values["Recorded billing rows"] == "0 of 6 months"
    assert "not confirmed zero" in no_billing_reason["explanation"]
    assert "absence of records" in no_billing_values["Interpretation"].lower()

    # Previously billing, no recent records: missing rows are not zero-filled.
    lapsed = [
        item
        for item in body["suggestions"]
        if any(reason["rule_code"] == "billing_lapsed" for reason in item["reasons"])
    ]
    assert lapsed
    lapsed_reason = _reason(lapsed[0], "billing_lapsed")
    lapsed_values = _supporting(lapsed_reason)
    assert lapsed_values["Months recorded in window"] == "0 of 3"
    assert "No billing row is recorded" in lapsed_reason["explanation"]
    assert "not confirmed zero" in lapsed_reason["explanation"]


def test_follow_up_due_window_and_reactivation_ordering(client: TestClient) -> None:
    before = _my_day(client, "BDM008")
    suggested = {item["outlet"]["outlet_code"] for item in before["suggestions"]}
    planned = {item["outlet"]["outlet_code"] for item in before["plan"]}
    candidate = next(
        item["outlet_code"]
        for item in before["available_outlets"]
        if item["outlet_code"] not in suggested and item["outlet_code"] not in planned
    )

    created = client.post(
        "/api/visits",
        json={
            "outlet_code": candidate,
            "outcome_note": "Owner asked for a demo unit next week.",
            "commitments": [
                {"description": "Bring demo unit", "due_date": "2026-08-05"},
            ],
        },
        headers=auth("BDM008"),
    )
    assert created.status_code == 201, created.text
    after = _my_day(client, "BDM008")
    item = next(
        entry for entry in after["suggestions"] if entry["outlet"]["outlet_code"] == candidate
    )
    follow_up = _reason(item, "follow_up_due")
    values = _supporting(follow_up)
    assert follow_up["points"] == 60
    assert follow_up["category"] == "follow_up"
    assert item["has_follow_up"] is True
    assert values["Earliest due date"] == "05 Aug 2026"
    assert "07 Aug 2026" in values["Window"] or "08 Aug 2026" in values["Window"]
    assert "Bring demo unit" in values["Earliest commitment"]
    assert "Earliest due date" in values

    # Reactivation suggestions are listed ahead of this follow-up-only active outlet.
    seen_follow_up_only = False
    for entry in after["suggestions"]:
        if entry["is_reactivation"]:
            assert not seen_follow_up_only
        else:
            seen_follow_up_only = True
            assert entry["outlet"]["outlet_code"] == candidate

    # Narrow the transparent window so the due-soon commitment no longer triggers it.
    narrow = {**DEFAULT_RULES, "follow_up_window_days": 2}
    narrowed = client.put(
        "/api/my-day/rules", json=narrow, headers=auth("BDM008")
    )
    assert narrowed.status_code == 200
    narrowed_body = narrowed.json()
    assert narrowed_body["rule_info"]["settings"]["follow_up_window_days"] == 2
    assert candidate not in {
        entry["outlet"]["outlet_code"] for entry in narrowed_body["suggestions"]
    }
    # The visit was recorded, so its brief still shows the open follow-up from the new visit.
    brief = _brief(client, candidate, "BDM008")
    assert brief["latest_recorded_visit"]["record_type"] == "demo_app"
    assert brief["latest_recorded_visit"]["visit_date"] == "2026-08-01"
    assert len(brief["open_commitments_from_new_visits"]) == 1
    assert brief["open_commitments_from_new_visits"][0]["description"] == "Bring demo unit"
    assert brief["suggestion_context"]["is_suggested"] is False

    restored = client.put("/api/my-day/rules", json=DEFAULT_RULES, headers=auth("BDM008"))
    assert restored.status_code == 200
    item_again = next(
        entry
        for entry in restored.json()["suggestions"]
        if entry["outlet"]["outlet_code"] == candidate
    )
    assert _reason(item_again, "follow_up_due")["points"] == 60


def test_rule_settings_are_configurable_validated_and_used_by_brief(
    client: TestClient,
) -> None:
    baseline = _my_day(client, "BDM012")
    assert "OA0008" in {item["outlet"]["outlet_code"] for item in baseline["suggestions"]}

    # At a 40% threshold the 35.3% decline is no longer significant.
    strict = {**DEFAULT_RULES, "decline_threshold_pct": 40, "recent_months": 2}
    updated = client.put("/api/my-day/rules", json=strict, headers=auth("BDM012"))
    assert updated.status_code == 200
    body = updated.json()
    assert body["rule_info"]["settings"] == strict
    assert body["rule_info"]["recent_window_months"] == ["2026-06", "2026-07"]
    assert body["rule_info"]["prior_window_months"] == [
        "2026-02",
        "2026-03",
        "2026-04",
        "2026-05",
    ]
    assert "OA0008" not in {item["outlet"]["outlet_code"] for item in body["suggestions"]}
    brief_strict = _brief(client, "OA0008")
    assert brief_strict["suggestion_context"]["is_suggested"] is False
    assert brief_strict["suggestion_context"]["reasons"] == []
    assert "No active My Day rule" in brief_strict["suggestion_context"]["summary"]
    # The comparison itself is still factual and shown on the brief.
    assert brief_strict["unit_comparison"]["decline_pct"] == pytest.approx(35.3)

    # At 35% the 35.3% decline qualifies again; the same threshold is shown in the reason.
    at_threshold = {**DEFAULT_RULES, "decline_threshold_pct": 35}
    body = client.put(
        "/api/my-day/rules", json=at_threshold, headers=auth("BDM012")
    ).json()
    oa0008 = next(
        item for item in body["suggestions"] if item["outlet"]["outlet_code"] == "OA0008"
    )
    decline = _reason(oa0008, "unit_decline")
    assert "35% decline threshold" in decline["explanation"]
    assert _supporting(decline)["Decline threshold"] == ">= 35%"
    brief_at = _brief(client, "OA0008")
    assert brief_at["suggestion_context"]["is_suggested"] is True
    assert _reason(brief_at["suggestion_context"], "unit_decline")["rule_code"] == "unit_decline"

    # Bounds and required fields are validated; settings are BDM-scoped.
    assert client.put(
        "/api/my-day/rules",
        json={**DEFAULT_RULES, "decline_threshold_pct": 0},
        headers=auth("BDM012"),
    ).status_code == 422
    assert client.put(
        "/api/my-day/rules",
        json={**DEFAULT_RULES, "follow_up_window_days": 61},
        headers=auth("BDM012"),
    ).status_code == 422
    assert client.put(
        "/api/my-day/rules", json={}, headers=auth("BDM012")
    ).status_code == 422
    other = _my_day(client, "BDM001")
    assert other["rule_info"]["settings"] == DEFAULT_RULES


def test_plan_reorder_remove_dismiss_override_and_persistence(client: TestClient) -> None:
    bdm = "BDM012"
    initial = _my_day(client, bdm)
    first = "OA0008"
    second_item = next(
        item for item in initial["suggestions"] if item["outlet"]["outlet_code"] != first
    )
    second = second_item["outlet"]["outlet_code"]

    # Add a suggested outlet to the persistent daily plan.
    added = client.post("/api/my-day/plan", json={"outlet_code": first}, headers=auth(bdm))
    assert added.status_code == 200, added.text
    data = added.json()
    assert _codes(data["plan"]) == [first]
    plan_item = data["plan"][0]
    assert plan_item["position"] == 0
    assert plan_item["plan_date"] == "2026-08-01"
    assert plan_item["source"] == "suggested"
    assert plan_item["priority_score"] == 75
    assert _reason(plan_item, "unit_decline")["rule_code"] == "unit_decline"
    assert first not in _codes(data["suggestions"])
    assert data["counts"]["planned_count"] == 1
    assert data["counts"]["suggestion_count"] == initial["counts"]["suggestion_count"] - 1
    # Adding again is idempotent and never duplicates the outlet.
    again = client.post("/api/my-day/plan", json={"outlet_code": first}, headers=auth(bdm))
    assert again.status_code == 200
    assert _codes(again.json()["plan"]) == [first]
    baseline_plan_codes = _codes(again.json()["plan"])

    # Add a second suggested outlet, then reorder.
    data = client.post(
        "/api/my-day/plan", json={"outlet_code": second}, headers=auth(bdm)
    ).json()
    assert _codes(data["plan"]) == [first, second]
    assert [item["position"] for item in data["plan"]] == [0, 1]
    data = client.put(
        "/api/my-day/plan/order",
        json={"outlet_codes": [second, first]},
        headers=auth(bdm),
    ).json()
    assert _codes(data["plan"]) == [second, first]
    assert [item["position"] for item in data["plan"]] == [0, 1]

    # Reorder must contain each currently planned outlet exactly once.
    for bad_order in ([first], [second, first, first], [first, "OA9999"], []):
        bad = client.put(
            "/api/my-day/plan/order",
            json={"outlet_codes": bad_order},
            headers=auth(bdm),
        )
        assert bad.status_code == 422
    assert _codes(_my_day(client, bdm)["plan"]) == [second, first]

    # Add a manual outlet that has no active suggestion rule.
    suggested_codes = {item["outlet"]["outlet_code"] for item in data["suggestions"]}
    planned_codes = set(_codes(data["plan"]))
    manual_code = next(
        item["outlet_code"]
        for item in data["available_outlets"]
        if item["outlet_code"] not in suggested_codes
        and item["outlet_code"] not in planned_codes
    )
    data = client.post(
        "/api/my-day/plan", json={"outlet_code": manual_code}, headers=auth(bdm)
    ).json()
    assert _codes(data["plan"]) == [second, first, manual_code]
    manual = data["plan"][-1]
    assert manual["source"] == "manual"
    assert manual["reasons"] == []
    assert manual["priority_score"] == 0
    assert manual["position"] == 2

    # Dismissing a suggestion records the BDM's override and reason note.
    dismiss_item = data["suggestions"][0]
    dismiss_code = dismiss_item["outlet"]["outlet_code"]
    dismissed = client.post(
        f"/api/my-day/suggestions/{dismiss_code}/dismiss",
        json={"note": "  Owner asked us to wait until next month  "},
        headers=auth(bdm),
    )
    assert dismissed.status_code == 200, dismissed.text
    data = dismissed.json()
    assert dismiss_code not in _codes(data["suggestions"])
    dismissed_item = next(
        item
        for item in data["dismissed_suggestions"]
        if item["outlet"]["outlet_code"] == dismiss_code
    )
    assert dismissed_item["dismiss_note"] == "Owner asked us to wait until next month"
    assert dismissed_item["dismissed_at"]
    assert dismissed_item["reasons"]
    assert data["counts"]["dismissed_count"] == 1
    assert "OA0008" not in {item["outlet"]["outlet_code"] for item in data["dismissed_suggestions"]}

    # A non-suggested outlet cannot be dismissed as if it were a suggestion.
    assert client.post(
        f"/api/my-day/suggestions/{manual_code}/dismiss", json={}, headers=auth(bdm)
    ).status_code == 422

    # Out-of-scope outlets are rejected on every mutation path.
    available = {item["outlet_code"] for item in data["available_outlets"]}
    conn = connect()
    try:
        outside_code = next(
            row["outlet_code"]
            for row in conn.execute(
                "SELECT outlet_code FROM outlets WHERE assigned_bdm_code = 'BDM001'"
            )
            if row["outlet_code"] not in available
        )
    finally:
        conn.close()
    assert client.post(
        "/api/my-day/plan", json={"outlet_code": outside_code}, headers=auth(bdm)
    ).status_code == 404
    assert client.delete(
        f"/api/my-day/plan/{outside_code}", headers=auth(bdm)
    ).status_code == 404
    assert client.post(
        f"/api/my-day/suggestions/{outside_code}/dismiss", json={}, headers=auth(bdm)
    ).status_code == 404
    assert client.delete(
        f"/api/my-day/suggestions/{outside_code}/dismiss", headers=auth(bdm)
    ).status_code == 404
    assert client.put(
        "/api/my-day/plan/order",
        json={"outlet_codes": [second, first, manual_code, outside_code]},
        headers=auth(bdm),
    ).status_code == 422

    # Restoring puts the suggestion back and removes the override.
    restored = client.delete(
        f"/api/my-day/suggestions/{dismiss_code}/dismiss", headers=auth(bdm)
    )
    assert restored.status_code == 200
    data = restored.json()
    assert dismiss_code in _codes(data["suggestions"])
    assert data["dismissed_suggestions"] == []
    assert data["counts"]["dismissed_count"] == 0

    # Remove from plan, positions normalize, and the outlet returns to suggestions.
    data = client.delete(f"/api/my-day/plan/{manual_code}", headers=auth(bdm)).json()
    assert _codes(data["plan"]) == [second, first]
    assert [item["position"] for item in data["plan"]] == [0, 1]
    data = client.delete(f"/api/my-day/plan/{first}", headers=auth(bdm)).json()
    assert _codes(data["plan"]) == [second]
    assert data["plan"][0]["position"] == 0
    assert first in _codes(data["suggestions"])
    # Removing an accessible outlet that is not planned is a safe no-op.
    data = client.delete(f"/api/my-day/plan/{first}", headers=auth(bdm)).json()
    assert _codes(data["plan"]) == [second]

    # Plan, dismissal and tuned rules survive a forced re-import and app restart.
    dismiss_code_2 = next(
        code
        for code, item in (
            (entry["outlet"]["outlet_code"], entry) for entry in data["suggestions"]
        )
        if code not in {second, dismiss_code}
        and any(reason["rule_code"] != "unit_decline" for reason in item["reasons"])
    )
    data = client.post(
        f"/api/my-day/suggestions/{dismiss_code_2}/dismiss",
        json={"note": "Not today"},
        headers=auth(bdm),
    ).json()
    custom_rules = {
        **DEFAULT_RULES,
        "follow_up_window_days": 5,
        "decline_threshold_pct": 36,
    }
    data = client.put(
        "/api/my-day/rules", json=custom_rules, headers=auth(bdm)
    ).json()
    assert _codes(data["plan"]) == [second]
    assert dismiss_code_2 in _codes(data["dismissed_suggestions"])

    import_dataset(force=True)
    after_import = _my_day(client, bdm)
    assert _codes(after_import["plan"]) == [second]
    assert after_import["plan"][0]["source"] == "suggested"
    assert after_import["rule_info"]["settings"] == custom_rules
    assert dismiss_code_2 in _codes(after_import["dismissed_suggestions"])
    assert after_import["dismissed_suggestions"][0]["dismiss_note"] == "Not today"

    from app.main import app

    with TestClient(app) as restarted:
        after_restart = restarted.get("/api/my-day", headers=auth(bdm)).json()
        assert _codes(after_restart["plan"]) == [second]
        assert after_restart["rule_info"]["settings"] == custom_rules
        assert dismiss_code_2 in _codes(after_restart["dismissed_suggestions"])
        # Another BDM has an independent plan, dismissals and rule settings.
        other = restarted.get("/api/my-day", headers=auth("BDM001")).json()
        assert other["plan"] == []
        assert other["dismissed_suggestions"] == []
        assert other["rule_info"]["settings"] == DEFAULT_RULES
        assert second not in _codes(other["plan"])
        assert client.get("/api/bootstrap").json()["counts"]["app_visits"] == 0

    # Baseline assertions remain untouched by the plan persistence checks.
    assert baseline_plan_codes == [first]


def test_brief_reports_period_comparison_visit_commitments_and_rule_context(
    client: TestClient,
) -> None:
    brief = _brief(client, "OA0008", "BDM012")
    assert brief["outlet"]["outlet_code"] == "OA0008"
    assert brief["outlet"]["outlet_name"] == "Sri Krishna Communications"
    assert brief["outlet"]["outlet_type"] == "General Trade"
    assert brief["outlet"]["town"] == "Salem"
    assert brief["outlet"]["owner_name"] == "Vignesh Kumar"
    assert brief["outlet"]["phone_status"] == "valid"
    assert brief["outlet"]["phone"] == "+918696735474"
    assert brief["outlet"]["phone_raw"] == "8696735474"
    assert brief["reporting_months"] == [
        "2026-02",
        "2026-03",
        "2026-04",
        "2026-05",
        "2026-06",
        "2026-07",
    ]
    assert "6 reporting months" in brief["reporting_period_label"]
    assert brief["latest_reporting_month"] == "2026-07"
    assert brief["data_as_of"] == "2026-07-31"
    assert "Demo business date" in brief["business_date_notice"]
    assert "not the wall clock" in brief["business_date_notice"]

    # Six-month recorded units and explicit-month history.
    months = [item["month"] for item in brief["billing"]["months"]]
    units = [item["units"] for item in brief["billing"]["months"]]
    assert months == brief["reporting_months"]
    assert units == [31, 56, 35, 60, 51, 33]
    assert all(item["state"] == "recorded" for item in brief["billing"]["months"])

    comparison = brief["unit_comparison"]
    assert comparison["earlier_month"] == "2026-06"
    assert comparison["later_month"] == "2026-07"
    assert comparison["earlier_units"] == 51
    assert comparison["later_units"] == 33
    assert comparison["unit_change"] == -18
    assert comparison["state"] == "decline"
    assert comparison["decline_pct"] == pytest.approx(35.3)
    assert comparison["change_pct"] == pytest.approx(-35.3)
    assert "51" in comparison["explanation"] and "33" in comparison["explanation"]
    assert "35.3%" in comparison["explanation"]
    assert "51" in comparison["headline"] or "35.3%" in comparison["headline"]

    # Latest recorded visit is explicitly historical, self-reported and unverified.
    latest = brief["latest_recorded_visit"]
    assert latest["record_type"] == "historical_import"
    assert latest["visit_ref"] == "V03223"
    assert latest["visit_date"] == "2026-07-29"
    assert latest["verified"] is False
    assert latest["self_reported"] is True
    assert "Historical" in latest["source_label"]
    assert "self-reported" in latest["source_label"].lower()
    assert "not verified attendance" in latest["note"].lower()
    assert brief["open_commitments_from_new_visits"] == []

    # Why this outlet was suggested, with supporting values, matches My Day.
    context = brief["suggestion_context"]
    assert context["is_suggested"] is True
    assert context["in_plan"] is False
    assert context["dismissed"] is False
    assert context["priority_score"] == 75
    decline_context = _reason(context, "unit_decline")
    assert _supporting(decline_context)["Unit decline"] == "35.3%"
    assert "down 18 units (35.3%)" in decline_context["explanation"]

    # Zero denominator is explicit and is never treated as a percentage decline.
    zero = _brief(client, "OA0321", "BDM010")
    zero_comparison = zero["unit_comparison"]
    assert zero_comparison["state"] == "not_comparable_zero_baseline"
    assert zero_comparison["earlier_units"] == 0
    assert zero_comparison["later_units"] == 5
    assert zero_comparison["unit_change"] == 5
    assert zero_comparison["change_pct"] is None
    assert zero_comparison["decline_pct"] is None
    assert "zero denominator" in zero_comparison["explanation"].lower()
    assert "undefined" in zero_comparison["explanation"].lower()
    assert all(
        reason["rule_code"] != "unit_decline"
        for reason in zero["suggestion_context"]["reasons"]
    )

    # Missing billing months are explicit and not zero-filled in the comparison.
    missing = _brief(client, "OA0001", "BDM006")
    missing_comparison = missing["unit_comparison"]
    assert missing_comparison["state"] == "not_comparable_missing_month"
    assert missing_comparison["earlier_month"] == "2026-06"
    assert missing_comparison["later_month"] == "2026-07"
    assert missing_comparison["earlier_units"] is None
    assert missing_comparison["later_units"] is None
    assert missing_comparison["change_pct"] is None
    assert missing_comparison["decline_pct"] is None
    assert "no billing row is recorded" in missing_comparison["explanation"].lower()
    assert "not zero" in missing_comparison["explanation"].lower()
    missing_months = {item["month"]: item for item in missing["billing"]["months"]}
    assert missing_months["2026-06"]["state"] == "no_recorded_billing"
    assert missing_months["2026-06"]["units"] is None
    assert missing_months["2026-07"]["state"] == "no_recorded_billing"
    assert missing_months["2026-07"]["units"] is None
    lapsed = _reason(missing["suggestion_context"], "billing_lapsed")
    assert _supporting(lapsed)["Months recorded in window"] == "0 of 3"

    # Logging a demo visit makes it the latest recorded visit and shows open new-visit commitments.
    created = client.post(
        "/api/visits",
        json={
            "outlet_code": "OA0014",
            "outcome_tag": "follow_up_needed",
            "outcome_note": "Owner wants a price list and a demo unit.",
            "commitments": [
                {"description": "Share price list", "due_date": "2026-08-05"},
            ],
        },
        headers=auth("BDM008"),
    )
    assert created.status_code == 201, created.text
    new_brief = _brief(client, "OA0014", "BDM008")
    latest_app = new_brief["latest_recorded_visit"]
    assert latest_app["record_type"] == "demo_app"
    assert latest_app["visit_date"] == "2026-08-01"
    assert latest_app["verified"] is False
    assert "Demo app" in latest_app["source_label"]
    assert new_brief["open_commitments_from_new_visits"]
    assert [item["description"] for item in new_brief["open_commitments_from_new_visits"]] == [
        "Share price list"
    ]
    assert new_brief["open_commitments_from_new_visits"][0]["source_visit_id"] is not None
    assert new_brief["suggestion_context"]["is_suggested"] is True
    follow = _reason(new_brief["suggestion_context"], "follow_up_due")
    assert follow["points"] == 60
    assert _supporting(follow)["Earliest commitment"] == "Share price list"
