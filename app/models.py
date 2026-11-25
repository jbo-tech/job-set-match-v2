"""Schémas Pydantic — contrats partagés entre plugin, backend et vault."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    AfterValidator,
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
# Dossier de candidature (schémas v2) — voir docs/proposition-structure.md §6, §9
# =============================================================================


def _check_uuid(value: str) -> str:
    """Refuse une chaîne qui n'est pas un UUID (la chaîne d'origine est conservée)."""
    UUID(value)
    return value


UUIDStr = Annotated[str, AfterValidator(_check_uuid)]


def _reject_unknown_in(data: Any, field: str, validated: BaseModel) -> None:
    """Lève ValueError si `data[field]` contient une clé absente du modèle validé."""
    if isinstance(data, dict) and isinstance(data.get(field), dict):
        known = validated.model_dump(mode="json")
        unknown = _unknown_keys(data[field], known, field)
        if unknown:
            raise ValueError(f"Clés inconnues dans {field} : {unknown}")


class PersistedAnalysisV2(BaseModel):
    """Analyse persistée du dossier (`annexes/analyses/{analysis_id}.json`).

    Comme `PersistedAnalysis` (v1, mise en page à plat, inchangée), avec les
    identifiants de rattachement au dossier. Toute clé inconnue est refusée,
    y compris dans `analysis`.
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[2] = 2
    application_id: str
    analysis_id: str
    company_revision_id: str | None = None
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
        cls, data: Any, handler: ModelWrapValidatorHandler["PersistedAnalysisV2"]
    ) -> "PersistedAnalysisV2":
        """Étend `extra="forbid"` à `analysis` (même mécanisme que la v1)."""
        model = handler(data)
        _reject_unknown_in(data, "analysis", model.analysis)
        return model


class PersistedGeneration(BaseModel):
    """Génération persistée (`annexes/documents/{generation_id}.json`, §9.2).

    Source des sorties générées et de leur provenance. Toute clé inconnue est
    refusée, y compris dans `outreach` (le modèle `OutreachResult` reste
    permissif pour parser la sortie du LLM).
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    generation_id: str
    application_id: str
    analysis_id: str
    company_revision_id: str | None = None
    letter: str | None = None
    outreach: OutreachResult | None = None
    prompt_versions: dict[str, str] = Field(default_factory=dict)
    docs_version: str | None = None
    generated_at: datetime

    @model_validator(mode="wrap")
    @classmethod
    def _reject_unknown_nested_keys(
        cls, data: Any, handler: ModelWrapValidatorHandler["PersistedGeneration"]
    ) -> "PersistedGeneration":
        """Étend `extra="forbid"` à `outreach` (même mécanisme que l'analyse)."""
        model = handler(data)
        if model.outreach is not None:
            _reject_unknown_in(data, "outreach", model.outreach)
        return model


class ApplicationNote(BaseModel):
    """Frontmatter de `{slug} - Candidature.md` (§6), note canonique du suivi.

    Une clé inconnue est refusée : une faute de frappe dans Obsidian doit
    échouer bruyamment. Exception : les propriétés natives d'Obsidian `tags`,
    `aliases` et `cssclasses`, que l'application ne gère pas mais préserve.
    """

    model_config = ConfigDict(extra="forbid")

    type: Literal["candidature"] = "candidature"
    schema_version: Literal[1] = 1
    application_id: UUIDStr
    entreprise: str
    poste: str
    source_url: str
    decision_humaine: Literal["undecided", "apply", "skip"] = "undecided"
    status: Literal[
        "to_review", "to_prepare", "ready", "sent", "interview", "closed"
    ] = "to_review"
    decision_modele: bool
    score_chance: float | None = None
    current_analysis_id: str
    current_generation_id: str | None = None
    company_revision_id: str | None = None
    context_outdated: bool = False
    analysis_completeness: Literal["complete", "partial"]
    next_action_at: date | None = None
    sent_at: date | None = None
    closed_reason: Literal["rejected", "offer", "withdrawn", "no_response"] | None = None
    # Propriétés natives d'Obsidian, seules clés hors schéma tolérées.
    tags: list[str] | None = None
    aliases: list[str] | None = None
    cssclasses: list[str] | None = None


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
    application_id: str | None = None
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
    documents: list[Literal["letter", "outreach"]] = Field(
        default_factory=lambda: ["letter", "outreach"],
        description="Documents demandés",
    )
    regenerate: bool = Field(
        False, description="Régénère un document déjà présent dans Candidature.md"
    )


class GenerateResponse(BaseModel):
    """Réponse de `POST /generate` (contrat consommé par le plugin Firefox)."""

    model_config = ConfigDict(extra="forbid")

    status: str = Field(..., description="success | error")
    letter_generated: bool = False
    outreach_generated: bool = False
    vault_path: str | None = None
    cost_usd: float | None = None
    error: str | None = None
    application_id: str | None = None
    kept: list[str] = Field(default_factory=list, description="Documents déjà présents, non régénérés")
    warnings: list[str] = Field(default_factory=list)
