"""FastAPI application factory."""

from __future__ import annotations

import importlib.util
import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from stem_tutor import __version__
from stem_tutor.api.deps import Services
from stem_tutor.api.routes import router
from stem_tutor.config import Settings, get_settings
from stem_tutor.core.tutor import Tutor
from stem_tutor.learning import BUILTIN_PACKS_DIR, Learning, QuestionBank
from stem_tutor.llm import LLMProvider, create_provider
from stem_tutor.log import configure_logging
from stem_tutor.rag.embeddings import Encoder, SentenceTransformerEncoder
from stem_tutor.rag.hybrid import HybridRetriever
from stem_tutor.storage.conversations import ConversationStore
from stem_tutor.storage.documents import DocumentLibrary
from stem_tutor.storage.learning import LearningStore
from stem_tutor.tools.base import ToolRegistry, default_registry

log = logging.getLogger(__name__)


def build_encoder(settings: Settings) -> Encoder | None:
    if not settings.enable_vector_search:
        return None
    if importlib.util.find_spec("sentence_transformers") is None:
        log.warning("sentence-transformers not installed; using BM25 only. pip install '.[vector]'")
        return None
    return SentenceTransformerEncoder(settings.embedding_model)


def build_tutor(
    settings: Settings,
    llm: LLMProvider | None = None,
    retriever: HybridRetriever | None = None,
    tools: ToolRegistry | None = None,
) -> Tutor:
    """Wire up the tutor. Anything passed in replaces the default (useful for tests)."""
    if retriever is None:
        retriever = HybridRetriever(settings.index_dir, build_encoder(settings))
        retriever.load()
    return Tutor(
        settings=settings,
        llm=llm if llm is not None else create_provider(settings),
        retriever=retriever,
        tools=tools if tools is not None else default_registry(),
    )


def create_app(
    settings: Settings | None = None,
    *,
    llm: LLMProvider | None = None,
    retriever: HybridRetriever | None = None,
    tools: ToolRegistry | None = None,
    preload_model: bool = True,
) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        tutor = build_tutor(settings, llm=llm, retriever=retriever, tools=tools)
        app.state.services = Services(
            tutor=tutor,
            conversations=ConversationStore(settings.db_path),
            library=DocumentLibrary(settings.docs_dir, settings.max_upload_mb * 1024 * 1024),
            learning=Learning(
                QuestionBank.load(BUILTIN_PACKS_DIR, settings.packs_dir),
                LearningStore(settings.db_path),
            ),
        )
        if preload_model:
            # Load in the background so the server answers /health (and tool questions)
            # while a multi-gigabyte model is still being read from disk.
            threading.Thread(target=tutor.llm.load, name="llm-loader", daemon=True).start()
        yield

    app = FastAPI(
        title="Offline STEM Tutor",
        version=__version__,
        description="Local-first AI tutor for Computer Science, Chemistry and Math.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Content-Type"],
    )
    app.include_router(router)
    return app
