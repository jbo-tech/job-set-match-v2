"""Tests pour CompanyAnalyzer (mock LLMClient + brave_search + doc_loader)."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.llm.protocol import LLMResponse, ToolCall, Usage
from app.services import company_analyzer as ca_module
from app.services.company_analyzer import CompanyAnalyzer

DEFAULT_STATS = {
    "company_iterations": 0,
    "company_searches": [],
    "company_forced_final": False,
    "company_empty_results": 0,
    "company_search_errors": 0,
}


@pytest.fixture(autouse=True)
def _stub_log_usage(monkeypatch):
    monkeypatch.setattr(ca_module, "log_usage", lambda *a, **kw: 0.0)


def _doc_loader() -> MagicMock:
    loader = MagicMock()
    loader.build_system_blocks.return_value = [{"type": "text", "text": "system"}]
    loader.build_system_text.return_value = "system"
    return loader


def _client() -> MagicMock:
    client = MagicMock()
    client.model_id = "claude-test"
    client.complete = AsyncMock()
    client.complete_with_tools = AsyncMock()
    client.format_assistant_message = MagicMock(
        return_value={"role": "assistant", "content": []}
    )
    client.format_tool_results = MagicMock(
        return_value=[{"role": "user", "content": []}]
    )
    return client


def _text_response(text: str) -> LLMResponse:
    return LLMResponse(
        text=text,
        usage=Usage(input_tokens=10, output_tokens=20),
        model="claude-test",
        stop_reason="end_turn",
    )


def _tool_response(query: str, tool_id: str = "tool_1") -> LLMResponse:
    return LLMResponse(
        text="",
        tool_calls=[
            ToolCall(id=tool_id, name="brave_search", arguments={"query": query})
        ],
        usage=Usage(input_tokens=10, output_tokens=20),
        model="claude-test",
        stop_reason="tool_use",
    )


async def test_returns_none_if_company_empty():
    c = _client()
    analyzer = CompanyAnalyzer(c, _doc_loader(), brave_api_key="brave-fake")

    report, stats = await analyzer.analyze("")
    assert report is None
    assert stats == DEFAULT_STATS

    report, stats = await analyzer.analyze("   ")
    assert report is None
    assert stats == DEFAULT_STATS
    c.complete_with_tools.assert_not_called()


async def test_returns_none_if_brave_key_missing():
    c = _client()
    analyzer = CompanyAnalyzer(c, _doc_loader(), brave_api_key="")

    report, stats = await analyzer.analyze("Acme")

    assert report is None
    assert stats == DEFAULT_STATS
    c.complete_with_tools.assert_not_called()


async def test_immediate_text_response():
    c = _client()
    c.complete_with_tools.return_value = _text_response(
        "# Rapport Acme\nContenu markdown."
    )

    analyzer = CompanyAnalyzer(c, _doc_loader(), brave_api_key="brave-fake")
    report, stats = await analyzer.analyze("Acme")

    assert report is not None
    assert "Rapport Acme" in report
    assert c.complete_with_tools.await_count == 1
    assert stats["company_iterations"] == 1
    assert stats["company_searches"] == []
    assert stats["company_forced_final"] is False
    assert stats["company_empty_results"] == 0


async def test_tool_use_loop(monkeypatch):
    brave_mock = AsyncMock(return_value="- Acme — Leader (https://acme.example)")
    monkeypatch.setattr(ca_module, "brave_web_search", brave_mock)

    c = _client()
    c.complete_with_tools.side_effect = [
        _tool_response("Acme entreprise"),
        _text_response("# Rapport final"),
    ]

    analyzer = CompanyAnalyzer(c, _doc_loader(), brave_api_key="brave-fake")
    report, stats = await analyzer.analyze("Acme")

    assert report == "# Rapport final"
    assert brave_mock.await_count == 1
    assert c.complete_with_tools.await_count == 2
    # Convergence en 2 tours : c'est précisément ce que ces champs doivent montrer.
    assert stats["company_iterations"] == 2
    assert stats["company_searches"] == ["Acme entreprise"]
    assert stats["company_forced_final"] is False
    assert stats["company_empty_results"] == 0


async def test_brave_error_passes_error_back(monkeypatch):
    from app.services.brave_search import BraveSearchError

    brave_mock = AsyncMock(side_effect=BraveSearchError("offline"))
    monkeypatch.setattr(ca_module, "brave_web_search", brave_mock)

    c = _client()
    c.complete_with_tools.side_effect = [
        _tool_response("Acme"),
        _text_response("Rapport partiel"),
    ]

    analyzer = CompanyAnalyzer(c, _doc_loader(), brave_api_key="brave-fake")
    report, stats = await analyzer.analyze("Acme")

    assert report == "Rapport partiel"
    assert stats["company_searches"] == ["Acme"]
    # Une panne Brave n'est pas une recherche sans résultat.
    assert stats["company_empty_results"] == 0
    assert stats["company_search_errors"] == 1


async def test_empty_brave_result_counted(monkeypatch):
    brave_mock = AsyncMock(return_value="(aucun résultat)")
    monkeypatch.setattr(ca_module, "brave_web_search", brave_mock)

    c = _client()
    c.complete_with_tools.side_effect = [
        _tool_response("Acme obscure"),
        _text_response("Rapport"),
    ]

    analyzer = CompanyAnalyzer(c, _doc_loader(), brave_api_key="brave-fake")
    _, stats = await analyzer.analyze("Acme")

    assert stats["company_empty_results"] == 1
    assert stats["company_searches"] == ["Acme obscure"]


async def test_max_iterations_forces_final_report(monkeypatch):
    brave_mock = AsyncMock(return_value="- result")
    monkeypatch.setattr(ca_module, "brave_web_search", brave_mock)

    c = _client()
    c.complete_with_tools.side_effect = [
        _tool_response("query")
    ] * ca_module.MAX_TOOL_ITERATIONS
    c.complete.return_value = _text_response("Rapport forcé")

    analyzer = CompanyAnalyzer(c, _doc_loader(), brave_api_key="brave-fake")
    report, stats = await analyzer.analyze("Acme")

    assert report == "Rapport forcé"
    assert c.complete_with_tools.await_count == ca_module.MAX_TOOL_ITERATIONS
    assert c.complete.await_count == 1
    # Saturation : les 5 itérations sont consommées et le forçage est tracé.
    assert stats["company_iterations"] == ca_module.MAX_TOOL_ITERATIONS
    assert stats["company_forced_final"] is True
    assert len(stats["company_searches"]) == ca_module.MAX_TOOL_ITERATIONS


async def test_exception_returns_none():
    c = _client()
    c.complete_with_tools.side_effect = RuntimeError("API down")

    analyzer = CompanyAnalyzer(c, _doc_loader(), brave_api_key="brave-fake")
    report, stats = await analyzer.analyze("Acme")

    assert report is None
    # L'échec est survenu pendant la 1ère itération : elle a bien été consommée.
    assert stats["company_iterations"] == 1


async def test_exception_after_forced_final_keeps_saturation_stats(monkeypatch):
    """Un échec qui a consommé les 5 itérations doit le montrer, pas repartir à 0."""
    brave_mock = AsyncMock(return_value="- result")
    monkeypatch.setattr(ca_module, "brave_web_search", brave_mock)

    c = _client()
    c.complete_with_tools.side_effect = [
        _tool_response("query")
    ] * ca_module.MAX_TOOL_ITERATIONS
    c.complete.side_effect = RuntimeError("API down pendant le forçage")

    analyzer = CompanyAnalyzer(c, _doc_loader(), brave_api_key="brave-fake")
    report, stats = await analyzer.analyze("Acme")

    assert report is None
    assert stats["company_iterations"] == ca_module.MAX_TOOL_ITERATIONS
    assert stats["company_forced_final"] is True


async def test_job_context_appears_when_provided():
    c = _client()
    c.complete_with_tools.return_value = _text_response("# Rapport Acme")

    analyzer = CompanyAnalyzer(c, _doc_loader(), brave_api_key="brave-fake")
    await analyzer.analyze(
        "Acme",
        job_title="Responsable projets digitaux",
        job_location="Lyon",
        offer_url="https://example.com/offre/1",
    )

    message = c.complete_with_tools.call_args.kwargs["messages"][0]["content"]
    assert "Responsable projets digitaux" in message
    assert "Lyon" in message
    assert "https://example.com/offre/1" in message


async def test_job_context_absent_leaves_no_orphan_label():
    c = _client()
    c.complete_with_tools.return_value = _text_response("# Rapport Acme")

    analyzer = CompanyAnalyzer(c, _doc_loader(), brave_api_key="brave-fake")
    await analyzer.analyze("Acme")

    message = c.complete_with_tools.call_args.kwargs["messages"][0]["content"]
    assert "Poste visé" not in message
    assert "Lieu :" not in message
    assert "Offre :" not in message
    # Pas de ligne vide laissée par un champ absent.
    assert "\n\n\n" not in message


async def test_system_blocks_passed():
    c = _client()
    c.complete_with_tools.return_value = _text_response("# Rapport")

    loader = _doc_loader()
    analyzer = CompanyAnalyzer(c, loader, brave_api_key="brave-fake")
    await analyzer.analyze("Acme")

    loader.build_system_blocks.assert_called_once()
    loader.build_system_text.assert_called_once()
    call_kwargs = c.complete_with_tools.call_args.kwargs
    assert call_kwargs["system_blocks"] == [{"type": "text", "text": "system"}]
    assert call_kwargs["system"] == "system"
