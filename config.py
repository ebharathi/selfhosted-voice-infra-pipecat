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
