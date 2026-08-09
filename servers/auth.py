"""Master-admin auth: this is a self-hosted, single-operator instance, so
there's exactly one login (LOGIN_EMAIL/LOGIN_PASSWORD/LOGIN_CODE in .env) —
no user table, no per-organization accounts.

Login issues a short-lived access JWT + a longer-lived refresh JWT, both
set as httpOnly cookies (never exposed to frontend JS). `require_admin` is
the FastAPI dependency every admin route (servers/admin_api.py, and
/voice/admin/connect in servers/twilio_server.py) is gated behind.
"""

from __future__ import annotations

import datetime
import hmac
from typing import Literal

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from config import JWT_SECRET, LOGIN_CODE, LOGIN_EMAIL, LOGIN_PASSWORD, PUBLIC_BASE_URL

ACCESS_TOKEN_TTL = datetime.timedelta(minutes=15)
REFRESH_TOKEN_TTL = datetime.timedelta(days=7)
ACCESS_COOKIE = "access_token"
REFRESH_COOKIE = "refresh_token"
_ADMIN_SUBJECT = "admin"

# Cookies are only marked Secure when we're actually serving over https —
# lets local http dev (no ngrok tunnel yet) still set/read the cookie.
_COOKIE_SECURE = bool(PUBLIC_BASE_URL) and PUBLIC_BASE_URL.startswith("https://")

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _require_jwt_secret() -> str:
    if not JWT_SECRET:
        raise HTTPException(500, "JWT_SECRET is not set in .env")
    return JWT_SECRET


def _make_token(token_type: Literal["access", "refresh"], ttl: datetime.timedelta) -> str:
    now = datetime.datetime.now(datetime.timezone.utc)
    payload = {"sub": _ADMIN_SUBJECT, "type": token_type, "iat": now, "exp": now + ttl}
    return jwt.encode(payload, _require_jwt_secret(), algorithm="HS256")


def _decode_token(token: str, expected_type: Literal["access", "refresh"]) -> dict:
    try:
        payload = jwt.decode(token, _require_jwt_secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Invalid or expired token")
    if payload.get("type") != expected_type or payload.get("sub") != _ADMIN_SUBJECT:
        raise HTTPException(401, "Invalid token")
    return payload


def _set_auth_cookies(response: Response) -> None:
    response.set_cookie(
        ACCESS_COOKIE,
        _make_token("access", ACCESS_TOKEN_TTL),
        max_age=int(ACCESS_TOKEN_TTL.total_seconds()),
        httponly=True,
        secure=_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        REFRESH_COOKIE,
        _make_token("refresh", REFRESH_TOKEN_TTL),
        max_age=int(REFRESH_TOKEN_TTL.total_seconds()),
        httponly=True,
        secure=_COOKIE_SECURE,
        samesite="lax",
        # Scoped to /api/auth so it's never sent on ordinary API calls —
        # only the refresh/logout routes need it.
        path="/api/auth",
    )


def require_admin(request: Request) -> None:
    """FastAPI dependency: 401s unless a valid access-token cookie is present."""
    token = request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise HTTPException(401, "Not authenticated")
    _decode_token(token, "access")


class LoginRequest(BaseModel):
    email: str
    password: str
    code: str


@router.post("/login")
def login(body: LoginRequest, response: Response):
    if not (LOGIN_EMAIL and LOGIN_PASSWORD and LOGIN_CODE):
        raise HTTPException(500, "LOGIN_EMAIL/LOGIN_PASSWORD/LOGIN_CODE are not set in .env")

    # constant-time comparisons — this is the only auth check in the app,
    # worth not leaking timing info on.
    valid = (
        hmac.compare_digest(body.email, LOGIN_EMAIL)
        and hmac.compare_digest(body.password, LOGIN_PASSWORD)
        and hmac.compare_digest(body.code, LOGIN_CODE)
    )
    if not valid:
        raise HTTPException(401, "Invalid email, password, or code")

    _set_auth_cookies(response)
    return {"ok": True}


@router.post("/refresh")
def refresh(request: Request, response: Response):
    token = request.cookies.get(REFRESH_COOKIE)
    if not token:
        raise HTTPException(401, "Not authenticated")
    _decode_token(token, "refresh")
    _set_auth_cookies(response)  # rotate both tokens
    return {"ok": True}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(ACCESS_COOKIE, path="/")
    response.delete_cookie(REFRESH_COOKIE, path="/api/auth")
    return {"ok": True}


@router.get("/me")
def me(_: None = Depends(require_admin)):
    """Lets the frontend check on load whether the current session is still valid."""
    return {"ok": True}
