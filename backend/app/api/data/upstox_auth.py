import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.engines.data.upstox import auth as upstox_auth

router = APIRouter(prefix="/api/upstox", tags=["upstox-auth"])


@router.get("/login")
def login():
    return RedirectResponse(upstox_auth.build_login_url())


@router.get("/callback", response_class=HTMLResponse)
def callback(code: str, db: Session = Depends(get_db)):
    try:
        payload = upstox_auth.exchange_code_for_token(code)
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502, detail=f"Upstox token exchange failed: {exc.response.text}"
        ) from exc

    token = upstox_auth.save_token(db, payload)
    return (
        f"<html><body style='font-family: sans-serif; padding: 2rem;'>"
        f"<h3>Upstox connected</h3>"
        f"<p>Logged in as {token.user_name or token.email} ({token.broker}). "
        f"Token valid until {token.expires_at.isoformat()}.</p>"
        f"<p>You can close this tab.</p>"
        f"</body></html>"
    )


@router.get("/status")
def status(db: Session = Depends(get_db)):
    token = upstox_auth.get_active_token(db)
    if token is None:
        return {"connected": False}
    return {
        "connected": True,
        "email": token.email,
        "broker": token.broker,
        "user_name": token.user_name,
        "expires_at": token.expires_at,
    }
