"""Admin API: everything the (not-yet-built) admin frontend needs —
list/create organizations, connect an organization's Twilio number,
create squads/nodes/tools. Every route here requires the master-admin
session (see servers/auth.py); there's no other login in this app.

Mounted onto the same FastAPI app as the Twilio webhook routes (see
servers/twilio_server.py) — one process, one port. Swagger at /docs.
"""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from twilio.rest import Client as TwilioClient

from config import PUBLIC_BASE_URL
from db import session_scope
from repositories import nodes as nodes_repo
from repositories import organizations as organizations_repo
from repositories import squads as squads_repo
from repositories import tools as tools_repo
from servers.auth import require_admin

router = APIRouter(prefix="/api", tags=["admin"], dependencies=[Depends(require_admin)])


def connect_organization_twilio(organization_id: str) -> dict:
    """Points an organization's Twilio number's voice webhook at this
    server, via Twilio's REST API (same mechanism Vapi's dashboard uses
    under the hood — plain Account SID + Auth Token, not OAuth). Run once
    per number whenever PUBLIC_BASE_URL changes (e.g. a new ngrok tunnel).
    """
    if not PUBLIC_BASE_URL:
        raise HTTPException(500, "PUBLIC_BASE_URL is not set in .env")

    with session_scope() as session:
        twilio_config = organizations_repo.get_organization_twilio_config(session, organization_id)
    if not twilio_config or not twilio_config["account_sid"] or not twilio_config["auth_token"]:
        raise HTTPException(404, f"No Twilio credentials on file for organization {organization_id!r}")

    client = TwilioClient(twilio_config["account_sid"], twilio_config["auth_token"])
    matches = client.incoming_phone_numbers.list(phone_number=twilio_config["phone_number"], limit=1)
    if not matches:
        raise HTTPException(404, f"Number {twilio_config['phone_number']} not found on this Twilio account")

    voice_url = f"{PUBLIC_BASE_URL}/voice/call"
    client.incoming_phone_numbers(matches[0].sid).update(voice_url=voice_url, voice_method="POST")
    logger.info(f"{organization_id}: {twilio_config['phone_number']} voice webhook -> {voice_url}")
    return {"organization_id": organization_id, "phone_number": twilio_config["phone_number"], "voice_url": voice_url}


# ---- organizations ----------------------------------------------------


class CreateOrganizationRequest(BaseModel):
    name: str


class SetTwilioCredentialsRequest(BaseModel):
    account_sid: str
    auth_token: str
    phone_number: str


@router.get("/organizations")
def list_organizations():
    with session_scope() as session:
        return organizations_repo.list_organizations(session)


@router.post("/organizations")
def create_organization(body: CreateOrganizationRequest):
    with session_scope() as session:
        return organizations_repo.create_organization(session, body.name)


@router.get("/organizations/{organization_id}")
def get_organization(organization_id: str):
    with session_scope() as session:
        org = organizations_repo.get_organization(session, organization_id)
    if not org:
        raise HTTPException(404, "Organization not found")
    return org


@router.put("/organizations/{organization_id}/twilio")
def set_organization_twilio(organization_id: str, body: SetTwilioCredentialsRequest):
    with session_scope() as session:
        org = organizations_repo.set_organization_twilio_credentials(
            session,
            organization_id,
            account_sid=body.account_sid,
            auth_token=body.auth_token,
            phone_number=body.phone_number,
        )
    if not org:
        raise HTTPException(404, "Organization not found")
    return org


@router.post("/organizations/{organization_id}/twilio/connect")
def connect_organization_twilio_route(organization_id: str):
    return connect_organization_twilio(organization_id)


# ---- squads -------------------------------------------------------------


class CreateSquadRequest(BaseModel):
    type: str
    name: Optional[str] = None


class UpdateSquadRequest(BaseModel):
    type: Optional[str] = None
    name: Optional[str] = None
    is_active: Optional[bool] = None


_ACTIVE_SQUAD_CONFLICT = (
    "An active squad of this type already exists for this organization — "
    "edit it, or deactivate it first."
)


@router.get("/organizations/{organization_id}/squads")
def list_squads(organization_id: str):
    with session_scope() as session:
        return squads_repo.list_squads_for_organization(session, organization_id)


@router.post("/organizations/{organization_id}/squads")
def create_squad(organization_id: str, body: CreateSquadRequest):
    try:
        with session_scope() as session:
            return squads_repo.create_squad(session, organization_id, body.type, body.name)
    except IntegrityError:
        raise HTTPException(409, _ACTIVE_SQUAD_CONFLICT)


@router.put("/organizations/{organization_id}/squads/{squad_id}")
def update_squad(organization_id: str, squad_id: str, body: UpdateSquadRequest):
    try:
        with session_scope() as session:
            squad = squads_repo.update_squad(
                session, squad_id, squad_type=body.type, name=body.name, is_active=body.is_active
            )
    except IntegrityError:
        raise HTTPException(409, _ACTIVE_SQUAD_CONFLICT)
    if not squad:
        raise HTTPException(404, "Squad not found")
    return squad


# ---- squad nodes ----------------------------------------------------------


class CreateNodeVersionRequest(BaseModel):
    node_key: str
    role_message: Optional[str] = None
    task_messages: list[dict]
    functions: list[str] = []
    pre_actions: Optional[list] = None
    post_actions: Optional[list] = None
    context_strategy: Optional[str] = None
    respond_immediately: bool = True
    is_start: bool = False


@router.get("/squads/{squad_id}/nodes")
def list_nodes(squad_id: str):
    with session_scope() as session:
        return nodes_repo.get_latest_nodes_for_squad(session, squad_id)


@router.post("/squads/{squad_id}/nodes")
def create_node_version(squad_id: str, body: CreateNodeVersionRequest):
    node_key = body.node_key
    fields = body.model_dump(exclude={"node_key"})
    with session_scope() as session:
        return nodes_repo.insert_node_version(session, squad_id, node_key, **fields)


# ---- tools ----------------------------------------------------------------


class CreateToolVersionRequest(BaseModel):
    name: str
    description: str
    parameters: dict = {"type": "object", "properties": {}, "required": []}
    handler_kind: str  # 'transition' | 'human_handoff' | 'rest_api'
    target_node_key: Optional[str] = None
    config: Optional[dict] = None


@router.get("/organizations/{organization_id}/tools")
def list_tools(organization_id: str):
    with session_scope() as session:
        return tools_repo.list_latest_tools_for_organization(session, organization_id)


@router.post("/organizations/{organization_id}/tools")
def create_tool_version(organization_id: str, body: CreateToolVersionRequest):
    name = body.name
    fields = body.model_dump(exclude={"name"})
    with session_scope() as session:
        return tools_repo.insert_tool_version(session, organization_id, name, **fields)
