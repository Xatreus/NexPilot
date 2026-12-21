"""Repository, planning and model settings API. See jobs for task execution."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from sqlalchemy.exc import SQLAlchemyError

from app.agent import ask, source_for
from app.changes import propose
from app.config import get_settings
from app.conversations import Forget
from app.db import clear_history, owner, recent_inspections, record_inspection
from app.guide import GuideQuestion, GuideReply, guide
from app.models import (
    Answer,
    AskRequest,
    EditRequest,
    EngineeringPlan,
    HealthResponse,
    InspectionRecord,
    PlanRequest,
    Proposal,
    ProviderId,
    RepositoryInspectRequest,
    RepositoryReport,
    SnapshotId,
)
from app.providers import (
    KeyInput,
    ProviderInfo,
    Verification,
    generate,
    provider_info,
    remove_key,
    save_key,
)
from app.repository import clear_chats, github_snapshot, snapshot
from app.services import create_plan

router = APIRouter(prefix="/api/v1")


def log(kind, subject):
    try:
        record_inspection(kind, subject)
    except SQLAlchemyError:
        pass


@router.get("/health")
def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        model_configured=any(item.source != "none" for item in provider_info()),
        github_configured=bool(settings.github_token and owner.get() == "local"),
    )


@router.post("/guide")
async def product_help(request: GuideQuestion) -> GuideReply:
    return await guide(request)


@router.post("/plans")
async def plan_task(request: PlanRequest) -> EngineeringPlan:
    result = await create_plan(request)
    log("plan", request.task)
    return result


@router.post("/repositories/inspect")
async def repository_inspection(request: RepositoryInspectRequest) -> RepositoryReport:
    from app.integrations import github_key

    access = github_key() if request.authenticated else None
    report = (await github_snapshot(str(request.repository_url), request.index, access)).report
    log("repository", report.repository)
    return report


@router.get("/repositories/{key}")
def report(key: SnapshotId) -> RepositoryReport:
    return snapshot(key).report


@router.get("/repositories/{key}/source")
def source(key: SnapshotId, path: str) -> dict[str, str]:
    return {"content": source_for(key, path)}


@router.post("/repositories/{key}/forget", status_code=204)
def forget_questions(key: SnapshotId, request: Forget):
    snapshot(key).chats.forget(request.conversation_id)


@router.post("/ask")
async def question(request: AskRequest) -> Answer:
    result = await ask(request)
    log("question", request.question)
    return result


@router.post("/proposals")
async def preview(request: EditRequest) -> Proposal:
    result = await propose(request)
    log("preview", result.repository + " / " + result.path)
    return result


@router.get("/history")
def inspection_history(limit: Annotated[int, Query(ge=1, le=100)] = 10) -> list[InspectionRecord]:
    try:
        return recent_inspections(limit)
    except SQLAlchemyError as exc:
        raise HTTPException(503, "History is temporarily unavailable.") from exc


@router.delete("/history", status_code=204)
def forget():
    clear_history()
    clear_chats()


@router.get("/settings/providers")
def providers() -> list[ProviderInfo]:
    return provider_info()


@router.post("/settings/providers/{name}", status_code=204)
def store_provider(name: ProviderId, details: KeyInput):
    save_key(name, details)


@router.delete("/settings/providers/{name}", status_code=204)
def delete_provider(name: ProviderId):
    remove_key(name)


@router.post("/settings/providers/{name}/test")
async def verify_provider(name: ProviderId, details: KeyInput | None = None) -> Verification:
    return await generate(name, 'Respond with {"status":"ok"}.', {}, Verification, details)
