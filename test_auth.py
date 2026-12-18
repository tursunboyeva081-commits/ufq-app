import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest

from auth import validate_init_data

TOKEN = "123456:TEST-TOKEN"


def make(user_id=7945904880, age=0, token=TOKEN, tamper=False):
    fields = {
        "auth_date": str(int(time.time()) - age),
        "user": json.dumps({"id": user_id, "first_name": "Ace"}),
    }
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    fields["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if tamper:
        fields["user"] = json.dumps({"id": 1, "first_name": "Hacker"})
    return urlencode(fields)


def test_valid():
    assert validate_init_data(make(), TOKEN, 86400)["id"] == 7945904880


def test_wrong_token():
    with pytest.raises(ValueError):
        validate_init_data(make(token="999:OTHER"), TOKEN, 86400)


def test_tampered():
    with pytest.raises(ValueError):
        validate_init_data(make(tamper=True), TOKEN, 86400)


def test_expired():
    with pytest.raises(ValueError):
        validate_init_data(make(age=90000), TOKEN, 86400)


def test_empty():
    with pytest.raises(ValueError):
        validate_init_data("", TOKEN, 86400)
