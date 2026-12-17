"""Request and response models for the HTTP API."""

from __future__ import annotations

from pydantic import BaseModel, Field

from stem_tutor.core.types import Mode, Role, Subject


class HistoryItem(BaseModel):
    role: Role
    content: str = Field(max_length=8000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    subject: Subject = Subject.CS
    mode: Mode = Mode.EXPLAIN
    history: list[HistoryItem] = Field(default_factory=list, max_length=50)

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"question": "What is the molar mass of Ca(OH)2?", "subject": "chem"},
                {"question": "Explain recursion", "subject": "cs", "mode": "socratic"},
            ]
        }
    }


class CitationOut(BaseModel):
    source: str
    page: int
    chunk_id: str
    snippet: str
    score: float


class AskResponse(BaseModel):
    answer: str
    route: str = Field(description='What answered: "tool:<name>", "llm", or "error".')
    citations: list[CitationOut] = Field(default_factory=list)
    latency_ms: float


class LLMStatus(BaseModel):
    provider: str
    ready: bool
    error: str | None
    model_path: str | None


class IndexStatus(BaseModel):
    chunks: int
    vectors: bool
    docs_dir: str


class HealthResponse(BaseModel):
    ok: bool
    version: str
    llm: LLMStatus
    index: IndexStatus
    tools: int


class ToolInfo(BaseModel):
    name: str
    description: str
    subjects: list[Subject]


class IngestResponse(BaseModel):
    ok: bool
    chunks: int
    docs_dir: str
