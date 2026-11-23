"""OutreachGenerator — génère accroche LinkedIn, email intro, suggestions CV.

Pattern identique à CoverLetterGenerator : system prompt + docs perso +
offre + analyse JSON dans le message user. Retourne un OutreachResult structuré.
"""

import json
import logging
import re
from typing import Any

from app.llm.protocol import LLMClient
from app.models import AnalysisResult, OutreachResult
from app.services.document_loader import DocumentLoader
from app.utils.token_logger import log_usage

logger = logging.getLogger(__name__)

SYSTEM_INSTRUCTION = (
    "Tu es un expert en stratégie de candidature. Tu produis des artefacts "
    "d'approche (LinkedIn, email, suggestions CV) en français, en suivant "
    "strictement le format JSON demandé."
)


class OutreachError(RuntimeError):
    """Erreur de génération outreach (API LLM, parsing JSON...)."""


class OutreachGenerator:
    """Génère les artefacts d'approche à partir d'une analyse + offre."""

    def __init__(
        self,
        client: LLMClient,
        doc_loader: DocumentLoader,
        *,
        prompt: str = "",
        max_tokens: int = 4096,
        temperature: float = 0.5,
    ) -> None:
        self.client = client
        self.doc_loader = doc_loader
        self.prompt = prompt
        self.max_tokens = max_tokens
        self.temperature = temperature

    async def generate(self, analysis: AnalysisResult, offer_content: str, company_report: str | None = None) -> OutreachResult:
        """Produit les artefacts d'approche."""
        analysis_json = json.dumps(
            analysis.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
        )

        # La fiche va dans le message user : le préfixe système est partagé et mis en cache.
        company_section = f"## Fiche entreprise\n\n{company_report}\n\n" if company_report else ""

        user_message = (
            f"## Offre d'emploi\n\n{offer_content}\n\n"
            f"## Analyse structurée de l'offre\n\n"
            f"```json\n{analysis_json}\n```\n\n"
            f"{company_section}"
            f"## Instructions\n\n{self.prompt}"
        )

        response = await self.client.complete(
            messages=[{"role": "user", "content": user_message}],
            system=self.doc_loader.build_system_text(SYSTEM_INSTRUCTION),
            system_blocks=self.doc_loader.build_system_blocks(SYSTEM_INSTRUCTION),
            max_tokens=self.max_tokens,
            temperature=self.temperature,
        )

        log_usage(response.usage, "outreach", response.model, self.client.provider)

        # Même raison que dans offer_analyzer : un JSON coupé par la limite de
        # jetons doit se nommer, pas se déguiser en erreur de syntaxe.
        if response.stop_reason == "max_tokens":
            raise OutreachError(
                f"Réponse coupée par max_tokens ({self.max_tokens}) : "
                f"{response.usage.output_tokens} jetons produits, JSON incomplet. "
                "Relever `llm.max_tokens_outreach` dans config.yaml."
            )

        if not response.text:
            raise OutreachError("Réponse LLM vide pour l'outreach")

        try:
            data = _extract_json(response.text)
            return OutreachResult.model_validate(data)
        except (json.JSONDecodeError, ValueError) as e:
            logger.error(
                "Échec parsing JSON outreach : %s\n--- raw ---\n%s",
                e,
                _error_excerpt(response.text, e),
            )
            raise OutreachError(f"Réponse outreach non parsable : {e}") from e


def _extract_json(text: str) -> dict[str, Any]:
    """Extrait le premier objet JSON valide du texte."""
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fence:
        candidate = fence.group(1)
    else:
        start = text.find("{")
        end = text.rfind("}")
        if not (start >= 0 and end > start):
            raise ValueError("Aucun JSON trouvé dans la réponse outreach")
        candidate = text[start : end + 1]

    try:
        return json.loads(candidate)
    except json.JSONDecodeError as e:
        # Dernier recours : virgules traînantes (sortie complète mais non conforme)
        repaired = _strip_trailing_commas(candidate)
        if repaired == candidate:
            raise
        try:
            data = json.loads(repaired)
        except json.JSONDecodeError:
            raise e from None
        logger.warning("Réponse outreach réparée (virgule traînante supprimée)")
        return data


def _strip_trailing_commas(text: str) -> str:
    """Supprime les virgules suivies seulement d'espaces puis de } ou ].

    Scanner conscient des chaînes : le contenu des chaînes JSON (y compris
    les échappements \\" et \\\\) n'est jamais modifié.
    """
    out: list[str] = []
    in_string = False
    escaped = False
    for i, ch in enumerate(text):
        if in_string:
            out.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == ",":
            rest = text[i + 1 :].lstrip()
            if rest[:1] in ("}", "]"):
                continue
        out.append(ch)
    return "".join(out)


def _error_excerpt(text: str, error: Exception, radius: int = 300) -> str:
    """Extrait de la réponse brute centré sur la position de l'erreur JSON."""
    pos = getattr(error, "pos", None)
    if not isinstance(pos, int):
        return text[:1000]
    window = text[max(0, pos - radius) : pos + radius]
    return f"[position {pos} sur {len(text)} caractères]\n{window}"
