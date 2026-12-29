from __future__ import annotations

import io
import random
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from PIL import Image

from app.db import connect


def auth(code: str) -> dict[str, str]:
    return {"X-Demo-BDM": code}


def first_outlet_for(bdm_code: str, *, exclude: str | None = None) -> str:
    conn = connect()
    try:
        row = conn.execute(
            "SELECT outlet_code FROM outlets WHERE assigned_bdm_code = ? "
            "AND latitude IS NOT NULL AND longitude IS NOT NULL "
            "AND (? IS NULL OR outlet_code <> ?) ORDER BY outlet_code LIMIT 1",
            (bdm_code, exclude, exclude),
        ).fetchone()
        assert row is not None
        return row["outlet_code"]
    finally:
        conn.close()


def outlet_coords(outlet_code: str) -> tuple[float, float]:
    conn = connect()
    try:
        row = conn.execute(
            "SELECT latitude, longitude FROM outlets WHERE outlet_code = ?", (outlet_code,)
        ).fetchone()
        assert row is not None and row["latitude"] is not None and row["longitude"] is not None
        return float(row["latitude"]), float(row["longitude"])
    finally:
        conn.close()


def make_image_bytes(seed: int = 1, size: tuple[int, int] = (160, 120), fmt: str = "JPEG") -> bytes:
    rng = random.Random(seed)
    image = Image.new("RGB", size)
    pixels = image.load()
    # Blocky pseudo-random pattern so dHash stays stable across resizing/compression.
    cell = 20
    palette = [
        (rng.randrange(0, 256), rng.randrange(0, 256), rng.randrange(0, 256))
        for _ in range(64)
    ]
    for y in range(size[1]):
        for x in range(size[0]):
            pixels[x, y] = palette[((x // cell) * 7 + (y // cell) * 13) % len(palette)]
    buffer = io.BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def new_capture_session(client: TestClient, bdm: str, outlet: str, request_id: str) -> str:
    response = client.post(
        "/api/capture-sessions",
        json={"outlet_code": outlet, "client_request_id": request_id},
        headers=auth(bdm),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["session_token"]
    assert "not proof" in body["limitation"].lower()
    return body["session_token"]


def upload_photo(
    client: TestClient,
    *,
    bdm: str,
    token: str,
    capture_id: str,
    data: bytes | None = None,
    category: str = "bdm_photo",
    captured_at: str = "2026-08-01T09:15:00+00:00",
    location_status: str = "captured",
    latitude: float | None = None,
    longitude: float | None = None,
    accuracy_m: float | None = 15.0,
    mime: str = "image/jpeg",
    filename: str = "capture.jpg",
):
    form: dict[str, str] = {
        "capture_token": token,
        "client_capture_id": capture_id,
        "category": category,
        "captured_at": captured_at,
        "location_status": location_status,
    }
    if location_status == "captured":
        form["latitude"] = str(latitude)
        form["longitude"] = str(longitude)
        form["accuracy_m"] = str(accuracy_m)
        form["location_captured_at"] = captured_at
    return client.post(
        "/api/evidence/upload",
        data=form,
        files={"file": (filename, data or make_image_bytes(), mime)},
        headers=auth(bdm),
    )


def conversation_payload(outlet: str, request_id: str, **overrides) -> dict:
    payload = {
        "outlet_code": outlet,
        "client_request_id": request_id,
        "outcome": "conversation_completed",
        "confirmation": {"method": "manual", "manual_reason": "QR unavailable"},
        "location_status": "not_requested",
        "outcome_note": "Owner reviewed demand and asked for a demo unit.",
        "blocker": "Display stock is low before festival week.",
        "order_interest": "interested",
        "collection_discussion": "discussed_follow_up_needed",
        "collection_note": "Owner will review terms; not verified payment.",
        "agreed_action": "Share demo unit and price list",
        "responsible_person": "BDM008",
        "follow_up_date": "2026-08-04",
    }
    payload.update(overrides)
    return payload


def test_capture_session_scope_and_evidence_validation(client: TestClient) -> None:
    outlet = first_outlet_for("BDM008")
    # Missing demo identity.
    assert (
        client.post(
            "/api/capture-sessions",
            json={"outlet_code": outlet, "client_request_id": "validation-0001"},
        ).status_code
        == 401
    )
    # Out-of-scope outlet cannot obtain a session.
    other_outlet = first_outlet_for("BDM009")
    assert (
        client.post(
            "/api/capture-sessions",
            json={"outlet_code": other_outlet, "client_request_id": "validation-0002"},
            headers=auth("BDM008"),
        ).status_code
        in (404, 403)
    )

    token = new_capture_session(client, "BDM008", outlet, "validation-0003")
    lat, lon = outlet_coords(outlet)

    # Wrong BDM cannot use the session token.
    wrong_bdm = upload_photo(
        client, bdm="BDM009", token=token, capture_id="capture-0001", latitude=lat, longitude=lon
    )
    assert wrong_bdm.status_code in (404, 422)
    assert "demo BDM" in wrong_bdm.json()["detail"]

    # Non-image bytes rejected even with an image content type.
    not_image = upload_photo(
        client,
        bdm="BDM008",
        token=token,
        capture_id="capture-0002",
        data=b"<script>alert(1)</script>",
        latitude=lat,
        longitude=lon,
    )
    assert not_image.status_code == 422

    # Declared type must match detected content.
    png = make_image_bytes(seed=2, fmt="PNG")
    mismatch = upload_photo(
        client,
        bdm="BDM008",
        token=token,
        capture_id="capture-0003",
        data=png,
        mime="image/jpeg",
        latitude=lat,
        longitude=lon,
    )
    assert mismatch.status_code == 422
    assert "does not match" in mismatch.json()["detail"]

    # Unsupported content type rejected.
    gif = upload_photo(
        client,
        bdm="BDM008",
        token=token,
        capture_id="capture-0004",
        data=make_image_bytes(seed=3, fmt="GIF"),
        mime="image/gif",
        filename="capture.gif",
        latitude=lat,
        longitude=lon,
    )
    assert gif.status_code == 422

    # Oversized upload rejected with 413.
    client_max = 1024
    import os

    os.environ["EVIDENCE_MAX_UPLOAD_BYTES"] = str(client_max)
    try:
        huge = b"x" * (client_max + 10)
        # Send oversized payload with an otherwise valid multipart shape.
        response = upload_photo(
            client,
            bdm="BDM008",
            token=token,
            capture_id="capture-0005",
            data=huge,
            latitude=lat,
            longitude=lon,
        )
        assert response.status_code == 413
    finally:
        os.environ.pop("EVIDENCE_MAX_UPLOAD_BYTES", None)

    # Captured location requires full coordinates/accuracy.
    missing = upload_photo(
        client,
        bdm="BDM008",
        token=token,
        capture_id="capture-0006",
        location_status="captured",
        latitude=lat,
        longitude=lon,
        accuracy_m=None,
    )
    assert missing.status_code == 422


def test_evidence_proximity_duplicates_images_and_authorised_retrieval(
    client: TestClient,
) -> None:
    outlet = first_outlet_for("BDM008")
    lat, lon = outlet_coords(outlet)
    token = new_capture_session(client, "BDM008", outlet, "evidence-flow-0001")
    photo = make_image_bytes(seed=10)

    first = upload_photo(
        client,
        bdm="BDM008",
        token=token,
        capture_id="capture-flow-0001",
        data=photo,
        latitude=lat,
        longitude=lon,
        accuracy_m=12.0,
    )
    assert first.status_code == 201, first.text
    body = first.json()
    assert body["idempotent_replay"] is False
    ev = body["evidence"]
    assert ev["category"] == "bdm_photo"
    assert "signage" in ev["category_label"]
    assert ev["captured_at_client"] == "2026-08-01T09:15:00+00:00"
    assert ev["received_at_server"] != ev["captured_at_client"]
    assert ev["location_status"] == "captured"
    assert ev["proximity_status"] == "within_threshold"
    assert ev["distance_m"] is not None and ev["distance_m"] < 5
    assert ev["duplicate_status"] == "none"
    assert ev["review_flag"] is False
    assert ev["outlet_has_coordinates"] is True
    assert len(ev["sha256"]) == 64
    assert ev["phash"]
    assert ev["limitation"]

    # Idempotent retry with the same client capture id returns the same evidence.
    replay = upload_photo(
        client,
        bdm="BDM008",
        token=token,
        capture_id="capture-flow-0001",
        data=photo,
        latitude=lat,
        longitude=lon,
        accuracy_m=12.0,
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["evidence"]["id"] == ev["id"]

    # Authorised retrieval: owning BDM and manager header; other BDM denied.
    own = client.get(ev["image_endpoint"], headers=auth("BDM008"))
    assert own.status_code == 200
    assert own.content == photo
    assert own.headers["content-type"].startswith("image/jpeg")
    assert client.get(ev["image_endpoint"], headers=auth("BDM009")).status_code == 403
    assert client.get(ev["image_endpoint"]).status_code == 403
    manager = client.get(ev["image_endpoint"], headers={"X-Demo-Manager": "1"})
    assert manager.status_code == 200
    assert manager.content == photo

    # Same bytes on another outlet/BDM are flagged as exact duplicates, never merged.
    other_outlet = first_outlet_for("BDM009")
    other_token = new_capture_session(client, "BDM009", other_outlet, "evidence-flow-0002")
    o_lat, o_lon = outlet_coords(other_outlet)
    cross = upload_photo(
        client,
        bdm="BDM009",
        token=other_token,
        capture_id="capture-flow-0002",
        data=photo,
        latitude=o_lat,
        longitude=o_lon,
    )
    assert cross.status_code == 201
    cross_ev = cross.json()["evidence"]
    assert cross_ev["duplicate_status"] == "exact_duplicate"
    assert cross_ev["duplicate_of_evidence_ref"] == ev["evidence_ref"]
    assert cross_ev["review_flag"] is True
    match = cross_ev["duplicate_matches"][0]
    assert match["relation"] == "exact"
    assert match["outlet_code"] == outlet and match["bdm_code"] == "BDM008"

    # Resized + recompressed version is detected as suspicious similarity.
    image = Image.open(io.BytesIO(photo))
    resized = image.resize((120, 90))
    buffer = io.BytesIO()
    resized.save(buffer, format="JPEG", quality=65)
    similar_data = buffer.getvalue()
    assert similar_data != photo
    similar = upload_photo(
        client,
        bdm="BDM009",
        token=other_token,
        capture_id="capture-flow-0003",
        data=similar_data,
        latitude=o_lat,
        longitude=o_lon,
    )
    assert similar.status_code == 201
    sim_ev = similar.json()["evidence"]
    assert sim_ev["duplicate_status"] in {"similar_image", "exact_duplicate"}
    assert sim_ev["review_flag"] is True
    assert sim_ev["duplicate_of_evidence_ref"]

    # Different image has no duplicate match.
    unique = upload_photo(
        client,
        bdm="BDM009",
        token=other_token,
        capture_id="capture-flow-0004",
        data=make_image_bytes(seed=77, size=(180, 140)),
        latitude=o_lat,
        longitude=o_lon,
    )
    assert unique.json()["evidence"]["duplicate_status"] == "none"


def test_location_edge_cases_do_not_block_evidence(client: TestClient) -> None:
    outlet = first_outlet_for("BDM008")
    lat, lon = outlet_coords(outlet)
    token = new_capture_session(client, "BDM008", outlet, "loc-edge-0001")

    outside = upload_photo(
        client,
        bdm="BDM008",
        token=token,
        capture_id="loc-capture-0001",
        data=make_image_bytes(seed=21),
        latitude=lat + 0.01,
        longitude=lon,
        accuracy_m=10.0,
    )
    assert outside.status_code == 201
    ev = outside.json()["evidence"]
    assert ev["proximity_status"] == "outside_threshold"
    assert ev["distance_m"] > 1000
    assert ev["review_flag"] is True
    assert "review flag, not proof" in ev["limitation"]

    poor = upload_photo(
        client,
        bdm="BDM008",
        token=token,
        capture_id="loc-capture-0002",
        data=make_image_bytes(seed=22),
        latitude=lat,
        longitude=lon,
        accuracy_m=500.0,
    )
    assert poor.status_code == 201
    assert poor.json()["evidence"]["proximity_status"] == "poor_accuracy"

    denied = upload_photo(
        client,
        bdm="BDM008",
        token=token,
        capture_id="loc-capture-0003",
        data=make_image_bytes(seed=23),
        location_status="denied",
    )
    assert denied.status_code == 201
    ev_denied = denied.json()["evidence"]
    assert ev_denied["location_status"] == "denied"
    assert ev_denied["proximity_status"] == "missing_location"
    assert ev_denied["distance_m"] is None

    # Outlet with missing stored coordinates: never invent coordinates.
    conn = connect()
    try:
        row = conn.execute(
            "SELECT outlet_code FROM outlets WHERE assigned_bdm_code = 'BDM008' "
            "AND latitude IS NULL ORDER BY outlet_code LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    assert row is not None
    no_coord_outlet = row["outlet_code"]
    no_coord_token = new_capture_session(
        client, "BDM008", no_coord_outlet, "loc-edge-0002"
    )
    no_coords = upload_photo(
        client,
        bdm="BDM008",
        token=no_coord_token,
        capture_id="loc-capture-0004",
        data=make_image_bytes(seed=24),
        latitude=lat,
        longitude=lon,
        accuracy_m=10.0,
    )
    assert no_coords.status_code == 201
    ev_no_coords = no_coords.json()["evidence"]
    assert ev_no_coords["outlet_has_coordinates"] is False
    assert ev_no_coords["proximity_status"] == "missing_outlet_coordinates"
    assert ev_no_coords["distance_m"] is None


def test_workflow_save_binds_evidence_and_blocks_other_draft_evidence(
    client: TestClient,
) -> None:
    outlet = first_outlet_for("BDM008")
    lat, lon = outlet_coords(outlet)
    token = new_capture_session(client, "BDM008", outlet, "workflow-evidence-0001")
    first = upload_photo(
        client,
        bdm="BDM008",
        token=token,
        capture_id="wf-capture-0001",
        data=make_image_bytes(seed=31),
        latitude=lat,
        longitude=lon,
    ).json()["evidence"]
    second = upload_photo(
        client,
        bdm="BDM008",
        token=token,
        capture_id="wf-capture-0002",
        category="shop_evidence",
        data=make_image_bytes(seed=32),
        latitude=lat,
        longitude=lon,
    ).json()["evidence"]

    payload = conversation_payload(
        outlet,
        "workflow-evidence-0001",
        evidence_ids=[first["id"], second["id"]],
    )
    created = client.post("/api/visits/workflow", json=payload, headers=auth("BDM008"))
    assert created.status_code == 201, created.text
    body = created.json()
    summary = body["summary"]
    assert len(summary["photos"]) == 2
    assert {p["category"] for p in summary["photos"]} == {"bdm_photo", "shop_evidence"}
    assert all(p["visit_id"] == body["visit"]["id"] for p in summary["photos"])
    signals = {item["signal"]: item for item in summary["evidence"]}
    assert signals["photo_evidence"]["label"] == "Photo evidence available"
    assert signals["browser_proximity"]["status"] == "within_threshold"
    assert summary["acknowledgement_status"] == "not_requested"
    # No combined trust score or banned claims.
    combined = " ".join(
        [summary["outcome_label"], *(item["label"] for item in summary["evidence"])]
    ).lower()
    for banned in ("fraud-proof", "guaranteed attendance", "fully verified"):
        assert banned not in combined

    # Idempotent replay returns the same evidence without duplicating.
    replay = client.post("/api/visits/workflow", json=payload, headers=auth("BDM008"))
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert len(replay.json()["summary"]["photos"]) == 2

    # Fetch visit detail contains photos and metadata.
    detail = client.get(
        f"/api/visits/{body['visit']['id']}", headers=auth("BDM008")
    )
    assert detail.status_code == 200
    assert len(detail.json()["summary"]["photos"]) == 2

    # Evidence uploaded under a different draft/request id cannot be attached.
    other_token = new_capture_session(client, "BDM008", outlet, "workflow-evidence-0002")
    foreign = upload_photo(
        client,
        bdm="BDM008",
        token=other_token,
        capture_id="wf-capture-0003",
        data=make_image_bytes(seed=33),
        latitude=lat,
        longitude=lon,
    ).json()["evidence"]
    bad = client.post(
        "/api/visits/workflow",
        json=conversation_payload(
            outlet, "workflow-evidence-0002", evidence_ids=[foreign["id"], first["id"]]
        ),
        headers=auth("BDM008"),
    )
    assert bad.status_code == 422
    # Evidence from BDM009 cannot be attached by BDM008.
    other_outlet = first_outlet_for("BDM009")
    o_lat, o_lon = outlet_coords(other_outlet)
    other_tok = new_capture_session(client, "BDM009", other_outlet, "workflow-evidence-0003")
    foreign2 = upload_photo(
        client,
        bdm="BDM009",
        token=other_tok,
        capture_id="wf-capture-0004",
        data=make_image_bytes(seed=34),
        latitude=o_lat,
        longitude=o_lon,
    ).json()["evidence"]
    bad_scope = client.post(
        "/api/visits/workflow",
        json=conversation_payload(
            outlet, "workflow-evidence-0004", evidence_ids=[foreign2["id"]]
        ),
        headers=auth("BDM008"),
    )
    assert bad_scope.status_code == 422


def test_otp_acknowledgement_lifecycle_resend_summary_and_scope(
    client: TestClient, monkeypatch
) -> None:
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SECONDS", "1")
    # Control the service clock rather than depending on a fast machine or
    # where the request lands within the server's whole-second timestamps.
    from app import evidence_service
    now = datetime.now(timezone.utc).replace(microsecond=0)
    monkeypatch.setattr(evidence_service, "_now", lambda: now)
    outlet = first_outlet_for("BDM008")
    request_id = "otp-flow-000001"
    payload = conversation_payload(outlet, request_id)

    prepared = client.post(
        "/api/visits/acknowledgement/otp", json=payload, headers=auth("BDM008")
    )
    assert prepared.status_code == 200, prepared.text
    otp_body = prepared.json()
    challenge_ref = otp_body["challenge_ref"]
    assert challenge_ref.startswith("OTP-")
    assert otp_body["status"] == "pending"
    assert otp_body["simulated"] is True
    assert "no real sms" in otp_body["provider_label"].lower()
    assert "otp_code" not in otp_body
    assert "otp" not in {k.lower() for k in otp_body.keys() if k != "challenge_ref"}
    assert otp_body["attempts_remaining"] == 5
    # OTP must never be exposed in the BDM response or challenge reference.
    serialized = str(otp_body)
    inbox = client.get("/api/simulated-shopkeeper/inbox")
    assert inbox.status_code == 200
    inbox_body = inbox.json()
    assert "SIMULATED" in inbox_body["notice"]
    delivery = next(d for d in inbox_body["deliveries"] if d["challenge_ref"] == challenge_ref)
    assert "no real" in delivery["provider_label"].lower()
    assert delivery["otp_code"].isdigit() and len(delivery["otp_code"]) == 4
    otp_code = delivery["otp_code"]
    assert f'"{otp_code}"' not in serialized

    # Contact is masked, not full phone.
    assert otp_body["contact_phone_masked"] and otp_body["contact_phone_masked"].startswith("+91 ******")

    # Cross-BDM and cross-outlet verification are blocked.
    wrong_bdm = client.post(
        "/api/visits/acknowledgement/verify",
        json={**payload, "challenge_ref": challenge_ref, "otp": otp_code},
        headers=auth("BDM009"),
    )
    assert wrong_bdm.status_code in (404, 422)
    other_outlet = first_outlet_for("BDM008", exclude=outlet)
    wrong_outlet = client.post(
        "/api/visits/acknowledgement/verify",
        json={
            **conversation_payload(other_outlet, request_id),
            "challenge_ref": challenge_ref,
            "otp": otp_code,
        },
        headers=auth("BDM008"),
    )
    assert wrong_outlet.status_code == 422

    # Wrong OTP decrements attempts but does not consume the code.
    wrong = client.post(
        "/api/visits/acknowledgement/verify",
        json={**payload, "challenge_ref": challenge_ref, "otp": "0000" if otp_code != "0000" else "1111"},
        headers=auth("BDM008"),
    )
    assert wrong.status_code == 200
    assert wrong.json()["verified"] is False
    assert wrong.json()["attempts_remaining"] == 4

    # Correct OTP verifies once.
    verified = client.post(
        "/api/visits/acknowledgement/verify",
        json={**payload, "challenge_ref": challenge_ref, "otp": otp_code},
        headers=auth("BDM008"),
    )
    assert verified.status_code == 200, verified.text
    assert verified.json()["verified"] is True
    assert verified.json()["status"] == "simulated_acknowledged"
    assert "simulated" in verified.json()["label"].lower()
    # Replay is rejected.
    replay_verify = client.post(
        "/api/visits/acknowledgement/verify",
        json={**payload, "challenge_ref": challenge_ref, "otp": otp_code},
        headers=auth("BDM008"),
    )
    assert replay_verify.status_code == 200
    assert replay_verify.json()["verified"] is False
    assert replay_verify.json()["status"] == "already_used"

    # Saving with the verified challenge records simulated acknowledgement.
    payload_ack = {**payload, "otp_challenge_ref": challenge_ref}
    saved = client.post("/api/visits/workflow", json=payload_ack, headers=auth("BDM008"))
    assert saved.status_code == 201, saved.text
    summary = saved.json()["summary"]
    assert summary["acknowledgement_status"] == "simulated_acknowledged"
    assert summary["acknowledgement_label"] == "Simulated owner acknowledgement"
    assert summary["acknowledgement_ref"] == challenge_ref

    # Challenge cannot be reused for a second visit in the same draft/BDM.
    reuse = client.post(
        "/api/visits/workflow",
        json={**conversation_payload(outlet, "otp-flow-000002"), "otp_challenge_ref": challenge_ref},
        headers=auth("BDM008"),
    )
    assert reuse.status_code == 422  # challenge belongs to a different client_request_id

    # Resend invalidates previous OTP.
    resend_payload = conversation_payload(outlet, "otp-flow-000003")
    first_prepare = client.post(
        "/api/visits/acknowledgement/otp", json=resend_payload, headers=auth("BDM008")
    ).json()
    first_ref = first_prepare["challenge_ref"]
    first_code = next(
        d["otp_code"]
        for d in client.get("/api/simulated-shopkeeper/inbox").json()["deliveries"]
        if d["challenge_ref"] == first_ref
    )
    # Immediate resend is blocked by cooldown.
    early = client.post(
        "/api/visits/acknowledgement/otp",
        json={**resend_payload, "resend": True},
        headers=auth("BDM008"),
    )
    assert early.status_code == 422
    assert "cooldown" in early.json()["detail"].lower()
    now += timedelta(seconds=2)
    second_prepare = client.post(
        "/api/visits/acknowledgement/otp",
        json={**resend_payload, "resend": True},
        headers=auth("BDM008"),
    )
    assert second_prepare.status_code == 200, second_prepare.text
    second_ref = second_prepare.json()["challenge_ref"]
    assert second_ref != first_ref
    second_code = next(
        d["otp_code"]
        for d in client.get("/api/simulated-shopkeeper/inbox").json()["deliveries"]
        if d["challenge_ref"] == second_ref
    )
    old_verify = client.post(
        "/api/visits/acknowledgement/verify",
        json={**resend_payload, "challenge_ref": first_ref, "otp": first_code},
        headers=auth("BDM008"),
    )
    assert old_verify.json()["verified"] is False
    assert old_verify.json()["status"] in {"invalidated", "already_used"}

    # Changing the conversation summary invalidates the pending acknowledgement.
    changed = {**resend_payload, "outcome_note": "Owner changed mind and wants a different model."}
    changed_verify = client.post(
        "/api/visits/acknowledgement/verify",
        json={**changed, "challenge_ref": second_ref, "otp": second_code},
        headers=auth("BDM008"),
    )
    assert changed_verify.json()["verified"] is False
    assert changed_verify.json()["status"] == "invalidated"
    assert "summary changed" in changed_verify.json()["message"].lower()
    # Saving the changed summary without a new OTP does not record acknowledgement.
    saved_changed = client.post(
        "/api/visits/workflow",
        json={**changed, "otp_challenge_ref": second_ref},
        headers=auth("BDM008"),
    )
    assert saved_changed.status_code == 201
    assert saved_changed.json()["summary"]["acknowledgement_status"] == "not_acknowledged"


def test_otp_expiry_attempt_limit_and_unavailable_contact(
    client: TestClient, monkeypatch
) -> None:
    monkeypatch.setenv("OTP_MAX_ATTEMPTS", "2")
    monkeypatch.setenv("OTP_RESEND_COOLDOWN_SECONDS", "1")
    outlet = first_outlet_for("BDM008")
    payload = conversation_payload(outlet, "otp-limits-0001")
    prepared = client.post(
        "/api/visits/acknowledgement/otp", json=payload, headers=auth("BDM008")
    ).json()
    ref = prepared["challenge_ref"]
    code = next(
        d["otp_code"]
        for d in client.get("/api/simulated-shopkeeper/inbox").json()["deliveries"]
        if d["challenge_ref"] == ref
    )
    wrong_code = "0000" if code != "0000" else "1111"
    for remaining in (1, 0):
        attempt = client.post(
            "/api/visits/acknowledgement/verify",
            json={**payload, "challenge_ref": ref, "otp": wrong_code},
            headers=auth("BDM008"),
        ).json()
        assert attempt["verified"] is False
        assert attempt["attempts_remaining"] == remaining
    locked = client.post(
        "/api/visits/acknowledgement/verify",
        json={**payload, "challenge_ref": ref, "otp": code},
        headers=auth("BDM008"),
    ).json()
    assert locked["verified"] is False
    assert locked["status"] == "locked"
    # Locked OTP still allows visit save without acknowledgement.
    saved = client.post(
        "/api/visits/workflow",
        json={**payload, "otp_challenge_ref": ref},
        headers=auth("BDM008"),
    )
    assert saved.status_code == 201
    assert saved.json()["summary"]["acknowledgement_status"] == "not_acknowledged"

    # Expired OTP cannot be verified and visit saves as expired.
    payload2 = conversation_payload(outlet, "otp-limits-0002")
    prepared2 = client.post(
        "/api/visits/acknowledgement/otp", json=payload2, headers=auth("BDM008")
    ).json()
    ref2 = prepared2["challenge_ref"]
    conn = connect()
    try:
        conn.execute(
            "UPDATE otp_challenges SET expires_at = ? WHERE challenge_ref = ?",
            ((datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat(), ref2),
        )
        conn.commit()
    finally:
        conn.close()
    expired = client.post(
        "/api/visits/acknowledgement/verify",
        json={**payload2, "challenge_ref": ref2, "otp": "1234"},
        headers=auth("BDM008"),
    ).json()
    assert expired["verified"] is False
    assert expired["status"] == "expired"
    saved2 = client.post(
        "/api/visits/workflow",
        json={**payload2, "otp_challenge_ref": ref2},
        headers=auth("BDM008"),
    )
    assert saved2.status_code == 201
    assert saved2.json()["summary"]["acknowledgement_status"] == "expired"

    # Unusable registered contact: no OTP sent, but visit saves with contact_unavailable.
    bad_contact_outlet = "OA0017"  # assigned to BDM008 with missing phone
    payload3 = conversation_payload(bad_contact_outlet, "otp-limits-0003")
    unavailable = client.post(
        "/api/visits/acknowledgement/otp", json=payload3, headers=auth("BDM008")
    )
    assert unavailable.status_code == 200
    u_body = unavailable.json()
    assert u_body["status"] == "contact_unavailable"
    assert u_body["verified"] is False
    assert u_body["contact_phone_masked"] is None
    # No simulated delivery was created for an unusable contact.
    assert all(
        d["challenge_ref"] != u_body["challenge_ref"]
        for d in client.get("/api/simulated-shopkeeper/inbox").json()["deliveries"]
    )
    saved3 = client.post("/api/visits/workflow", json=payload3, headers=auth("BDM008"))
    assert saved3.status_code == 201
    assert saved3.json()["summary"]["acknowledgement_status"] == "contact_unavailable"


def test_unsuccessful_and_missing_evidence_visits_save_without_otp(
    client: TestClient,
) -> None:
    outlet = first_outlet_for("BDM008")
    payload = {
        "outlet_code": outlet,
        "client_request_id": "unsuccessful-0001",
        "outcome": "shop_closed",
        "confirmation": {"method": "manual", "manual_reason": "Shutter down, no QR visible"},
        "location_status": "denied",
        "outcome_note": "Shop closed during visit window.",
        "missing_photo_reason": "Shop closed; no live photo taken.",
        "missing_location_reason": "Location permission denied on device.",
    }
    response = client.post("/api/visits/workflow", json=payload, headers=auth("BDM008"))
    assert response.status_code == 201, response.text
    summary = response.json()["summary"]
    assert summary["outcome_label"] == "Shop closed"
    assert summary["acknowledgement_status"] == "not_requested"
    assert summary["missing_photo_reason"] == "Shop closed; no live photo taken."
    assert summary["missing_location_reason"] == "Location permission denied on device."
    signals = {item["signal"]: item for item in summary["evidence"]}
    assert "reason" in signals["photo_evidence"]["label"].lower()
    assert signals["photo_evidence"]["status"] == "missing"
    assert "no continuous tracking" in signals["browser_location"]["limitation"].lower()

    # Unsuccessful visit cannot request an OTP.
    bad_otp = client.post(
        "/api/visits/acknowledgement/otp", json=payload, headers=auth("BDM008")
    )
    assert bad_otp.status_code == 422
    # Unsuccessful visit cannot reference an OTP challenge.
    bad_ref = client.post(
        "/api/visits/workflow",
        json={**payload, "client_request_id": "unsuccessful-0002", "otp_challenge_ref": "OTP-fake"},
        headers=auth("BDM008"),
    )
    assert bad_ref.status_code == 422


def test_manager_evidence_counts_filters_and_review_workflow(client: TestClient) -> None:
    outlet = first_outlet_for("BDM008")
    lat, lon = outlet_coords(outlet)
    token = new_capture_session(client, "BDM008", outlet, "manager-flow-0001")
    # Outside threshold triggers needs_review and location discrepancy.
    outside = upload_photo(
        client,
        bdm="BDM008",
        token=token,
        capture_id="mgr-capture-0001",
        data=make_image_bytes(seed=41),
        latitude=lat + 0.01,
        longitude=lon,
    ).json()["evidence"]
    created = client.post(
        "/api/visits/workflow",
        json=conversation_payload(
            outlet,
            "manager-flow-0001",
            evidence_ids=[outside["id"]],
            missing_location_reason=None,
        ),
        headers=auth("BDM008"),
    )
    assert created.status_code == 201, created.text
    visit_id = created.json()["visit"]["id"]
    visit_ref = created.json()["visit"]["visit_ref"]

    summary = client.get("/api/manager/summary")
    assert summary.status_code == 200
    data = summary.json()
    assert data["structured_visits_with_photo"] >= 1
    assert data["structured_visits_with_location"] >= 1
    assert data["structured_visits_location_discrepancy"] >= 1
    assert data["structured_visits_requiring_review"] >= 1
    item = next(v for v in data["structured_visits"] if v["visit_id"] == visit_id)
    assert item["has_photo_evidence"] is True
    assert item["has_location_evidence"] is True
    assert item["location_discrepancy"] is True
    assert item["requires_review"] is True
    assert item["review_status"] == "needs_review"
    assert len(item["photos"]) == 1
    assert item["photos"][0]["image_endpoint"].startswith("/api/evidence/")
    assert any(o["outlet_code"] == outlet for o in data["outlet_options"])
    # Imported history stays separate from structured visits.
    assert all(v.get("record_type") == "structured_demo_visit" for v in data["structured_visits"])

    # Filters (new unified summary endpoint rejects unknown outlet cleanly).
    filtered = client.get(
        "/api/manager/summary",
        params={
            "bdm_code": "BDM008",
            "outlet_code": outlet,
            "outcome": "conversation_completed",
            "review_status": "needs_review",
            "acknowledgement_status": "not_requested",
        },
    )
    assert filtered.status_code == 200
    f_data = filtered.json()
    assert [v["visit_id"] for v in f_data["structured_visits"]] == [visit_id]
    assert f_data["applied_filters"]["outlet_code"] == outlet
    assert f_data["applied_filters"]["review_status"] == "needs_review"
    assert f_data["applied_filters"]["acknowledgement_status"] == "not_requested"
    assert (
        client.get("/api/manager/summary", params={"outlet_code": "NOPE"}).status_code
        == 422
    )

    # Manager can add a review note/status; visit leaves the needs_review queue.
    reviewed = client.patch(
        f"/api/manager/visits/{visit_id}/review",
        json={
            "review_status": "reviewed_concern",
            "review_note": "Approximate location outside threshold; asked BDM for clarification.",
        },
    )
    assert reviewed.status_code == 200, reviewed.text
    r_body = reviewed.json()
    assert r_body["visit_ref"] == visit_ref
    assert r_body["review_status"] == "reviewed_concern"
    assert r_body["reviewed_at"]
    # Invalid review note rejected.
    assert (
        client.patch(
            f"/api/manager/visits/{visit_id}/review",
            json={"review_status": "reviewed_ok", "review_note": "  "},
        ).status_code
        == 422
    )
    after = client.get("/api/manager/summary").json()
    item_after = next(v for v in after["structured_visits"] if v["visit_id"] == visit_id)
    assert item_after["review_status"] == "reviewed_concern"
    assert item_after["requires_review"] is False
    concern_filter = client.get(
        "/api/manager/summary", params={"review_status": "reviewed_concern"}
    ).json()
    assert [v["visit_id"] for v in concern_filter["structured_visits"]] == [visit_id]
    # BDM view reflects the review note, not a penalty.
    detail = client.get(f"/api/visits/{visit_id}", headers=auth("BDM008")).json()
    assert detail["summary"]["review_status"] == "reviewed_concern"
    assert detail["summary"]["review_note"].startswith("Approximate location")
