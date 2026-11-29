"""MaintTrack - multi-source maintenance data verification and documentation tool."""

from typing import Any

__version__ = "1.0.0"
__all__ = ["__version__", "run_pipeline"]


def __getattr__(name: str) -> Any:
    if name == "run_pipeline":
        from .pipeline import run_pipeline

        return run_pipeline
    raise AttributeError(f"module 'maintrack' has no attribute {name!r}")
