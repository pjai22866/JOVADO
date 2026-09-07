"""Upstox OAuth2 client: login-URL construction, code-for-token exchange,
and token persistence.

Verified against Upstox's current (2026) developer docs -- login and token
endpoints stay on /v2 even though market-data calls elsewhere use v3:
- authorize: GET https://api.upstox.com/v2/login/authorization/dialog
- token exchange: POST https://api.upstox.com/v2/login/authorization/token
  (application/x-www-form-urlencoded)

Upstox issues no refresh token. Every access_token, regardless of when it
was generated, expires at 3:30 AM IST the following calendar day (a token
minted at 2:30 AM IST expires that same day at 3:30 AM). Re-authentication
is a manual daily browser login -- there is nothing to silently refresh.
"""

from datetime import datetime, time, timedelta
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.models.upstox_token import UpstoxToken

AUTHORIZE_URL = "https://api.upstox.com/v2/login/authorization/dialog"
TOKEN_URL = "https://api.upstox.com/v2/login/authorization/token"

IST = ZoneInfo("Asia/Kolkata")
TOKEN_EXPIRY_TIME_IST = time(3, 30)


def build_login_url(state: str | None = None) -> str:
    params = {
        "client_id": settings.upstox_api_key,
        "redirect_uri": settings.upstox_redirect_uri,
        "response_type": "code",
    }
    if state:
        params["state"] = state
    return f"{AUTHORIZE_URL}?{urlencode(params)}"


def exchange_code_for_token(code: str) -> dict:
    response = httpx.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": settings.upstox_api_key,
            "client_secret": settings.upstox_api_secret,
            "redirect_uri": settings.upstox_redirect_uri,
            "grant_type": "authorization_code",
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=15.0,
    )
    response.raise_for_status()
    return response.json()


def compute_expiry(obtained_at: datetime) -> datetime:
    obtained_ist = obtained_at.astimezone(IST)
    expiry_date = obtained_ist.date()
    if obtained_ist.time() >= TOKEN_EXPIRY_TIME_IST:
        expiry_date += timedelta(days=1)
    return datetime.combine(expiry_date, TOKEN_EXPIRY_TIME_IST, tzinfo=IST)


def save_token(db: Session, payload: dict) -> UpstoxToken:
    obtained_at = datetime.now(tz=IST)
    user_id = payload["user_id"]

    token = db.get(UpstoxToken, user_id)
    if token is None:
        token = UpstoxToken(user_id=user_id)
        db.add(token)

    token.access_token = payload["access_token"]
    token.extended_token = payload.get("extended_token")
    token.email = payload.get("email")
    token.broker = payload.get("broker")
    token.user_name = payload.get("user_name")
    token.exchanges = payload.get("exchanges")
    token.products = payload.get("products")
    token.order_types = payload.get("order_types")
    token.is_active = payload.get("is_active")
    token.obtained_at = obtained_at
    token.expires_at = compute_expiry(obtained_at)

    db.commit()
    db.refresh(token)
    return token


def get_active_token(db: Session) -> UpstoxToken | None:
    token = db.query(UpstoxToken).order_by(UpstoxToken.obtained_at.desc()).first()
    if token is None:
        return None
    if datetime.now(tz=IST) >= token.expires_at.astimezone(IST):
        return None
    return token
