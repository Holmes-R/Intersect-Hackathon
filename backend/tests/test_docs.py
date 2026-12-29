from contextlib import closing

from app.db import connect

BASE = "/api/v1/docs"


def test_help_catalog_and_links(client):
    catalog = client.get(BASE).json()
    assert client.get(BASE + "/version").json()["version"] == catalog["version"]
    seen = set()
    for lang in ("en", "ta"):
        pages = client.get(BASE, params={"lang":lang}).json()["pages"]
        assert len(client.get(BASE + "/navigation", params={"lang":lang}).json()) == len(pages)
        keys = []
        for guide in pages:
            assert client.get(f"{BASE}/pages/{guide['slug']}?lang={lang}").json() == guide
            for section in guide["sections"]:
                key = section["key"]
                assert client.get(f"{BASE}/features/{key}?lang={lang}").json() == section
                assert section["description"] and key not in keys
                keys.append(key)
        if seen:
            assert seen == set(keys)
        seen = set(keys)
    assert client.get(BASE + "/faqs").json()
    assert client.get(BASE + "/pages/unknown").status_code == 404
    assert client.get(BASE + "/features/unknown").status_code == 404
    assert client.get(BASE + "?lang=invalid").status_code == 422
    assert client.get("/api/docs").status_code == 200


def test_help_search_and_feedback(client):
    assert client.get(BASE + "/search?q=PHOTO+capture").json()[0]["key"] == "visits.photo-evidence"
    assert client.get(BASE + "/search", params={"q":"கடை","lang":"ta"}).json()
    assert client.get(BASE + "/search?q=%20").status_code == 422
    vote = {"slug":"my-day","helpful":False}
    for _ in range(2):
        assert client.post(BASE + "/feedback",json=vote).status_code == 201
    assert client.post(BASE + "/feedback",json={**vote,"slug":"unknown"}).status_code == 404
    assert client.post(BASE + "/feedback",json={**vote,"helpful":"no"}).status_code == 422
    with closing(connect()) as db:
        assert db.execute("SELECT votes FROM docs_feedback WHERE slug='my-day'").fetchone()[0] == 2


def test_ui_help_references(client):
    import re
    from pathlib import Path

    src = Path(__file__).resolve().parents[2] / "frontend" / "src"
    if not src.exists():
        import pytest
        pytest.skip("frontend source unavailable in backend-only image")
    keys = {s["key"] for p in client.get(BASE).json()["pages"] for s in p["sections"]}
    refs = {"follow-ups.complete", "follow-ups.reschedule"}
    for path in src.rglob("*.tsx"):
        refs.update(re.findall(r'<Help topic="([\w.-]+)"', path.read_text()))
    for filename in ("catalog.ts", "Help.tsx"):
        refs.update(re.findall(r'"([a-z-]+\.[a-z-]+)"', (src / "help" / filename).read_text()))
    assert refs <= keys
