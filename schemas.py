import re

from pydantic import BaseModel, Field, field_validator

import config


MEDIA_URL = re.compile(r"^/api/media/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def normalize_phone(value: str) -> str:
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 9:
        digits = "998" + digits
    if not 9 <= len(digits) <= 15:
        raise ValueError("Telefon raqami noto'g'ri")
    return "+" + digits


class RegisterIn(BaseModel):
    phone: str
    region: str

    @field_validator("phone")
    @classmethod
    def _phone(cls, v):
        return normalize_phone(v)

    @field_validator("region")
    @classmethod
    def _region(cls, v):
        if v not in config.REGIONS:
            raise ValueError("Hudud noto'g'ri")
        return v


class SettingsIn(BaseModel):
    lang: str | None = Field(default=None, pattern="^(uz|ru)$")
    theme: str | None = Field(default=None, pattern="^(light|dark)$")


class ListingIn(BaseModel):
    title: str = Field(min_length=3, max_length=80)
    description: str = Field(default="", max_length=1000)
    start_price: int = Field(ge=1000, le=10**11)
    est_price: int | None = Field(default=None, ge=0, le=10**11)
    duration_hours: int = Field(ge=config.MIN_HOURS, le=config.MAX_HOURS)
    photos: list[str] = Field(min_length=1, max_length=config.MAX_PHOTOS)
    phone: str

    @field_validator("phone")
    @classmethod
    def _phone(cls, v):
        return normalize_phone(v)

    @field_validator("photos")
    @classmethod
    def _photos(cls, v):
        for url in v:
            if not MEDIA_URL.match(url):
                raise ValueError("Rasm havolasi noto'g'ri")
        return v


class BidIn(BaseModel):
    amount: int = Field(gt=0, le=10**11)


class RejectIn(BaseModel):
    reason: str = Field(default="", max_length=200)
