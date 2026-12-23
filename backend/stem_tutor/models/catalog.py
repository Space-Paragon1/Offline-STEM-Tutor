"""Models the app can download.

Each entry pins one file at one commit, with its size and SHA-256 as published by
Hugging Face, so a download is either exactly this file or rejected. Only
models with a licence that allows any use are listed. Any other GGUF file still
works: put it in the models folder and pick it in the UI.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CatalogModel:
    id: str
    name: str
    description: str
    license: str
    filename: str
    url: str
    size_bytes: int
    sha256: str
    min_ram_gb: float  # total memory of a computer that can run it
    comfortable_ram_gb: float | None = None  # …with room for other apps, if that takes more


def _hugging_face(repo: str, commit: str, filename: str) -> str:
    return f"https://huggingface.co/{repo}/resolve/{commit}/{filename}"


CATALOG: tuple[CatalogModel, ...] = (
    CatalogModel(
        id="qwen2.5-0.5b",
        name="Qwen2.5 0.5B",
        description="Smallest and fastest. Runs on almost anything, but explanations are basic.",
        license="Apache-2.0",
        filename="qwen2.5-0.5b-instruct-q4_k_m.gguf",
        url=_hugging_face(
            "Qwen/Qwen2.5-0.5B-Instruct-GGUF",
            "9217f5db79a29953eb74d5343926648285ec7e67",
            "qwen2.5-0.5b-instruct-q4_k_m.gguf",
        ),
        size_bytes=491_400_032,
        sha256="74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db",
        min_ram_gb=2,
    ),
    CatalogModel(
        id="qwen2.5-1.5b",
        name="Qwen2.5 1.5B",
        description="A good balance for laptops with 4 to 8 GB of memory.",
        license="Apache-2.0",
        filename="qwen2.5-1.5b-instruct-q4_k_m.gguf",
        url=_hugging_face(
            "Qwen/Qwen2.5-1.5B-Instruct-GGUF",
            "91cad51170dc346986eccefdc2dd33a9da36ead9",
            "qwen2.5-1.5b-instruct-q4_k_m.gguf",
        ),
        size_bytes=1_117_320_736,
        sha256="6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e",
        min_ram_gb=4,
    ),
    CatalogModel(
        id="phi-3-mini",
        name="Phi-3 Mini 3.8B",
        description="The largest and slowest. Runs with 8 GB of memory, but 16 GB is better.",
        license="MIT",
        filename="Phi-3-mini-4k-instruct-q4.gguf",
        url=_hugging_face(
            "microsoft/Phi-3-mini-4k-instruct-gguf",
            "a64113399c2f6b8ad3e11c394733a2ddadaa7f33",
            "Phi-3-mini-4k-instruct-q4.gguf",
        ),
        size_bytes=2_393_231_072,
        sha256="8a83c7fb9049a9b2e92266fa7ad04933bb53aa1e85136b7b30f1b8000ff2edef",
        min_ram_gb=8,
        comfortable_ram_gb=12,
    ),
)


def recommend(catalog: tuple[CatalogModel, ...], ram_gb: float | None) -> CatalogModel | None:
    """The largest model this computer runs with memory to spare for other apps."""
    if not catalog:
        return None
    if ram_gb is None:
        return min(catalog, key=lambda m: m.min_ram_gb)
    # Computers report a little less than their nominal memory (7.7 for "8 GB").
    fitting = [m for m in catalog if (m.comfortable_ram_gb or m.min_ram_gb) <= ram_gb * 1.1]
    return max(fitting, key=lambda m: m.min_ram_gb, default=None)
