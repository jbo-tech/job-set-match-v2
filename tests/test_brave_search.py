"""Tests pour brave_web_search (mock httpx) et l'espacement des appels."""

import asyncio

import httpx
import pytest

from app.services import brave_search
from app.services.brave_search import BraveSearchError, brave_web_search


@pytest.fixture(autouse=True)
def _reset_rate_limiter_state():
    """Réinitialise l'horodatage module entre chaque test.

    Sans ça, l'ordre d'exécution des tests deviendrait significatif : un test
    précédent laisserait un horodatage récent qui ferait attendre le suivant.
    """
    brave_search._last_call_monotonic = None
    yield
    brave_search._last_call_monotonic = None


class _FakeClock:
    """Horloge monotone contrôlable manuellement par les tests."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = start

    def monotonic(self) -> float:
        return self.now

    def advance(self, delta: float) -> None:
        self.now += delta


@pytest.fixture
def fake_clock(monkeypatch):
    clock = _FakeClock()
    monkeypatch.setattr(brave_search.time, "monotonic", clock.monotonic)
    return clock


@pytest.fixture
def sleep_calls(monkeypatch, fake_clock):
    """Remplace asyncio.sleep : n'attend jamais réellement, avance l'horloge factice.

    Un vrai `sleep(0)` est conservé pour forcer un point de suspension réel et
    permettre l'entrelacement des tâches dans le test de concurrence.
    """
    calls: list[float] = []
    real_sleep = asyncio.sleep

    async def fake_sleep(duration: float) -> None:
        calls.append(duration)
        fake_clock.advance(duration)
        await real_sleep(0)

    monkeypatch.setattr(asyncio, "sleep", fake_sleep)
    return calls


class _MockResponse:
    def __init__(self, status_code: int = 200, json_data: dict | None = None) -> None:
        self.status_code = status_code
        self._json = json_data or {}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                "error",
                request=httpx.Request("GET", "https://x"),
                response=self,  # type: ignore[arg-type]
            )

    def json(self) -> dict:
        return self._json


class _MockAsyncClient:
    def __init__(
        self, response: _MockResponse | None = None, raise_exc: Exception | None = None
    ):
        self._response = response
        self._raise = raise_exc

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def get(self, *args, **kwargs):
        if self._raise:
            raise self._raise
        return self._response


async def test_brave_search_formats_results(monkeypatch):
    payload = {
        "web": {
            "results": [
                {
                    "title": "Acme Corp",
                    "description": "Leader du widget",
                    "url": "https://acme.example",
                },
                {
                    "title": "Acme Jobs",
                    "description": "Carrières chez Acme",
                    "url": "https://acme.example/jobs",
                },
            ]
        }
    }
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: _MockAsyncClient(_MockResponse(200, payload)),
    )

    result = await brave_web_search("acme corp", api_key="fake-key")

    assert "Acme Corp" in result
    assert "Leader du widget" in result
    assert "https://acme.example" in result
    assert "Acme Jobs" in result


async def test_brave_search_no_results(monkeypatch):
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: _MockAsyncClient(_MockResponse(200, {"web": {"results": []}})),
    )
    result = await brave_web_search("inexistant", api_key="fake-key")
    assert result == "(aucun résultat)"


async def test_brave_search_missing_api_key():
    with pytest.raises(BraveSearchError, match="non configurée"):
        await brave_web_search("test", api_key="")


async def test_brave_search_http_error(monkeypatch):
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: _MockAsyncClient(raise_exc=httpx.ConnectError("boom")),
    )
    with pytest.raises(BraveSearchError, match="HTTP error"):
        await brave_web_search("test", api_key="fake-key")


async def test_brave_search_respects_count(monkeypatch):
    payload = {
        "web": {
            "results": [
                {"title": f"R{i}", "description": f"D{i}", "url": f"https://x/{i}"}
                for i in range(10)
            ]
        }
    }
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda *a, **kw: _MockAsyncClient(_MockResponse(200, payload)),
    )
    result = await brave_web_search("test", api_key="fake-key", count=3)
    # 3 lignes attendues
    assert result.count("\n") == 2


async def test_rate_limiter_spaces_successive_calls(fake_clock, sleep_calls):
    await brave_search._wait_for_rate_limit()
    assert sleep_calls == []

    fake_clock.advance(0.2)  # deuxième appel quasi immédiat après le premier
    await brave_search._wait_for_rate_limit()

    assert len(sleep_calls) == 1
    assert sleep_calls[0] == pytest.approx(brave_search.MIN_INTERVAL_S - 0.2)


async def test_rate_limiter_first_call_never_waits(fake_clock, sleep_calls):
    fake_clock.advance(
        10_000_000.0
    )  # horloge très en avance, mais pas d'appel précédent
    await brave_search._wait_for_rate_limit()
    assert sleep_calls == []


async def test_rate_limiter_spaces_concurrent_calls(fake_clock, sleep_calls):
    await (
        brave_search._wait_for_rate_limit()
    )  # établit un premier horodatage, sans attente
    assert sleep_calls == []

    await asyncio.gather(
        brave_search._wait_for_rate_limit(),
        brave_search._wait_for_rate_limit(),
    )

    assert len(sleep_calls) == 2
    assert all(
        delay == pytest.approx(brave_search.MIN_INTERVAL_S) for delay in sleep_calls
    )


class _SequencedClient(_MockAsyncClient):
    """Client simulé qui rejoue une suite de réponses et compte les appels."""

    def __init__(self, responses: list[_MockResponse], calls: list[str]) -> None:
        super().__init__()
        self._responses = responses
        self._calls = calls

    async def get(self, *args, **kwargs):
        self._calls.append(kwargs["params"]["q"])
        return self._responses[len(self._calls) - 1]


def _patch_sequence(monkeypatch, responses: list[_MockResponse]) -> list[str]:
    calls: list[str] = []
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda *a, **kw: _SequencedClient(responses, calls)
    )
    return calls


async def test_brave_search_retries_once_on_429(monkeypatch, sleep_calls):
    payload = {"web": {"results": [{"title": "T", "description": "D", "url": "u"}]}}
    calls = _patch_sequence(
        monkeypatch, [_MockResponse(429), _MockResponse(200, payload)]
    )

    result = await brave_web_search("acme", api_key="fake-key")

    assert result == "- T — D (u)"
    assert len(calls) == 2
    # L'attente de la nouvelle tentative passe par le limiteur partagé.
    assert sleep_calls == [pytest.approx(brave_search.MIN_INTERVAL_S)]


async def test_brave_search_gives_up_after_two_429(monkeypatch, sleep_calls):
    calls = _patch_sequence(monkeypatch, [_MockResponse(429), _MockResponse(429)])

    with pytest.raises(BraveSearchError, match="HTTP error"):
        await brave_web_search("acme", api_key="fake-key")

    assert len(calls) == 2


async def test_brave_search_does_not_retry_on_500(monkeypatch, sleep_calls):
    calls = _patch_sequence(monkeypatch, [_MockResponse(500), _MockResponse(200)])

    with pytest.raises(BraveSearchError, match="HTTP error"):
        await brave_web_search("acme", api_key="fake-key")

    assert len(calls) == 1
    assert sleep_calls == []


def test_rate_limit_lock_survives_a_second_event_loop():
    """Deux boucles successives dans un même processus ne doivent pas échouer."""

    async def use_lock() -> None:
        async with brave_search._get_rate_limit_lock():
            await asyncio.sleep(0)

    asyncio.run(use_lock())
    asyncio.run(use_lock())
