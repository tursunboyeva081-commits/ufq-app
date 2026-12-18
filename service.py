from fastapi import HTTPException

import config
from db import conn


def _iso(dt):
    return dt.isoformat() if dt else None


def min_next_bid(row) -> int:
    if row["bids_count"] == 0:
        return row["start_price"]
    return row["current_price"] + config.MIN_STEP


def public(row, viewer_id: int) -> dict:
    ended = row["status"] == "ended"
    won = ended and row["winner_id"] == viewer_id
    out = {
        "id": row["id"],
        "title": row["title"],
        "description": row["description"],
        "start_price": row["start_price"],
        "est_price": row["est_price"],
        "current_price": row["current_price"],
        "min_next_bid": min_next_bid(row),
        "bids_count": row["bids_count"],
        "region": row["region"],
        "photos": row["photos"],
        "video": row["video"],
        "status": row["status"],
        "duration_hours": row["duration_hours"],
        "created_at": _iso(row["created_at"]),
        "ends_at": _iso(row["ends_at"]),
        "is_mine": row["seller_id"] == viewer_id,
        "i_won": won,
    }
    if won:
        out["contact_phone"] = row["phone"]  # faqat g'olibga
    return out


def close_expired() -> int:
    """Vaqti tugagan auksionlarni yopadi va g'olibni belgilaydi."""
    with conn() as c, c.transaction():
        n = c.execute(
            """
            update listings l set status='ended', winner_id=b.bidder_id
            from (select distinct on (listing_id) listing_id, bidder_id
                  from bids order by listing_id, amount desc, id asc) b
            where l.status='live' and l.ends_at <= now() and b.listing_id = l.id
            """
        ).rowcount
        n += c.execute(
            "update listings set status='ended' where status='live' and ends_at <= now()"
        ).rowcount
    return n


def upsert_user(tg_user: dict, phone: str, region: str) -> dict:
    with conn() as c:
        return c.execute(
            """
            insert into users (tg_id, phone, region, first_name)
            values (%s,%s,%s,%s)
            on conflict (tg_id) do update
              set phone=excluded.phone, region=excluded.region, first_name=excluded.first_name
            returning *
            """,
            (tg_user["id"], phone, region, tg_user.get("first_name", "")),
        ).fetchone()


def get_user(tg_id: int):
    with conn() as c:
        return c.execute("select * from users where tg_id=%s", (tg_id,)).fetchone()


def require_user(tg_id: int) -> dict:
    user = get_user(tg_id)
    if not user:
        raise HTTPException(403, "Avval ro'yxatdan o'ting")
    return user


def update_settings(tg_id: int, lang, theme) -> dict:
    with conn() as c:
        return c.execute(
            "update users set lang=coalesce(%s,lang), theme=coalesce(%s,theme) "
            "where tg_id=%s returning *",
            (lang, theme, tg_id),
        ).fetchone()


MAX_MEDIA_BYTES = 1_500_000


def save_media(owner: int, data: bytes) -> str:
    if len(data) > MAX_MEDIA_BYTES:
        raise HTTPException(413, "Rasm juda katta")
    if data[:3] != b"\xff\xd8\xff":
        raise HTTPException(400, "Faqat JPEG rasm qabul qilinadi")
    with conn() as c:
        recent = c.execute(
            "select count(*) as n from media where owner=%s and created_at > now() - interval '1 hour'",
            (owner,),
        ).fetchone()["n"]
        if recent >= 30:
            raise HTTPException(429, "Juda ko'p rasm yuklandi, keyinroq urinib ko'ring")
        row = c.execute(
            "insert into media (owner, data) values (%s,%s) returning id", (owner, data)
        ).fetchone()
    return str(row["id"])


def get_media(media_id):
    with conn() as c:
        row = c.execute("select data from media where id=%s", (media_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Topilmadi")
    return bytes(row["data"])


def create_listing(user: dict, data) -> dict:
    from psycopg.types.json import Jsonb

    ids = [u.rsplit("/", 1)[1] for u in data.photos]
    with conn() as c:
        n = c.execute(
            "select count(*) as n from media where owner=%s and id = any(%s::uuid[])",
            (user["tg_id"], ids),
        ).fetchone()["n"]
        if n != len(set(ids)):
            raise HTTPException(400, "Rasm topilmadi, qayta yuklang")
        row = c.execute(
            """
            insert into listings (seller_id,title,description,start_price,est_price,
                current_price,duration_hours,region,photos,video,phone)
            values (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) returning *
            """,
            (user["tg_id"], data.title, data.description, data.start_price, data.est_price,
             data.start_price, data.duration_hours, user["region"], Jsonb(data.photos),
             None, data.phone),
        ).fetchone()
    return row


def list_live(viewer: dict, all_regions: bool, q: str | None, limit: int, offset: int):
    close_expired()
    sql = "select * from listings where status='live'"
    args: list = []
    if not all_regions:
        sql += " and region=%s"
        args.append(viewer["region"])
    if q:
        sql += " and title ilike %s"
        args.append(f"%{q}%")
    sql += " order by ends_at asc limit %s offset %s"
    args += [limit, offset]
    with conn() as c:
        return c.execute(sql, args).fetchall()


def get_listing(listing_id: int, viewer_id: int, is_admin: bool = False):
    close_expired()
    with conn() as c:
        row = c.execute("select * from listings where id=%s", (listing_id,)).fetchone()
    if not row:
        raise HTTPException(404, "E'lon topilmadi")
    visible = row["status"] in ("live", "ended") or row["seller_id"] == viewer_id or is_admin
    if not visible:
        raise HTTPException(404, "E'lon topilmadi")
    return row


def my_listings(tg_id: int):
    close_expired()
    with conn() as c:
        return c.execute(
            "select * from listings where seller_id=%s order by created_at desc", (tg_id,)
        ).fetchall()


def bid_history(listing_id: int, viewer_id: int):
    with conn() as c:
        rows = c.execute(
            "select bidder_id, amount, created_at from bids "
            "where listing_id=%s order by amount desc, id asc limit 20",
            (listing_id,),
        ).fetchall()
    # Ishtirokchilar ismi ko'rsatilmaydi, faqat \"siz\" belgisi.
    return [
        {"amount": r["amount"], "at": _iso(r["created_at"]), "mine": r["bidder_id"] == viewer_id}
        for r in rows
    ]


def place_bid(listing_id: int, bidder_id: int, amount: int) -> dict:
    close_expired()
    with conn() as c, c.transaction():
        row = c.execute(
            "select * from listings where id=%s for update", (listing_id,)
        ).fetchone()
        if not row or row["status"] != "live":
            raise HTTPException(400, "Auksion faol emas")
        if row["seller_id"] == bidder_id:
            raise HTTPException(400, "O'z e'loningizga stavka qo'ya olmaysiz")
        need = min_next_bid(row)
        if amount < need:
            raise HTTPException(400, f"Stavka kamida {need} so'm bo'lishi kerak")
        c.execute(
            "insert into bids (listing_id,bidder_id,amount) values (%s,%s,%s)",
            (listing_id, bidder_id, amount),
        )
        row = c.execute(
            "update listings set current_price=%s, bids_count=bids_count+1 "
            "where id=%s returning *",
            (amount, listing_id),
        ).fetchone()
    return row


def pending_listings():
    with conn() as c:
        return c.execute(
            "select * from listings where status='pending' order by created_at asc"
        ).fetchall()


def approve(listing_id: int) -> dict:
    with conn() as c, c.transaction():
        row = c.execute(
            """
            update listings
               set status='live', approved_at=now(),
                   ends_at = now() + make_interval(hours => duration_hours)
             where id=%s and status='pending' returning *
            """,
            (listing_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Kutilayotgan ariza topilmadi")
    return row


def reject(listing_id: int) -> dict:
    with conn() as c, c.transaction():
        row = c.execute(
            "update listings set status='rejected' where id=%s and status='pending' returning *",
            (listing_id,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Kutilayotgan ariza topilmadi")
    return row
