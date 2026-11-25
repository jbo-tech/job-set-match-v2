"""Schémas Pydantic — contrats partagés entre plugin, backend et vault."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    ModelWrapValidatorHandler,
    model_validator,
)


# =============================================================================
# Requête entrante depuis le plugin Firefox
# =============================================================================


class AnalyzeRequest(BaseModel):
    """Payload reçu depuis l'extension Firefox."""

    url: HttpUrl
    title: str
    content: str = Field(
        ...,
        max_length=50_000,
        description="Texte extrait de la page (body.innerText)",
    )
    page_html: str | None = Field(
        default=None,
        max_length=3_000_000,
        description="HTML de l'onglet (sans script/iframe) pour rendre le PDF depuis la page de l'utilisateur",
    )
    needs_fetch: bool = Field(
        default=False,
        description="True si l'extension a flag le contenu comme trop court (< 200 chars)",
    )
    refresh: bool = Field(
        default=False,
        description="True pour forcer la ré-analyse (bypass caches URL et entité)",
    )
    force_generation: bool = Field(
        default=False,
        description="True pour produire lettre et outreach même si la porte du modèle est fermée",
    )
    origin: Literal["plugin", "cli"] = Field(
        default="plugin",
        description="Origine du contenu fourni (journal de run) : extension ou mode CLI",
    )


# =============================================================================
# Sous-modèles du résultat ANALYSIS_PROMPT
# =============================================================================


class JobSummary(BaseModel):
    """Section 1 — résumé de l'offre."""

    jobTitle: str = ""
    jobCompany: str = ""
    jobLocation: str = ""
    jobOverview: str = ""
    jobFailureFactors: list[str] = Field(default_factory=list)
    jobPainPointsAnalysis: list[str] = Field(default_factory=list)


class CareerFitAnalysis(BaseModel):
    """Section 2 — alignement avec la trajectoire de carrière."""

    careerAnalysis: list[str] = Field(default_factory=list)
    careerDevelopmentRating: float = 0.0


class ProfileMatchAssessment(BaseModel):
    """Section 3 — adéquation profil/offre."""

    profileMatchAnalysis: list[str] = Field(default_factory=list)
    matchCompatibilityRating: float = 0.0


class CompetitiveProfile(BaseModel):
    """Section 4 — différenciation compétitive."""

    competitiveAnalysis: list[str] = Field(default_factory=list)
    successProbabilityRating: float = 0.0


class ShouldApply(BaseModel):
    """Décision go/no-go."""

    decision: bool = False
    explanation: str = ""
    chanceRating: float = 0.0


class StrategicRecommendations(BaseModel):
    """Section 5 — recommandations stratégiques."""

    shouldApply: ShouldApply = Field(default_factory=ShouldApply)
    keyPointsInJobOffer: list[str] = Field(default_factory=list)
    matchingPointsWithProfile: list[str] = Field(default_factory=list)
    keyWordsToUse: list[str] = Field(default_factory=list)
    preparationSteps: str = ""
    interviewFocusAreas: str = ""


class AnalysisResult(BaseModel):
    """Résultat complet retourné par ANALYSIS_PROMPT (parsé depuis JSON Claude)."""

    jobSummary: JobSummary
    careerFitAnalysis: CareerFitAnalysis
    profileMatchAssessment: ProfileMatchAssessment
    competitiveProfile: CompetitiveProfile
    strategicRecommendations: StrategicRecommendations
    offerContent: str = ""

    @property
    def score_total(self) -> float:
        """Somme des 4 scores principaux (sur 40)."""
        return round(
            self.careerFitAnalysis.careerDevelopmentRating
            + self.profileMatchAssessment.matchCompatibilityRating
            + self.competitiveProfile.successProbabilityRating
            + self.strategicRecommendations.shouldApply.chanceRating,
            1,
        )


# =============================================================================
# Persistance — JSON relu par les générateurs (lot 1)
# =============================================================================


def _unknown_keys(raw: Any, known: Any, path: str = "") -> list[str]:
    """Liste les clés de `raw` absentes de `known` (même forme, parcours récursif)."""
    found: list[str] = []
    if isinstance(raw, dict) and isinstance(known, dict):
        for key, value in raw.items():
            sub = f"{path}.{key}" if path else key
            if key not in known:
                found.append(sub)
            else:
                found.extend(_unknown_keys(value, known[key], sub))
    elif isinstance(raw, list) and isinstance(known, list):
        for i, (value, ref) in enumerate(zip(raw, known)):
            found.extend(_unknown_keys(value, ref, f"{path}[{i}]"))
    return found


class PersistedAnalysis(BaseModel):
    """Analyse persistée à côté du `.analyse.md` (`{slug}.analyse.json`).

    Source de vérité relue par les générateurs : toute clé inconnue est refusée,
    y compris dans `analysis` (voir `_reject_unknown_nested_keys`).
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    slug: str
    url: str
    analyzed_at: date
    prompt_version: str | None = None
    docs_version: str | None = None
    analysis: AnalysisResult
    offer_content: str

    @model_validator(mode="wrap")
    @classmethod
    def _reject_unknown_nested_keys(
        cls, data: Any, handler: ModelWrapValidatorHandler["PersistedAnalysis"]
    ) -> "PersistedAnalysis":
        """Étend `extra="forbid"` aux modèles imbriqués.

        `AnalysisResult` reste permissif (il parse la sortie du LLM, qui peut
        ajouter des clés). Ici, on valide d'abord, puis on cherche dans l'entrée
        brute toute clé que le modèle validé, re-sérialisé, ne contient pas.
        """
        model = handler(data)
        if isinstance(data, dict) and isinstance(data.get("analysis"), dict):
            known = model.analysis.model_dump(mode="json")
            unknown = _unknown_keys(data["analysis"], known, "analysis")
            if unknown:
                raise ValueError(f"Clés inconnues dans l'analyse : {unknown}")
        return model


# =============================================================================
# Outreach — accroche LinkedIn, email, suggestions CV
# =============================================================================


class EmailIntroduction(BaseModel):
    """Email d'introduction structuré."""

    objet: str = ""
    corps: str = ""


class CvSuggestions(BaseModel):
    """Suggestions d'ajustement CV pour une offre spécifique."""

    mots_cles: list[str] = Field(default_factory=list)
    experiences_a_valoriser: list[str] = Field(default_factory=list)
    competences_a_mettre_en_avant: list[str] = Field(default_factory=list)
    ajustements_recommandes: list[str] = Field(default_factory=list)


class OutreachResult(BaseModel):
    """Résultat de la génération d'artefacts d'approche."""

    accroche_linkedin: str = ""
    email_introduction: EmailIntroduction = Field(default_factory=EmailIntroduction)
    suggestions_cv: CvSuggestions = Field(default_factory=CvSuggestions)


# =============================================================================
# Réponse renvoyée à l'extension Firefox
# =============================================================================


class AnalyzeResponse(BaseModel):
    """Réponse synthétique pour le popup du plugin."""

    status: str = Field(..., description="success | deduplicated | not_an_offer | error")
    company: str | None = None
    position: str | None = None
    decision: bool | None = None
    score_total: float | None = None
    chance_rating: float | None = None
    cost_usd: float | None = None
    vault_path: str | None = None
    slug: str | None = None
    letter_generated: bool | None = None
    outreach_generated: bool | None = None
    error: str | None = None


class OfferMetadata(BaseModel):
    """Verdict de la garde « est-ce une offre ? » et métadonnées extraites."""

    model_config = ConfigDict(extra="forbid")

    est_une_offre: bool
    raison: str
    entreprise: str | None = None
    poste: str | None = None
    localisation: str | None = None


class GenerateRequest(BaseModel):
    """Demande de génération des documents pour une offre déjà analysée."""

    model_config = ConfigDict(extra="forbid")

    slug: str = Field(..., min_length=1, description="Slug de l'offre analysée")


class GenerateResponse(BaseModel):
    """Réponse de `POST /generate` (contrat consommé par le plugin Firefox)."""

    model_config = ConfigDict(extra="forbid")

    status: str = Field(..., description="success | error")
    letter_generated: bool = False
    outreach_generated: bool = False
    vault_path: str | None = None
    cost_usd: float | None = None
    error: str | None = None
