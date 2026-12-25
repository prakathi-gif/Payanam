import urllib.request

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests use replay and can never reach a real API or spend quota."""
    monkeypatch.setenv("MODE", "replay")
    monkeypatch.setenv("AVIATIONSTACK_API_KEY", "test-secret-key")

    def blocked(*args, **kwargs):
        raise AssertionError("a test tried to use the network")
    monkeypatch.setattr(urllib.request, "urlopen", blocked)


@pytest.fixture
def anyio_backend():
    return "asyncio"
