from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import conversation_ai
from app import conversation_service as cv
from app import config as app_config
from app.db import connect


def auth(code: str) -> dict[str, str]:
    return {"X-Demo-BDM": code}


def manager_headers() -> dict[str, str]:
    return {"X-Demo-Manager": "1"}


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


def audio_for_script(index: int) -> bytes:
    for i in range(2000):
        data = (b"RIFF-demo-wave-data-" + f"seed-{index}-{i}".encode()).ljust(64, b".")
        if conversation_ai.select_mock_script_index(data) == index:
            return data
    raise AssertionError(f"Could not find deterministic sample for script {index}")


def create_consent(
    client: TestClient,
    bdm: str,
    outlet: str,
    request_id: str,
    **overrides,
):
    payload = {
        "outlet_code": outlet,
        "client_request_id": request_id,
        "consent_given": True,
        "consent_method": "verbal",
        "consented_at_client": "2026-08-01T09:00:00+00:00",
        "note": "Explained purpose and retention; owner agreed verbally.",
    }
    payload.update(overrides)
    return client.post("/api/conversations/consent", json=payload, headers=auth(bdm))


def upload_recording(
    client: TestClient,
    bdm: str,
    consent_id: int,
    audio: bytes,
    *,
    client_recording_id: str = "recording-0001",
    duration_seconds: float = 92.5,
    captured_at: str = "2026-08-01T09:05:00+00:00",
    mime: str = "audio/webm;codecs=opus",
    filename: str = "conversation.webm",
    language_hint: str | None = "ta-en",
):
    form = {
        "consent_id": str(consent_id),
        "client_recording_id": client_recording_id,
        "duration_seconds": str(duration_seconds),
        "captured_at": captured_at,
        "language_hint": language_hint or "",
    }
    return client.post(
        "/api/conversations/recordings",
        data=form,
        files={"file": (filename, audio, mime)},
        headers=auth(bdm),
    )


def prepared_recording(
    client: TestClient,
    *,
    bdm: str = "BDM008",
    outlet: str | None = None,
    request_id: str = "conv-test-0001",
    script_index: int = 0,
    client_recording_id: str = "recording-0001",
):
    outlet = outlet or first_outlet_for(bdm)
    consent_resp = create_consent(client, bdm, outlet, request_id)
    assert consent_resp.status_code == 201, consent_resp.text
    consent = consent_resp.json()
    audio = audio_for_script(script_index)
    upload_resp = upload_recording(
        client, bdm, consent["id"], audio, client_recording_id=client_recording_id
    )
    assert upload_resp.status_code == 201, upload_resp.text
    body = upload_resp.json()
    return {
        "outlet": outlet,
        "request_id": request_id,
        "consent": consent,
        "audio": audio,
        "recording": body["recording"],
        "upload": body,
    }


def workflow_payload(
    outlet: str,
    request_id: str,
    *,
    recording_id: int | None = None,
    agreed_action: str = "Share demo unit and price list",
    responsible_person: str = "BDM008",
    follow_up_date: str = "2026-08-05",
):
    return {
        "outlet_code": outlet,
        "client_request_id": request_id,
        "outcome": "conversation_completed",
        "confirmation": {"method": "manual", "manual_reason": "QR unavailable"},
        "location_status": "not_requested",
        "outcome_note": "Owner discussed stock, pricing and collection.",
        "blocker": "Pricing objection compared with competitor.",
        "order_interest": "interested",
        "collection_discussion": "discussed_follow_up_needed",
        "collection_note": "Owner stated payment plan; not verified payment.",
        "agreed_action": agreed_action,
        "responsible_person": responsible_person,
        "follow_up_date": follow_up_date,
        "conversation_recording_id": recording_id,
    }


def test_consent_gate_scoped_private_audio_and_upload_validation(
    client: TestClient, tmp_path
) -> None:
    bdm = "BDM008"
    outlet = first_outlet_for(bdm)
    other_bdm = "BDM009"
    other_outlet = first_outlet_for(other_bdm)
    request_id = "conv-consent-0001"

    # Missing identity and explicit-consent requirement.
    assert (
        client.post(
            "/api/conversations/consent",
            json={
                "outlet_code": outlet,
                "client_request_id": request_id,
                "consent_given": True,
                "consented_at_client": "2026-08-01T09:00:00+00:00",
            },
        ).status_code
        == 401
    )
    no_consent = create_consent(
        client, bdm, outlet, request_id, consent_given=False
    )
    assert no_consent.status_code == 422

    # Out-of-scope outlet cannot create consent.
    out_of_scope = create_consent(client, bdm, other_outlet, request_id)
    assert out_of_scope.status_code == 404

    consent = create_consent(client, bdm, outlet, request_id)
    assert consent.status_code == 201, consent.text
    consent_body = consent.json()
    assert consent_body["consent_ref"].startswith("CS-")
    assert consent_body["consent_given"] is True
    assert "consent" in consent_body["consent_text"].lower()
    assert consent_body["consent_version"] == "demo-consent-v1"

    # Idempotent consent replay returns the same record.
    replay = create_consent(client, bdm, outlet, request_id)
    assert replay.status_code == 201
    assert replay.json()["id"] == consent_body["id"]

    # Consent from another BDM cannot be used by this BDM; wrong BDM cannot use consent.
    wrong_bdm_upload = upload_recording(
        client, other_bdm, consent_body["id"], audio_for_script(0)
    )
    assert wrong_bdm_upload.status_code == 403
    assert (
        upload_recording(client, bdm, 99999, audio_for_script(0)).status_code == 404
    )

    # Validation failures.
    assert (
        upload_recording(
            client, bdm, consent_body["id"], audio_for_script(0), duration_seconds=0
        ).status_code
        == 422
    )
    assert (
        upload_recording(
            client,
            bdm,
            consent_body["id"],
            audio_for_script(0),
            mime="application/octet-stream",
            filename="evil.bin",
        ).status_code
        == 422
    )
    assert (
        upload_recording(client, bdm, consent_body["id"], b"tiny").status_code == 422
    )

    audio = audio_for_script(0)
    upload = upload_recording(
        client, bdm, consent_body["id"], audio, client_recording_id="recording-0001"
    )
    assert upload.status_code == 201, upload.text
    detail = upload.json()
    recording = detail["recording"]
    assert recording["recording_ref"].startswith("CR-")
    assert recording["audio_available"] is True
    assert recording["consent_ref"] == consent_body["consent_ref"]
    assert recording["visit_id"] is None
    assert "not proof" in recording["limitation"].lower()
    assert "not proof" in detail["limitations"][0].lower()

    # Audio is stored privately outside the frontend tree.
    audio_files = list((tmp_path / "conversations").glob("*"))
    assert len(audio_files) == 1
    assert audio == audio_files[0].read_bytes()
    assert app_config.get_conversation_audio_dir() == (tmp_path / "conversations").resolve()

    # Idempotent re-upload returns the existing recording without duplicate storage.
    replay_upload = upload_recording(
        client, bdm, consent_body["id"], audio, client_recording_id="recording-0001"
    )
    assert replay_upload.status_code == 200
    assert replay_upload.json()["recording"]["id"] == recording["id"]
    assert replay_upload.json()["idempotent_replay"] is True
    assert len(list((tmp_path / "conversations").glob("*"))) == 1

    # Owner can read detail and audio stream; another BDM cannot; manager demo can.
    streaming = client.get(
        f"/api/conversations/recordings/{recording['id']}/audio", headers=auth(bdm)
    )
    assert streaming.status_code == 200
    assert streaming.content == audio
    assert streaming.headers["cache-control"] == "private, no-store"
    assert streaming.headers["x-content-type-options"] == "nosniff"
    assert (
        client.get(
            f"/api/conversations/recordings/{recording['id']}",
            headers=auth(bdm),
        ).status_code
        == 200
    )
    for path in (
        f"/api/conversations/recordings/{recording['id']}",
        f"/api/conversations/recordings/{recording['id']}/audio",
    ):
        assert client.get(path).status_code == 403
        assert client.get(path, headers=auth(other_bdm)).status_code == 403
        assert client.get(path, headers=manager_headers()).status_code == 200


def test_transcribe_edit_grounded_insights_and_review_actions(
    client: TestClient,
) -> None:
    prepared = prepared_recording(client, script_index=0)
    bdm = "BDM008"
    outlet = prepared["outlet"]
    request_id = prepared["request_id"]
    recording_id = prepared["recording"]["id"]
    other_headers = auth("BDM009")

    # Transcription is owner-only.
    assert (
        client.post(
            f"/api/conversations/recordings/{recording_id}/transcribe",
            headers=other_headers,
        ).status_code
        == 403
    )
    transcribe = client.post(
        f"/api/conversations/recordings/{recording_id}/transcribe", headers=auth(bdm)
    )
    assert transcribe.status_code == 200, transcribe.text
    body = transcribe.json()
    transcript = body["transcript"]
    assert transcript["is_mock"] is True
    assert "not real speech recognition" in transcript["provider_label"].lower()
    assert "iPhone 15" in transcript["transcript"]
    assert "iPhone 15" in transcript["translation"]
    assert transcript["pii_redacted"] is True
    assert "9845012345" not in transcript["transcript"]
    assert "[PHONE]" in transcript["transcript"]
    assert transcript["transcript_original"] == transcript["transcript"]
    assert transcript["is_edited"] is False

    # Re-transcribe returns the existing transcript (does not clobber edits silently).
    again = client.post(
        f"/api/conversations/recordings/{recording_id}/transcribe", headers=auth(bdm)
    )
    assert again.status_code == 200
    assert again.json()["transcript"]["transcript"] == transcript["transcript"]

    # BDM edits transcript and translation; edited flags are recorded.
    edited_text = transcript["transcript"].replace(
        "Shop owner:", "Owner (edited):", 1
    )
    update = client.patch(
        f"/api/conversations/recordings/{recording_id}/transcript",
        json={
            "transcript": edited_text,
            "translation": transcript["translation"].replace(
                "Shop owner:", "Owner (edited):", 1
            ),
        },
        headers=auth(bdm),
    )
    assert update.status_code == 200, update.text
    updated = update.json()["transcript"]
    assert updated["is_edited"] is True
    assert updated["translation_edited"] is True
    assert updated["transcript"] == edited_text
    assert updated["transcript_original"] == transcript["transcript_original"]
    assert (
        client.patch(
            f"/api/conversations/recordings/{recording_id}/transcript",
            json={"transcript": "   "},
            headers=auth(bdm),
        ).status_code
        == 422
    )

    # Analyse transcript: all insights/suggestions/recommendations cite exact excerpts.
    analysis_resp = client.post(
        f"/api/conversations/recordings/{recording_id}/analyze", headers=auth(bdm)
    )
    assert analysis_resp.status_code == 200, analysis_resp.text
    analysis_body = analysis_resp.json()
    analysis = analysis_body["analysis"]
    assert analysis["is_mock"] is True
    assert "rule-based" in analysis["provider_label"].lower()
    assert "not a production llm" in analysis["provider_label"].lower()
    assert "not verified" in analysis["limitation"].lower() or "AI-generated" in analysis["limitation"]
    current_transcript = analysis_body["transcript"]["transcript"]
    assert analysis["stale"] is False

    categories = {item["category"] for item in analysis["insights"]}
    assert {
        "product_enquiry",
        "stock_concern",
        "pricing_objection",
        "competitor_mention",
        "payment_collection",
        "order_interest",
        "commitment",
        "follow_up",
    }.issubset(categories)
    assert analysis["insights"]
    for insight in analysis["insights"]:
        assert insight["excerpt"]
        assert insight["excerpt"] in current_transcript
        assert insight["category_label"]
        assert insight["text"]

    suggestion_fields = {item["field_name"]: item for item in analysis["suggestions"]}
    assert {
        "outcome",
        "outcome_note",
        "blocker",
        "order_interest",
        "collection_discussion",
        "collection_note",
        "agreed_action",
        "responsible_person",
        "follow_up_date",
    }.issubset(suggestion_fields)
    for suggestion in suggestion_fields.values():
        assert suggestion["status"] == "pending"
        assert suggestion["excerpt"] in current_transcript
        assert suggestion["rationale"]
        assert suggestion["field_label"]
    assert suggestion_fields["follow_up_date"]["suggested_value"] == "2026-08-05"
    assert suggestion_fields["order_interest"]["suggested_value"] in {
        "interested",
        "needs_follow_up",
    }

    recommendation_kinds = {
        item["kind"]: item for item in analysis["follow_up_recommendations"]
    }
    assert {
        "pricing",
        "model_availability",
        "payment_commitment",
        "distributor_escalation",
        "another_visit",
    }.issubset(recommendation_kinds)
    for recommendation in recommendation_kinds.values():
        assert recommendation["status"] == "pending"
        assert recommendation["excerpt"] in current_transcript
        assert recommendation["suggested_action"]
        assert recommendation["suggested_due_date"]

    # Suggestion review (review/edit/accept and reject) is owner-only.
    blocker_suggestion = suggestion_fields["blocker"]
    assert (
        client.patch(
            f"/api/conversations/suggestions/{blocker_suggestion['id']}",
            json={"status": "accepted", "final_value": "Edited blocker"},
            headers=other_headers,
        ).status_code
        == 403
    )
    accepted = client.patch(
        f"/api/conversations/suggestions/{blocker_suggestion['id']}",
        json={"status": "accepted", "final_value": "Edited pricing blocker"},
        headers=auth(bdm),
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    assert accepted.json()["final_value"] == "Edited pricing blocker"
    assert accepted.json()["reviewed_at"]

    rejected = client.patch(
        f"/api/conversations/suggestions/{suggestion_fields['responsible_person']['id']}",
        json={"status": "rejected"},
        headers=auth(bdm),
    )
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["final_value"] is None
    assert (
        client.patch(
            f"/api/conversations/suggestions/{suggestion_fields['responsible_person']['id']}",
            json={"status": "rejected", "final_value": "not allowed"},
            headers=auth(bdm),
        ).status_code
        == 422
    )
    # Invalid typed suggestion value rejected.
    assert (
        client.patch(
            f"/api/conversations/suggestions/{suggestion_fields['outcome']['id']}",
            json={"status": "accepted", "final_value": "not_a_real_outcome"},
            headers=auth(bdm),
        ).status_code
        == 422
    )

    # Follow-up recommendation approval creates a persistent follow-up (idempotent).
    payment_rec = recommendation_kinds["payment_commitment"]
    assert (
        client.patch(
            f"/api/conversations/follow-up-recommendations/{payment_rec['id']}",
            json={"status": "accepted", "final_action": "Collect payment"},
            headers=auth(bdm),
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/conversations/follow-up-recommendations/{payment_rec['id']}",
            json={
                "status": "accepted",
                "final_action": "Collect payment",
                "final_due_date": "2026-07-01",
            },
            headers=auth(bdm),
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/conversations/follow-up-recommendations/{payment_rec['id']}",
            json={
                "status": "accepted",
                "final_action": "Collect payment",
                "final_due_date": "2026-08-05",
            },
            headers=other_headers,
        ).status_code
        == 403
    )
    rec_accept = client.patch(
        f"/api/conversations/follow-up-recommendations/{payment_rec['id']}",
        json={
            "status": "accepted",
            "final_action": "Payment follow-up with outlet",
            "final_responsible": "BDM008",
            "final_due_date": "2026-08-05",
        },
        headers=auth(bdm),
    )
    assert rec_accept.status_code == 200, rec_accept.text
    accepted_rec = rec_accept.json()
    assert accepted_rec["status"] == "accepted"
    assert accepted_rec["final_action"] == "Payment follow-up with outlet"
    assert accepted_rec["commitment_id"] is not None
    follow_ups = client.get("/api/follow-ups", headers=auth(bdm)).json()
    matched = [
        item for item in follow_ups["open"] if item["id"] == accepted_rec["commitment_id"]
    ]
    assert len(matched) == 1
    assert matched[0]["description"] == "Payment follow-up with outlet"
    assert matched[0]["due_date"] == "2026-08-05"
    # Before the visit is saved the follow-up is not yet attached to a visit.
    assert matched[0]["source_visit_id"] is None

    # Toggling to rejected removes the pending follow-up link.
    rec_reject = client.patch(
        f"/api/conversations/follow-up-recommendations/{payment_rec['id']}",
        json={"status": "rejected"},
        headers=auth(bdm),
    )
    assert rec_reject.status_code == 200
    assert rec_reject.json()["status"] == "rejected"
    assert rec_reject.json()["commitment_id"] is None
    follow_ups_after = client.get("/api/follow-ups", headers=auth(bdm)).json()
    assert not any(
        item["id"] == accepted_rec["commitment_id"] for item in follow_ups_after["open"]
    )

    # Editing the transcript marks the existing analysis stale, then re-analysis is clean.
    stale_update = client.patch(
        f"/api/conversations/recordings/{recording_id}/transcript",
        json={"transcript": edited_text + "\nBDM: I will share the details."},
        headers=auth(bdm),
    )
    assert stale_update.status_code == 200
    after_edit = client.get(
        f"/api/conversations/recordings/{recording_id}", headers=auth(bdm)
    ).json()
    assert after_edit["analysis"]["stale"] is True
    reanalyzed = client.post(
        f"/api/conversations/recordings/{recording_id}/analyze", headers=auth(bdm)
    )
    assert reanalyzed.status_code == 200
    new_analysis = reanalyzed.json()["analysis"]
    assert new_analysis["id"] > analysis["id"]
    assert new_analysis["stale"] is False


def test_workflow_save_binds_recording_followups_detail_and_manager_view(
    client: TestClient,
) -> None:
    bdm = "BDM008"
    outlet = first_outlet_for(bdm)
    request_id = "conv-save-0001"
    prepared = prepared_recording(
        client, bdm=bdm, outlet=outlet, request_id=request_id, script_index=0
    )
    recording_id = prepared["recording"]["id"]
    transcribe = client.post(
        f"/api/conversations/recordings/{recording_id}/transcribe", headers=auth(bdm)
    )
    assert transcribe.status_code == 200
    analyzed = client.post(
        f"/api/conversations/recordings/{recording_id}/analyze", headers=auth(bdm)
    )
    assert analyzed.status_code == 200
    analysis = analyzed.json()["analysis"]
    # BDM reviews AI field suggestions before saving: one accepted with edit, one rejected.
    blocker_suggestion = next(
        item for item in analysis["suggestions"] if item["field_name"] == "blocker"
    )
    responsible_suggestion = next(
        item
        for item in analysis["suggestions"]
        if item["field_name"] == "responsible_person"
    )
    accepted_blocker = client.patch(
        f"/api/conversations/suggestions/{blocker_suggestion['id']}",
        json={
            "status": "accepted",
            "final_value": "Pricing objection compared with competitor.",
        },
        headers=auth(bdm),
    )
    assert accepted_blocker.status_code == 200
    rejected_responsible = client.patch(
        f"/api/conversations/suggestions/{responsible_suggestion['id']}",
        json={"status": "rejected"},
        headers=auth(bdm),
    )
    assert rejected_responsible.status_code == 200
    payment_rec = next(
        item
        for item in analysis["follow_up_recommendations"]
        if item["kind"] == "payment_commitment"
    )
    accepted = client.patch(
        f"/api/conversations/follow-up-recommendations/{payment_rec['id']}",
        json={
            "status": "accepted",
            "final_action": payment_rec["suggested_action"],
            "final_responsible": "BDM008",
            "final_due_date": "2026-08-05",
        },
        headers=auth(bdm),
    )
    assert accepted.status_code == 200, accepted.text
    commitment_id = accepted.json()["commitment_id"]

    # Recording cannot be attached to a different visit draft or outlet.
    wrong_draft = client.post(
        "/api/visits/workflow",
        json=workflow_payload(outlet, "conv-save-other", recording_id=recording_id),
        headers=auth(bdm),
    )
    assert wrong_draft.status_code == 422
    assert "draft" in wrong_draft.json()["detail"].lower()

    payload = workflow_payload(
        outlet,
        request_id,
        recording_id=recording_id,
        agreed_action=payment_rec["suggested_action"],
        responsible_person="BDM008",
        follow_up_date="2026-08-05",
    )
    created = client.post("/api/visits/workflow", json=payload, headers=auth(bdm))
    assert created.status_code == 201, created.text
    body = created.json()
    visit_id = body["visit"]["id"]
    summary = body["summary"]
    conversation = summary["conversation"]
    assert conversation is not None
    assert conversation["recording"]["visit_id"] == visit_id
    assert conversation["recording"]["audio_available"] is True
    assert conversation["analysis"]["summary"]
    assert conversation["analysis"]["suggestions"]
    # The accepted recommendation was attached, and identical agreed_action did not duplicate it.
    created_follow_ups = body["created_follow_ups"]
    assert len(created_follow_ups) == 1
    assert created_follow_ups[0]["id"] == commitment_id
    assert created_follow_ups[0]["source_visit_id"] == visit_id
    assert summary["follow_up"]["id"] == commitment_id
    # BDM-confirmed fields stay distinct from AI suggestions.
    assert summary["order_interest"] == "interested"
    assert summary["agreed_action"] == payment_rec["suggested_action"]
    assert "not proof" in " ".join(summary["limitations"]).lower()

    # Idempotent replay returns the same visit without duplicating follow-ups/bindings.
    replay = client.post("/api/visits/workflow", json=payload, headers=auth(bdm))
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["visit"]["id"] == visit_id
    assert len(replay.json()["created_follow_ups"]) == 1

    # Recording cannot be attached to another visit after binding.
    second = client.post(
        "/api/visits/workflow",
        json=workflow_payload(outlet, "conv-save-0002", recording_id=recording_id),
        headers=auth(bdm),
    )
    assert second.status_code == 422

    # Visit detail exposes conversation for the owning BDM only.
    detail = client.get(f"/api/visits/{visit_id}", headers=auth(bdm))
    assert detail.status_code == 200
    assert detail.json()["summary"]["conversation"]["recording"]["id"] == recording_id
    assert (
        client.get(f"/api/visits/{visit_id}", headers=auth("BDM009")).status_code == 404
    )

    # Manager view includes conversation analytics by BDM/territory/outlet and filters.
    manager = client.get("/api/manager/summary")
    assert manager.status_code == 200, manager.text
    data = manager.json()
    conv_summary = data["conversation_summary"]
    assert conv_summary["conversations_recorded"] >= 1
    assert conv_summary["visits_with_consent"] >= 1
    assert conv_summary["transcripts_available"] >= 1
    assert conv_summary["analyzed_conversations"] >= 1
    assert conv_summary["total_insights"] >= 1
    assert conv_summary["accepted_follow_up_recommendations"] >= 1
    assert conv_summary["accepted_field_suggestions"] >= 1
    assert conv_summary["conversation_open_follow_ups"] >= 1
    assert "not proof" in conv_summary["disclosure"].lower()
    assert "never proof" in data["conversation_note"].lower()

    categories = {item["category"]: item for item in data["conversation_insight_categories"]}
    assert "pricing_objection" in categories
    assert categories["pricing_objection"]["count"] >= 1
    assert categories["pricing_objection"]["outlets_count"] >= 1
    products = {item["product"]: item for item in data["conversation_product_demands"]}
    assert any("iPhone" in name for name in products)
    assert all(item["mentions"] >= 1 for item in products.values())
    issues = {item["issue_key"]: item for item in data["recurring_distributor_issues"]}
    assert {"pricing_pressure", "stock_availability", "competitor_offers", "payment_collection"}.issubset(
        issues
    )
    assert all(item["example_excerpts"] for item in issues.values())

    bdm_rows = {row["bdm_code"]: row for row in data["conversation_by_bdm"]}
    assert bdm == "BDM008"
    assert bdm_rows[bdm]["conversations"] >= 1
    assert bdm_rows[bdm]["analyzed"] >= 1
    assert bdm_rows[bdm]["accepted_field_suggestions"] >= 1
    assert bdm_rows[bdm]["open_follow_ups"] >= 1
    assert bdm_rows[bdm]["territory"]

    outlet_rows = {row["outlet_code"]: row for row in data["conversation_by_outlet"]}
    assert outlet in outlet_rows
    assert outlet_rows[outlet]["conversations"] >= 1
    assert outlet_rows[outlet]["pricing_objections"] >= 1
    assert outlet_rows[outlet]["open_follow_ups"] >= 1

    manager_item = next(
        item for item in data["conversations"] if item["visit_id"] == visit_id
    )
    assert manager_item["conversation"]["recording"]["id"] == recording_id
    assert manager_item["agreed_action"] == payment_rec["suggested_action"]
    assert manager_item["follow_ups"]
    assert "not proof" in manager_item["record_note"].lower()
    # Manager review view has accepted vs pending AI suggestions clearly present.
    statuses = {
        s["status"] for s in manager_item["conversation"]["analysis"]["suggestions"]
    }
    assert "accepted" in statuses and "rejected" in statuses

    # Filters: BDM filter includes, other BDM filter excludes; date filter works.
    filtered = client.get("/api/manager/summary", params={"bdm_code": bdm}).json()
    assert filtered["conversation_summary"]["conversations_recorded"] >= 1
    other = client.get("/api/manager/summary", params={"bdm_code": "BDM009"}).json()
    assert other["conversation_summary"]["conversations_recorded"] == 0
    assert other["conversations"] == []
    excluded_dates = client.get(
        "/api/manager/summary",
        params={"date_from": "2026-08-10", "date_to": "2026-08-20"},
    ).json()
    assert excluded_dates["conversation_summary"]["conversations_recorded"] == 0
    booth_filtered = client.get(
        "/api/manager/summary", params={"outlet_code": outlet}
    ).json()
    assert booth_filtered["conversation_summary"]["conversations_recorded"] >= 1
    manner_filtered = client.get(
        "/api/manager/summary",
        params={"bdm_code": bdm, "territory": bdm_rows[bdm]["territory"]},
    ).json()
    assert manner_filtered["conversation_summary"]["conversations_recorded"] >= 1

    # Manager can stream the audio read-only; BDM can delete the recording after save.
    assert (
        client.get(
            f"/api/conversations/recordings/{recording_id}/audio",
            headers=manager_headers(),
        ).status_code
        == 200
    )
    deletion = client.delete(
        f"/api/conversations/recordings/{recording_id}", headers=auth("BDM009")
    )
    assert deletion.status_code == 403
    deleted = client.delete(
        f"/api/conversations/recordings/{recording_id}", headers=auth(bdm)
    )
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert (
        client.get(
            f"/api/conversations/recordings/{recording_id}", headers=auth(bdm)
        ).status_code
        == 404
    )
    assert not list(app_config.get_conversation_audio_dir().glob("*.webm"))
    after_delete = client.get(f"/api/visits/{visit_id}", headers=auth(bdm)).json()
    assert after_delete["summary"]["conversation"] is None
    # BDM-confirmed visit and follow-up are preserved after conversation deletion.
    assert after_delete["summary"]["agreed_action"] == payment_rec["suggested_action"]
    follow_ups_after = client.get("/api/follow-ups", headers=auth(bdm)).json()
    assert any(item["id"] == commitment_id for item in follow_ups_after["open"])


def test_retention_purge_provider_interface_and_grounding(
    client: TestClient, monkeypatch
) -> None:
    bdm = "BDM008"
    outlet = first_outlet_for(bdm)

    # ---- Retention purge removes old private audio bytes but keeps derived data ----
    first = prepared_recording(
        client,
        bdm=bdm,
        outlet=outlet,
        request_id="conv-retention-0001",
        script_index=1,
        client_recording_id="recording-ret-1",
    )
    recording_id = first["recording"]["id"]
    audio_path = next(app_config.get_conversation_audio_dir().glob("*.webm"))
    transcribe = client.post(
        f"/api/conversations/recordings/{recording_id}/transcribe", headers=auth(bdm)
    )
    assert transcribe.status_code == 200
    assert (
        client.post(
            f"/api/conversations/recordings/{recording_id}/analyze", headers=auth(bdm)
        ).status_code
        == 200
    )
    saved = client.post(
        "/api/visits/workflow",
        json=workflow_payload(
            outlet,
            "conv-retention-0001",
            recording_id=recording_id,
            agreed_action="Review stock and pricing",
            follow_up_date="2026-08-06",
        ),
        headers=auth(bdm),
    )
    assert saved.status_code == 201, saved.text
    old = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat(timespec="seconds")
    conn = connect()
    try:
        conn.execute(
            "UPDATE conversation_recordings SET received_at_server = ? WHERE id = ?",
            (old, recording_id),
        )
        conn.commit()
        monkeypatch.setenv("CONVERSATION_RETENTION_DAYS", "1")
        purged = cv.purge_expired_conversations(conn)
    finally:
        conn.close()
    assert purged == 1
    assert not audio_path.exists()
    detail = client.get(
        f"/api/conversations/recordings/{recording_id}", headers=auth(bdm)
    ).json()
    assert detail["recording"]["audio_available"] is False
    assert detail["recording"]["audio_purged_at"] is not None
    assert detail["recording"]["status"] == "audio_purged"
    assert detail["transcript"] is not None
    assert detail["analysis"] is not None
    assert (
        client.get(
            f"/api/conversations/recordings/{recording_id}/audio", headers=auth(bdm)
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/conversations/recordings/{recording_id}/transcribe?force=true",
            headers=auth(bdm),
        ).status_code
        == 422
    )
    manager = client.get("/api/manager/summary").json()
    assert manager["conversation_summary"]["audio_purged_count"] >= 1

    # ---- Custom provider interfaces and strict excerpt grounding ----
    class FakeTranscriber(conversation_ai.TranscriptionProvider):
        name = "test-fake-transcriber"
        label = "Test fake transcriber label"
        is_mock = False

        def transcribe(self, *, audio_bytes, mime_type, language_hint=None, context=None):
            return conversation_ai.TranscriptionResult(
                transcript=(
                    "Shop owner: Price is too high for our shop.\n"
                    "BDM: Call me on 9876543210 or email owner@example.com about the price list."
                ),
                translation=(
                    "Shop owner: Price is too high for our shop.\n"
                    "BDM: Call me on 9876543210 or email owner@example.com about the price list."
                ),
                language="en",
                language_label="English",
                provider=self.name,
                provider_label=self.label,
                is_mock=False,
            )

    class FakeIntelligence(conversation_ai.ConversationIntelligenceProvider):
        name = "test-fake-intel"
        label = "Test fake intelligence label"
        is_mock = False

        def analyze(self, *, transcript, translation, business_date, context=None):
            return conversation_ai.AnalysisResult(
                summary="Fake summary from transcript.",
                insights=[
                    conversation_ai.InsightDraft(
                        category="pricing_objection",
                        text="Pricing objection: Price is too high.",
                        excerpt="Price is too high for our shop.",
                    ),
                    conversation_ai.InsightDraft(
                        category="stock_concern",
                        text="Fabricated stock concern.",
                        excerpt="This sentence is not in the transcript.",
                    ),
                ],
                suggestions=[
                    conversation_ai.FieldSuggestionDraft(
                        field_name="blocker",
                        suggested_value="Pricing is too high",
                        rationale="Grounded in the quoted excerpt.",
                        excerpt="Price is too high for our shop.",
                    ),
                    conversation_ai.FieldSuggestionDraft(
                        field_name="outlet_code",
                        suggested_value="OA9999",
                        rationale="Unsupported field.",
                        excerpt="Price is too high for our shop.",
                    ),
                ],
                recommendations=[
                    conversation_ai.FollowUpRecommendationDraft(
                        kind="pricing",
                        title="Review pricing",
                        detail="Discuss pricing.",
                        rationale="Grounded.",
                        excerpt="Price is too high for our shop.",
                        suggested_action="Discuss pricing options",
                        suggested_responsible="BDM",
                        suggested_due_date=(business_date + timedelta(days=2)).isoformat(),
                    ),
                    conversation_ai.FollowUpRecommendationDraft(
                        kind="another_visit",
                        title="Fabricated visit",
                        detail="Should be dropped.",
                        rationale="Fabricated quote.",
                        excerpt="Totally invented sentence.",
                        suggested_action="Visit again",
                        suggested_responsible="BDM",
                        suggested_due_date=(business_date + timedelta(days=3)).isoformat(),
                    ),
                ],
            )

    conversation_ai.register_transcription_provider(
        "test-fake-transcriber", FakeTranscriber
    )
    conversation_ai.register_intelligence_provider("test-fake-intel", FakeIntelligence)
    second = prepared_recording(
        client,
        bdm=bdm,
        outlet=outlet,
        request_id="conv-provider-0001",
        script_index=2,
        client_recording_id="recording-provider-1",
    )
    recording_id = second["recording"]["id"]
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "test-fake-transcriber")
    monkeypatch.setenv("CONVERSATION_INTELLIGENCE_PROVIDER", "test-fake-intel")
    transcribe = client.post(
        f"/api/conversations/recordings/{recording_id}/transcribe", headers=auth(bdm)
    )
    assert transcribe.status_code == 200, transcribe.text
    tr = transcribe.json()["transcript"]
    assert tr["provider"] == "test-fake-transcriber"
    assert tr["provider_label"] == "Test fake transcriber label"
    assert tr["is_mock"] is False
    assert "9876543210" not in tr["transcript"]
    assert "owner@example.com" not in tr["transcript"]
    assert "[PHONE]" in tr["transcript"] and "[EMAIL]" in tr["transcript"]
    assert tr["translation_edited"] is False

    analyzed = client.post(
        f"/api/conversations/recordings/{recording_id}/analyze", headers=auth(bdm)
    )
    assert analyzed.status_code == 200, analyzed.text
    analysis = analyzed.json()["analysis"]
    assert analysis["provider"] == "test-fake-intel"
    assert analysis["provider_label"] == "Test fake intelligence label"
    assert analysis["is_mock"] is False
    assert [i["category"] for i in analysis["insights"]] == ["pricing_objection"]
    assert [s["field_name"] for s in analysis["suggestions"]] == ["blocker"]
    assert [r["kind"] for r in analysis["follow_up_recommendations"]] == ["pricing"]
    assert analysis["insights"][0]["excerpt"] in analyzed.json()["transcript"]["transcript"]

    # Unknown configured provider fails cleanly with a retryable 503.
    third = prepared_recording(
        client,
        bdm=bdm,
        outlet=outlet,
        request_id="conv-provider-missing",
        script_index=0,
        client_recording_id="recording-missing-1",
    )
    monkeypatch.setenv("TRANSCRIPTION_PROVIDER", "definitely-not-installed")
    failed = client.post(
        f"/api/conversations/recordings/{third['recording']['id']}/transcribe",
        headers=auth(bdm),
    )
    assert failed.status_code == 503
    assert "not available" in failed.json()["detail"].lower() or "provider" in failed.json()["detail"].lower()
