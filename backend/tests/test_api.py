"""API tests: demo identity scoping, briefs, visits, follow-ups, persistence."""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from app.db import connect
from tests.conftest import auth


def test_health_and_bootstrap(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["database"] == "ready"
    assert body["latest_reporting_month"] == "2026-07"
    assert len(body["dataset_hash"]) == 64

    boot = client.get("/api/bootstrap")
    assert boot.status_code == 200
    data = boot.json()
    assert data["latest_reporting_month"] == "2026-07"
    assert data["latest_visit_date"] == "2026-07-31"
    assert data["business_date"] == "2026-08-01"
    assert "Demo authentication only" in data["demo_auth_notice"]
    assert "not outstanding debt" in data["data_notice"]
    assert len(data["bdms"]) == 12
    assert {b["bdm_code"] for b in data["bdms"]} == {f"BDM{i:03d}" for i in range(1, 13)}
    assert data["counts"]["outlets"] == 820
    assert data["counts"]["billing_rows"] == 2142
    assert data["counts"]["historical_visits"] == 5904
    assert data["counts"]["app_visits"] == 0
    assert data["counts"]["suspected_duplicate_outlets"] == 23
    assert [tag["value"] for tag in data["outcome_tags"]] == [
        "order_placed",
        "follow_up_needed",
        "no_order",
        "owner_unavailable",
        "other",
    ]


def test_demo_identity_required_and_validated(client: TestClient) -> None:
    missing = client.get("/api/outlets")
    assert missing.status_code == 401
    assert "Demo authentication" in missing.json()["detail"]
    unknown = client.get("/api/outlets", headers=auth("BDM999"))
    assert unknown.status_code == 401
    assert client.post("/api/visits", json={"outlet_code": "OA0014", "outcome_note": "x"}).status_code == 401
    assert client.get("/api/follow-ups").status_code == 401
    assert client.patch("/api/follow-ups/1", json={"action": "complete"}).status_code == 401
    # Shared manager/data-quality read views work without a BDM identity but are labelled demo.
    assert client.get("/api/manager/summary").status_code == 200
    assert "demo" in client.get("/api/manager/summary").json()["demo_auth_notice"].lower()


def test_queue_is_scoped_to_selected_bdm_territory(client: TestClient) -> None:
    conn = connect()
    try:
        territory = {
            row["outlet_code"]
            for row in conn.execute(
                "SELECT outlet_code FROM outlets WHERE assigned_bdm_code = 'BDM001'"
            )
        }
        cross_codes = {
            row["outlet_code"]
            for row in conn.execute(
                "SELECT DISTINCT outlet_code FROM historical_visits WHERE bdm_code = 'BDM001'"
            )
        } - territory
    finally:
        conn.close()
    assert len(territory) == 61
    assert len(cross_codes) > 0

    response = client.get("/api/outlets", headers=auth("BDM001"))
    assert response.status_code == 200
    body = response.json()
    assert body["bdm"]["bdm_code"] == "BDM001"
    assert body["scope"] == "territory"
    assert body["total_in_scope"] == 61
    assert body["returned_count"] == 61
    assert body["cross_territory_count"] == len(cross_codes)
    returned = {item["outlet_code"] for item in body["outlets"]}
    assert returned == territory
    assert returned.isdisjoint(cross_codes)
    assert all(item["scope_basis"] == "territory" for item in body["outlets"])
    scores = [item["priority_score"] for item in body["outlets"]]
    assert scores == sorted(scores, reverse=True)
    assert scores[0] > 0 and scores[-1] >= 0
    assert all(item["priority_reasons"] for item in body["outlets"] if item["priority_score"] > 0)
    assert all(
        item["priority_score"] == sum(r["points"] for r in item["priority_reasons"])
        for item in body["outlets"]
    )

    all_scope = client.get(
        "/api/outlets", params={"scope": "all"}, headers=auth("BDM001")
    ).json()
    assert all_scope["scope"] == "all"
    all_codes = {item["outlet_code"] for item in all_scope["outlets"]}
    assert territory.issubset(all_codes)
    assert cross_codes.issubset(all_codes)
    assert all_codes - territory == cross_codes
    assert all(
        item["scope_basis"] == "previously_visited"
        for item in all_scope["outlets"]
        if item["outlet_code"] in cross_codes
    )

    # A different selected BDM gets a different territory, never BDM001's.
    other = client.get("/api/outlets", headers=auth("BDM008")).json()
    assert other["bdm"]["bdm_code"] == "BDM008"
    assert other["total_in_scope"] == 85
    other_codes = {item["outlet_code"] for item in other["outlets"]}
    assert other_codes.isdisjoint(territory)
    assert len(other_codes) == 85


def test_queue_filters_and_search(client: TestClient) -> None:
    base = client.get("/api/outlets", headers=auth("BDM008")).json()
    ids = {item["outlet_code"] for item in base["outlets"]}
    gap = client.get(
        "/api/outlets", params={"filter": "visit_gap"}, headers=auth("BDM008")
    ).json()
    assert {item["outlet_code"] for item in gap["outlets"]}.issubset(ids)
    assert len(gap["outlets"]) >= 1
    assert all(
        any(
            reason["code"] in {"visit_gap", "visit_never_recorded", "high_value_visit_gap"}
            for reason in item["priority_reasons"]
        )
        for item in gap["outlets"]
    )
    billing = client.get(
        "/api/outlets", params={"filter": "billing_signals"}, headers=auth("BDM008")
    ).json()
    assert all(
        any(
            reason["code"].startswith("billing_")
            for reason in item["priority_reasons"]
        )
        for item in billing["outlets"]
    )
    # Filtering must not change scores or thresholds.
    base_score = {item["outlet_code"]: item["priority_score"] for item in base["outlets"]}
    assert all(base_score[item["outlet_code"]] == item["priority_score"] for item in billing["outlets"])
    # Duplicates filter surfaces flagged outlets, never merges them.
    dup = client.get(
        "/api/outlets", params={"scope": "all", "filter": "duplicates"}, headers=auth("BDM008")
    ).json()
    assert {item["outlet_code"] for item in dup["outlets"]} == {"OA0802", "OA0807"}
    by_code = {item["outlet_code"]: item for item in dup["outlets"]}
    assert by_code["OA0807"]["possible_duplicate_of"] == "OA0355"
    assert by_code["OA0802"]["possible_duplicate_of"] == "OA0523"
    assert by_code["OA0802"]["scope_basis"] == "territory"
    search = client.get(
        "/api/outlets", params={"q": "OA0014"}, headers=auth("BDM008")
    ).json()
    assert [item["outlet_code"] for item in search["outlets"]] == ["OA0014"]
    none = client.get(
        "/api/outlets", params={"q": "OA0002"}, headers=auth("BDM001")
    ).json()
    assert none["outlets"] == [] and none["returned_count"] == 0
    assert client.get(
        "/api/outlets", params={"filter": "bogus"}, headers=auth("BDM001")
    ).status_code == 422


def test_brief_scoping_and_missing_billing_semantics(client: TestClient) -> None:
    # BDM006 owns OA0001 (Thanjavur). BDM001 does not and has no relationship to it.
    denied = client.get("/api/outlets/OA0001", headers=auth("BDM001"))
    assert denied.status_code == 404
    assert client.get("/api/outlets/OA9999", headers=auth("BDM006")).status_code == 404

    allowed = client.get("/api/outlets/OA0001", headers=auth("BDM006"))
    assert allowed.status_code == 200
    brief = allowed.json()
    assert brief["access_basis"] == "territory"
    assert brief["bdm"]["bdm_code"] == "BDM006"
    assert brief["outlet"]["outlet_code"] == "OA0001"
    assert brief["latest_reporting_month"] == "2026-07"
    months = brief["billing"]["months"]
    assert [m["month"] for m in months] == [
        "2026-02",
        "2026-03",
        "2026-04",
        "2026-05",
        "2026-06",
        "2026-07",
    ]
    assert months[0] == {
        "month": "2026-02",
        "state": "recorded",
        "units": 1,
        "value": 62000,
    }
    # Months with no row are "no_recorded_billing" with null values, not zero.
    assert all(
        m["state"] == "no_recorded_billing" and m["units"] is None and m["value"] is None
        for m in months[2:]
    )
    assert brief["billing"]["recorded_month_count"] == 2
    assert brief["billing"]["months_without_record_count"] == 4
    assert brief["billing"]["total_units"] == 2
    assert brief["billing"]["total_value"] == 124000
    assert "do not represent outstanding dues" in brief["billing"]["notice"]
    assert brief["historical_visits"]
    assert all(v["source"] == "historical_import" and v["verified"] is False for v in brief["historical_visits"])
    assert all(v["record_note"].startswith("Imported historical log entry") for v in brief["historical_visits"])
    # Outstanding amount is never computed from credit terms + billing.
    assert any(
        "Recorded billing:" in line and "not represent outstanding dues" not in line
        for line in brief["conversation_context"]
    )
    assert any("Credit terms" in line and "no outstanding amount" in line for line in brief["conversation_context"])
    assert any("Imported" not in line and "Last recorded visit:" in line for line in brief["conversation_context"])

    # Active master status but zero billing rows: status and activity stay separate.
    no_billing = client.get("/api/outlets/OA0002", headers=auth("BDM003")).json()
    assert no_billing["outlet"]["status"] == "Active"
    assert no_billing["billing"]["recorded_month_count"] == 0
    assert no_billing["billing"]["total_units"] is None
    assert no_billing["billing"]["total_value"] is None
    assert all(m["state"] == "no_recorded_billing" for m in no_billing["billing"]["months"])
    assert any(
        "No recorded billing" in line and "not treated as zero" in line
        for line in no_billing["conversation_context"]
    )

    # Explicit zero row is reported as explicit_zero, distinct from missing.
    zero = client.get("/api/outlets/OA0038", headers=auth("BDM004")).json()
    states = {m["month"]: m for m in zero["billing"]["months"]}
    assert states["2026-07"]["state"] == "explicit_zero"
    assert states["2026-07"]["units"] == 0 and states["2026-07"]["value"] == 0
    assert sum(1 for m in states.values() if m["state"] == "no_recorded_billing") == 1
    assert zero["outlet"]["phone_status"] == "valid"
    assert zero["outlet"]["possible_duplicate_of"] is None
    # Missing phone raw '0' is kept as placeholder, display phone is None.
    bdm4 = next(b for b in client.get("/api/bootstrap").json()["bdms"] if b["bdm_code"] == "BDM004")
    assert bdm4["phone"] is None and bdm4["phone_status"] == "placeholder"

    # Flagged duplicate is visible with evidence and related outlet, not merged.
    dup = client.get("/api/outlets/OA0807", headers=auth("BDM008")).json()
    assert dup["outlet"]["possible_duplicate_of"] == "OA0355"
    assert "same normalised phone" in dup["outlet"]["duplicate_evidence"]
    assert any(item["outlet_code"] == "OA0355" for item in dup["possible_duplicates"])
    assert any(flag["code"] == "suspected_duplicate" for flag in dup["quality_flags"])
    assert any("Possible duplicate of OA0355" in line for line in dup["conversation_context"])
    dup_primary = client.get("/api/outlets/OA0355", headers=auth("BDM008")).json()
    assert any(item["outlet_code"] == "OA0807" for item in dup_primary["possible_duplicates"])

    # Previously visited outlet outside territory is readable with the documented basis.
    conn = connect()
    try:
        row = conn.execute(
            "SELECT hv.outlet_code, o.assigned_bdm_code FROM historical_visits hv "
            "JOIN outlets o USING(outlet_code) "
            "WHERE hv.bdm_code = 'BDM008' AND o.assigned_bdm_code <> 'BDM008' LIMIT 1"
        ).fetchone()
        cross_code, owner = row["outlet_code"], row["assigned_bdm_code"]
    finally:
        conn.close()
    cross = client.get(f"/api/outlets/{cross_code}", headers=auth("BDM008"))
    assert cross.status_code == 200
    assert cross.json()["access_basis"] == "previously_visited"
    assert owner != "BDM008"
    assert client.get(f"/api/outlets/{cross_code}", headers=auth(owner)).status_code == 200


def test_visit_and_follow_up_lifecycle_persists(client: TestClient) -> None:
    conn = connect()
    try:
        outlet = conn.execute(
            "SELECT outlet_code FROM outlets WHERE assigned_bdm_code = 'BDM008' ORDER BY outlet_code LIMIT 1"
        ).fetchone()["outlet_code"]
        other_code = conn.execute(
            "SELECT outlet_code FROM outlets WHERE assigned_bdm_code = 'BDM001' ORDER BY outlet_code LIMIT 1"
        ).fetchone()["outlet_code"]
    finally:
        conn.close()

    # Validation: blank note, past due date, out-of-scope outlet.
    assert client.post(
        "/api/visits", json={"outlet_code": outlet, "outcome_note": "   "}, headers=auth("BDM008")
    ).status_code == 422
    past = client.post(
        "/api/visits",
        json={
            "outlet_code": outlet,
            "outcome_note": "Order discussed",
            "commitments": [{"description": "Call back", "due_date": "2026-07-31"}],
        },
        headers=auth("BDM008"),
    )
    assert past.status_code == 422
    assert "demo business date" in past.json()["detail"]
    out_of_scope = client.post(
        "/api/visits",
        json={"outlet_code": other_code, "outcome_note": "Should fail"},
        headers=auth("BDM008"),
    )
    assert out_of_scope.status_code == 404

    created = client.post(
        "/api/visits",
        json={
            "outlet_code": outlet,
            "outcome_tag": "follow_up_needed",
            "outcome_note": "  Owner   wants a demo of the new model next week. ",
            "commitments": [
                {"description": "  Share   price list  ", "due_date": "2026-08-05"},
                {"description": "Visit again with demo unit", "due_date": "2026-08-01"},
            ],
        },
        headers=auth("BDM008"),
    )
    assert created.status_code == 201
    visit_body = created.json()
    assert visit_body["visit"]["visit_ref"].startswith("APP-")
    assert visit_body["visit"]["source"] == "demo_app"
    assert visit_body["visit"]["visit_date"] == "2026-08-01"
    assert visit_body["visit"]["outcome_note"] == "Owner wants a demo of the new model next week."
    assert len(visit_body["created_follow_ups"]) == 2
    first, second = visit_body["created_follow_ups"]
    assert first["description"] == "Share price list"
    assert first["status"] == "open"
    assert first["due_state"] == "upcoming"
    assert first["days_until_due"] == 4
    assert second["due_state"] == "due_today" and second["days_until_due"] == 0
    visit_id = visit_body["visit"]["id"]

    # App visit appears separately from historical visits in the brief.
    brief = client.get(f"/api/outlets/{outlet}", headers=auth("BDM008")).json()
    assert [v["id"] for v in brief["app_visits"]] == [visit_id]
    assert all(v["source"] == "historical_import" for v in brief["historical_visits"])
    assert all(v["visit_id"].startswith("V") for v in brief["historical_visits"])

    # Queue reflects the new visit and open follow-ups for the owning BDM only.
    queue = client.get(
        "/api/outlets", params={"q": outlet}, headers=auth("BDM008")
    ).json()
    item = queue["outlets"][0]
    assert item["last_recorded_visit_date"] == "2026-08-01"
    assert item["last_visit_source"] == "demo_app"
    assert item["open_follow_ups"] == 2
    assert item["overdue_follow_ups"] == 0
    reasons = {r["code"]: r for r in item["priority_reasons"]}
    assert "follow_up_due_today" in reasons
    assert "visit_gap" not in reasons
    assert "visit_never_recorded" not in reasons

    # Another BDM cannot see or mutate these follow-ups.
    other_list = client.get("/api/follow-ups", headers=auth("BDM001")).json()
    assert all(c["outlet_code"] != outlet for c in other_list["open"] + other_list["completed"])
    assert client.patch(
        f"/api/follow-ups/{first['id']}",
        json={"action": "complete", "completion_note": "Other BDM cannot close this"},
        headers=auth("BDM001"),
    ).status_code == 404

    # Follow-ups list sorted by due date; overdue/due-today/upcoming states.
    follow_ups = client.get("/api/follow-ups", headers=auth("BDM008")).json()
    assert [c["id"] for c in follow_ups["open"]] == [second["id"], first["id"]]
    assert follow_ups["open"][0]["due_state"] == "due_today"

    # Reschedule: requires due_date and a reason, and cannot move into the past.
    assert client.patch(
        f"/api/follow-ups/{first['id']}", json={"action": "reschedule"}, headers=auth("BDM008")
    ).status_code == 422
    assert client.patch(
        f"/api/follow-ups/{first['id']}",
        json={"action": "reschedule", "due_date": "2026-08-03", "reschedule_reason": "   "},
        headers=auth("BDM008"),
    ).status_code == 422
    assert client.patch(
        f"/api/follow-ups/{first['id']}",
        json={
            "action": "reschedule",
            "due_date": "2026-07-01",
            "reschedule_reason": "Owner asked for a later visit",
        },
        headers=auth("BDM008"),
    ).status_code == 422
    rescheduled = client.patch(
        f"/api/follow-ups/{first['id']}",
        json={
            "action": "reschedule",
            "due_date": "2026-08-03",
            "reschedule_reason": "  Owner asked to move the visit to Monday  ",
        },
        headers=auth("BDM008"),
    )
    assert rescheduled.status_code == 200
    rescheduled_body = rescheduled.json()
    assert rescheduled_body["due_date"] == "2026-08-03"
    assert rescheduled_body["due_state"] == "upcoming"
    assert rescheduled_body["previous_due_date"] == "2026-08-05"
    assert rescheduled_body["reschedule_reason"] == "Owner asked to move the visit to Monday"
    assert rescheduled_body["rescheduled_at"]
    assert rescheduled_body["source_visit_ref"].startswith("APP-")

    # Completing needs a short outcome; completion is idempotent and cannot be rescheduled afterwards.
    assert client.patch(
        f"/api/follow-ups/{first['id']}", json={"action": "complete"}, headers=auth("BDM008")
    ).status_code == 422
    done = client.patch(
        f"/api/follow-ups/{first['id']}",
        json={"action": "complete", "completion_note": "  Price list shared on WhatsApp  "},
        headers=auth("BDM008"),
    )
    assert done.status_code == 200
    assert done.json()["status"] == "done"
    assert done.json()["due_state"] == "completed"
    assert done.json()["completion_note"] == "Price list shared on WhatsApp"
    assert done.json()["completed_at"]
    again = client.patch(
        f"/api/follow-ups/{first['id']}",
        json={"action": "complete", "completion_note": "Price list already shared"},
        headers=auth("BDM008"),
    )
    assert again.status_code == 200
    assert again.json()["completion_note"] == "Price list shared on WhatsApp"
    assert client.patch(
        f"/api/follow-ups/{first['id']}",
        json={
            "action": "reschedule",
            "due_date": "2026-08-10",
            "reschedule_reason": "Try to move a completed follow-up",
        },
        headers=auth("BDM008"),
    ).status_code == 422

    # Second visit resolves an open follow-up and adds another in one transaction.
    second_visit = client.post(
        "/api/visits",
        json={
            "outlet_code": outlet,
            "outcome_tag": "order_placed",
            "outcome_note": "Demo done; order placed.",
            "commitments": [{"description": "Confirm delivery slot", "due_date": "2026-08-02"}],
            "completed_commitment_ids": [second["id"]],
        },
        headers=auth("BDM008"),
    )
    assert second_visit.status_code == 201
    body2 = second_visit.json()
    assert [c["id"] for c in body2["completed_follow_ups"]] == [second["id"]]
    assert body2["completed_follow_ups"][0]["status"] == "done"
    assert len(body2["created_follow_ups"]) == 1

    # Completing a follow-up from a different outlet/BDM or already-completed fails cleanly.
    bad_other_bdm = client.post(
        "/api/visits",
        json={
            "outlet_code": outlet,
            "outcome_note": "x",
            "completed_commitment_ids": [first["id"]],
        },
        headers=auth("BDM008"),
    )
    assert bad_other_bdm.status_code == 422
    assert "already completed" in bad_other_bdm.json()["detail"]
    # A commitment belonging to another outlet of the same BDM cannot be closed here.
    conn2 = sqlite3.connect(os.environ["DATABASE_PATH"])
    conn2.row_factory = sqlite3.Row
    other_outlet = conn2.execute(
        "SELECT outlet_code FROM outlets WHERE assigned_bdm_code = 'BDM008' AND outlet_code <> ? ORDER BY outlet_code LIMIT 1",
        (outlet,),
    ).fetchone()["outlet_code"]
    conn2.close()
    other_visit = client.post(
        "/api/visits",
        json={
            "outlet_code": other_outlet,
            "outcome_note": "Visit at another outlet",
            "commitments": [{"description": "Other outlet follow-up", "due_date": "2026-08-06"}],
        },
        headers=auth("BDM008"),
    )
    assert other_visit.status_code == 201
    other_open = other_visit.json()["created_follow_ups"][0]["id"]
    wrong_outlet = client.post(
        "/api/visits",
        json={
            "outlet_code": outlet,
            "outcome_note": "x",
            "completed_commitment_ids": [other_open],
        },
        headers=auth("BDM008"),
    )
    assert wrong_outlet.status_code == 422
    assert "different outlet" in wrong_outlet.json()["detail"]
    # A follow-up id that does not exist also fails cleanly.
    missing_follow = client.post(
        "/api/visits",
        json={"outlet_code": outlet, "outcome_note": "x", "completed_commitment_ids": [99999]},
        headers=auth("BDM008"),
    )
    assert missing_follow.status_code == 422

    # Persistence across app restart: a fresh TestClient triggers startup import,
    # which must skip (unchanged hash) and keep all recorded demo data.
    from app.main import app

    before = client.get(f"/api/outlets/{outlet}", headers=auth("BDM008")).json()
    with TestClient(app) as restarted:
        after = restarted.get(f"/api/outlets/{outlet}", headers=auth("BDM008")).json()
        assert [v["id"] for v in after["app_visits"]] == [v["id"] for v in before["app_visits"]]
        assert len(after["app_visits"]) == 2
        follow = restarted.get("/api/follow-ups", headers=auth("BDM008")).json()
        assert len(follow["open"]) == 2  # confirm-delivery + other-outlet follow-up
        assert len(follow["completed"]) == 2
        boot = restarted.get("/api/bootstrap").json()
        assert boot["counts"]["app_visits"] == 3
        assert boot["counts"]["historical_visits"] == 5904
    conn3 = sqlite3.connect(os.environ["DATABASE_PATH"])
    assert conn3.execute("SELECT COUNT(*) FROM import_runs").fetchone()[0] == 1
    conn3.close()


def test_manager_summary_and_data_quality(client: TestClient) -> None:
    summary = client.get("/api/manager/summary")
    assert summary.status_code == 200
    data = summary.json()
    assert data["business_date"] == "2026-08-01"
    assert data["latest_reporting_month"] == "2026-07"
    assert len(data["territories"]) == 12
    assert sum(t["territory_outlets"] for t in data["territories"]) == 820
    assert sum(t["historical_visits_imported"] for t in data["territories"]) == 5904
    bdm8 = next(t for t in data["territories"] if t["bdm_code"] == "BDM008")
    assert bdm8["territory"] == "Coimbatore"
    assert bdm8["territory_outlets"] == 85

    quality = client.get("/api/data-quality").json()
    assert quality["counts"]["total_outlets"] == 820
    assert quality["counts"]["assigned_outlets"] == 820
    assert quality["counts"]["unassigned_outlets"] == 0
    assert quality["counts"]["outlets_with_recorded_billing"] == 492
    assert quality["counts"]["outlets_without_recorded_billing"] == 328
    assert quality["counts"]["billing_rows"] == 2142
    assert quality["counts"]["historical_visits"] == 5904
    assert quality["missing"]["missing_outlet_names"] == 9
    assert quality["missing"]["outlets_without_usable_phone"] == 89
    assert quality["missing"]["outlets_missing_coordinates"] == 108
    assert quality["missing"]["outlets_status_unknown"] == 77
    assert quality["missing"]["outlets_credit_terms_unknown"] == 108
    assert quality["missing"]["visits_without_check_in"] == 14
    assert quality["missing"]["visits_without_duration"] == 811
    assert quality["missing"]["visits_without_purpose"] == 534
    assert quality["missing"]["visits_without_remarks"] == 2262
    assert quality["import_issue_count"] == 32
    assert quality["issue_counts_by_category"] == {
        "missing_outlet_name": 9,
        "suspected_duplicate_outlet": 23,
    }
    assert len(quality["suspected_duplicates"]) == 23
    first_dup = quality["suspected_duplicates"][0]
    assert first_dup["outlet_code"] == "OA0798"
    assert first_dup["possible_duplicate_of"] == "OA0284"
    assert quality["unassigned_outlets"] == []
    assert "unassigned" in quality["unassigned_town_note"].lower()


def test_business_date_override(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("DEMO_BUSINESS_DATE", "2026-08-10")
    assert client.get("/api/bootstrap").json()["business_date"] == "2026-08-10"
    # A follow-up due 2026-08-05 is overdue relative to the override.
    outlet = "OA0014"
    created = client.post(
        "/api/visits",
        json={
            "outlet_code": outlet,
            "outcome_note": "Follow-up promised",
            "commitments": [{"description": "Call owner", "due_date": "2026-08-20"}],
        },
        headers=auth("BDM008"),
    )
    assert created.status_code == 201
    follow = client.get("/api/follow-ups", headers=auth("BDM008")).json()
    assert follow["business_date"] == "2026-08-10"
