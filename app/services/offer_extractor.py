"""OfferExtractor — garde « cette page est-elle une offre d'emploi ? ».

Un appel LLM court, sans documents personnels, avant l'analyse : une page qui
n'est pas une offre (article, page d'accueil) arrête le run au lieu de payer
l'analyse, la recherche entreprise et la génération.
"""

import json
import logging

from pydantic import ValidationError

from app.llm.protocol import LLMClient
from app.models import OfferMetadata
from app.services.offer_analyzer import _extract_json
from app.utils.token_logger import log_usage

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTION = (
    "Tu classes des pages web : offre d'emploi ou non. Tu réponds uniquement "
    "par l'objet JSON demandé."
)

# La nature d'une offre se voit dans son début : 6000 caractères suffisent et
# gardent l'appel peu coûteux.
MAX_CONTENT_CHARS = 6000
# Sortie : cinq champs courts.
MAX_OUTPUT_TOKENS = 512


class OfferExtractionError(RuntimeError):
    """Réponse de la garde absente, coupée, non parsable ou hors contrat."""


class OfferExtractor:
    """Décide si une page est une offre et en extrait les métadonnées."""

    def __init__(
        self,
        client: LLMClient,
        *,
        prompt: str = "",
        temperature: float = 0.0,
    ) -> None:
        self.client = client
        self.prompt = prompt
        self.temperature = temperature

    async def extract(self, content: str, url: str) -> OfferMetadata:
        """Envoie le début de la page au LLM et retourne le verdict validé."""
        response = await self.client.complete(
            messages=[
                {
                    "role": "user",
                    "content": (
                        f"URL de la page : {url}\n\n"
                        f"Contenu de la page :\n{content[:MAX_CONTENT_CHARS]}\n\n"
                        f"{self.prompt}"
                    ),
                }
            ],
            system=SYSTEM_INSTRUCTION,
            max_tokens=MAX_OUTPUT_TOKENS,
            temperature=self.temperature,
        )
        log_usage(response.usage, "extraction", response.model, self.client.provider)

        if response.stop_reason == "max_tokens":
            raise OfferExtractionError(
                f"Réponse de la garde coupée par max_tokens ({MAX_OUTPUT_TOKENS})"
            )
        if not response.text:
            raise OfferExtractionError("Réponse de la garde vide")

        try:
            return OfferMetadata.model_validate(_extract_json(response.text))
        except (json.JSONDecodeError, ValidationError, ValueError) as e:
            logger.error(
                "Garde offre : réponse inexploitable : %s\n--- raw ---\n%s",
                e,
                response.text[:1000],
            )
            raise OfferExtractionError(
                f"Réponse de la garde non conforme au contrat : {e}"
            ) from e
