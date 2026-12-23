"""Request and response models for the HTTP API."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

from stem_tutor.core.types import Mode, Role, Subject


class HistoryItem(BaseModel):
    role: Role
    content: str = Field(max_length=8000)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    subject: Subject = Subject.CS
    mode: Mode = Mode.EXPLAIN
    history: list[HistoryItem] = Field(
        default_factory=list,
        max_length=50,
        description="Prior turns. Ignored when conversation_id is set (stored history is used).",
    )
    conversation_id: str | None = Field(
        None, description="Save this exchange to a conversation and use its stored history."
    )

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
    route: str = Field(
        description='What answered: "tool:<name>", "llm", "hint:<step>/<total>", '
        '"socratic:<step>/<total>", "refused" or "error".'
    )
    citations: list[CitationOut] = Field(default_factory=list)
    latency_ms: float
    trace_id: str | None = Field(None, description="For GET /v1/traces/{id}, while it is kept.")
    conversation_id: str | None = None
    suggested_subject: Subject | None = Field(
        None, description="Another subject whose tools can answer this question exactly."
    )


# --- System -----------------------------------------------------------------
class LLMStatus(BaseModel):
    provider: str
    ready: bool
    error: str | None
    model: str | None


class IndexStatus(BaseModel):
    chunks: int
    documents: int
    vectors: bool
    docs_dir: str


class HealthResponse(BaseModel):
    ok: bool
    version: str
    llm: LLMStatus
    index: IndexStatus
    tools: int
    code_runner: bool = Field(description="Whether POST /v1/run is enabled.")
    classroom: bool = Field(description="Whether students share this server.")


class ToolInfo(BaseModel):
    name: str
    description: str
    subjects: list[Subject]
    input_schema: dict[str, Any] = Field(description="JSON Schema of the tool's arguments.")


class ToolCallRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


class ToolCallResponse(BaseModel):
    tool: str
    answer: str = Field(description="Markdown, with the working shown.")
    data: dict[str, Any] = Field(description="Machine-readable results.")


class IngestResponse(BaseModel):
    ok: bool
    chunks: int
    docs_dir: str


# --- Conversations ----------------------------------------------------------
class ConversationCreate(BaseModel):
    subject: Subject = Subject.CS
    mode: Mode = Mode.EXPLAIN
    title: str | None = Field(None, max_length=200)


class ConversationUpdate(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    subject: Subject | None = None
    mode: Mode | None = None


class ConversationOut(BaseModel):
    id: str
    title: str
    subject: Subject
    mode: Mode
    created_at: str
    updated_at: str
    message_count: int


class MessageOut(BaseModel):
    id: int
    role: Role
    content: str
    created_at: str
    route: str | None = None
    latency_ms: float | None = None
    citations: list[CitationOut] = Field(default_factory=list)


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]


# --- Documents --------------------------------------------------------------
class DocumentOut(BaseModel):
    name: str
    kind: str
    size_bytes: int
    modified_at: str
    chunks: int
    origin: Literal["upload", "pack"] = Field(description='"pack": a note from a curriculum pack.')
    enabled: bool = Field(description="Whether answers may use this document.")


class DocumentUpdate(BaseModel):
    enabled: bool


class IndexProgressOut(BaseModel):
    active: bool
    stage: Literal["reading", "embedding"] | None = None
    done: int = 0
    total: int = 0
    current: str | None = None


class DocumentsChanged(BaseModel):
    documents: list[DocumentOut]
    chunks: int


# --- Practice and progress ---------------------------------------------------
class SkillOut(BaseModel):
    id: str
    name: str
    subject: Subject
    description: str
    pack: str
    questions: int = Field(description="Written questions; generated skills have unlimited more.")
    generated: bool


class PackOut(BaseModel):
    id: str
    name: str
    version: str
    description: str
    skills: int
    questions: int
    documents: int


class QuizRequest(BaseModel):
    subject: Subject | None = None
    skill_id: str | None = Field(None, description="Omit for a mix of due and weak skills.")
    count: int = Field(5, ge=1, le=20)


class WriteQuizRequest(BaseModel):
    subject: Subject
    topic: str = Field(min_length=2, max_length=200)
    count: int = Field(3, ge=1, le=5)


class QuestionOut(BaseModel):
    """A question as the student sees it: never includes the answer."""

    id: str
    skill_id: str
    kind: Literal["multiple_choice", "numeric", "short_answer"]
    prompt: str
    options: list[str] | None = None
    unit: str | None = None


class QuizOut(BaseModel):
    questions: list[QuestionOut]


class AnswerRequest(BaseModel):
    question_id: str = Field(min_length=1)
    answer: str = Field(max_length=2000)


class SkillProgressOut(BaseModel):
    skill_id: str
    name: str
    subject: Subject
    pack: str
    mastery: float = Field(
        description="Probability the skill is known (Bayesian Knowledge Tracing)."
    )
    attempts: int
    correct: int
    accuracy: float | None
    due: str | None = Field(description="Next review time (FSRS), ISO 8601.")
    status: Literal["new", "learning", "due", "mastered"]
    has_questions: bool


class AnswerOut(BaseModel):
    correct: bool
    score: float
    feedback: str
    expected: str
    explanation: str
    mastery_before: float | None = Field(description="Null for model-written questions.")
    skill: SkillProgressOut | None = Field(description="Null for model-written questions.")


class SuggestionOut(BaseModel):
    skill_id: str | None
    reason: str


class ProgressOut(BaseModel):
    skills: list[SkillProgressOut]
    attempts: int
    correct: int
    accuracy: float | None
    streak_days: int
    due_count: int
    mastered_count: int
    suggestion: SuggestionOut


# --- Classroom --------------------------------------------------------------
class AssignedSkillOut(BaseModel):
    skill_id: str
    name: str
    subject: Subject
    correct: int = Field(description="Different questions right so far, up to the goal.")
    goal: int


class AssignmentOut(BaseModel):
    id: str
    title: str
    due: date | None
    done: bool
    skills: list[AssignedSkillOut]


class TeacherLogin(BaseModel):
    code: str = Field(max_length=100)


class AssignmentCreate(BaseModel):
    title: str = Field(min_length=1, max_length=100)
    skill_ids: list[str] = Field(min_length=1, max_length=50)
    goal: int = Field(3, ge=1, le=20, description="Different questions to get right per skill.")
    due: date | None = None


class ClassSkillOut(BaseModel):
    skill_id: str
    name: str
    subject: Subject
    pack: str
    has_questions: bool
    students: int | None = Field(description="Who tried it. Null: too few to say.")
    mastered: int | None
    mastery: float | None = Field(description="Average over those who tried it.")
    accuracy: float | None


class ClassAssignmentOut(BaseModel):
    id: str
    title: str
    goal: int
    due: date | None
    skills: list[str]
    finished: int | None


class ClassOut(BaseModel):
    students: int = Field(description="Who practised in the last `active_days` days.")
    answers: int | None
    min_group: int = Field(description="Below this many students, numbers are null.")
    active_days: int
    skills: list[ClassSkillOut]
    assignments: list[ClassAssignmentOut]


# --- Models -----------------------------------------------------------------
class ModelOut(BaseModel):
    id: str | None = Field(description="Set for models that can be downloaded.")
    name: str
    filename: str
    description: str
    license: str | None
    size_bytes: int
    min_ram_gb: float | None
    installed: bool
    active: bool
    recommended: bool
    partial_bytes: int = Field(description="Size of an unfinished download that can continue.")


class DownloadOut(BaseModel):
    model_id: str
    status: Literal["downloading", "verifying", "done", "failed", "cancelled"]
    received_bytes: int
    total_bytes: int
    error: str | None


class ModelsOut(BaseModel):
    provider: str
    can_download: bool
    can_switch: bool
    runtime_installed: bool = Field(description="Whether llama-cpp-python is installed.")
    ram_gb: float | None
    models_dir: str
    models: list[ModelOut]
    download: DownloadOut | None


class DownloadRequest(BaseModel):
    id: str


class ActivateRequest(BaseModel):
    filename: str = Field(min_length=1, max_length=255)


class RunRequest(BaseModel):
    code: str = Field(min_length=1, max_length=20_000)
    stdin: str = Field("", max_length=10_000, description="Text the program reads with input().")


class PythonErrorOut(BaseModel):
    type: str
    message: str
    line: int | None


class RunResponse(BaseModel):
    status: Literal["ok", "error", "timeout", "output_limit"]
    stdout: str
    stderr: str
    exit_code: int | None
    duration_ms: float
    truncated: bool = Field(description="Output was cut to the size limit.")
    error: PythonErrorOut | None
    explanation: str | None = Field(description="What probably went wrong, in plain language.")
