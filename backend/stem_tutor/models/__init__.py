"""Finding, downloading, checking and switching local language models."""

from stem_tutor.llm.selection import ModelSelection
from stem_tutor.models.catalog import CATALOG, CatalogModel
from stem_tutor.models.manager import DownloadState, ModelError, ModelInfo, ModelManager

__all__ = [
    "CATALOG",
    "CatalogModel",
    "DownloadState",
    "ModelError",
    "ModelInfo",
    "ModelManager",
    "ModelSelection",
]
