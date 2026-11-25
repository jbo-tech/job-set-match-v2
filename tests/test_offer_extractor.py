"""Tests pour OfferExtractor — verdict, contrat JSON, troncature."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from app.llm.protocol import LLMResponse, Usage
from app.services.offer_extractor import (
    MAX_CONTENT_CHARS,
    OfferExtractionError,
    OfferExtractor,
)


def _extractor(text: str, stop_reason: str = "end_turn") -> OfferExtractor:
    client = MagicMock()
    client.provider = "anthropic"
    client.complete = AsyncMock(
        return_value=LLMResponse(
            text=text, usage=Usage(), model="claude-test", stop_reason=stop_reason
        )
    )
    return OfferExtractor(client, prompt="PROMPT")


async def test_extract_parse_un_verdict_valide():
    extractor = _extractor(
        '{"est_une_offre": true, "raison": "poste décrit", "entreprise": "Acme",'
        ' "poste": "Data Engineer", "localisation": null}'
    )

    meta = await extractor.extract("contenu", "https://example.com/1")

    assert meta.est_une_offre is True
    assert meta.entreprise == "Acme"
    assert meta.localisation is None


async def test_extract_tronque_le_contenu_envoye():
    extractor = _extractor('{"est_une_offre": false, "raison": "article"}')

    await extractor.extract("a" * 10_000, "https://example.com/1")

    sent = extractor.client.complete.call_args.kwargs["messages"][0]["content"]
    assert "a" * MAX_CONTENT_CHARS in sent
    assert "a" * (MAX_CONTENT_CHARS + 1) not in sent


@pytest.mark.parametrize(
    "text",
    [
        "pas du json",
        '{"est_une_offre": true}',
        '{"est_une_offre": true, "raison": "x", "cle_inconnue": 1}',
        "",
    ],
)
async def test_extract_rejette_une_reponse_hors_contrat(text):
    with pytest.raises(OfferExtractionError):
        await _extractor(text).extract("contenu", "https://example.com/1")


async def test_extract_signale_une_sortie_coupee():
    with pytest.raises(OfferExtractionError, match="max_tokens"):
        await _extractor('{"est_une', stop_reason="max_tokens").extract("c", "u")
