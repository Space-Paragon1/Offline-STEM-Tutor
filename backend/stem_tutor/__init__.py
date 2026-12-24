"""Offline STEM Tutor: a local-first AI tutor for Computer Science, Chemistry, Math and
Physics."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("stem-tutor")
except PackageNotFoundError:  # running from a source checkout without install
    __version__ = "0.0.0+local"

__all__ = ["__version__"]
