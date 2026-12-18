import asyncio
import logging
from contextlib import asynccontextmanager

from pathlib import Path

from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, RedirectResponse

import config
import db
import service
from auth import admin_user, current_user
from schemas import BidIn, ListingIn, RegisterIn, RejectIn, SettingsIn

log = logging.getLogger("ufq")


async def _closer():
    # Har 30 soniyada tugagan auksionlarni yopadi. Render uxlab qolsa,
    # o'qish so'rovlari ham yopadi (service.list_live/get_listing).
    while True:
        try:
            await asyncio.to_thread(service.close_expired)
        except Exception:
            log.exception("auksionni yopishda xato")
        await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_pool()
    task = asyncio.create_task(_closer())
    yield
    task.cancel()
    db.close_pool()


app = FastAPI(title="UFQ", lifespan=lifespan)


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/api/regions")
def regions():
    return {"regions": config.REGIONS, "min_hours": config.MIN_HOURS,
            "max_hours": config.MAX_HOURS, "min_step": config.MIN_STEP}


def _me(user_row: dict, tg_id: int) -> dict:
    return {
        "id": user_row["tg_id"], "phone": user_row["phone"], "region": user_row["region"],
        "lang": user_row["lang"], "theme": user_row["theme"],
        "is_admin": bool(config.ADMIN_ID) and tg_id == config.ADMIN_ID,
    }


@app.get("/api/me")
def me(tg: dict = Depends(current_user)):
    row = service.get_user(tg["id"])
    if not row:
        return {"registered": False,
                "is_admin": bool(config.ADMIN_ID) and tg["id"] == config.ADMIN_ID}
    return {"registered": True, **_me(row, tg["id"])}


@app.post("/api/register")
def register(body: RegisterIn, tg: dict = Depends(current_user)):
    return _me(service.upsert_user(tg, body.phone, body.region), tg["id"])


@app.patch("/api/me")
def settings(body: SettingsIn, tg: dict = Depends(current_user)):
    service.require_user(tg["id"])
    return _me(service.update_settings(tg["id"], body.lang, body.theme), tg["id"])


@app.post("/api/listings")
def create_listing(body: ListingIn, tg: dict = Depends(current_user)):
    user = service.require_user(tg["id"])
    row = service.create_listing(user, body)
    return service.public(row, tg["id"])


@app.post("/api/media")
async def upload_media(request: Request, tg: dict = Depends(current_user)):
    if int(request.headers.get("content-length") or 0) > service.MAX_MEDIA_BYTES + 1000:
        raise HTTPException(413, "Rasm juda katta")
    data = await request.body()
    await asyncio.to_thread(service.require_user, tg["id"])
    media_id = await asyncio.to_thread(service.save_media, tg["id"], data)
    return {"url": f"/api/media/{media_id}"}


@app.get("/api/media/{media_id}")
def get_media(media_id: UUID):
    # <img> sarlavha yubora olmaydi, shuning uchun havola taxmin qilib bo'lmaydigan UUID.
    data = service.get_media(str(media_id))
    return Response(data, media_type="image/jpeg",
                    headers={"Cache-Control": "public, max-age=31536000, immutable"})


@app.get("/api/listings")
def listings(
    all_regions: bool = False,
    q: str | None = Query(default=None, max_length=40),
    limit: int = Query(default=30, ge=1, le=50),
    offset: int = Query(default=0, ge=0),
    tg: dict = Depends(current_user),
):
    user = service.require_user(tg["id"])
    rows = service.list_live(user, all_regions, q, limit, offset)
    return {"items": [service.public(r, tg["id"]) for r in rows]}


@app.get("/api/my/listings")
def my_listings(tg: dict = Depends(current_user)):
    service.require_user(tg["id"])
    return {"items": [service.public(r, tg["id"]) for r in service.my_listings(tg["id"])]}


@app.get("/api/listings/{listing_id}")
def listing(listing_id: int, tg: dict = Depends(current_user)):
    service.require_user(tg["id"])
    is_admin = bool(config.ADMIN_ID) and tg["id"] == config.ADMIN_ID
    row = service.get_listing(listing_id, tg["id"], is_admin)
    return {**service.public(row, tg["id"]), "bids": service.bid_history(listing_id, tg["id"])}


@app.post("/api/listings/{listing_id}/bid")
def bid(listing_id: int, body: BidIn, tg: dict = Depends(current_user)):
    service.require_user(tg["id"])
    row = service.place_bid(listing_id, tg["id"], body.amount)
    return service.public(row, tg["id"])


# ---------- Admin (faqat ADMIN_ID) ----------
@app.get("/api/admin/pending")
def admin_pending(tg: dict = Depends(admin_user)):
    out = []
    for r in service.pending_listings():
        item = service.public(r, tg["id"])
        item["seller_phone"] = r["phone"]
        out.append(item)
    return {"items": out}


@app.post("/api/admin/listings/{listing_id}/approve")
def admin_approve(listing_id: int, tg: dict = Depends(admin_user)):
    return service.public(service.approve(listing_id), tg["id"])


@app.post("/api/admin/listings/{listing_id}/reject")
def admin_reject(listing_id: int, body: RejectIn, tg: dict = Depends(admin_user)):
    return service.public(service.reject(listing_id), tg["id"])


# ---------- Ariza beruvchilar Mini App'i (bitta sahifa) ----------
BASE = Path(__file__).resolve().parent


@app.get("/", include_in_schema=False)
def root():
    return RedirectResponse("/apply/")


@app.get("/apply", include_in_schema=False)
@app.get("/apply/", include_in_schema=False)
def apply_page():
    return FileResponse(BASE / "index.html", media_type="text/html")
