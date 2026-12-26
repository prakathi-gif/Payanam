import urllib.request

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests use replay and can never reach a real API or spend quota."""
    monkeypatch.setenv("MODE", "replay")
    monkeypatch.setenv("WORLD_LOOKUP", "off")
    monkeypatch.setenv("AERODATABOX_API_KEY", "test-secret-key")

    def blocked(*args, **kwargs):
        raise AssertionError("a test tried to use the network")
    monkeypatch.setattr(urllib.request, "urlopen", blocked)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def rules_only(monkeypatch, tmp_path):
    """No model and no writes to the real data folder, unless a test says so."""
    from payanam.core import world
    from payanam.llm import provider
    monkeypatch.setattr(world, "CACHE", tmp_path / "world")
    monkeypatch.setenv("LLM_PROVIDER", "rules")
    monkeypatch.setenv("PAYANAM_DATA_DIR", str(tmp_path / "app"))
    monkeypatch.setattr(provider, "CACHE", tmp_path / "llm")
    monkeypatch.setattr(provider, "USAGE", tmp_path / "llm_usage.json")
    monkeypatch.setattr(provider, "GROQ_SECONDS_BETWEEN_CALLS", 0)
