import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from fastapi import Depends, Header, HTTPException

import config


def validate_init_data(init_data: str, token: str, max_age: int) -> dict:
    """Telegram Mini App initData imzosini tekshiradi va foydalanuvchini qaytaradi."""
    if not init_data or not token:
        raise ValueError("initData yoki token yo'q")
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received = pairs.pop("hash", None)
    if not received:
        raise ValueError("hash yo'q")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(calc, received):
        raise ValueError("imzo noto'g'ri")
    if time.time() - int(pairs.get("auth_date", "0")) > max_age:
        raise ValueError("initData eskirgan")
    user = json.loads(pairs.get("user", "{}"))
    if not isinstance(user.get("id"), int):
        raise ValueError("foydalanuvchi yo'q")
    return user


def current_user(x_init_data: str = Header(default="")) -> dict:
    try:
        return validate_init_data(x_init_data, config.BOT_TOKEN, config.INIT_DATA_MAX_AGE)
    except Exception:
        raise HTTPException(401, "Telegram orqali qayta kiring")


def admin_user(user: dict = Depends(current_user)) -> dict:
    # Admin faqat serverda tekshiriladi: ID Telegram imzosidan olinadi.
    if not config.ADMIN_ID or user["id"] != config.ADMIN_ID:
        raise HTTPException(403, "Ruxsat yo'q")
    return user
