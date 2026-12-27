"""Follow-up loop, My Day due actions, visit detail and manager field activity."""
from __future__ import annotations

import sqlite3

from fastapi.testclient import TestClient

from app.db import connect


def auth(code: str) -> dict[str, str]:
    return {"X-Demo-BDM": code}


def insert_commitment(
    *,
    bdm_code: str,
    outlet_code: str,
    description: str,
    due_date: str,
    status: str = "open",
    completion_note: str | None = None,
    source_visit_id: int | None = None,
) -> int:
    conn = connect()
    try:
        now = "2026-08-01T09:00:00+00:00"
        cursor = conn.execute(
            "INSERT INTO commitments "
            "(bdm_code, outlet_code, source_visit_id, description, due_date, status, "
            "created_at, updated_at, completed_at, completion_note) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                bdm_code,
                outlet_code,
                source_visit_id,
                description,
                due_date,
                status,
                now,
                now,
                now if status == "done" else None,
                completion_note,
            ),
        )
        conn.commit()
        assert cursor.lastrowid is not None
        return int(cursor.lastrowid)
    finally:
        conn.close()


def outlet_for(bdm_code: str, *, exclude: str | None = None) -> str:
    conn = connect()
    try:
        row = conn.execute(
            "SELECT outlet_code FROM outlets WHERE assigned_bdm_code = ? "
            "AND (? IS NULL OR outlet_code <> ?) ORDER BY outlet_code LIMIT 1",
            (bdm_code, exclude, exclude),
        ).fetchone()
        assert row is not None
        return row["outlet_code"]
    finally:
        conn.close()


def create_structured_visit(
    client: TestClient,
    *,
    bdm_code: str,
    outlet_code: str,
    request_id: str,
    outcome: str = "conversation_completed",
    confirmation: dict | None = None,
    location_status: str = "not_requested",
    location: dict | None = None,
    follow_up_date: str | None = "2026-08-03",
) -> dict:
    payload: dict = {
        "outlet_code": outlet_code,
        "client_request_id": request_id,
        "outcome": outcome,
        "confirmation": confirmation
        or {"method": "qr", "qr_payload": f"VC1|OUTLET|{outlet_code}", "qr_source": "camera_scan"},
        "location_status": location_status,
    }
    if location is not None:
        payload["location"] = location
    if outcome == "conversation_completed":
        payload.update(
            {
                "outcome_note": "Owner discussed current month performance.",
                "blocker": "Competitor scheme on counter",
                "order_interest": "interested",
                "collection_discussion": "discussed_no_commitment",
                "collection_note": "Collection discussed; no payment verified.",
                "agreed_action": "Share revised price list",
                "responsible_person": "BDM",
                "follow_up_date": follow_up_date,
            }
        )
    else:
        payload["outcome_note"] = "Owner was not available at the counter."
    response = client.post("/api/visits/workflow", json=payload, headers=auth(bdm_code))
    assert response.status_code == 201, response.text
    return response.json()


def test_follow_up_groups_my_day_due_actions_and_visit_detail(client: TestClient) -> None:
    outlet = outlet_for("BDM008")
    created = create_structured_visit(
        client,
        bdm_code="BDM008",
        outlet_code=outlet,
        request_id="loop-visit-0001",
        location_status="captured",
        location={
            "latitude": 13.0827,
            "longitude": 80.2707,
            "accuracy_m": 25.0,
            "captured_at": "2026-08-01T09:15:00+00:00",
        },
    )
    visit_id = created["visit"]["id"]
    upcoming_id = created["created_follow_ups"][0]["id"]
    assert created["created_follow_ups"][0]["due_date"] == "2026-08-03"

    overdue_id = insert_commitment(
        bdm_code="BDM008",
        outlet_code=outlet,
        description="Overdue price confirmation",
        due_date="2026-07-30",
        source_visit_id=None,
    )
    due_today_id = insert_commitment(
        bdm_code="BDM008",
        outlet_code=outlet,
        description="Due today stock check",
        due_date="2026-08-01",
    )

    groups = client.get("/api/follow-ups", headers=auth("BDM008")).json()
    assert groups["business_date"] == "2026-08-01"
    assert [item["id"] for item in groups["overdue"]] == [overdue_id]
    assert [item["id"] for item in groups["due_today"]] == [due_today_id]
    assert [item["id"] for item in groups["upcoming"]] == [upcoming_id]
    assert {item["id"] for item in groups["open"]} == {
        overdue_id,
        due_today_id,
        upcoming_id,
    }
    assert groups["completed"] == []

    my_day = client.get("/api/my-day", headers=auth("BDM008")).json()
    assert [item["id"] for item in my_day["due_follow_ups"]] == [overdue_id, due_today_id]
    assert my_day["counts"]["due_follow_up_count"] == 2
    assert my_day["counts"]["overdue_follow_up_count"] == 1
    assert all(item["due_state"] in {"overdue", "due_today"} for item in my_day["due_follow_ups"])
    due_today_item = next(item for item in my_day["due_follow_ups"] if item["id"] == due_today_id)
    assert due_today_item["outlet_code"] == outlet
    upcoming_item = next(item for item in groups["upcoming"] if item["id"] == upcoming_id)
    assert upcoming_item["source_visit_id"] == visit_id
    assert upcoming_item["source_visit_ref"].startswith("APP-")

    # Complete needs a short outcome; completing removes it from due actions.
    missing_outcome = client.patch(
        f"/api/follow-ups/{due_today_id}", json={"action": "complete"}, headers=auth("BDM008")
    )
    assert missing_outcome.status_code == 422
    completed = client.patch(
        f"/api/follow-ups/{due_today_id}",
        json={"action": "complete", "completion_note": "Stock checked; list shared"},
        headers=auth("BDM008"),
    )
    assert completed.status_code == 200
    completed_body = completed.json()
    assert completed_body["status"] == "done"
    assert completed_body["due_state"] == "completed"
    assert completed_body["completion_note"] == "Stock checked; list shared"
    assert completed_body["completed_at"]

    # Reschedule with a reason persists the previous due date and audit fields.
    missing_reason = client.patch(
        f"/api/follow-ups/{overdue_id}",
        json={"action": "reschedule", "due_date": "2026-08-04"},
        headers=auth("BDM008"),
    )
    assert missing_reason.status_code == 422
    same_date = client.patch(
        f"/api/follow-ups/{overdue_id}",
        json={
            "action": "reschedule",
            "due_date": "2026-07-30",
            "reschedule_reason": "No actual change",
        },
        headers=auth("BDM008"),
    )
    assert same_date.status_code == 422
    rescheduled = client.patch(
        f"/api/follow-ups/{overdue_id}",
        json={
            "action": "reschedule",
            "due_date": "2026-08-04",
            "reschedule_reason": "Owner asked for next week",
        },
        headers=auth("BDM008"),
    )
    assert rescheduled.status_code == 200
    rescheduled_body = rescheduled.json()
    assert rescheduled_body["due_state"] == "upcoming"
    assert rescheduled_body["due_date"] == "2026-08-04"
    assert rescheduled_body["previous_due_date"] == "2026-07-30"
    assert rescheduled_body["reschedule_reason"] == "Owner asked for next week"
    assert rescheduled_body["rescheduled_at"]

    after = client.get("/api/follow-ups", headers=auth("BDM008")).json()
    assert [item["id"] for item in after["overdue"]] == []
    assert [item["id"] for item in after["due_today"]] == []
    assert [item["id"] for item in after["completed"]] == [due_today_id]
    assert {item["id"] for item in after["upcoming"]} == {overdue_id, upcoming_id}
    my_day_after = client.get("/api/my-day", headers=auth("BDM008")).json()
    assert my_day_after["due_follow_ups"] == []
    assert my_day_after["counts"]["due_follow_up_count"] == 0

    # Visit detail opens the originating structured visit with separate evidence signals.
    detail = client.get(f"/api/visits/{visit_id}", headers=auth("BDM008"))
    assert detail.status_code == 200, detail.text
    summary = detail.json()["summary"]
    assert summary["visit_id"] == visit_id
    assert summary["outlet_code"] == outlet
    assert summary["outcome"] == "conversation_completed"
    assert summary["agreed_action"] == "Share revised price list"
    assert summary["responsible_person"] == "BDM"
    assert summary["follow_up_date"] == "2026-08-03"
    signals = {item["signal"]: item for item in summary["evidence"]}
    assert set(signals) == {"outlet_qr", "browser_location", "self_reported_record"}
    assert signals["outlet_qr"]["status"] == "matched"
    assert "Camera QR scan" in signals["outlet_qr"]["label"]
    assert "not proof" in signals["outlet_qr"]["limitation"].lower()
    assert signals["browser_location"]["status"] == "captured"
    assert "not proof" in signals["browser_location"]["limitation"].lower()
    assert "not independently" in signals["self_reported_record"]["limitation"].lower()
    assert summary["created_follow_ups"][0]["id"] == upcoming_id
    assert any("not verified payment" in line.lower() for line in summary["limitations"])

    # Visit detail is scoped to the selected demo BDM.
    assert client.get(f"/api/visits/{visit_id}", headers=auth("BDM001")).status_code == 404
    assert client.get(f"/api/visits/{visit_id}").status_code == 401
    assert client.get("/api/visits/99999", headers=auth("BDM008")).status_code == 404


def distinct_bdm_territories() -> tuple[tuple[str, str], tuple[str, str], tuple[str, str]]:
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT bdm_code, territory FROM bdms WHERE territory IS NOT NULL "
            "ORDER BY bdm_code"
        ).fetchall()
        first = rows[0]
        second = next(row for row in rows if row["territory"] != first["territory"])
        third = next(
            row
            for row in rows
            if row["territory"] not in {first["territory"], second["territory"]}
        )
        return (
            (first["bdm_code"], first["territory"]),
            (second["bdm_code"], second["territory"]),
            (third["bdm_code"], third["territory"]),
        )
    finally:
        conn.close()


def test_manager_filters_outcomes_evidence_and_attention(client: TestClient) -> None:
    (bdm_a, territory_a), (bdm_b, territory_b), (bdm_c, territory_c) = distinct_bdm_territories()
    outlet_a1 = outlet_for(bdm_a)
    outlet_a2 = outlet_for(bdm_a, exclude=outlet_a1)
    outlet_b = outlet_for(bdm_b)

    visit_a1 = create_structured_visit(
        client,
        bdm_code=bdm_a,
        outlet_code=outlet_a1,
        request_id="manager-visit-0001",
        location_status="captured",
        location={
            "latitude": 13.0827,
            "longitude": 80.2707,
            "accuracy_m": 30.0,
            "captured_at": "2026-08-01T10:00:00+00:00",
        },
    )
    visit_a2 = create_structured_visit(
        client,
        bdm_code=bdm_a,
        outlet_code=outlet_a2,
        request_id="manager-visit-0002",
        outcome="shop_closed",
        confirmation={"method": "manual", "manual_reason": "Shutter down; label not reachable"},
        location_status="denied",
    )
    # Move the second structured visit to an earlier date to exercise the date filter.
    conn = connect()
    try:
        conn.execute(
            "UPDATE app_visits SET visit_date = ? WHERE id = ?",
            ("2026-07-30", visit_a2["visit"]["id"]),
        )
        conn.commit()
    finally:
        conn.close()

    visit_b = create_structured_visit(
        client,
        bdm_code=bdm_b,
        outlet_code=outlet_b,
        request_id="manager-visit-0003",
        outcome="owner_unavailable",
        confirmation={
            "method": "qr",
            "qr_payload": f"VC1|OUTLET|{outlet_b}",
            "qr_source": "demo_alternative",
        },
        location_status="unavailable",
    )

    overdue_id = insert_commitment(
        bdm_code=bdm_a,
        outlet_code=outlet_a1,
        description="Overdue owner callback",
        due_date="2026-07-31",
        source_visit_id=visit_a1["visit"]["id"],
    )
    due_today_id = insert_commitment(
        bdm_code=bdm_a,
        outlet_code=outlet_a2,
        description="Due today display check",
        due_date="2026-08-01",
    )
    upcoming_id = insert_commitment(
        bdm_code=bdm_a,
        outlet_code=outlet_a1,
        description="Upcoming demo unit",
        due_date="2026-08-06",
    )
    completed_id = insert_commitment(
        bdm_code=bdm_a,
        outlet_code=outlet_a1,
        description="Already done",
        due_date="2026-08-01",
        status="done",
        completion_note="Completed earlier",
    )
    other_bdm_open_id = insert_commitment(
        bdm_code=bdm_b,
        outlet_code=outlet_b,
        description="Other BDM open action",
        due_date="2026-08-07",
    )

    full = client.get("/api/manager/summary")
    assert full.status_code == 200, full.text
    body = full.json()
    assert body["structured_visits_recorded"] == 3
    assert body["structured_visits_returned"] == 3
    assert body["structured_visits_truncated"] is False
    assert body["historical_visits_imported_in_scope"] == 5904
    assert "not verified" in body["structured_visit_note"].lower()
    assert "visit recorded" in body["structured_visit_note"].lower()
    assert all(
        visit["record_type"] == "structured_demo_visit"
        and "not verified" in visit["source_label"].lower()
        for visit in body["structured_visits"]
    )
    assert all(visit["visit_ref"].startswith("APP-") for visit in body["structured_visits"])

    outcomes = {item["outcome"]: item for item in body["structured_visits_by_outcome"]}
    assert outcomes["conversation_completed"]["count"] == 1
    assert outcomes["shop_closed"]["count"] == 1
    assert outcomes["owner_unavailable"]["count"] == 1
    assert outcomes["visit_not_completed"]["count"] == 0
    assert sum(item["count"] for item in body["structured_visits_by_outcome"]) == 3
    assert abs(sum(item["share_pct"] or 0 for item in body["structured_visits_by_outcome"]) - 100.0) <= 0.2
    assert outcomes["shop_closed"]["share_pct"] == 33.3

    # Evidence categories are always shown separately, never merged into one score.
    by_ref = {visit["visit_ref"]: visit for visit in body["structured_visits"]}
    signals_a1 = {item["signal"] for item in by_ref[visit_a1["visit"]["visit_ref"]]["evidence"]}
    assert signals_a1 == {"outlet_qr", "browser_location", "self_reported_record"}
    signals_a2 = {item["signal"] for item in by_ref[visit_a2["visit"]["visit_ref"]]["evidence"]}
    assert signals_a2 == {"manual_confirmation", "browser_location", "self_reported_record"}
    ev_a2 = {item["signal"]: item for item in by_ref[visit_a2["visit"]["visit_ref"]]["evidence"]}
    assert ev_a2["manual_confirmation"]["status"] == "self_reported"
    assert ev_a2["browser_location"]["status"] == "denied"
    ev_b = {item["signal"]: item for item in by_ref[visit_b["visit"]["visit_ref"]]["evidence"]}
    assert "demo qr label" in ev_b["outlet_qr"]["label"].lower()
    assert "not a camera scan" in ev_b["outlet_qr"]["label"].lower()
    assert ev_b["browser_location"]["status"] == "unavailable"

    agreed = by_ref[visit_a1["visit"]["visit_ref"]]
    assert agreed["agreed_action"] == "Share revised price list"
    assert agreed["responsible_person"] == "BDM"
    assert agreed["follow_up_date"] == "2026-08-03"
    assert agreed["follow_ups"][0]["id"] == visit_a1["created_follow_ups"][0]["id"]

    # Open and overdue commitments, with completed entries excluded.
    open_ids = {item["id"] for item in body["open_commitments"]}
    assert {overdue_id, due_today_id, upcoming_id, other_bdm_open_id} <= open_ids
    assert completed_id not in open_ids
    assert {item["id"] for item in body["overdue_commitments"]} == {overdue_id}

    # Outlets needing attention = open commitments due on/before business date.
    attention = {item["outlet_code"]: item for item in body["outlets_needing_attention"]}
    assert set(attention) == {outlet_a1, outlet_a2}
    assert attention[outlet_a1]["overdue_commitments"] == 1
    assert attention[outlet_a1]["open_commitments"] == 3
    assert attention[outlet_a1]["earliest_due_date"] == "2026-07-31"
    assert attention[outlet_a2]["due_today_commitments"] == 1

    # Filter by BDM.
    by_bdm = client.get(
        "/api/manager/summary", params={"bdm_code": bdm_a}
    ).json()
    assert by_bdm["applied_filters"]["bdm_code"] == bdm_a
    assert by_bdm["structured_visits_recorded"] == 2
    assert {visit["bdm_code"] for visit in by_bdm["structured_visits"]} == {bdm_a}
    assert {item["id"] for item in by_bdm["overdue_commitments"]} == {overdue_id}
    assert {item["id"] for item in by_bdm["open_commitments"]} == {
        overdue_id,
        due_today_id,
        upcoming_id,
        visit_a1["created_follow_ups"][0]["id"],
    }
    assert bdm_b not in {visit["bdm_code"] for visit in by_bdm["structured_visits"]}
    assert by_bdm["historical_visits_imported_in_scope"] < body["historical_visits_imported_in_scope"]

    # Filter by territory (matches BDM's normalized territory).
    by_territory = client.get(
        "/api/manager/summary", params={"territory": territory_b}
    ).json()
    assert by_territory["applied_filters"]["territory"] == territory_b
    assert by_territory["structured_visits_recorded"] == 1
    assert [visit["bdm_code"] for visit in by_territory["structured_visits"]] == [bdm_b]
    assert {item["id"] for item in by_territory["open_commitments"]} == {other_bdm_open_id}
    assert by_territory["overdue_commitments"] == []
    assert by_territory["outlets_needing_attention"] == []

    # Territory with no visits returns precise zero totals and empty lists.
    by_empty_territory = client.get(
        "/api/manager/summary", params={"territory": territory_c}
    ).json()
    assert by_empty_territory["structured_visits_recorded"] == 0
    assert by_empty_territory["structured_visits"] == []
    assert all(item["count"] == 0 for item in by_empty_territory["structured_visits_by_outcome"])
    assert all(item["share_pct"] is None for item in by_empty_territory["structured_visits_by_outcome"])

    # Date filter applies to structured visit date and commitment due date.
    by_date = client.get(
        "/api/manager/summary",
        params={
            "bdm_code": bdm_a,
            "date_from": "2026-08-01",
            "date_to": "2026-08-01",
        },
    ).json()
    assert by_date["structured_visits_recorded"] == 1
    assert [visit["visit_id"] for visit in by_date["structured_visits"]] == [
        visit_a1["visit"]["id"]
    ]
    assert {item["id"] for item in by_date["open_commitments"]} == {due_today_id}
    assert {item["id"] for item in by_date["overdue_commitments"]} == set()
    assert by_date["outlets_needing_attention"][0]["outlet_code"] == outlet_a2

    # Historical imported records use their own date filter and stay separate.
    july = client.get(
        "/api/manager/summary",
        params={"bdm_code": bdm_a, "date_from": "2026-07-01", "date_to": "2026-07-31"},
    ).json()
    # The shop_closed structured visit was moved to 2026-07-30; no workflow visits in July? It is one.
    assert july["structured_visits_recorded"] == 1
    assert july["historical_visits_imported_in_scope"] > 0
    assert all(visit["record_type"] == "structured_demo_visit" for visit in july["structured_visits"])

    # Invalid filters fail with clear validation messages.
    bad_range = client.get(
        "/api/manager/summary",
        params={"date_from": "2026-08-10", "date_to": "2026-08-01"},
    )
    assert bad_range.status_code == 422
    assert "date_from" in bad_range.json()["detail"]
    unknown_bdm = client.get("/api/manager/summary", params={"bdm_code": "BDM999"})
    assert unknown_bdm.status_code == 422
    assert "Unknown BDM" in unknown_bdm.json()["detail"]
    unknown_territory = client.get("/api/manager/summary", params={"territory": "Atlantis"})
    assert unknown_territory.status_code == 422
    assert "Unknown territory" in unknown_territory.json()["detail"]
