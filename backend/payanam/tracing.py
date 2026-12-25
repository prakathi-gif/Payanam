"""Optional Langfuse tracing. Does nothing unless both keys are in .env."""
import os
import re
from contextlib import contextmanager
from functools import lru_cache

from .config import setting


@lru_cache
def _client():
    public, secret = setting("LANGFUSE_PUBLIC_KEY"), setting("LANGFUSE_SECRET_KEY")
    if not (public and secret):
        return None
    from langfuse import Langfuse
    return Langfuse(public_key=public, secret_key=secret,
                    base_url=setting("LANGFUSE_BASE_URL", "https://cloud.langfuse.com"))


def mask(text: str) -> str:
    """Hide e-mail addresses and phone numbers before anything leaves the machine."""
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "[email]", text)
    return re.sub(r"\+?\d[\d -]{8,}\d", "[number]", text)


class _Nothing:
    def update(self, **_):
        pass


@contextmanager
def observe(name: str, kind: str = "span", **details):
    """Trace one step. A tracing problem must never break a trip."""
    client = None if os.environ.get("PYTEST_CURRENT_TEST") else _client()
    if client is None:
        yield _Nothing()
        return
    with client.start_as_current_observation(as_type=kind, name=name, **details) as span:
        yield span


def flush() -> None:
    if _client.cache_info().currsize and _client():
        _client().flush()
