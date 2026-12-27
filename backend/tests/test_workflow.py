from __future__ import annotations

from fastapi.testclient import TestClient

from app.db import connect


def auth(code: str) -> dict[str, str]:
    return {"X-Demo-BDM": code}


def first_outlet_for(bdm_code: str, *, exclude: str | None = None) -> str:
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


def visit_count(client: TestClient, outlet_code: str, bdm_code: str) -> int:
    brief = client.get(f"/api/outlets/{outlet_code}", headers=auth(bdm_code))
    assert brief.status_code == 200
    return len(brief.json()["app_visits"])


def valid_qr(outlet_code: str) -> str:
    return f"VC1|OUTLET|{outlet_code}"


def test_workflow_context_has_bounded_tailored_prompts_and_qr(client: TestClient) -> None:
    # OA0008 (BDM012) has recorded billing and a unit decline, so the template is personalised.
    brief = client.get("/api/outlets/OA0008", headers=auth("BDM012"))
    assert brief.status_code == 200
    data = brief.json()
    workflow = data["workflow"]
    assert workflow["qr_payload"] == "VC1|OUTLET|OA0008"
    assert workflow["conversation_template_id"] == "proposed-field-visit-v1"
    assert "not supplied business policy" in workflow["conversation_template_notice"]
    prompts = workflow["prompts"]
    assert len(prompts) <= 5
    kinds = [prompt["kind"] for prompt in prompts]
    assert kinds == [
        "performance",
        "blocker",
        "outlet_type_check",
        "interest_collection",
        "next_step",
    ]
    assert workflow["outcomes"]
    assert {item["value"] for item in workflow["outcomes"]} == {
        "conversation_completed",
        "owner_unavailable",
        "shop_closed",
        "visit_not_completed",
    }
    assert any("2026-07" in p["text"] or "recorded billing" in p["text"] for p in prompts)
    assert any("Order interest" in p["text"] or "order interest" in p["text"] for p in prompts)
    assert any("collection" in p["text"].lower() for p in prompts)
    assert any("not verified payment" in p["text"].lower() for p in prompts)
    assert any("static" in line.lower() for line in workflow["evidence_limitations"])
    assert workflow["suggested_follow_up_date"] == "2026-08-03"

    # A different outlet type gets a different type-specific check.
    conn = connect()
    try:
        specialist = conn.execute(
            "SELECT outlet_code FROM outlets WHERE outlet_type = 'Mobile Specialist' "
            "AND assigned_bdm_code = 'BDM008' ORDER BY outlet_code LIMIT 1"
        ).fetchone()["outlet_code"]
        multi = conn.execute(
            "SELECT outlet_code FROM outlets WHERE outlet_type = 'Multi-Yard' "
            "AND assigned_bdm_code = 'BDM008' ORDER BY outlet_code LIMIT 1"
        ).fetchone()["outlet_code"]
    finally:
        conn.close()
    spec_prompts = client.get(
        f"/api/outlets/{specialist}/workflow", headers=auth("BDM008")
    ).json()["prompts"]
    multi_prompts = client.get(
        f"/api/outlets/{multi}/workflow", headers=auth("BDM008")
    ).json()["prompts"]
    assert "demo units" in spec_prompts[2]["text"]
    assert "counters" in multi_prompts[2]["text"]
    assert spec_prompts[2]["id"] != multi_prompts[2]["id"]

    # Nested workflow context available directly on the brief too.
    assert data["workflow"]["qr_payload_format"] == "VC1|OUTLET|<outlet_code>"
    assert client.get("/api/outlets/OA0008/workflow", headers=auth("BDM008")).status_code == 404
    assert client.get("/api/outlets/OA0008/workflow").status_code == 401


def test_qr_validation_accepts_match_and_rejects_unknown_and_mismatch(client: TestClient) -> None:
    outlet = first_outlet_for("BDM008")
    other = first_outlet_for("BDM008", exclude=outlet)
    ok = client.post(
        "/api/workflow/validate-qr",
        json={"outlet_code": outlet, "qr_payload": valid_qr(outlet)},
        headers=auth("BDM008"),
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["valid"] is True
    assert body["outlet_code"] == outlet
    assert "not proof" in body["limitation"].lower()

    mismatch = client.post(
        "/api/workflow/validate-qr",
        json={"outlet_code": outlet, "qr_payload": valid_qr(other)},
        headers=auth("BDM008"),
    )
    assert mismatch.status_code == 422
    detail = mismatch.json()["detail"]
    assert "QR mismatch" in detail
    assert other in detail and outlet in detail

    unknown = client.post(
        "/api/workflow/validate-qr",
        json={"outlet_code": outlet, "qr_payload": "VC1|OUTLET|OA9999"},
        headers=auth("BDM008"),
    )
    assert unknown.status_code == 422
    assert "Unknown outlet QR label" in unknown.json()["detail"]
    assert "OA9999" in unknown.json()["detail"]

    malformed = client.post(
        "/api/workflow/validate-qr",
        json={"outlet_code": outlet, "qr_payload": "not-a-visit-companion-label"},
        headers=auth("BDM008"),
    )
    assert malformed.status_code == 422
    assert "Unrecognized QR payload" in malformed.json()["detail"]


def test_successful_workflow_visit_saves_summary_follow_up_and_replays_idempotently(
    client: TestClient,
) -> None:
    outlet = first_outlet_for("BDM008")
    payload = {
        "outlet_code": outlet,
        "client_request_id": "workflow-success-0001",
        "outcome": "conversation_completed",
        "confirmation": {
            "method": "qr",
            "qr_payload": valid_qr(outlet),
            "qr_source": "camera_scan",
        },
        "location_status": "captured",
        "location": {
            "latitude": 11.0168,
            "longitude": 76.9558,
            "accuracy_m": 18.5,
            "captured_at": "2026-08-01T09:45:00+00:00",
        },
        "outcome_note": "Owner reviewed June-July units and asked for a demo unit.",
        "blocker": "Display stock is low before the festival week.",
        "order_interest": "interested",
        "collection_discussion": "discussed_follow_up_needed",
        "collection_note": "Owner will review terms with accountant; not verified payment.",
        "agreed_action": "Share demo unit and price list on WhatsApp",
        "responsible_person": "BDM008",
        "follow_up_date": "2026-08-04",
    }
    created = client.post(
        "/api/visits/workflow", json=payload, headers=auth("BDM008")
    )
    assert created.status_code == 201
    body = created.json()
    assert body["idempotent_replay"] is False
    visit = body["visit"]
    assert visit["visit_ref"].startswith("APP-")
    assert visit["workflow_outcome"] == "conversation_completed"
    assert visit["outcome_tag"] is None
    assert visit["blocker"] == payload["blocker"]
    assert visit["agreed_action"] == payload["agreed_action"]
    assert visit["responsible_person"] == "BDM008"
    assert visit["follow_up_date"] == "2026-08-04"

    summary = body["summary"]
    assert summary["outlet_code"] == outlet
    assert summary["outlet_display_name"]
    assert summary["outcome_label"] == "Conversation completed"
    assert summary["blocker"] == payload["blocker"]
    assert summary["agreed_action"] == payload["agreed_action"]
    assert summary["responsible_person"] == "BDM008"
    assert summary["follow_up_date"] == "2026-08-04"
    assert summary["order_interest"] == "interested"
    assert summary["order_interest_label"] == "Interested"
    assert summary["collection_discussion"] == "discussed_follow_up_needed"
    assert "not verified payment" in summary["collection_discussion_label"].lower() or (
        "follow-up" in summary["collection_discussion_label"].lower()
    )
    assert len(summary["created_follow_ups"]) == 1
    follow = summary["created_follow_ups"][0]
    assert follow["description"] == payload["agreed_action"]
    assert follow["due_date"] == "2026-08-04"
    assert follow["responsible_person"] == "BDM008"
    assert follow["source_visit_ref"] == visit["visit_ref"]
    assert summary["follow_up"]["id"] == follow["id"]

    signals = {item["signal"]: item for item in summary["evidence"]}
    assert signals["outlet_qr"]["label"] == "Camera QR scan matched outlet label"
    assert "not proof" in signals["outlet_qr"]["limitation"].lower()
    assert signals["browser_location"]["status"] == "captured"
    assert "11.01680" in signals["browser_location"]["value"]
    assert "No continuous tracking" in signals["browser_location"]["limitation"]
    assert signals["self_reported_record"]["status"] == "self_reported"
    assert any("not proof" in line.lower() for line in summary["limitations"])
    assert any("receivables" in line.lower() or "outstanding" in line.lower() for line in summary["limitations"])

    # Persisted in brief and follow-up lists.
    brief = client.get(f"/api/outlets/{outlet}", headers=auth("BDM008")).json()
    assert any(v["id"] == visit["id"] for v in brief["app_visits"])
    assert any(
        item["id"] == follow["id"]
        for item in brief["open_commitments_from_new_visits"]
    )
    follow_ups = client.get("/api/follow-ups", headers=auth("BDM008")).json()
    assert any(item["id"] == follow["id"] for item in follow_ups["open"])

    # Retry / double-tap with the same client_request_id returns the same visit,
    # HTTP 200 and does not create duplicate visits or follow-ups.
    counts_before = _table_counts()
    replay = client.post(
        "/api/visits/workflow", json=payload, headers=auth("BDM008")
    )
    assert replay.status_code == 200
    replay_body = replay.json()
    assert replay_body["idempotent_replay"] is True
    assert replay_body["visit"]["id"] == visit["id"]
    assert replay_body["visit"]["visit_ref"] == visit["visit_ref"]
    assert [c["id"] for c in replay_body["created_follow_ups"]] == [follow["id"]]
    assert _table_counts() == counts_before

    # Reusing the same idempotency key for another outlet is rejected.
    other = first_outlet_for("BDM008", exclude=outlet)
    conflict = dict(payload)
    conflict["outlet_code"] = other
    conflict["confirmation"] = {
        "method": "manual",
        "manual_reason": "QR unavailable",
    }
    conflict["location_status"] = "not_requested"
    conflict.pop("location")
    assert (
        client.post(
            "/api/visits/workflow", json=conflict, headers=auth("BDM008")
        ).status_code
        == 422
    )

    # Same key under another BDM is independent.
    other_bdm_outlet = first_outlet_for("BDM001")
    other_body = dict(payload)
    other_body["outlet_code"] = other_bdm_outlet
    other_body["confirmation"] = {
        "method": "qr",
        "qr_payload": valid_qr(other_bdm_outlet),
        "qr_source": "manual_entry",
    }
    other_body["location_status"] = "not_requested"
    other_body.pop("location")
    other_resp = client.post(
        "/api/visits/workflow", json=other_body, headers=auth("BDM001")
    )
    assert other_resp.status_code == 201
    assert other_resp.json()["visit"]["id"] != visit["id"]


def _table_counts() -> tuple[int, int]:
    conn = connect()
    try:
        return (
            int(conn.execute("SELECT COUNT(*) FROM app_visits").fetchone()[0]),
            int(conn.execute("SELECT COUNT(*) FROM commitments").fetchone()[0]),
        )
    finally:
        conn.close()


def test_closed_shop_and_denied_location_save_without_invented_conversation(
    client: TestClient,
) -> None:
    outlet = first_outlet_for("BDM008")
    payload = {
        "outlet_code": outlet,
        "client_request_id": "workflow-closed-0001",
        "outcome": "shop_closed",
        "confirmation": {"method": "manual", "manual_reason": "Shutter down; QR not reachable"},
        "location_status": "denied",
        "outcome_note": "Shop was closed; shutter down.",
    }
    response = client.post(
        "/api/visits/workflow", json=payload, headers=auth("BDM008")
    )
    assert response.status_code == 201
    body = response.json()
    summary = body["summary"]
    assert summary["outcome"] == "shop_closed"
    assert summary["outcome_label"] == "Shop closed"
    assert summary["outcome_note"] == "Shop was closed; shutter down."
    assert summary["blocker"] is None
    assert summary["order_interest"] is None
    assert summary["collection_discussion"] is None
    assert summary["agreed_action"] is None
    assert summary["responsible_person"] is None
    assert summary["follow_up_date"] is None
    assert summary["follow_up"] is None
    assert summary["created_follow_ups"] == []

    signals = {item["signal"]: item for item in summary["evidence"]}
    assert signals["manual_confirmation"]["value"].startswith("Shutter down")
    assert "not independent verification" in signals["manual_confirmation"]["limitation"]
    assert signals["browser_location"]["status"] == "denied"
    assert "visit continued" in signals["browser_location"]["value"]
    assert signals["self_reported_record"]["status"] == "self_reported"

    # All unsuccessful outcomes work with no conversation fields at all.
    for idx, outcome in enumerate(
        ["owner_unavailable", "visit_not_completed"], start=1
    ):
        minimal = {
            "outlet_code": outlet,
            "client_request_id": f"workflow-unsuccessful-{idx:04d}",
            "outcome": outcome,
            "confirmation": {"method": "manual", "manual_reason": "QR unavailable"},
            "location_status": "not_requested",
        }
        resp = client.post(
            "/api/visits/workflow", json=minimal, headers=auth("BDM008")
        )
        assert resp.status_code == 201
        s = resp.json()["summary"]
        assert s["outcome"] == outcome
        assert s["order_interest"] is None and s["blocker"] is None and s["follow_up"] is None

    # Invalid fabricated conversation details on an unsuccessful visit are rejected.
    bad = {
        "outlet_code": outlet,
        "client_request_id": "workflow-bad-unsuccessful-1",
        "outcome": "owner_unavailable",
        "confirmation": {"method": "manual", "manual_reason": "Owner out"},
        "order_interest": "interested",
    }
    assert (
        client.post("/api/visits/workflow", json=bad, headers=auth("BDM008")).status_code
        == 422
    )


def test_workflow_validation_qr_mismatch_location_and_conversation_completeness(
    client: TestClient,
) -> None:
    outlet = first_outlet_for("BDM008")
    other = first_outlet_for("BDM008", exclude=outlet)
    base = {
        "outlet_code": outlet,
        "client_request_id": "workflow-invalid-0001",
        "outcome": "conversation_completed",
        "confirmation": {
            "method": "qr",
            "qr_payload": valid_qr(outlet),
            "qr_source": "demo_alternative",
        },
        "location_status": "not_requested",
        "outcome_note": "Talked to owner.",
        "blocker": "Stock",
        "order_interest": "needs_follow_up",
        "collection_discussion": "not_discussed",
        "agreed_action": "Call back Friday",
        "responsible_person": "BDM008",
        "follow_up_date": "2026-08-05",
    }
    before = _table_counts()

    # QR mismatch on save is rejected and nothing is saved.
    mismatch = dict(base)
    mismatch["confirmation"] = {
        "method": "qr",
        "qr_payload": valid_qr(other),
        "qr_source": "manual_entry",
    }
    resp = client.post(
        "/api/visits/workflow", json=mismatch, headers=auth("BDM008")
    )
    assert resp.status_code == 422
    assert "QR mismatch" in resp.json()["detail"]
    assert _table_counts() == before

    # Unknown QR rejected.
    unknown = dict(base)
    unknown["confirmation"] = {
        "method": "qr",
        "qr_payload": "VC1|OUTLET|OA9999",
        "qr_source": "manual_entry",
    }
    resp = client.post(
        "/api/visits/workflow", json=unknown, headers=auth("BDM008")
    )
    assert resp.status_code == 422
    assert "Unknown outlet QR label" in resp.json()["detail"]
    assert _table_counts() == before

    # Manual confirmation requires a reason.
    manual_missing = dict(base)
    manual_missing["confirmation"] = {"method": "manual"}
    assert (
        client.post(
            "/api/visits/workflow", json=manual_missing, headers=auth("BDM008")
        ).status_code
        == 422
    )

    # Captured location status requires a location object, and vice versa.
    missing_loc = dict(base)
    missing_loc["location_status"] = "captured"
    assert (
        client.post(
            "/api/visits/workflow", json=missing_loc, headers=auth("BDM008")
        ).status_code
        == 422
    )
    extra_loc = dict(base)
    extra_loc["location_status"] = "denied"
    extra_loc["location"] = {
        "latitude": 11.0,
        "longitude": 77.0,
        "accuracy_m": 10,
        "captured_at": "2026-08-01T10:00:00Z",
    }
    assert (
        client.post(
            "/api/visits/workflow", json=extra_loc, headers=auth("BDM008")
        ).status_code
        == 422
    )

    # Completed conversation without blocker/action/owner/date is rejected.
    incomplete = dict(base)
    for key in (
        "blocker",
        "order_interest",
        "collection_discussion",
        "agreed_action",
        "responsible_person",
        "follow_up_date",
    ):
        incomplete.pop(key)
    assert (
        client.post(
            "/api/visits/workflow", json=incomplete, headers=auth("BDM008")
        ).status_code
        == 422
    )

    # Follow-up date before demo business date rejected; transaction rolls back.
    past = dict(base)
    past["follow_up_date"] = "2026-07-31"
    resp = client.post(
        "/api/visits/workflow", json=past, headers=auth("BDM008")
    )
    assert resp.status_code == 422
    assert "demo business date" in resp.json()["detail"]
    assert _table_counts() == before

    # Out-of-scope outlet rejected with 404.
    other_bdm_outlet = first_outlet_for("BDM001")
    out_scope = dict(base)
    out_scope["outlet_code"] = other_bdm_outlet
    out_scope["confirmation"] = {
        "method": "qr",
        "qr_payload": valid_qr(other_bdm_outlet),
        "qr_source": "manual_entry",
    }
    assert (
        client.post(
            "/api/visits/workflow", json=out_scope, headers=auth("BDM008")
        ).status_code
        == 404
    )

    # Demo-alternative label confirmation records the labelled source, not a camera claim.
    demo_alt = dict(base)
    resp = client.post(
        "/api/visits/workflow", json=demo_alt, headers=auth("BDM008")
    )
    assert resp.status_code == 201
    signals = {item["signal"]: item for item in resp.json()["summary"]["evidence"]}
    assert signals["outlet_qr"]["label"] == (
        "Demo QR label payload matched outlet (not a camera scan)"
    )
    assert "demo alternative" in signals["outlet_qr"]["value"].lower()
    assert "not proof" in signals["outlet_qr"]["limitation"].lower()


def test_workflow_visit_and_follow_up_survive_restart_and_forced_reimport(
    client: TestClient, monkeypatch
) -> None:
    outlet = first_outlet_for("BDM008")
    payload = {
        "outlet_code": outlet,
        "client_request_id": "workflow-restart-0001",
        "outcome": "conversation_completed",
        "confirmation": {
            "method": "manual",
            "manual_reason": "Camera unavailable; owner known",
        },
        "location_status": "unavailable",
        "outcome_note": "Discussed display restock.",
        "blocker": "Low display stock",
        "order_interest": "needs_follow_up",
        "collection_discussion": "not_discussed",
        "agreed_action": "Send restock plan",
        "responsible_person": "BDM008",
        "follow_up_date": "2026-08-06",
    }
    created = client.post(
        "/api/visits/workflow", json=payload, headers=auth("BDM008")
    )
    assert created.status_code == 201
    visit_id = created.json()["visit"]["id"]
    follow_id = created.json()["summary"]["follow_up"]["id"]

    from app.importer import import_dataset
    from app.config import get_dataset_dir
    from app.main import app

    summary = import_dataset(get_dataset_dir(), force=True)
    assert summary is not None

    with TestClient(app) as restarted:
        brief = restarted.get(f"/api/outlets/{outlet}", headers=auth("BDM008")).json()
        assert any(v["id"] == visit_id and v["workflow_outcome"] == "conversation_completed" for v in brief["app_visits"])
        assert any(item["id"] == follow_id for item in brief["open_commitments_from_new_visits"])
        replay = restarted.post(
            "/api/visits/workflow", json=payload, headers=auth("BDM008")
        )
        assert replay.status_code == 200
        assert replay.json()["visit"]["id"] == visit_id
        assert replay.json()["summary"]["follow_up"]["id"] == follow_id
    assert _table_counts()[0] >= 1
