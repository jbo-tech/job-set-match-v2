"""Tests pour ObsidianWriter R2 (artefacts plats, slug Obsidian, versioning)."""

from datetime import date
from pathlib import Path

import json

import pytest
import yaml

from app.models import (
    AnalysisResult,
    CareerFitAnalysis,
    CompetitiveProfile,
    CvSuggestions,
    EmailIntroduction,
    JobSummary,
    OutreachResult,
    ProfileMatchAssessment,
    ShouldApply,
    StrategicRecommendations,
)
from pydantic import ValidationError

from app.services.obsidian_writer import MissingAnalysisError, ObsidianWriter
from app.vault_layout import VaultLayout, VaultPaths


def _make_layout(tmp_path: Path) -> VaultLayout:
    vault = tmp_path / "vault"
    vault.mkdir()
    return VaultLayout(
        vault_root=vault,
        paths=VaultPaths(applications="04_Applications", companies="02_Companies"),
        personal_docs={},
    )


def _make_result(
    company: str = "Acme Corp",
    position: str = "Data Engineer",
    decision: bool = True,
    chance: float = 7.5,
) -> AnalysisResult:
    return AnalysisResult(
        jobSummary=JobSummary(
            jobTitle=position,
            jobCompany=company,
            jobLocation="Paris",
            jobOverview="Description de l'offre",
            jobFailureFactors=["facteur 1"],
            jobPainPointsAnalysis=["pain point 1"],
        ),
        careerFitAnalysis=CareerFitAnalysis(
            careerAnalysis=["analyse carrière"],
            careerDevelopmentRating=8.0,
        ),
        profileMatchAssessment=ProfileMatchAssessment(
            profileMatchAnalysis=["analyse profil"],
            matchCompatibilityRating=7.5,
        ),
        competitiveProfile=CompetitiveProfile(
            competitiveAnalysis=["analyse compétitive"],
            successProbabilityRating=7.0,
        ),
        strategicRecommendations=StrategicRecommendations(
            shouldApply=ShouldApply(
                decision=decision, explanation="Bon match", chanceRating=chance
            ),
            keyPointsInJobOffer=["mot-clé 1"],
            matchingPointsWithProfile=["match 1"],
            keyWordsToUse=["python"],
            preparationSteps="préparer le portfolio",
            interviewFocusAreas="data engineering",
        ),
        offerContent="Texte complet de l'offre",
    )


# --- Structure des artefacts ---


def test_write_creates_flat_artifacts(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()
    writer.write(
        result,
        url="https://example.com/job/1",
        offer_content="Contenu de l'offre",
        cover_letter="Madame, Monsieur,",
        pdf_bytes=b"%PDF-1.4 fake",
        offer_date=date(2026, 4, 22),
    )

    apps = layout.vault_root / "04_Applications"
    slug = "Acme Corp - Data Engineer - 2026-04-22"
    assert (apps / f"{slug}.offre.md").exists()
    assert (apps / f"{slug}.analyse.md").exists()
    assert (apps / f"{slug}.lettre.md").exists()
    assert (apps / f"{slug}.pdf").exists()


def test_write_returns_the_analyse_file_path(tmp_path: Path):
    """write() retourne le fichier .analyse.md, pas le dossier applications.

    C'est ce chemin qui est journalisé dans runs.jsonl (`vault_path`) : il doit
    pointer directement sur le fichier dont le frontmatter `status` constitue
    la vérité terrain (mise à jour manuelle dans Obsidian).
    """
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()
    analyse_path = writer.write(result, url="https://example.com/1", offer_date=date(2026, 4, 22))

    assert analyse_path.name == "Acme Corp - Data Engineer - 2026-04-22.analyse.md"
    assert analyse_path.exists()


def test_slug_preserves_spaces_and_accents(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result(company="Société Générale", position="Ingénieur Data (H/F)")
    writer.write(result, url="https://x.com/1", offer_date=date(2026, 5, 1))

    apps = layout.vault_root / "04_Applications"
    slug = "Société Générale - Ingénieur Data (H_F) - 2026-05-01"
    assert (apps / f"{slug}.analyse.md").exists()


def test_write_without_optional_artifacts(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()
    writer.write(result, url="https://example.com/1", offer_date=date(2026, 4, 22))

    apps = layout.vault_root / "04_Applications"
    slug = "Acme Corp - Data Engineer - 2026-04-22"
    assert (apps / f"{slug}.offre.md").exists()
    assert (apps / f"{slug}.analyse.md").exists()
    assert not (apps / f"{slug}.lettre.md").exists()
    assert not (apps / f"{slug}.pdf").exists()


# --- Frontmatter ---


def test_analyse_frontmatter_uses_spec_field_names(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()
    writer.write(result, url="https://example.com/1", offer_date=date(2026, 4, 22))

    apps = layout.vault_root / "04_Applications"
    content = (apps / "Acme Corp - Data Engineer - 2026-04-22.analyse.md").read_text()
    fm_text = content.split("---\n")[1]
    fm = yaml.safe_load(fm_text)

    assert fm["type"] == "analyse"
    assert fm["score_interet"] == 8.0
    assert fm["score_adequation"] == 7.5
    assert fm["score_succes"] == 7.0
    assert fm["score_chance"] == 7.5
    assert fm["score_total"] == 30.0
    assert fm["decision"] is True
    assert fm["status"] == "pending"
    assert fm["entreprise"] == "[[02_Companies/Acme Corp]]"


def test_analyse_frontmatter_includes_attribution(tmp_path: Path):
    """analysis_meta (version prompt + modèle + température + coût) atterrit en frontmatter."""
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()
    writer.write(
        result,
        url="https://example.com/1",
        offer_date=date(2026, 4, 22),
        analysis_meta={
            "prompt_version": "a1b2c3d4",
            "model": "claude-sonnet-4-20250514",
            "temperature": 0.2,
            "cost_usd": 0.0123,
        },
    )
    apps = layout.vault_root / "04_Applications"
    fm = yaml.safe_load(
        (apps / "Acme Corp - Data Engineer - 2026-04-22.analyse.md")
        .read_text()
        .split("---\n")[1]
    )
    assert fm["prompt_version"] == "a1b2c3d4"
    assert fm["model"] == "claude-sonnet-4-20250514"
    assert fm["temperature"] == 0.2
    assert fm["cost_usd"] == 0.0123


def test_analyse_frontmatter_without_attribution(tmp_path: Path):
    """Sans analysis_meta, aucune clé d'attribution n'est ajoutée (rétro-compat)."""
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    writer.write(_make_result(), url="https://example.com/1", offer_date=date(2026, 4, 22))
    apps = layout.vault_root / "04_Applications"
    fm = yaml.safe_load(
        (apps / "Acme Corp - Data Engineer - 2026-04-22.analyse.md")
        .read_text()
        .split("---\n")[1]
    )
    assert "prompt_version" not in fm
    assert "model" not in fm


def test_offre_frontmatter(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()
    writer.write(
        result,
        url="https://www.welcometothejungle.com/fr/companies/acme/jobs/data",
        offer_content="Le contenu",
        offer_date=date(2026, 4, 22),
    )

    apps = layout.vault_root / "04_Applications"
    content = (apps / "Acme Corp - Data Engineer - 2026-04-22.offre.md").read_text()
    fm_text = content.split("---\n")[1]
    fm = yaml.safe_load(fm_text)

    assert fm["type"] == "offre"
    assert fm["source"] == "www.welcometothejungle.com"
    assert fm["poste"] == "Data Engineer"
    assert "Le contenu" in content


def test_lettre_frontmatter(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()
    writer.write(
        result,
        url="https://x.com/1",
        cover_letter="Cher recruteur,",
        offer_date=date(2026, 4, 22),
    )

    apps = layout.vault_root / "04_Applications"
    content = (apps / "Acme Corp - Data Engineer - 2026-04-22.lettre.md").read_text()
    fm_text = content.split("---\n")[1]
    fm = yaml.safe_load(fm_text)

    assert fm["type"] == "lettre"
    assert fm["lettre_status"] == "draft"
    assert fm["sent_at"] is None
    assert "Cher recruteur," in content


# --- Cache et versioning ---


def test_url_already_analyzed(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()

    assert not writer.url_already_analyzed("https://example.com/job/1")
    writer.write(result, url="https://example.com/job/1", offer_date=date(2026, 4, 22))
    assert writer.url_already_analyzed("https://example.com/job/1")
    assert not writer.url_already_analyzed("https://example.com/job/2")


def test_offre_md_not_overwritten(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()

    writer.write(result, url="https://x.com/1", offer_content="V1", offer_date=date(2026, 4, 22))
    writer.write(result, url="https://x.com/1", offer_content="V2", offer_date=date(2026, 4, 22))

    apps = layout.vault_root / "04_Applications"
    content = (apps / "Acme Corp - Data Engineer - 2026-04-22.offre.md").read_text()
    assert "V1" in content
    assert "V2" not in content


def test_analyse_versioning(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()

    writer.write(result, url="https://x.com/1", offer_date=date(2026, 4, 22))
    writer.write(result, url="https://x.com/2", offer_date=date(2026, 4, 22))

    apps = layout.vault_root / "04_Applications"
    slug = "Acme Corp - Data Engineer - 2026-04-22"
    assert (apps / f"{slug}.analyse.md").exists()
    assert (apps / f"{slug}.analyse.v2.md").exists()


# --- Company ---


def test_company_md_created_in_companies_dir(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()
    writer.write(
        result,
        url="https://x.com/1",
        company_report="# Acme Corp\nRapport",
        offer_date=date(2026, 4, 22),
    )

    companies = layout.vault_root / "02_Companies"
    assert (companies / "Acme Corp.md").exists()
    assert "Rapport" in (companies / "Acme Corp.md").read_text()


def test_company_md_not_overwritten(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()

    writer.write(
        result, url="https://x.com/1", company_report="V1", offer_date=date(2026, 4, 22)
    )
    writer.write(
        result, url="https://x.com/2", company_report="V2", offer_date=date(2026, 4, 22)
    )

    companies = layout.vault_root / "02_Companies"
    assert "V1" in (companies / "Acme Corp.md").read_text()


def _write_report(writer, report: str, refresh: bool, n: int = 1) -> None:
    writer.write(
        _make_result(),
        url=f"https://x.com/{n}",
        company_report=report,
        offer_date=date(2026, 4, 22),
        refresh=refresh,
    )


def _split_md(text: str) -> tuple[dict, str]:
    """Sépare frontmatter YAML et corps d'un fichier Markdown."""
    assert text.startswith("---\n")
    fm_text, body = text[4:].split("\n---\n", 1)
    return yaml.safe_load(fm_text), body.lstrip("\n")


def test_company_md_absent_created_without_refresh(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)

    _write_report(writer, "RAPPORT", refresh=False)

    companies = layout.vault_root / "02_Companies"
    fm, body = _split_md((companies / "Acme Corp.md").read_text())
    assert fm == {
        "type": "entreprise",
        "nom": "Acme Corp",
        "slug": "Acme Corp",
        "analyzed_at": date(2026, 4, 22),
    }
    assert body == "RAPPORT"


def test_company_md_present_without_refresh_is_skipped(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    companies = layout.vault_root / "02_Companies"
    companies.mkdir()
    (companies / "Acme Corp.md").write_text("ORIGINAL")

    _write_report(writer, "NOUVEAU", refresh=False)

    assert (companies / "Acme Corp.md").read_text() == "ORIGINAL"
    assert [f.name for f in companies.iterdir()] == ["Acme Corp.md"]


def test_company_md_present_with_refresh_writes_new_version(tmp_path: Path, caplog):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    companies = layout.vault_root / "02_Companies"
    companies.mkdir()
    original = "ORIGINAL annoté à la main\n".encode("utf-8")
    (companies / "Acme Corp.md").write_bytes(original)

    with caplog.at_level("WARNING"):
        _write_report(writer, "NOUVEAU", refresh=True)

    assert (companies / "Acme Corp.md").read_bytes() == original
    fm, body = _split_md((companies / "Acme Corp.v2.md").read_text())
    assert fm == {
        "type": "entreprise",
        "nom": "Acme Corp",
        "slug": "Acme Corp",
        "analyzed_at": date(2026, 4, 22),
    }
    assert body == "NOUVEAU"
    assert "Acme Corp.v2.md" in caplog.text


def test_company_md_successive_refresh_make_distinct_versions(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    companies = layout.vault_root / "02_Companies"
    _write_report(writer, "V1", refresh=False)

    _write_report(writer, "V2", refresh=True, n=2)
    _write_report(writer, "V3", refresh=True, n=3)

    assert _split_md((companies / "Acme Corp.md").read_text())[1] == "V1"
    assert _split_md((companies / "Acme Corp.v2.md").read_text())[1] == "V2"
    assert _split_md((companies / "Acme Corp.v3.md").read_text())[1] == "V3"


# --- Sécurité ---


def test_path_traversal_blocked(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result(company="../../etc")
    analyse_path = writer.write(result, url="https://x.com/1", offer_date=date(2026, 4, 22))
    assert str(analyse_path.resolve()).startswith(str(layout.vault_root.resolve()))


def test_company_exists_true(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    companies = layout.vault_root / "02_Companies"
    companies.mkdir()
    (companies / "Acme Corp.md").write_text("# Acme Corp")

    assert writer.company_exists("Acme Corp") is True


def test_company_exists_false(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)

    assert writer.company_exists("Acme Corp") is False


def test_company_exists_uses_vault_slug(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    companies = layout.vault_root / "02_Companies"
    companies.mkdir()
    (companies / "Société Générale.md").write_text("# SG")

    assert writer.company_exists("Société Générale") is True
    assert writer.company_exists("Acme") is False


def test_score_total_calculation():
    result = _make_result()
    assert result.score_total == 30.0


# --- URL index ---


def test_url_index_built_at_init(tmp_path: Path):
    """L'index est construit au démarrage à partir des offre.md existantes."""
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()
    writer.write(result, url="https://example.com/job/99", offer_date=date(2026, 5, 10))

    writer2 = ObsidianWriter(layout)
    assert writer2.url_already_analyzed("https://example.com/job/99")
    assert not writer2.url_already_analyzed("https://example.com/job/other")


def test_url_index_updated_on_write(tmp_path: Path):
    """Après écriture, l'index est mis à jour sans re-scan."""
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()

    assert not writer.url_already_analyzed("https://example.com/new")
    writer.write(result, url="https://example.com/new", offer_date=date(2026, 5, 10))
    assert writer.url_already_analyzed("https://example.com/new")


# --- Slug collision unknown ---


def test_slug_collision_unknown_segments(tmp_path: Path):
    """Deux offres même jour avec company/position vides → fichiers distincts."""
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result1 = _make_result(company="", position="")
    result2 = _make_result(company="", position="")

    writer.write(result1, url="https://a.com/1", offer_date=date(2026, 5, 10))
    writer.write(result2, url="https://b.com/2", offer_date=date(2026, 5, 10))

    apps = layout.vault_root / "04_Applications"
    offre_files = list(apps.glob("*.offre.md"))
    assert len(offre_files) == 2


def test_slug_normal_no_hash(tmp_path: Path):
    """Offres normales n'ont pas de suffixe hash."""
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result(company="Acme Corp", position="Data Engineer")
    writer.write(result, url="https://x.com/1", offer_date=date(2026, 5, 10))

    apps = layout.vault_root / "04_Applications"
    expected = "Acme Corp - Data Engineer - 2026-05-10.offre.md"
    assert (apps / expected).exists()


# --- Outreach ---


def test_lettre_includes_outreach(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()
    outreach = OutreachResult(
        accroche_linkedin="Bonjour, votre travail m'intéresse.",
        email_introduction=EmailIntroduction(
            objet="Candidature Data Engineer",
            corps="Bonjour, je me permets de vous contacter.",
        ),
        suggestions_cv=CvSuggestions(
            mots_cles=["Python", "ETL"],
            experiences_a_valoriser=["Direction pôle 13 experts"],
            competences_a_mettre_en_avant=["Gestion de projet"],
            ajustements_recommandes=["Ajouter section data"],
        ),
    )
    writer.write(
        result,
        url="https://x.com/1",
        cover_letter="Madame, Monsieur,",
        outreach=outreach,
        offer_date=date(2026, 5, 24),
    )

    apps = layout.vault_root / "04_Applications"
    content = (apps / "Acme Corp - Data Engineer - 2026-05-24.lettre.md").read_text()
    assert "## Lettre de motivation" in content
    assert "Madame, Monsieur," in content
    assert "## Accroche LinkedIn" in content
    assert "Bonjour, votre travail" in content
    assert "## Email d'introduction" in content
    assert "Candidature Data Engineer" in content
    assert "## Suggestions CV" in content
    assert "`Python`" in content
    assert "Direction pôle 13 experts" in content
    assert "Ajouter section data" in content


def test_lettre_outreach_only(tmp_path: Path):
    """Outreach sans lettre crée quand même le fichier."""
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    result = _make_result()
    outreach = OutreachResult(
        accroche_linkedin="Hello",
    )
    writer.write(
        result,
        url="https://x.com/1",
        outreach=outreach,
        offer_date=date(2026, 5, 24),
    )

    apps = layout.vault_root / "04_Applications"
    content = (apps / "Acme Corp - Data Engineer - 2026-05-24.lettre.md").read_text()
    assert "## Accroche LinkedIn" in content
    assert "## Lettre de motivation" not in content
# --- Company : métadonnées du frontmatter ---

_GOOD_BLOCK = (
    '---\nsecteur: "ESN"\ntaille: "ETI"\nmaturite_data: 3\nscore_culture: 3.5\n---\n\n'
)
_BODY = "### I. Identity Card\nContenu du rapport\n"


def _company_fm(tmp_path: Path, report: str):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    _write_report(writer, report, refresh=False)
    return _split_md((layout.vault_root / "02_Companies" / "Acme Corp.md").read_text())


def test_company_meta_well_formed(tmp_path: Path):
    fm, body = _company_fm(tmp_path, _GOOD_BLOCK + _BODY)
    assert fm == {
        "secteur": "ESN",
        "taille": "ETI",
        "maturite_data": 3,
        "score_culture": 3.5,
        "type": "entreprise",
        "nom": "Acme Corp",
        "slug": "Acme Corp",
        "analyzed_at": date(2026, 4, 22),
    }
    assert body == _BODY


def test_company_meta_code_keys_win(tmp_path: Path, caplog):
    block = (
        "---\ntype: pirate\nnom: Autre\nslug: autre\nanalyzed_at: 1999-01-01\n"
        "secteur: ESN\n---\n\n"
    )
    with caplog.at_level("WARNING"):
        fm, body = _company_fm(tmp_path, block + _BODY)
    assert fm["type"] == "entreprise"
    assert fm["nom"] == "Acme Corp"
    assert fm["slug"] == "Acme Corp"
    assert fm["analyzed_at"] == date(2026, 4, 22)
    assert fm["secteur"] == "ESN"
    for key in ("type", "nom", "slug", "analyzed_at"):
        assert key in caplog.text
    assert body == _BODY


def test_company_meta_unknown_key_ignored(tmp_path: Path, caplog):
    with caplog.at_level("WARNING"):
        fm, _ = _company_fm(tmp_path, "---\nsecteur: ESN\ncouleur: bleu\n---\n" + _BODY)
    assert "couleur" not in fm
    assert "couleur" in caplog.text


def test_company_meta_out_of_domain_becomes_null(tmp_path: Path, caplog):
    block = (
        "---\nsecteur: ESN\ntaille: géant\nmaturite_data: 7\nscore_culture: 42\n---\n"
    )
    with caplog.at_level("WARNING"):
        fm, body = _company_fm(tmp_path, block + _BODY)
    assert fm["secteur"] == "ESN"
    assert fm["taille"] is None
    assert fm["maturite_data"] is None
    assert fm["score_culture"] is None
    for needle in ("taille", "géant", "maturite_data", "7", "score_culture", "42"):
        assert needle in caplog.text
    assert body == _BODY


def test_company_meta_null_kept_without_warning(tmp_path: Path, caplog):
    with caplog.at_level("WARNING"):
        fm, _ = _company_fm(
            tmp_path, "---\nsecteur: null\nscore_culture: null\n---\n" + _BODY
        )
    assert fm["secteur"] is None and fm["score_culture"] is None
    assert caplog.text == ""


def test_company_meta_absent_block_writes_as_before(tmp_path: Path, caplog):
    with caplog.at_level("INFO"):
        fm, body = _company_fm(tmp_path, _BODY)
    assert list(fm) == ["type", "nom", "slug", "analyzed_at"]
    assert body == _BODY
    assert "sans métadonnées" in caplog.text


def test_company_meta_invalid_yaml_writes_as_before(tmp_path: Path, caplog):
    report = "---\nsecteur: [ouvert\n: : :\n---\n" + _BODY
    with caplog.at_level("INFO"):
        fm, body = _company_fm(tmp_path, report)
    assert list(fm) == ["type", "nom", "slug", "analyzed_at"]
    assert body == report
    assert "sans métadonnées" in caplog.text


def test_company_meta_applies_to_refresh_version(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    _write_report(writer, "V1", refresh=False)
    _write_report(writer, _GOOD_BLOCK + _BODY, refresh=True, n=2)
    companies = layout.vault_root / "02_Companies"
    assert (companies / "Acme Corp.md").read_text().endswith("V1")
    fm, body = _split_md((companies / "Acme Corp.v2.md").read_text())
    assert fm["secteur"] == "ESN" and fm["maturite_data"] == 3
    assert fm["type"] == "entreprise"
    assert body == _BODY


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("Grand groupe", "grand groupe"), ('"ETI "', "ETI"), ("pme", "PME")],
)
def test_company_meta_size_is_normalized_to_canonical_form(
    tmp_path: Path, caplog, raw: str, expected: str
):
    with caplog.at_level("WARNING"):
        fm, _ = _company_fm(tmp_path, f"---\ntaille: {raw}\n---\n" + _BODY)
    assert fm["taille"] == expected
    assert caplog.text == ""


def test_company_meta_size_with_comment_stays_out_of_domain(tmp_path: Path, caplog):
    with caplog.at_level("WARNING"):
        fm, _ = _company_fm(
            tmp_path, '---\ntaille: "grand groupe (CAC 40)"\n---\n' + _BODY
        )
    assert fm["taille"] is None
    assert "CAC 40" in caplog.text


def _write_with_letter(writer, refresh: bool, letter: str) -> None:
    writer.write(
        _make_result(),
        url="https://x.com/1",
        cover_letter=letter,
        offer_date=date(2026, 4, 22),
        refresh=refresh,
    )


def test_refresh_keeps_hand_edited_letter_and_versions_the_new_draft(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    apps = layout.vault_root / "04_Applications"
    slug = "Acme Corp - Data Engineer - 2026-04-22"

    _write_with_letter(writer, refresh=False, letter="LETTRE 1")
    original = apps / f"{slug}.lettre.md"
    fm, body = _split_md(original.read_text())
    fm["lettre_status"] = "sent"
    fm["sent_at"] = date(2026, 4, 23)
    original.write_text(
        "---\n" + yaml.safe_dump(fm, sort_keys=False) + "---\n\n" + body
    )

    _write_with_letter(writer, refresh=True, letter="LETTRE 2")

    kept_fm, kept_body = _split_md(original.read_text())
    assert kept_fm["lettre_status"] == "sent"
    assert kept_fm["sent_at"] == date(2026, 4, 23)
    assert "LETTRE 1" in kept_body
    new_fm, new_body = _split_md((apps / f"{slug}.lettre.v2.md").read_text())
    assert new_fm["lettre_status"] == "draft"
    assert new_fm["sent_at"] is None
    assert "LETTRE 2" in new_body


def test_refresh_without_existing_letter_writes_the_base_file(tmp_path: Path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    _write_with_letter(writer, refresh=True, letter="LETTRE")
    apps = layout.vault_root / "04_Applications"
    slug = "Acme Corp - Data Engineer - 2026-04-22"
    assert (apps / f"{slug}.lettre.md").exists()
    assert not (apps / f"{slug}.lettre.v2.md").exists()


# --- JSON persisté (lot 1) ---

_SLUG = "Acme Corp - Data Engineer - 2026-04-22"


def _write_one(writer: ObsidianWriter, **kw):
    return writer.write(
        _make_result(),
        url="https://example.com/job/1",
        offer_content="Contenu",
        offer_date=date(2026, 4, 22),
        analysis_meta={"prompt_version": "abc12345", "docs_version": "def67890"},
        **kw,
    )


def test_analyse_json_written_and_round_trips(tmp_path: Path):
    writer = ObsidianWriter(_make_layout(tmp_path))
    _write_one(writer)

    assert (writer.apps_dir / f"{_SLUG}.analyse.json").exists()
    persisted = writer.read_analysis(_SLUG)
    assert persisted.slug == _SLUG
    assert persisted.docs_version == "def67890"
    assert persisted.prompt_version == "abc12345"
    assert persisted.offer_content == "Contenu"
    assert persisted.analysis == _make_result()


def test_read_analysis_rejects_unknown_top_level_key(tmp_path: Path):
    writer = ObsidianWriter(_make_layout(tmp_path))
    _write_one(writer)
    path = writer.apps_dir / f"{_SLUG}.analyse.json"
    data = json.loads(path.read_text())
    data["inconnue"] = 1
    path.write_text(json.dumps(data))

    with pytest.raises(ValidationError):
        writer.read_analysis(_SLUG)


def test_read_analysis_rejects_unknown_nested_key(tmp_path: Path):
    writer = ObsidianWriter(_make_layout(tmp_path))
    _write_one(writer)
    path = writer.apps_dir / f"{_SLUG}.analyse.json"
    data = json.loads(path.read_text())
    data["analysis"]["strategicRecommendations"]["shouldApply"]["typo"] = 1
    path.write_text(json.dumps(data))

    with pytest.raises(ValidationError, match="typo"):
        writer.read_analysis(_SLUG)


def test_read_analysis_missing_json_raises(tmp_path: Path):
    writer = ObsidianWriter(_make_layout(tmp_path))
    _write_one(writer)
    (writer.apps_dir / f"{_SLUG}.analyse.json").unlink()

    with pytest.raises(MissingAnalysisError, match="--refresh"):
        writer.read_analysis(_SLUG)


def test_read_analysis_prefers_v2(tmp_path: Path):
    writer = ObsidianWriter(_make_layout(tmp_path))
    _write_one(writer)
    writer.write(
        _make_result(position="Data Engineer"),
        url="https://example.com/job/1",
        offer_content="Version 2",
        offer_date=date(2026, 4, 22),
    )

    assert (writer.apps_dir / f"{_SLUG}.analyse.v2.json").exists()
    assert writer.read_analysis(_SLUG).offer_content == "Version 2"


def test_read_analysis_rejects_path_traversal(tmp_path: Path):
    writer = ObsidianWriter(_make_layout(tmp_path))
    _write_one(writer)

    with pytest.raises(ValueError, match="Path traversal"):
        writer.read_analysis("../x")


def test_read_company_report_returns_body_of_latest(tmp_path: Path):
    writer = ObsidianWriter(_make_layout(tmp_path))
    writer.companies_dir.mkdir(parents=True)
    (writer.companies_dir / "Acme Corp.md").write_text("---\nnom: Acme\n---\n\nAncien")
    assert writer.read_company_report("Acme Corp") == "Ancien"

    (writer.companies_dir / "Acme Corp.v2.md").write_text("---\nnom: Acme\n---\n\nRécent")
    assert writer.read_company_report("Acme Corp") == "Récent"


def test_read_company_report_absent_returns_none(tmp_path: Path):
    writer = ObsidianWriter(_make_layout(tmp_path))
    assert writer.read_company_report("Acme Corp") is None
