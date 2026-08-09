# pipecat-voice — self-hosted Vapi alternative

A standalone, self-hosted voice AI phone system built on
[pipecat](https://github.com/pipecat-ai/pipecat): a real phone call reaches
Twilio, which hits this server, which resolves the organization from the
dialed number and runs a **database-driven conversation flow** (prompts,
tools, and handoffs — Vapi calls this a "squad") for the call's duration.

Extracted from a working proof-of-concept (real inbound Twilio call, proven
live, DB-driven squads, transfer-to-human, end-of-call reporting) into a
clean, generic template — no dependency on any other app's schema, own
`organization` tenant table, own `public` Postgres schema.

## Architecture

```
[caller] → Twilio → POST /voice/call (organization resolved from dialed number, returns TwiML)
                  → WS /voice/ws (the actual call audio, Media Stream)
                       → transport.input() → STT → FlowManager-managed LLM context → TTS → transport.output()
                  → [caller]
```

A phone call reaches Twilio, which POSTs to `/voice/call` — we look up the
organization by the dialed number (`To`) and return TwiML telling Twilio to
open a WebSocket to `/voice/ws`, passing the resolved `organization_id`
along as a Stream `<Parameter>`. That WebSocket is where the actual audio
flows: pipecat's `websocket` transport + `TwilioFrameSerializer` decode/
encode Twilio's audio format, feeding a real-time STT → LLM → TTS pipeline.

## Structure

```
pipecat-voice/
├── servers/twilio_server.py — FastAPI + WebSocket server. Routes under /voice/:
│                                 POST /voice/call    — Twilio's TwiML webhook
│                                 WS   /voice/ws      — the actual call audio
│                                 POST /voice/admin/connect/{organization_id}
│                                   — points that org's Twilio number's webhook
│                                     at this server via Twilio's REST API
│                                     (no console clicking; same mechanism
│                                     Vapi's dashboard uses under the hood —
│                                     plain Account SID + Auth Token, not OAuth)
├── db/, models/, repositories/  — DB layer (own `public` Postgres schema,
│                                   nothing external)
├── alembic/, alembic.ini         — migrations
├── flows/
│   ├── builder.py      — DB rows -> pipecat NodeConfig objects
│   ├── handlers.py     — generic zero-code handler for handoff-only tools,
│   │                      plus transfer_to_human (redirects the live call
│   │                      to a real phone number via Twilio's REST API)
│   ├── reports.py       — end-of-call report (own schema)
│   └── configs/         — JSON source of truth (git-tracked), see "Flows" below
├── scripts/sync_flows.py — loads flows/configs/ JSON into the DB
├── tests/test_flow_builder.py — flows/builder.py output vs what FlowManager expects
├── requirements.txt, Dockerfile, .dockerignore
└── .env.example
```

## Database

Four tables, all in this project's own `public` schema — bring your own
`organization`-equivalent data, or use this table as-is:

| Table | Purpose | Key columns |
|---|---|---|
| `organization` | Tenant — one phone number, one Twilio account. | `id`, `name`, `twilio_phone_number`, `twilio_account_id`, `twilio_auth_token_enc` (pgcrypto-encrypted) |
| `squad` | Squad identity — which org, which type (e.g. inbound/outbound, free text not enum). **Not versioned.** | `id`, `organization_id`, `type`, `name`, `is_active` |
| `squad_node` | One version of one node in a squad's handoff graph. **Append-only versioned** — an edit is a new row, never `UPDATE`. | `id`, `squad_id`, `node_key`, `version`, `role_message`, `task_messages` (jsonb), `functions` (jsonb array of tool names), `context_strategy` |
| `tool` | One version of one tool, shared across an org's squads. Same append-only versioning. | `id`, `organization_id`, `name`, `version`, `description`, `parameters` (jsonb, LLM-facing schema), `handler_kind` (`'transition'`\|`'human_handoff'`\|`'rest_api'`), `target_node_key`, `config` (jsonb, handler-internal, NOT shown to the LLM) |
| `call_usage` | Cost log — one row per call, written at hangup. Not versioned. | `id`, `call_sid`, `organization_id`, `stt_audio_seconds`, `tts_characters`, `llm_prompt_tokens`, `llm_completion_tokens`, `cost_usd` |

"Current" version of a node/tool = highest `version` for that name, fetched
via a Postgres `DISTINCT ON` query — never mutated in place. Full history
always available.

## Flows (squads, prompts, tools, handoffs)

Prompts/tools/handoffs are authored as **JSON files in git**
(`flows/configs/<org-slug>/`), not edited directly in the DB — git is the
review/history layer (PR review before anything goes live), `scripts/
sync_flows.py` loads them into the DB for fast runtime lookup. Idempotent:
unchanged files are a no-op, an edit inserts exactly one new version.

**A handoff is just a tool call.** There's no separate "handoff" mechanism —
when the LLM decides to move the conversation elsewhere, it calls a
function like `go_to_booking`. Three `handler_kind`s exist, all resolved
generically (by kind, not by tool name — a tool named anything can use any
kind, zero code changes needed):

- **`'transition'`** — a pure handoff, no external call at all. One generic
  handler in `flows/handlers.py` reads `target_node_key` and swaps the
  conversation to that node. In the admin UI these aren't created via the
  Tools page — dragging a connection between two nodes on a squad's diagram
  creates (or re-versions) the transition tool and attaches it to the
  source node automatically.
- **`'human_handoff'`** — redirects the *live* call away from this
  pipeline entirely, via Twilio's REST API
  (`calls(call_sid).update(twiml='<Dial>...')`), to `tool.config.transfer_number`.
  No Twilio credentials needed for the destination number itself, it's
  just a phone number; Twilio dials out to it using the credentials of the
  account already handling the call. Needs call-specific context
  (`call_sid` + that org's Twilio credentials) a node-swap handler
  doesn't — stashed on `flow_manager.call_context` by
  `servers/twilio_server.py` right after constructing `FlowManager`. Once
  Twilio redirects the call, it closes our Media Stream, which ends the
  pipeline — the end-of-call report fires the same as a normal hangup, no
  special-casing needed.
- **`'rest_api'`** — calls an external HTTP API with the LLM's
  function-call arguments as the JSON body (or query params for
  GET/DELETE). `tool.config`: `{"url", "method", "headers", "auth":
  {"type": "none"|"basic"|"bearer"|"api_key", ...}}` — this is the generic
  "do real work" tool; most integrations (check availability, book
  something, look up an order) need nothing but a `tool` row, no Python.
  Runs off the event loop (`asyncio.to_thread`) since `requests` is
  blocking and this happens mid-call.

Both `'human_handoff'` and `'rest_api'` stay on the current node (no
`target_node_key`) — only `'transition'` moves the conversation.

## Admin API (auth + org/squad/tool CRUD)

This is a self-hosted, single-operator instance — one master-admin login,
no per-organization user accounts. `LOGIN_EMAIL`/`LOGIN_PASSWORD`/
`LOGIN_CODE` (a static 6-digit code, not TOTP) in `.env` are the only
credentials; `POST /api/auth/login` checks them and sets two httpOnly
cookies — a 15-minute access token and a 7-day refresh token (`JWT_SECRET`
in `.env` signs both). `POST /api/auth/refresh` rotates both from the
refresh cookie; `POST /api/auth/logout` clears them. Every other `/api/*`
route (`servers/admin_api.py`) requires a valid access-token cookie via
the `require_admin` FastAPI dependency — that's also now required on
`/voice/admin/connect/{organization_id}`.

`/api/organizations` (list/create), `/api/organizations/{id}/twilio` (set
credentials) + `/api/organizations/{id}/twilio/connect` (point the
webhook — same operation as `/voice/admin/connect`), `/api/organizations/
{id}/squads`, `/api/squads/{id}/nodes`, `/api/organizations/{id}/tools`
cover what the admin frontend needs to list orgs and create
squads/nodes/tools. Full request/response shapes: `/docs` (Swagger,
built into FastAPI, no extra work).

## Admin UI (`frontend/`)

A React + Vite SPA, independent of the backend (its own `package.json`,
talks to `/api/*` over `fetch` with `credentials: 'include'` for the
cookie session). CORS is locked to `http://localhost:5173` plus
`ADMIN_UI_ORIGIN` (`.env`) for a real deployment.

```bash
cd frontend
npm install
cp .env.example .env   # VITE_API_BASE_URL, defaults to http://localhost:8765
npm run dev             # -> http://localhost:5173
```

Sidebar-based, real routes (`react-router-dom`, not view-state toggling):
organizations list at `/`, then per-organization `/organizations/:id/{squads,tools,twilio}`.
The squads section is a visual node/edge editor (`@xyflow/react`) —
clicking a node loads it into an editable side panel (Save only appears
once something's actually changed); **dragging a connection between two
nodes creates a `'transition'` tool** (prompts for the reason, which
becomes the tool's LLM-facing `description`) instead of using a form.
`'human_handoff'`/`'rest_api'` tools are created on the Tools page.

## Cost tracking

`flows/usage.py`'s `UsageTracker` is attached to every call's pipeline as
an observer — it reads the same `MetricsFrame`s pipecat's own
`enable_usage_metrics=True` already produces (STT seconds, TTS characters,
LLM prompt/completion tokens), prices them against a `PRICING` dict of
OpenAI list rates, and `servers/twilio_server.py` writes one `call_usage`
row per call at hangup. `PRICING` is hardcoded to the models this repo
uses by default (`gpt-4o-mini`, `gpt-4o-transcribe`, `gpt-4o-mini-tts`) —
update it if you change models or rates drift.

## End-of-call reports

`flows/reports.py` builds a report after every call (whether it ends
normally or crashes) — `call_sid`, `organization_id`, timestamps, duration,
`ended_reason`, and the full message transcript, including every tool call
and result (handoffs included — they're just tool calls). One global
`CALL_REPORT_URL` (not per-organization) — if unset, the report is logged,
not sent; if set, it's POSTed there as JSON. Deliberately a custom, simple
shape — not trying to match any other platform's webhook schema, since
those tend to carry provider-specific concepts that don't map cleanly here.

## Local setup

Postgres-specific (schema, `DISTINCT ON` queries, pgcrypto) — SQLite would
mean forking the queries, so local dev uses a real disposable Postgres in
Docker instead.

```bash
uv venv --python 3.12 .venv && source .venv/bin/activate
uv pip install -r requirements.txt python-dotenv
cp .env.example .env   # add OPENAI_API_KEY, LOGIN_EMAIL/LOGIN_PASSWORD/LOGIN_CODE, JWT_SECRET

docker run -d --name pipecat-pg -e POSTGRES_PASSWORD=pipecat_dev \
  -e POSTGRES_DB=pipecat -p 5434:5432 postgres:17

# in .env: DATABASE_URL=postgresql+psycopg://postgres:pipecat_dev@localhost:5434/pipecat
#          SECRETS_ENCRYPTION_KEY=<any value, used to encrypt/decrypt twilio_auth_token_enc>
#          JWT_SECRET=<openssl rand -hex 32>
#          LOGIN_EMAIL / LOGIN_PASSWORD / LOGIN_CODE=<pick your own admin login>

alembic upgrade head   # creates organization/squad/squad_node/tool

# seed one organization
docker exec -i pipecat-pg psql -U postgres -d pipecat << 'EOF'
INSERT INTO organization (name, twilio_phone_number, twilio_account_id, twilio_auth_token_enc)
VALUES ('My Org', '<Twilio number, E.164>', '<Twilio Account SID>',
    pgp_sym_encrypt('<Twilio Auth Token>', '<same value as SECRETS_ENCRYPTION_KEY>'))
RETURNING id;
EOF
# put the returned id into flows/configs/organizations.json's "example-org" value

python scripts/sync_flows.py   # loads flows/configs/ JSON into the DB
```

**Run the server + expose it to Twilio:**

```bash
uvicorn servers.twilio_server:app --port 8765   # terminal 1
ngrok http 8765                                  # terminal 2 — copy the https URL
```

Set `PUBLIC_BASE_URL=https://<ngrok-domain>` in `.env`, restart the server,
then point the Twilio number at it (no Twilio console needed):

```bash
curl -X POST http://127.0.0.1:8765/voice/admin/connect/<organization_id>
```

Call the Twilio number from a real phone — the server log shows the whole
pipeline live (organization lookup, `FlowManager` node transitions, real
LLM/TTS turns).

## Docker

```bash
docker build -t pipecat-server .
docker run --rm --env-file .env pipecat-server alembic upgrade head   # migrations are manual, not automatic on start
docker run -d -p 8765:8765 --env-file .env pipecat-server
```

## Scaling

Each live phone call = one running pipeline (an asyncio task holding open
STT/LLM/TTS connections for the call's duration). The STT/LLM/TTS work
happens on the provider's servers (OpenAI/Deepgram/etc.), not locally — the
box just streams audio to/from them and runs the tiny Silero VAD
(sub-millisecond, no GPU). Since each call is mostly waiting on network
I/O, one modest box should handle many concurrent calls fine — the more
likely ceiling is provider-side rate limits (concurrent connection caps on
OpenAI/Deepgram/Twilio accounts), not the box itself. Horizontal scaling
(multiple instances behind a load balancer) only becomes relevant past
that ceiling.

## Not built yet

- `/voice/call` and `/voice/ws` stay unauthenticated by necessity (Twilio
  can't carry our cookie) — everything else (`/api/*`, `/voice/admin/
  connect`) requires the master-admin login now.
- `frontend/` — a React + Vite admin SPA — covers organizations, squads
  (visual node/edge editor), tools, and Twilio connect. See "Admin API"
  above and `frontend/`'s own structure.
- Multiple organizations/squad-types tested only with one dummy org so far.
- Deepgram/Cartesia (lower-latency STT/TTS) — currently OpenAI-only.
