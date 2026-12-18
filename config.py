import os

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = int(os.environ.get("ADMIN_ID") or 0)
DATABASE_URL = os.environ.get("DATABASE_URL", "")

INIT_DATA_MAX_AGE = 24 * 3600  # Telegram imzosi 24 soatdan keyin eskirgan hisoblanadi
MIN_HOURS = 4
MAX_HOURS = 48
MIN_STEP = 50_000  # so'm
MAX_PHOTOS = 5

# 12 viloyat + Qoraqalpog'iston. Kerak bo'lsa shu ro'yxatni o'zgartiring.
REGIONS = [
    "Andijon", "Buxoro", "Farg'ona", "Jizzax", "Xorazm", "Namangan",
    "Navoiy", "Qashqadaryo", "Samarqand", "Sirdaryo", "Surxondaryo",
    "Toshkent", "Qoraqalpog'iston",
]

