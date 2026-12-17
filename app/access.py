"""Separate, revocable workspaces. Only the operator can issue a production access key."""

import base64
import binascii
import hashlib
import secrets
import uuid

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.db import Access, SessionLocal, owner
from app.repository import SourceError

router = APIRouter(prefix="/api/v1")


class Invite(BaseModel):
    name: str = Field(min_length=2, max_length=48, pattern=r"^[a-zA-Z0-9][a-zA-Z0-9 _.@-]+$")


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def identity(request: Request, settings):
    if not settings.workspace_password:
        if settings.environment == "production":
            return None
        # An unconfigured loopback deployment belongs to its local operator.
        return ("local", "Local workspace")
    auth = request.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        key = auth[7:]
    elif auth.startswith("Basic "):
        try:
            name, key = base64.b64decode(auth[6:], validate=True).decode().split(":", 1)
            if name != "nexpilot":
                return None
        except (ValueError, binascii.Error):
            return None
    else:
        return None
    if secrets.compare_digest(
        key.encode(), settings.workspace_password.get_secret_value().encode()
    ):
        return ("local", "Administrator")
    if not key.startswith("np_"):
        return None
    with SessionLocal() as db:
        member = db.scalar(select(Access).where(Access.digest == digest(key)))
        return (member.uid, member.name) if member else None


def operator():
    if owner.get() != "local":
        raise SourceError("Administrator access required.", 403)


@router.get("/workspace")
def current(request: Request):
    return {
        "id": owner.get(),
        "name": request.state.username,
        "operator": owner.get() == "local",
        "managed": request.state.managed,
        "default_provider": request.state.default_provider,
    }


@router.post("/members")
def invite(details: Invite, request: Request):
    operator()
    if not request.state.managed:
        raise SourceError("Enable authenticated workspaces before inviting users.", 409)
    key = "np_" + secrets.token_urlsafe(32)
    member = Access(name=details.name, uid=uuid.uuid4().hex, digest=digest(key))
    with SessionLocal() as db:
        db.add(member)
        db.commit()
    return {"id": member.uid, "name": member.name, "key": key}


@router.get("/members")
def members():
    operator()
    with SessionLocal() as db:
        return [{"id": entry.uid, "name": entry.name} for entry in db.scalars(select(Access))]


@router.delete("/members/{uid}", status_code=204)
def revoke(uid: str):
    operator()
    with SessionLocal() as db:
        member = db.get(Access, uid)
        if not member:
            raise SourceError("Unknown member.", 404)
        db.delete(member)
        db.commit()
