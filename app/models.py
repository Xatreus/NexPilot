"""Contracts shared by the web workspace and the terminal."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, model_validator

from app.conversations import ConversationId

VERSION = "1.0.1"
ProviderId = Literal["gemini", "groq", "zai", "nvidia", "cloudflare", "openrouter"]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
SnapshotId = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    service: str = "NexPilot"
    version: str = VERSION
    model_configured: bool = False
    github_configured: bool = False


class SourceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    snapshot_id: SnapshotId | None = None
    repository_url: HttpUrl | None = None

    @model_validator(mode="after")
    def one_source(self):
        if self.snapshot_id and self.repository_url:
            raise ValueError("Select a snapshot or a GitHub URL.")
        return self


class PlanRequest(SourceRequest):
    task: str = Field(min_length=8, max_length=4000)
    context: str | None = Field(default=None, max_length=8000)
    use_model: bool = False
    provider: ProviderId = "openrouter"


class PlanStep(BaseModel):
    title: Text
    details: Text
    category: Literal["inspect", "design", "implement", "test", "deliver", "operate"]


class Citation(BaseModel):
    path: str
    start: int
    end: int
    excerpt: str
    url: str | None = None


class EngineeringPlan(BaseModel):
    title: Text
    summary: Text
    assumptions: list[Text] = Field(default_factory=list, max_length=12)
    steps: list[PlanStep] = Field(min_length=1, max_length=15)
    risks: list[Text] = Field(min_length=1, max_length=12)
    acceptance_criteria: list[Text] = Field(min_length=1, max_length=15)
    generated_by: Literal["deterministic"] | ProviderId = "deterministic"
    repository: str | None = None
    sources: list[Citation] = Field(default_factory=list)
    warning: str | None = None


class RepositoryInspectRequest(BaseModel):
    repository_url: HttpUrl
    authenticated: bool = False
    index: bool = True


class RepositoryFinding(BaseModel):
    category: str
    status: Literal["present", "missing", "unknown"]
    evidence: str
    paths: list[str]
    recommendation: str


class WorkflowRun(BaseModel):
    name: str
    number: int
    status: str
    commit: str
    url: str
    created_at: datetime
    failures: list[str] = Field(default_factory=list)


class RepositoryReport(BaseModel):
    snapshot_id: str
    private: bool = False
    authenticated: bool = False
    repository: str
    url: str | None
    description: str | None = None
    default_branch: str | None = None
    revision: str
    stars: int = 0
    language: str | None = None
    languages: dict[str, int]
    file_count: int
    file_map: dict[str, list[str]]
    indexed_files: list[str]
    findings: list[RepositoryFinding]
    runs: list[WorkflowRun]
    inspected_at: datetime
    limitations: list[str] = Field(default_factory=list)


class AskRequest(BaseModel):
    remember: bool = False
    conversation_id: ConversationId | None = None
    model_config = ConfigDict(str_strip_whitespace=True)
    snapshot_id: SnapshotId
    question: str = Field(min_length=3, max_length=1000)
    use_model: bool = False
    provider: ProviderId = "openrouter"


class Answer(BaseModel):
    conversation_id: ConversationId | None = None
    answer: str
    sources: list[Citation]
    generated_by: Literal["local"] | ProviderId = "local"
    warning: str | None = None


class EditRequest(BaseModel):
    snapshot_id: SnapshotId
    path: str = Field(min_length=1, max_length=300)
    # An editor submits a full proposed file. The model returns a single exact edit.
    content: str | None = Field(default=None, max_length=80000)
    instruction: Text | None = None
    provider: ProviderId = "openrouter"

    @model_validator(mode="after")
    def one_edit(self):
        if (self.content is None) == (self.instruction is None):
            raise ValueError("Provide file content or a model instruction.")
        return self


class Proposal(BaseModel):
    repository: str
    revision: str
    path: str
    before_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    content: str = Field(max_length=80000)
    diff: str = Field(max_length=200000)


class InspectionRecord(BaseModel):
    id: int
    kind: str
    subject: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)
