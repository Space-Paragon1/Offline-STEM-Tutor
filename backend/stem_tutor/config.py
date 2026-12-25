"""Typed application settings, read from environment variables.

Every setting can be overridden with an environment variable prefixed with
``STEM_TUTOR_`` (for example ``STEM_TUTOR_LLM_PROVIDER=fake``) or from a ``.env``
file in the working directory.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from stem_tutor.runner.sandbox import RunLimits


def home_dir(package_parent: Path) -> Path:
    """The folder that holds ``models/`` and ``data/``.

    That is ``backend/`` in a source checkout. An installed package must not write next to
    itself: that is ``site-packages``, which is lost with the virtual environment.
    """
    if (package_parent / "pyproject.toml").is_file():
        return package_parent
    return Path.home() / ".stem-tutor"


PACKAGE_DIR = Path(__file__).resolve().parent
HOME_DIR = home_dir(PACKAGE_DIR.parent)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="STEM_TUTOR_",
        env_file=".env",
        extra="ignore",
    )

    # --- Server -------------------------------------------------------------
    host: str = "127.0.0.1"
    port: int = 8123
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    cors_origins: list[str] = Field(
        default_factory=lambda: [
            "http://localhost:1420",
            "http://127.0.0.1:1420",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "tauri://localhost",  # the desktop app on macOS and Linux
            "http://tauri.localhost",  # and on Windows
        ]
    )

    ui_dir: Path | None = Field(
        PACKAGE_DIR / "ui", description="The built web app, served at / when the folder exists."
    )
    classroom: bool = Field(
        False,
        description="Many students on one server: separate chats, and no shared settings.",
    )

    # --- LLM ----------------------------------------------------------------
    llm_provider: Literal["llama_cpp", "ollama", "fake"] = "llama_cpp"
    model_path: Path = HOME_DIR / "models" / "model.gguf"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "phi3:mini"
    fake_token_delay: float = Field(
        0.02, ge=0.0, description="Seconds between tokens for the fake provider (UI demos)."
    )
    n_ctx: int = Field(2048, ge=256)
    n_threads: int | None = Field(None, ge=1, description="Defaults to half the CPU cores.")
    n_batch: int = Field(64, ge=1)
    max_tokens: int = Field(512, ge=1, description="Length limit of an answer.")
    temperature: float = Field(0.2, ge=0.0, le=2.0)
    top_p: float = Field(0.9, gt=0.0, le=1.0)

    # --- Tools --------------------------------------------------------------
    tool_routing: Literal["keywords", "hybrid", "model"] = Field(
        "hybrid",
        description="Who picks a tool: keyword rules, keywords then the model, or the model first.",
    )

    # --- Prompts and tracing ------------------------------------------------
    prompt_version: str = Field("v2", description="Prompt wording; see core/prompts.py.")
    cite_sources: bool = Field(
        True, description="Mark which source a generated sentence matches; see core/citing.py."
    )
    enable_tracing: bool = Field(
        True, description="Keep recent traces in memory for the app's debug panel."
    )

    # --- Retrieval ----------------------------------------------------------
    data_dir: Path = HOME_DIR / "data"
    embedding_model: str = "all-MiniLM-L6-v2"
    enable_vector_search: bool = True
    retrieval_top_k: int = Field(3, ge=1, le=20)
    retrieval_candidates: int = Field(8, ge=1, le=100)
    chunk_size: int = Field(900, ge=100)
    chunk_overlap: int = Field(150, ge=0)
    max_context_chars: int = Field(800, ge=100)

    # --- Conversation -------------------------------------------------------
    history_turns: int = Field(6, ge=0, description="Messages of history kept in the prompt.")
    database_path: Path | None = Field(None, description="Defaults to <data_dir>/tutor.db.")

    # --- Documents ----------------------------------------------------------
    enable_pack_documents: bool = Field(
        True, description="Add the notes that come with curriculum packs to the library."
    )
    max_upload_mb: int = Field(50, ge=1)

    # --- Code runner --------------------------------------------------------
    enable_code_runner: bool = Field(True, description="Allow running Python from the UI and MCP.")
    run_timeout: float = Field(5.0, gt=0, le=60, description="Seconds before a program is stopped.")
    run_memory_mb: int = Field(512, ge=64, description="Memory limit (enforced on Linux).")

    @field_validator("prompt_version")
    @classmethod
    def _known_prompt_version(cls, value: str) -> str:
        from stem_tutor.core.prompts import PROMPT_VERSIONS

        if value not in PROMPT_VERSIONS:
            raise ValueError(f"unknown prompt version; choose from {', '.join(PROMPT_VERSIONS)}")
        return value

    @property
    def run_limits(self) -> RunLimits:
        return RunLimits(timeout_s=self.run_timeout, memory_mb=self.run_memory_mb)

    @property
    def models_dir(self) -> Path:
        """Where downloaded models go: the folder that holds ``model_path``."""
        return self.model_path.parent

    @property
    def model_selection_path(self) -> Path:
        return self.data_dir / "model.json"

    @property
    def docs_dir(self) -> Path:
        return self.data_dir / "docs"

    @property
    def index_dir(self) -> Path:
        return self.data_dir / "index"

    @property
    def packs_dir(self) -> Path:
        """Extra curriculum packs; a pack here overrides a built-in one with the same id."""
        return self.data_dir / "packs"

    @property
    def pack_docs_dir(self) -> Path:
        """Notes that come with curriculum packs, written out so they can be indexed."""
        return self.data_dir / "pack-docs"

    @property
    def db_path(self) -> Path:
        return self.database_path or self.data_dir / "tutor.db"


@lru_cache
def get_settings() -> Settings:
    return Settings()
