"""Photos: always with a credit, only with a free licence, and never needed."""
import json

from fastapi.testclient import TestClient

from payanam.api.main import app
from payanam.core import photos
from payanam.core.world import HOME


def _page(name, licence, **more):
    return {"title": f"File:{name}", "imageinfo": [{
        "thumburl": f"https://upload.wikimedia.org/x/960px-{name}?utm=1", "descriptionurl": "https://commons.wikimedia.org/x", "width": 2000,
        "height": 1000, "extmetadata": {"Artist": {"value": "<a href='x'>Asha &amp; co</a>"}, "LicenseShortName": {"value": licence}}, **more}]}


def test_only_free_photos_with_a_clean_credit(monkeypatch):
    pages = {"1": _page("a.jpg", "CC BY-SA 4.0"), "2": _page("b.jpg", "Fair use"), "3": {"title": "File:gone.jpg", "missing": ""}}
    monkeypatch.setattr(photos, "get_json", lambda *a, **k: {"query": {"pages": pages}})
    found = photos.describe(["a.jpg", "b.jpg", "gone.jpg"])
    assert list(found) == ["a.jpg"]
    assert found["a.jpg"]["by"] == "Asha & co" and found["a.jpg"]["url"].endswith("960px-a.jpg")


def test_every_saved_photo_has_a_credit_and_every_home_city_a_cover():
    saved = json.loads(photos.SHIPPED.read_text(encoding="utf-8"))
    for city in HOME:
        assert saved[city]["cover"], city
    for entry in saved.values():
        for p in [entry["cover"], *entry["places"].values()]:
            assert p["by"] and photos.FREE.match(p["license"])
            assert p["url"].split("/")[2] in ("upload.wikimedia.org", "thumb.wikimedia.org") and p["page"].startswith("https://commons.wikimedia.org/")


def test_a_city_without_photos_still_answers():
    client = TestClient(app)
    reply = client.get("/api/photos", params={"city": ["Paris", "Lima", "Nowhere at all"]}).json()
    assert list(reply["covers"]) == ["Paris"] and reply["places"]
    assert client.get("/api/photos").status_code == 422


def test_the_credits_page_names_everyone():
    rows = TestClient(app).get("/api/photo-credits").json()
    listed = {p["page"] for r in rows for p in r["photos"]}
    saved = json.loads(photos.SHIPPED.read_text(encoding="utf-8"))
    assert listed == {p["page"] for e in saved.values() for p in [e["cover"], *e["places"].values()]}
