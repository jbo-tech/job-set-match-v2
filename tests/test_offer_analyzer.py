"""Tests d'OfferAnalyzer — extraction JSON et garde de troncature.

Le module n'avait aucun test propre : il n'était exercé qu'à travers
`test_pipeline.py`, où l'analyseur est justement remplacé par un double. La
troncature observée le 2026-10-19 sur une offre réelle est passée par ce trou.
"""

import json

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.llm.protocol import LLMResponse, Usage
from app.services.offer_analyzer import AnalysisError, OfferAnalyzer, _extract_json

_VALID_JSON = json.dumps(
    {
        "jobSummary": {
            "jobTitle": "Chef de projet Data",
            "jobCompany": "Acme",
            "jobLocation": "Paris",
            "jobOverview": "Pilotage d'une plateforme data.",
        },
        "careerFitAnalysis": {"careerDevelopmentRating": 8},
        "profileMatchAssessment": {"matchCompatibilityRating": 7},
        "competitiveProfile": {"successProbabilityRating": 6},
        "strategicRecommendations": {
            "shouldApply": {"decision": True, "chanceRating": 7},
        },
    }
)


def _doc_loader() -> MagicMock:
    loader = MagicMock()
    loader.build_system_blocks.return_value = [{"type": "text", "text": "SYSTEM"}]
    loader.build_system_text.return_value = "SYSTEM"
    return loader


def _client() -> MagicMock:
    client = MagicMock()
    client.model_id = "deepseek-test"
    client.provider = "openrouter"
    client.complete = AsyncMock()
    return client


def _response(
    text: str, *, stop_reason: str = "end_turn", out: int = 200
) -> LLMResponse:
    return LLMResponse(
        text=text,
        usage=Usage(input_tokens=100, output_tokens=out),
        model="deepseek-test",
        stop_reason=stop_reason,
    )


def _analyzer(response: LLMResponse, *, max_tokens: int = 8192) -> OfferAnalyzer:
    client = _client()
    client.complete.return_value = response
    return OfferAnalyzer(client, _doc_loader(), prompt="P", max_tokens=max_tokens)


async def test_analyze_parses_valid_json():
    analyzer = _analyzer(_response(_VALID_JSON))

    result = await analyzer.analyze("Contenu de l'offre", "https://example.com/1")

    assert result.jobSummary.jobCompany == "Acme"
    assert result.strategicRecommendations.shouldApply.chanceRating == 7


async def test_analyze_names_the_truncation_instead_of_a_json_error():
    """Constat du 2026-10-19 : out == max_tokens, JSON coupé.

    Sans cette garde, l'échec se présentait comme
    `Expecting ',' delimiter: line 93 column 4`, ce qui désigne une position
    arbitraire du texte au lieu de la cause.
    """
    tronque = '{"jobSummary": {"jobTitle": "Chef de Projet Data expérimenté F/H"'
    analyzer = _analyzer(
        _response(tronque, stop_reason="max_tokens", out=8192), max_tokens=8192
    )

    with pytest.raises(AnalysisError) as excinfo:
        await analyzer.analyze("Offre verbeuse", "https://example.com/2")

    message = str(excinfo.value)
    assert "max_tokens" in message
    assert "8192" in message
    # Le diagnostic ne doit pas parler de syntaxe JSON.
    assert "delimiter" not in message


async def test_analyze_still_reports_a_real_json_error():
    """Une réponse complète mais mal formée reste une erreur de parsing."""
    analyzer = _analyzer(_response('{"jobSummary": oops}'))

    with pytest.raises(AnalysisError, match="non parsable"):
        await analyzer.analyze("Offre", "https://example.com/3")


async def test_analyze_names_the_truncation_when_no_text_was_emitted():
    analyzer = _analyzer(_response("", stop_reason="max_tokens", out=8192))

    with pytest.raises(AnalysisError, match="max_tokens") as excinfo:
        await analyzer.analyze("Offre", "https://example.com/5")
    assert "vide" not in str(excinfo.value)


async def test_analyze_rejects_an_empty_response():
    analyzer = _analyzer(_response(""))

    with pytest.raises(AnalysisError, match="vide"):
        await analyzer.analyze("Offre", "https://example.com/4")


def test_extract_json_direct():
    assert _extract_json('{"a": 1}') == {"a": 1}


def test_extract_json_from_markdown_fence():
    assert _extract_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_extract_json_from_surrounding_prose():
    assert _extract_json('Voici le résultat :\n{"a": 1}\nFin.') == {"a": 1}


def test_extract_json_without_any_object():
    with pytest.raises(ValueError, match="Aucun JSON"):
        _extract_json("pas de json ici")
