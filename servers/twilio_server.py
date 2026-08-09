"""Telephony server: a phone call reaches Twilio, which hits this server,
which resolves the organization from the dialed number and runs a
DB-driven pipecat flow for the call's duration.

Run (needs an ngrok tunnel pointed at this server for local dev):
    uvicorn servers.twilio_server:app --port 8765

Routes are namespaced under /voice/ (provider-agnostic — pipecat supports
several telephony providers, not just Twilio; keeps room to add another
without a URL-scheme rename):
    POST /voice/call              — Twilio's voice webhook (TwiML). Twilio
        can't carry our auth cookie, so this stays unauthenticated by
        necessity — it only ever returns TwiML, never data.
    WS   /voice/ws                — Twilio Media Stream (the actual audio). Same.
    POST /voice/admin/connect/{organization_id} — points that organization's
        Twilio number's voice webhook at this server, via Twilio's REST API
        (same mechanism Vapi's dashboard uses under the hood — plain
        Account SID + Auth Token, not OAuth). Requires admin auth.

Admin API (auth + organizations/squads/tools CRUD) lives in servers/auth.py
and servers/admin_api.py, mounted onto this same app under /api/ — see
those modules for the full route list and Swagger at /docs.
"""

import datetime
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from loguru import logger

from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.flows import FlowManager
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.serializers.twilio import TwilioFrameSerializer
from pipecat.services.openai.llm import OpenAILLMService
from pipecat.services.openai.stt import OpenAISTTService
from pipecat.services.openai.tts import OpenAITTSService
from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport
from pipecat.workers.runner import WorkerRunner

from config import ADMIN_UI_ORIGIN, PUBLIC_BASE_URL
from db import session_scope
from flows import reports as reports_module
from flows.builder import build_flow
from flows.usage import UsageTracker
from repositories import nodes as nodes_repo
from repositories import organizations as organizations_repo
from repositories import squads as squads_repo
from repositories import tools as tools_repo
from repositories import usage as usage_repo
from servers.admin_api import connect_organization_twilio
from servers.admin_api import router as admin_router
from servers.auth import require_admin
from servers.auth import router as auth_router

load_dotenv(override=True)

logger.remove(0)
logger.add(sys.stderr, level="DEBUG")

app = FastAPI(title="pipecat-voice admin API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"] + ([ADMIN_UI_ORIGIN] if ADMIN_UI_ORIGIN else []),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(auth_router)
app.include_router(admin_router)


@app.post("/voice/call")
async def incoming_call(request: Request):
    """Twilio's voice webhook — looks up the organization by the dialed
    number, tells Twilio to open a Media Stream to /voice/ws, and passes
    the resolved organization_id along as a Stream <Parameter> (this
    request and the /voice/ws connection are separate; Twilio's
    customParameters is how state crosses between them)."""
    form = await request.form()
    to_number = form.get("To")

    with session_scope() as session:
        organization_id = organizations_repo.get_organization_id_by_phone_number(session, to_number)
    if not organization_id:
        logger.warning(f"No organization found for To={to_number!r}")
        raise HTTPException(404, f"No organization configured for {to_number}")

    ws_url = f"{PUBLIC_BASE_URL.replace('https://', 'wss://').replace('http://', 'ws://')}/voice/ws"
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Connect>
    <Stream url="{ws_url}">
      <Parameter name="organization_id" value="{organization_id}" />
      <Parameter name="squad_type" value="inbound" />
    </Stream>
  </Connect>
</Response>"""
    return HTMLResponse(content=twiml, media_type="application/xml")


def _load_flow(organization_id: str, squad_type: str):
    with session_scope() as session:
        squad = squads_repo.get_active_squad(session, organization_id, squad_type)
        if not squad:
            raise RuntimeError(f"No active {squad_type!r} squad for organization {organization_id}")
        node_rows = nodes_repo.get_latest_nodes_for_squad(session, squad["id"])
        tool_names = sorted({name for n in node_rows for name in n.get("functions", [])})
        tool_rows = tools_repo.get_latest_tools_by_names(session, organization_id, tool_names)
    return build_flow(node_rows, tool_rows)


@app.websocket("/voice/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()

    # Twilio sends a "connected" event then a "start" event (streamSid,
    # callSid, and our customParameters from /voice/call) before any audio.
    messages = websocket.iter_text()
    await messages.__anext__()  # "connected"
    start_data = json.loads(await messages.__anext__())  # "start"
    stream_sid = start_data["start"]["streamSid"]
    call_sid = start_data["start"]["callSid"]
    custom_params = start_data["start"].get("customParameters", {})
    organization_id = custom_params["organization_id"]
    squad_type = custom_params.get("squad_type", "inbound")
    started_at = datetime.datetime.now(datetime.timezone.utc)
    logger.info(f"Twilio call connected: call_sid={call_sid} organization_id={organization_id}")

    with session_scope() as session:
        twilio_config = organizations_repo.get_organization_twilio_config(session, organization_id)

    serializer = TwilioFrameSerializer(
        stream_sid=stream_sid,
        call_sid=call_sid,
        account_sid=twilio_config["account_sid"],
        auth_token=twilio_config["auth_token"],
    )

    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            serializer=serializer,
        ),
    )

    stt = OpenAISTTService(api_key=os.environ["OPENAI_API_KEY"])
    tts = OpenAITTSService(api_key=os.environ["OPENAI_API_KEY"], voice="nova")
    llm = OpenAILLMService(
        api_key=os.environ["OPENAI_API_KEY"],
        settings=OpenAILLMService.Settings(model="gpt-4o-mini"),
    )

    context = LLMContext()
    context_aggregator = LLMContextAggregatorPair(
        context,
        user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer()),
    )

    pipeline = Pipeline(
        [
            transport.input(),
            stt,
            context_aggregator.user(),
            llm,
            tts,
            transport.output(),
            context_aggregator.assistant(),
        ]
    )

    usage_tracker = UsageTracker()
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(enable_metrics=True, enable_usage_metrics=True),
        observers=[usage_tracker],
    )

    flow_manager = FlowManager(
        worker=worker,
        llm=llm,
        context_aggregator=context_aggregator,
        transport=transport,
    )
    # Custom tool handlers (e.g. transfer_to_human) need call-specific
    # context FlowManager itself doesn't carry — call_sid + this
    # organization's Twilio credentials, to call Twilio's REST API directly.
    # See flows/handlers.py's make_transfer_to_human_handler.
    flow_manager.call_context = {
        "call_sid": call_sid,
        "account_sid": twilio_config["account_sid"],
        "auth_token": twilio_config["auth_token"],
    }
    initial_node, _ = _load_flow(organization_id, squad_type)
    await flow_manager.initialize(initial_node)

    runner = WorkerRunner()
    await runner.add_workers(worker)
    ended_reason = "completed"
    try:
        await runner.run()
    except Exception:
        ended_reason = "error"
        raise
    finally:
        report = reports_module.build_report(
            call_sid=call_sid,
            organization_id=organization_id,
            started_at=started_at,
            ended_reason=ended_reason,
            messages=context.get_messages(truncate_large_values=True),
        )
        reports_module.send_report(report)

        with session_scope() as session:
            usage_repo.insert_call_usage(
                session, call_sid=call_sid, organization_id=organization_id, **usage_tracker.totals()
            )


@app.post("/voice/admin/connect/{organization_id}")
async def connect_twilio(organization_id: str, _: None = Depends(require_admin)):
    """Kept for scripted/local use; servers/admin_api.py exposes the same
    operation under /api/organizations/{id}/twilio/connect for the UI."""
    return connect_organization_twilio(organization_id)
