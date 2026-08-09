"""Env var access. Loads .env once, everything else reads from here."""

import os

from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

# Symmetric key for decrypting organization.twilio_auth_token_enc (pgcrypto,
# pgp_sym_decrypt) — see repositories/secrets.py.
SECRETS_ENCRYPTION_KEY = os.getenv("SECRETS_ENCRYPTION_KEY")

# Public HTTPS base URL for this server (ngrok locally, a real domain once
# hosted) — Twilio's webhooks and our own websocket URL are both derived
# from this. See servers/twilio_server.py.
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL")

# Where end-of-call reports get POSTed — one constant for the whole
# deployment, not per-organization. If unset, reports are just logged, not
# sent. See flows/reports.py.
CALL_REPORT_URL = os.getenv("CALL_REPORT_URL")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

# Single master-admin login (this is a self-hosted, single-operator
# instance — no per-organization user accounts). See servers/auth.py.
LOGIN_EMAIL = os.getenv("LOGIN_EMAIL")
LOGIN_PASSWORD = os.getenv("LOGIN_PASSWORD")
LOGIN_CODE = os.getenv("LOGIN_CODE")

# Signs access/refresh JWTs — any long random string, e.g. `openssl rand -hex 32`.
JWT_SECRET = os.getenv("JWT_SECRET")

# Origin the admin frontend (frontend/) is served from, for CORS — needed
# because cookies won't flow cross-origin without it. Local Vite dev
# server (http://localhost:5173) is always allowed; set this for a real
# deployment.
ADMIN_UI_ORIGIN = os.getenv("ADMIN_UI_ORIGIN")
