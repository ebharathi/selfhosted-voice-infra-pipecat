"""Verifies servers/auth.py's login/cookie/require_admin flow end-to-end
via FastAPI's TestClient — no live DB needed (organizations list isn't
touched here).

Run: LOGIN_EMAIL=a@b.com LOGIN_PASSWORD=pw LOGIN_CODE=123456 JWT_SECRET=x \
     python tests/test_auth.py
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ.setdefault("LOGIN_EMAIL", "admin@test.com")
os.environ.setdefault("LOGIN_PASSWORD", "test-password")
os.environ.setdefault("LOGIN_CODE", "123456")
os.environ.setdefault("JWT_SECRET", "test-secret-not-for-prod")

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from servers.auth import require_admin
from servers.auth import router as auth_router

app = FastAPI()
app.include_router(auth_router)


@app.get("/protected")
def protected(_: None = Depends(require_admin)):
    return {"ok": True}


def main():
    client = TestClient(app)

    # No session yet.
    assert client.get("/protected").status_code == 401

    # Wrong credentials.
    resp = client.post("/api/auth/login", json={"email": "x", "password": "y", "code": "z"})
    assert resp.status_code == 401, resp.text

    # Right credentials -> cookies set -> protected route works.
    resp = client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "test-password", "code": "123456"},
    )
    assert resp.status_code == 200, resp.text
    assert "access_token" in resp.cookies and "refresh_token" in resp.cookies
    assert client.get("/protected").status_code == 200

    # Logout clears the session.
    assert client.post("/api/auth/logout").status_code == 200
    client.cookies.clear()
    assert client.get("/protected").status_code == 401

    # Refresh needs the refresh cookie, not just the access cookie.
    resp = client.post(
        "/api/auth/login",
        json={"email": "admin@test.com", "password": "test-password", "code": "123456"},
    )
    refresh_cookie = resp.cookies["refresh_token"]
    client.cookies.clear()
    client.cookies.set("refresh_token", refresh_cookie)
    resp = client.post("/api/auth/refresh")
    assert resp.status_code == 200, resp.text
    assert client.get("/protected").status_code == 200

    print("OK: login/logout/refresh gate /protected correctly, wrong creds rejected")


if __name__ == "__main__":
    main()
