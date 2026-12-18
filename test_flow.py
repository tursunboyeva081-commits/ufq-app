"""To'liq oqim: ariza -> tasdiq -> stavka -> g'olib. DATABASE_URL bo'lsa ishlaydi."""
import os

import pytest
from fastapi.testclient import TestClient

from test_auth import make

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="baza yo'q")

ADMIN, SELLER, B1, B2 = 7945904880, 111, 222, 333
JPEG = b"\xff\xd8\xff" + b"0" * 200 + b"\xff\xd9"


def upload(c, uid, data=JPEG):
    r = c.post("/api/media", content=data, headers={**h(uid), "Content-Type": "image/jpeg"})
    return r


def h(uid):
    return {"X-Init-Data": make(user_id=uid)}


@pytest.fixture(scope="module")
def client():
    from main import app
    with TestClient(app) as c:
        yield c


def reg(c, uid, region="Qashqadaryo"):
    r = c.post("/api/register", json={"phone": "90 123 45 67", "region": region}, headers=h(uid))
    assert r.status_code == 200, r.text
    assert r.json()["phone"] == "+998901234567"


def test_full_flow(client):
    c = client
    for uid in (SELLER, B1, B2):
        reg(c, uid)
    assert c.get("/api/me").status_code == 401
    # sotuvchi rasm yuklab, ariza beradi
    photo = upload(c, SELLER).json()["url"]
    body = {"title": "iPhone 14 Pro", "description": "yaxshi", "start_price": 4_000_000,
            "est_price": 5_000_000, "duration_hours": 4,
            "photos": [photo], "phone": "+998901112233"}
    r = c.post("/api/listings", json=body, headers=h(SELLER))
    assert r.status_code == 200 and r.json()["status"] == "pending"
    lid = r.json()["id"]
    bad = dict(body, duration_hours=3)
    assert c.post("/api/listings", json=bad, headers=h(SELLER)).status_code == 422
    assert c.post("/api/listings", json=dict(body, duration_hours=49), headers=h(SELLER)).status_code == 422
    # kutilayotgan ariza ko'rinmaydi
    assert all(i["id"] != lid for i in c.get("/api/listings", headers=h(B1)).json()["items"])
    # admin bo'lmaganlar tasdiqlay olmaydi
    assert c.post(f"/api/admin/listings/{lid}/approve", headers=h(B1)).status_code == 403
    # admin tasdiqlaydi
    assert c.get("/api/admin/pending", headers=h(ADMIN)).json()["items"][0]["seller_phone"]
    r = c.post(f"/api/admin/listings/{lid}/approve", headers=h(ADMIN))
    assert r.status_code == 200 and r.json()["status"] == "live"
    assert any(i["id"] == lid for i in c.get("/api/listings", headers=h(B1)).json()["items"])
    # boshqa hududda faqat all_regions=true bilan ko'rinadi
    reg(c, 444, region="Toshkent")
    assert all(i["id"] != lid for i in c.get("/api/listings", headers=h(444)).json()["items"])
    assert any(i["id"] == lid for i in c.get("/api/listings?all_regions=true", headers=h(444)).json()["items"])
    # stavkalar
    assert c.post(f"/api/listings/{lid}/bid", json={"amount": 5_000_000}, headers=h(SELLER)).status_code == 400
    assert c.post(f"/api/listings/{lid}/bid", json={"amount": 3_900_000}, headers=h(B1)).status_code == 400
    assert c.post(f"/api/listings/{lid}/bid", json={"amount": 4_000_000}, headers=h(B1)).status_code == 200
    assert c.post(f"/api/listings/{lid}/bid", json={"amount": 4_020_000}, headers=h(B2)).status_code == 400
    assert c.post(f"/api/listings/{lid}/bid", json={"amount": 4_100_000}, headers=h(B2)).status_code == 200
    d = c.get(f"/api/listings/{lid}", headers=h(B1)).json()
    assert d["current_price"] == 4_100_000 and d["bids_count"] == 2 and "contact_phone" not in d
    # vaqtni tugatamiz
    import db
    with db.conn() as conn:
        conn.execute("update listings set ends_at = now() - interval '1 second' where id=%s", (lid,))
    assert c.post(f"/api/listings/{lid}/bid", json={"amount": 9_000_000}, headers=h(B1)).status_code == 400
    win = c.get(f"/api/listings/{lid}", headers=h(B2)).json()
    assert win["status"] == "ended" and win["i_won"] and win["contact_phone"] == "+998901112233"
    lose = c.get(f"/api/listings/{lid}", headers=h(B1)).json()
    assert "contact_phone" not in lose and not lose["i_won"]
    assert any(i["id"] == lid for i in c.get("/api/my/listings", headers=h(SELLER)).json()["items"])


def test_media(client):
    c = client
    reg(c, SELLER)
    reg(c, B1)
    assert upload(c, SELLER, b"not a jpeg").status_code == 400
    assert upload(c, SELLER, JPEG + b"0" * 1_600_000).status_code == 413
    url = upload(c, SELLER).json()["url"]
    r = c.get(url)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content == JPEG
    assert c.get("/api/media/00000000-0000-0000-0000-000000000000").status_code == 404
    body = {"title": "Test", "start_price": 5000, "duration_hours": 4, "phone": "901234567", "photos": [url]}
    assert c.post("/api/listings", json=body, headers=h(B1)).status_code == 400  # boshqaning rasmi
    assert c.post("/api/listings", json=dict(body, photos=["https://evil.example/x.jpg"]), headers=h(B1)).status_code == 422
    assert c.post("/api/listings", json=dict(body, photos=[url] * 6), headers=h(SELLER)).status_code == 422
    assert c.post("/api/media", content=JPEG, headers={"Content-Type": "image/jpeg"}).status_code == 401


def test_apply_page_served(client):
    r = client.get("/apply/")
    assert r.status_code == 200
    assert 'id="splash"' in r.text and "Ufq" in r.text
    assert client.get("/", follow_redirects=False).status_code in (302, 307)
