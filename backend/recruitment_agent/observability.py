"""Optional metadata-only telemetry for structured model calls."""

import os
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from importlib import import_module
from typing import Literal

Provider = Literal["groq", "gemini"]
_STATUS = {"ok", "failed", "cancelled"}
_SCHEMA_NAMES = {
    "matcher_output",
    "reviewer_output",
    "interview_questions",
    "generated_rubric",
    "recruitment_email_draft",
}
_MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}")


def _opted_in() -> bool:
    return (
        os.getenv("RECRUITAI_LANGFUSE_ENABLED", "").strip().lower() == "true"
        and bool(os.getenv("LANGFUSE_PUBLIC_KEY"))
        and bool(os.getenv("LANGFUSE_SECRET_KEY"))
    )


@contextmanager
def observe_llm_completion(provider: Provider, model: str, schema_name: str) -> Iterator[None]:
    if not _opted_in():
        yield
        return

    started = time.perf_counter()
    status = "cancelled"
    try:
        yield
    except Exception:
        status = "failed"
        raise
    else:
        status = "ok"
    finally:
        elapsed_ms = round((time.perf_counter() - started) * 1000)
        _emit(provider, model, schema_name, status, elapsed_ms)


def _emit(provider: Provider, model: str, schema_name: str, status: str, elapsed_ms: int) -> None:
    # Do not pass request, response, exception, headers, or user IDs to the SDK.
    metadata = {
        "provider": provider if provider in {"groq", "gemini"} else "other",
        "model": model if _MODEL_NAME.fullmatch(model) else "other",
        "schema": schema_name if schema_name in _SCHEMA_NAMES else "other",
        "status": status if status in _STATUS else "failed",
        "duration_ms": elapsed_ms,
    }
    # A missing or broken exporter cannot change the outcome of screening.
    with suppress(Exception):
        sdk = import_module("langfuse")
        observation = sdk.get_client().start_observation(
            name="recruitai.structured_completion", as_type="span", metadata=metadata
        )
        observation.end()
