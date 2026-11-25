"""Tests des bornes de validation sur les schémas Pydantic."""

import pytest
import yaml
from pydantic import ValidationError

from app.models import (
    AnalysisResult,
    AnalyzeRequest,
    ApplicationNote,
    CareerFitAnalysis,
    CompetitiveProfile,
    JobSummary,
    OutreachResult,
    PersistedAnalysisV2,
    PersistedGeneration,
    ProfileMatchAssessment,
    ShouldApply,
    StrategicRecommendations,
)

# Doit rester aligné sur AnalyzeRequest.content (max_length) et MAX_CLI_CONTENT.
MAX_CONTENT = 50_000


def test_content_rejected_above_max_length():
    """Un payload `content` au-delà de la borne est refusé (anti-coût LLM)."""
    with pytest.raises(ValidationError):
        AnalyzeRequest(
            url="https://example.com/job",
            title="Titre",
            content="x" * (MAX_CONTENT + 1),
        )


def test_content_accepted_at_max_length():
    req = AnalyzeRequest(
        url="https://example.com/job",
        title="Titre",
        content="x" * MAX_CONTENT,
    )
    assert len(req.content) == MAX_CONTENT


MAX_PAGE_HTML = 3_000_000


def test_page_html_optional_and_accepted_at_max_length():
    base = {"url": "https://example.com/job", "title": "Titre", "content": "x"}
    assert AnalyzeRequest(**base).page_html is None
    req = AnalyzeRequest(**base, page_html="h" * MAX_PAGE_HTML)
    assert len(req.page_html) == MAX_PAGE_HTML


def test_page_html_rejected_above_max_length():
    with pytest.raises(ValidationError):
        AnalyzeRequest(
            url="https://example.com/job",
            title="Titre",
            content="x",
            page_html="h" * (MAX_PAGE_HTML + 1),
        )


# --- Dossier de candidature (schémas v2) -----------------------------------

APP_ID = "7f2e4f3d-1b2c-4d5e-8f90-a1b2c3d4e5f6"

NOTE_FRONTMATTER = f"""
type: candidature
schema_version: 1
application_id: {APP_ID}
entreprise: Acme
poste: Data Manager
source_url: https://example.com/job
decision_humaine: undecided
status: to_review
decision_modele: false
score_chance: 5.8
current_analysis_id: 20261101-090000-ab12
current_generation_id:
company_revision_id: 0123456789ab
context_outdated: false
analysis_completeness: complete
next_action_at:
sent_at:
closed_reason:
"""


def _note_data() -> dict:
    return yaml.safe_load(NOTE_FRONTMATTER)


def test_application_note_validates_reference_frontmatter():
    note = ApplicationNote.model_validate(_note_data())
    assert note.status == "to_review"
    assert note.sent_at is None


def test_application_note_rejects_typo_key():
    data = _note_data()
    data["decison_humaine"] = "apply"
    with pytest.raises(ValidationError):
        ApplicationNote.model_validate(data)


def test_application_note_accepts_obsidian_builtins():
    data = _note_data() | {"tags": ["a"], "aliases": ["b"], "cssclasses": ["c"]}
    assert ApplicationNote.model_validate(data).tags == ["a"]


@pytest.mark.parametrize(
    "key,value",
    [
        ("decision_humaine", "maybe"),
        ("status", "done"),
        ("closed_reason", "ghosted"),
        ("analysis_completeness", "full"),
        ("application_id", "pas-un-uuid"),
    ],
)
def test_application_note_rejects_bad_values(key, value):
    with pytest.raises(ValidationError):
        ApplicationNote.model_validate(_note_data() | {key: value})


def _analysis_dict() -> dict:
    analysis = AnalysisResult(
        jobSummary=JobSummary(
            jobTitle="Data Manager",
            jobCompany="Acme",
            jobLocation="Paris",
            jobOverview="Mission data.",
        ),
        careerFitAnalysis=CareerFitAnalysis(careerDevelopmentRating=8),
        profileMatchAssessment=ProfileMatchAssessment(matchCompatibilityRating=7),
        competitiveProfile=CompetitiveProfile(successProbabilityRating=6),
        strategicRecommendations=StrategicRecommendations(
            shouldApply=ShouldApply(decision=True, chanceRating=7),
        ),
    )
    return analysis.model_dump(mode="json")


def _analysis_v2_data() -> dict:
    return {
        "application_id": APP_ID,
        "analysis_id": "20261101-090000-ab12",
        "company_revision_id": None,
        "slug": "Acme - Data Manager - 2026-11-01",
        "url": "https://example.com/job",
        "analyzed_at": "2026-11-01",
        "analysis": _analysis_dict(),
        "offer_content": "texte",
    }


def test_persisted_analysis_v2_round_trip():
    model = PersistedAnalysisV2.model_validate(_analysis_v2_data())
    assert model.schema_version == 2
    assert PersistedAnalysisV2.model_validate_json(model.model_dump_json()) == model


def test_persisted_analysis_v2_rejects_unknown_nested_key():
    data = _analysis_v2_data()
    data["analysis"]["cle_inventee"] = 1
    with pytest.raises(ValidationError):
        PersistedAnalysisV2.model_validate(data)


def _generation_data() -> dict:
    return {
        "generation_id": "20261101-100000-cd34",
        "application_id": APP_ID,
        "analysis_id": "20261101-090000-ab12",
        "letter": "Bonjour",
        "outreach": OutreachResult().model_dump(mode="json"),
        "prompt_versions": {"cover_letter": "abc12345"},
        "generated_at": "2026-11-01T10:00:00",
    }


def test_persisted_generation_round_trip():
    model = PersistedGeneration.model_validate(_generation_data())
    assert PersistedGeneration.model_validate_json(model.model_dump_json()) == model


def test_persisted_generation_rejects_unknown_nested_key():
    data = _generation_data()
    data["outreach"]["email_introduction"]["cle_inventee"] = "x"
    with pytest.raises(ValidationError):
        PersistedGeneration.model_validate(data)


def test_persisted_generation_rejects_unknown_top_level_key():
    with pytest.raises(ValidationError):
        PersistedGeneration.model_validate(_generation_data() | {"extra": 1})
