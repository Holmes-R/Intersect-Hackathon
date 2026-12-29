"""Reviewer smoke checks from the supplied CSV, with a fresh database."""
import csv
from contextlib import closing

from fastapi.testclient import TestClient

from app.db import connect
from app.main import app
from tests.conftest import DATASET_DIR, auth


def test_oa0008_source_and_reviewer_save_retry_restart(client: TestClient):
    headers = auth("BDM012")
    outlet = "OA0008"
    with (DATASET_DIR / "billing-monthly.csv").open(newline="", encoding="utf-8-sig") as file:
        source = {
            row["Month"]: (int(row["Units"]), int(row["Value"]))
            for row in csv.DictReader(file) if row["Outlet Code"] == outlet
        }
    brief = client.get(f"/api/outlets/{outlet}", headers=headers).json()
    assert {row["month"]: (row["units"], row["value"])
            for row in brief["billing"]["months"]} == source
    before, after = source["2026-06"][0], source["2026-07"][0]
    assert (before, after) == (51, 33)
    assert brief["unit_comparison"]["unit_change"] == after - before
    assert brief["unit_comparison"]["decline_pct"] == round((before - after) / before * 100, 1)
    assert not brief["app_visits"]
    assert client.post("/api/my-day/plan", headers=headers,
                       json={"outlet_code": outlet}).status_code == 200

    payload = {
        "outlet_code": outlet,
        "client_request_id": "reviewer-demo-retry-001",
        "outcome": "conversation_completed",
        "confirmation": {"method": "manual", "manual_reason": "DEMO DATA — role-play"},
        "location_status": "denied",
        "outcome_note": "DEMO DATA — sample stock availability review.",
        "blocker": "DEMO DATA — sample stock concern",
        "order_interest": "interested",
        "collection_discussion": "not_discussed",
        "agreed_action": "DEMO DATA — share sample stock list",
        "responsible_person": "BDM012",
        "follow_up_date": "2026-08-03",
    }
    rejected = client.post("/api/visits/workflow", headers=headers,
                           json={**payload, "follow_up_date": "2026-07-31"})
    assert rejected.status_code == 422
    assert not client.get(f"/api/outlets/{outlet}", headers=headers).json()["app_visits"]
    saved = client.post("/api/visits/workflow", headers=headers, json=payload)
    assert saved.status_code == 201, saved.text
    visit_id = saved.json()["visit"]["id"]
    follow_id = saved.json()["summary"]["follow_up"]["id"]

    with TestClient(app) as restarted:
        replay = restarted.post("/api/visits/workflow", headers=headers, json=payload)
        assert replay.status_code == 200
        assert replay.json()["idempotent_replay"] is True
        assert replay.json()["visit"]["id"] == visit_id
        assert replay.json()["summary"]["follow_up"]["id"] == follow_id
        brief = restarted.get(f"/api/outlets/{outlet}", headers=headers).json()
        assert len(brief["app_visits"]) == 1
        assert len(brief["open_commitments_from_new_visits"]) == 1
    with closing(connect()) as db:
        assert db.execute("SELECT COUNT(*) FROM import_runs").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM app_visits").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM commitments").fetchone()[0] == 1
