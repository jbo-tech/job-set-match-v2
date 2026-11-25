"""Tests de `Pipeline.generate` sur un dossier de candidature, section par section."""

from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from app.application_layout import (
    ApplicationPaths,
    read_application_note,
    render_application_note,
)
from app.models import (
    CvSuggestions,
    EmailIntroduction,
    OutreachResult,
    PersistedGeneration,
)
from app.services.obsidian_writer import ObsidianWriter
from app.utils.ids import company_revision_id
from tests.test_pipeline import _make_analysis, _run_records
from tests.test_pipeline import pipeline  # noqa: F401  (fixture réutilisée)

JOURNAL_LINE = "- 2026-11-25 : documents générés"
LETTER_END = "<!-- jsm:end letter -->"
OUTREACH_FULL = OutreachResult(
    accroche_linkedin="Accroche neuve",
    email_introduction=EmailIntroduction(objet="Objet neuf", corps="Corps neuf"),
    suggestions_cv=CvSuggestions(mots_cles=["Python"]),
)


@pytest.fixture(autouse=True)
def _fixed_today(monkeypatch):
    """Date du journal figée : `date.today()` du writer vaut 2026-11-25."""

    class FixedDate(date):
        @classmethod
        def today(cls):
            return cls(2026, 11, 25)

    monkeypatch.setattr("app.services.obsidian_writer.date", FixedDate)


def _dossier(pipeline, *, documents: bool = False, company_context: str | None = None):  # noqa: F811
    """Dossier écrit par `write_application` ; retourne (slug, chemin de Candidature.md)."""
    written = pipeline.obsidian_writer.write_application(
        _make_analysis(),
        "https://example.com/job/1",
        offer_content="Texte de l'offre",
        company_context=company_context,
        cover_letter="Lettre d'origine" if documents else None,
        outreach=OUTREACH_FULL if documents else None,
        offer_date=date(2026, 11, 25),
    )
    return ObsidianWriter.slug_from_path(
        written.candidature_path
    ), written.candidature_path


def _arm(pipeline):  # noqa: F811
    pipeline.cover_letter_generator.generate = AsyncMock(return_value="Lettre neuve")
    pipeline.outreach_generator.generate = AsyncMock(return_value=OUTREACH_FULL)
    pipeline.offer_analyzer.analyze.reset_mock()
    pipeline.company_analyzer.analyze.reset_mock()


def _paths(pipeline, slug) -> ApplicationPaths:  # noqa: F811
    return ApplicationPaths(pipeline.obsidian_writer.apps_dir, slug)


def _rewrite(path: Path, edit) -> None:
    """Réécrit `Candidature.md` en transformant son corps."""
    note, body = read_application_note(path)
    path.write_text(render_application_note(note, edit(body)), encoding="utf-8")


async def test_sans_documents_ecrit_les_quatre_sections(pipeline, tmp_path):  # noqa: F811
    slug, path = _dossier(pipeline)
    _arm(pipeline)

    response = await pipeline.generate(slug)

    assert response.status == "success"
    assert response.letter_generated and response.outreach_generated
    assert response.kept == [] and response.warnings == []
    assert response.vault_path == str(path)
    pipeline.offer_analyzer.analyze.assert_not_called()
    pipeline.company_analyzer.analyze.assert_not_called()
    note, body = read_application_note(path)
    for name in ("letter", "linkedin", "email", "cv"):
        assert f"<!-- jsm:section {name} -->" in body
    assert "Lettre neuve" in body and "Objet : Objet neuf" in body
    assert note.current_generation_id is not None
    assert response.application_id == note.application_id
    generation = PersistedGeneration.model_validate_json(
        _paths(pipeline, slug)
        .generation_json(note.current_generation_id)
        .read_text(encoding="utf-8")
    )
    assert generation.letter == "Lettre neuve" and generation.outreach == OUTREACH_FULL
    assert generation.analysis_id == note.current_analysis_id
    assert body.rstrip("\n").endswith(f"{JOURNAL_LINE} (letter, outreach).")
    row = _run_records(tmp_path)[-1]
    assert row["action"] == "generate" and row["generation_reason"] == "human_request"
    assert row["application_id"] == note.application_id
    assert row["analysis_id"] == note.current_analysis_id
    assert row["generation_id"] == note.current_generation_id
    assert row["documents_regenerated"] == ["letter", "outreach"]
    assert row["documents_kept"] == []


async def test_documents_presents_sans_regenerate_ne_coutent_rien(pipeline, tmp_path):  # noqa: F811
    slug, path = _dossier(pipeline, documents=True)
    _arm(pipeline)
    before = path.read_bytes()

    response = await pipeline.generate(slug)

    assert response.status == "success"
    assert response.kept == ["letter", "outreach"]
    assert not response.letter_generated and not response.outreach_generated
    assert response.cost_usd == 0.0
    pipeline.cover_letter_generator.generate.assert_not_called()
    pipeline.outreach_generator.generate.assert_not_called()
    assert path.read_bytes() == before
    assert _run_records(tmp_path)[-1]["documents_kept"] == ["letter", "outreach"]


async def test_complete_les_documents_manquants(pipeline):  # noqa: F811
    slug, path = _dossier(pipeline)
    _arm(pipeline)
    await pipeline.generate(slug, documents=["letter"])
    pipeline.cover_letter_generator.generate.reset_mock()

    response = await pipeline.generate(slug)

    assert response.kept == ["letter"]
    assert response.outreach_generated and not response.letter_generated
    pipeline.cover_letter_generator.generate.assert_not_called()
    pipeline.outreach_generator.generate.assert_awaited_once()
    _, body = read_application_note(path)
    assert "Lettre neuve" in body and "Accroche neuve" in body


async def test_regenerate_lettre_seule_garde_le_reste_octet_pour_octet(pipeline):  # noqa: F811
    slug, path = _dossier(pipeline, documents=True)
    # Paragraphe manuscrit entre les sections et le journal.
    _rewrite(
        path, lambda b: b.replace("## Journal", "Mes notes à moi.\n\n## Journal", 1)
    )
    note, body = read_application_note(path)
    _arm(pipeline)
    start = body.index("<!-- jsm:section letter -->")
    old_letter = body[start : body.index(LETTER_END) + len(LETTER_END)]

    response = await pipeline.generate(slug, documents=["letter"], regenerate=True)

    assert response.letter_generated and not response.outreach_generated
    pipeline.outreach_generator.generate.assert_not_called()
    new_note, new_body = read_application_note(path)
    new_letter = (
        "<!-- jsm:section letter -->\n## Lettre de motivation\n\nLettre neuve\n"
        + LETTER_END
    )
    expected = (
        body.replace(old_letter, new_letter).rstrip("\n")
        + f"\n{JOURNAL_LINE} (letter).\n"
    )
    assert new_body == expected
    assert "Mes notes à moi." in new_body
    # Ni édité ni envoyé : aucune archive, le JSON précédent suffit.
    paths = _paths(pipeline, slug)
    assert not list(paths.documents_dir.glob("*.md"))
    # Le nouveau JSON est complet : l'outreach est repris de la génération précédente.
    generation = PersistedGeneration.model_validate_json(
        paths.generation_json(new_note.current_generation_id).read_text(
            encoding="utf-8"
        )
    )
    assert generation.letter == "Lettre neuve" and generation.outreach == OUTREACH_FULL
    unchanged = new_note.model_copy(
        update={"current_generation_id": note.current_generation_id}
    )
    assert unchanged == note


async def test_lettre_editee_est_archivee_avant_remplacement(pipeline):  # noqa: F811
    slug, path = _dossier(pipeline, documents=True)
    note, _ = read_application_note(path)
    _rewrite(path, lambda b: b.replace("Lettre d'origine", "Lettre corrigée main"))
    _arm(pipeline)
    paths = _paths(pipeline, slug)

    await pipeline.generate(slug, documents=["letter"], regenerate=True)

    archive = paths.generation_md(note.current_generation_id)
    assert "Lettre corrigée main" in archive.read_text(encoding="utf-8")
    _, new_body = read_application_note(path)
    assert "Lettre corrigée main" not in new_body

    # Une seconde édition de la même génération courante n'écrase pas l'archive.
    second_note, _ = read_application_note(path)
    _rewrite(path, lambda b: b.replace("Lettre neuve", "Encore corrigée"))
    await pipeline.generate(slug, documents=["letter"], regenerate=True)
    third = paths.generation_md(second_note.current_generation_id)
    assert "Encore corrigée" in third.read_text(encoding="utf-8")
    assert "Lettre corrigée main" in archive.read_text(encoding="utf-8")

    # Même génération courante réarchivée : suffixe -2.
    _rewrite(path, lambda b: b.replace("Lettre neuve", "Troisième édition"))
    current_note, _ = read_application_note(path)
    paths.generation_md(current_note.current_generation_id).write_text(
        "occupé", encoding="utf-8"
    )
    await pipeline.generate(slug, documents=["letter"], regenerate=True)
    suffixed = paths.generation_md(f"{current_note.current_generation_id}-2")
    assert "Troisième édition" in suffixed.read_text(encoding="utf-8")


async def test_dossier_envoye_est_archive(pipeline):  # noqa: F811
    slug, path = _dossier(pipeline, documents=True)
    note, body = read_application_note(path)
    sent = note.model_copy(update={"sent_at": date(2026, 11, 26)})
    path.write_text(render_application_note(sent, body), encoding="utf-8")
    _arm(pipeline)

    await pipeline.generate(slug, regenerate=True)

    archive = _paths(pipeline, slug).generation_md(note.current_generation_id)
    text = archive.read_text(encoding="utf-8")
    assert "Lettre d'origine" in text and "Accroche LinkedIn" in text
    new_note, _ = read_application_note(path)
    assert new_note.sent_at == date(2026, 11, 26)


async def test_fiche_modifiee_marque_le_contexte_perime(pipeline):  # noqa: F811
    slug, path = _dossier(pipeline, company_context="# Fiche A")
    companies = pipeline.obsidian_writer.companies_dir
    companies.mkdir(parents=True)
    (companies / "Acme Corp.md").write_text("# Fiche B", encoding="utf-8")
    _arm(pipeline)

    response = await pipeline.generate(slug)

    assert response.status == "success"
    assert len(response.warnings) == 1 and "fiche" in response.warnings[0].lower()
    assert pipeline.cover_letter_generator.generate.await_args.args[2] == "# Fiche B"
    note, _ = read_application_note(path)
    assert note.context_outdated is True


async def test_fiche_identique_ne_marque_rien(pipeline):  # noqa: F811
    slug, path = _dossier(pipeline, company_context="# Fiche A")
    companies = pipeline.obsidian_writer.companies_dir
    companies.mkdir(parents=True)
    (companies / "Acme Corp.md").write_text("# Fiche A", encoding="utf-8")
    _arm(pipeline)

    response = await pipeline.generate(slug)

    assert response.warnings == []
    note, _ = read_application_note(path)
    assert note.context_outdated is False


async def test_sans_fiche_genere_sans_contexte(pipeline):  # noqa: F811
    slug, _ = _dossier(pipeline)
    _arm(pipeline)

    response = await pipeline.generate(slug)

    assert response.status == "success" and response.warnings == []
    assert pipeline.cover_letter_generator.generate.await_args.args[2] is None


@pytest.mark.parametrize(
    "mutation",
    [
        lambda b: b.replace(LETTER_END, ""),
        lambda b: b + "\n<!-- jsm:section letter -->\nx\n" + LETTER_END + "\n",
        lambda b: b.replace(
            "<!-- jsm:section email -->",
            "<!-- jsm:end email -->\n<!-- jsm:section email -->",
            1,
        ),
    ],
    ids=["fin-manquante", "section-dupliquee", "fin-avant-debut"],
)
async def test_marqueurs_malformes_n_ecrivent_rien(pipeline, mutation):  # noqa: F811
    slug, path = _dossier(pipeline, documents=True)
    _rewrite(path, mutation)
    before = path.read_bytes()
    _arm(pipeline)
    paths = _paths(pipeline, slug)
    files_before = sorted(paths.folder.rglob("*"))

    response = await pipeline.generate(slug, regenerate=True)

    assert response.status == "error" and response.error
    assert path.read_bytes() == before
    assert sorted(paths.folder.rglob("*")) == files_before
    pipeline.cover_letter_generator.generate.assert_not_called()


async def test_dossier_sans_json_d_analyse_est_une_erreur(pipeline):  # noqa: F811
    slug, path = _dossier(pipeline)
    note, _ = read_application_note(path)
    _paths(pipeline, slug).analysis_json(note.current_analysis_id).unlink()
    _arm(pipeline)

    response = await pipeline.generate(slug)

    assert response.status == "error"
    pipeline.cover_letter_generator.generate.assert_not_called()


async def test_fiche_fraiche_a_bloc_yaml_ne_marque_pas_le_contexte_perime(pipeline):  # noqa: F811
    """L'empreinte porte sur le corps stocké, pas sur le rapport brut du LLM."""
    report = "---\nsecteur: Data\ntaille: PME\n---\n# Fiche fraîche\n\nCorps."
    written = pipeline.obsidian_writer.write_application(
        _make_analysis(),
        "https://example.com/job/1",
        offer_content="Texte de l'offre",
        company_report=report,
        company_context=report,
        offer_date=date(2026, 11, 25),
    )
    slug = ObsidianWriter.slug_from_path(written.candidature_path)
    stored = pipeline.obsidian_writer.read_company_report("Acme Corp")
    expected = company_revision_id(stored)
    assert stored != report
    assert written.company_revision_id == expected
    paths = _paths(pipeline, slug)
    analyse_fm, _ = read_application_note(written.candidature_path)
    assert analyse_fm.company_revision_id == expected
    assert f"company_revision_id: {expected}" in paths.analyse_md.read_text(encoding="utf-8")
    assert (
        paths.analysis_json(written.analysis_id).read_text(encoding="utf-8").count(expected) == 1
    )
    _arm(pipeline)

    response = await pipeline.generate(slug)

    assert response.warnings == []
    note, _ = read_application_note(written.candidature_path)
    assert note.context_outdated is False
