from html import escape
from secrets import compare_digest, token_urlsafe
from urllib.parse import urlsplit, urlunsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.db.base import get_db
from app.engines.data.upstox import auth as upstox_auth

router = APIRouter(prefix="/api/upstox", tags=["upstox-auth"])


@router.get("/login")
def login(request: Request):
    registered = urlsplit(upstox_auth.settings.upstox_redirect_uri)
    if registered.netloc and request.url.netloc != registered.netloc:
        callback_login = registered.path.removesuffix("/callback") + "/login"
        return RedirectResponse(urlunsplit((registered.scheme, registered.netloc, callback_login, "", "")))
    state = token_urlsafe(32)
    response = RedirectResponse(upstox_auth.build_login_url(state))
    response.set_cookie("tradon_upstox_state", state, max_age=600, httponly=True, samesite="lax")
    return response


@router.get("/callback", response_class=HTMLResponse)
def callback(request: Request, code: str, state: str = "", db: Session = Depends(get_db)):
    expected = request.cookies.get("tradon_upstox_state")
    if not expected or not expected.isascii() or not state.isascii() or not compare_digest(expected, state):
        raise HTTPException(status_code=400, detail="Upstox login session expired or could not be verified.")
    try:
        payload = upstox_auth.exchange_code_for_token(code)
    except httpx.HTTPStatusError as exc:
        raise HTTPException(
            status_code=502, detail="Upstox rejected the token exchange."
        ) from exc
    except (httpx.RequestError, ValueError) as exc:
        raise HTTPException(status_code=502, detail="Upstox token exchange unavailable.") from exc

    token = upstox_auth.save_token(db, payload)
    response = HTMLResponse(
        f"<html><body style='font-family: sans-serif; padding: 2rem;'>"
        f"<h3>Upstox connected</h3>"
        f"<p>Logged in as {escape(token.user_name or token.email or '')} ({escape(token.broker or '')}). "
        f"Token valid until {token.expires_at.isoformat()}.</p>"
        f"<p>You can close this tab.</p>"
        f"</body></html>"
    )
    response.delete_cookie("tradon_upstox_state")
    return response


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
