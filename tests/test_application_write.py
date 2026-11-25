"""Tests de `ObsidianWriter.write_application` : le dossier de candidature."""

import json
from datetime import date
from pathlib import Path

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
    PersistedAnalysisV2,
    PersistedGeneration,
)
from app.services.obsidian_writer import ObsidianWriter
from app.utils.ids import company_revision_id
from tests.test_obsidian_writer import _make_layout, _make_result

URL = "https://example.com/job/1"
SLUG = "Acme Corp - Data Engineer - 2026-11-25"
TODAY = date(2026, 11, 25)

OUTREACH = OutreachResult(
    accroche_linkedin="Bonjour, votre travail m'intéresse.",
    email_introduction=EmailIntroduction(objet="Candidature", corps="Bonjour,"),
    suggestions_cv=CvSuggestions(mots_cles=["Python"]),
)


def _front(path: Path) -> dict:
    import yaml

    text = path.read_text(encoding="utf-8")
    return yaml.safe_load(text.split("---\n", 2)[1])


def _files(folder: Path) -> set[str]:
    return {str(p.relative_to(folder)) for p in folder.rglob("*") if p.is_file()}


def _writer(tmp_path: Path) -> ObsidianWriter:
    return ObsidianWriter(_make_layout(tmp_path))


def _write(writer: ObsidianWriter, **kw):
    kw.setdefault("offer_date", TODAY)
    return writer.write_application(_make_result(), URL, offer_content="Texte", **kw)


def test_new_offer_creates_the_exact_file_set(tmp_path):
    writer = _writer(tmp_path)

    written = _write(writer, pdf_bytes=b"%PDF", company_context="# Fiche")

    folder = writer.apps_dir / SLUG
    assert _files(folder) == {
        f"{SLUG} - Offre.md",
        f"{SLUG} - Analyse.md",
        f"{SLUG} - Candidature.md",
        "annexes/Offre.pdf",
        f"annexes/analyses/{written.analysis_id}.json",
    }
    assert written.candidature_path == folder / f"{SLUG} - Candidature.md"
    assert not list(writer.apps_dir.glob("*.md"))


def test_new_offer_note_projections_and_ids(tmp_path):
    writer = _writer(tmp_path)

    written = _write(writer, company_context="# Fiche")

    paths = ApplicationPaths(writer.apps_dir, SLUG)
    note, body = read_application_note(paths.candidature_md)
    assert note.application_id == written.application_id
    assert note.decision_humaine == "undecided" and note.status == "to_review"
    assert note.decision_modele is True and note.score_chance == 7.5
    assert note.current_analysis_id == written.analysis_id
    assert note.current_generation_id is None
    assert note.company_revision_id == company_revision_id("# Fiche")
    assert note.analysis_completeness == "complete"
    assert body == (
        "\n# Candidature : Acme Corp, Data Engineer\n\n"
        "## Journal\n\n- 2026-11-25 : offre capturée depuis Firefox.\n"
    )
    offre_fm = _front(paths.offre_md)
    assert offre_fm["application_id"] == written.application_id
    assert offre_fm["url"] == URL
    analyse_fm = _front(paths.analyse_md)
    assert analyse_fm["analysis_id"] == written.analysis_id
    assert analyse_fm["company_revision_id"] == company_revision_id("# Fiche")
    assert analyse_fm["application_id"] == written.application_id
    persisted = PersistedAnalysisV2.model_validate_json(
        paths.analysis_json(written.analysis_id).read_text(encoding="utf-8")
    )
    assert persisted.application_id == written.application_id and persisted.url == URL


def test_cli_origin_and_partial_analysis(tmp_path):
    writer = _writer(tmp_path)

    written = _write(writer, origin="cli", analysis_partial=True)

    note, body = read_application_note(written.candidature_path)
    assert note.analysis_completeness == "partial"
    assert note.company_revision_id is None
    assert body.endswith("- 2026-11-25 : offre capturée en ligne de commande.\n")


def test_documents_become_four_sections_and_a_generation_json(tmp_path):
    writer = _writer(tmp_path)

    written = _write(
        writer,
        cover_letter="Madame, Monsieur,",
        outreach=OUTREACH,
        prompt_versions={"analysis": "a1", "generation": "g1", "outreach": "o1"},
    )

    paths = ApplicationPaths(writer.apps_dir, SLUG)
    note, body = read_application_note(paths.candidature_md)
    assert written.generation_id and note.current_generation_id == written.generation_id
    for name in ("letter", "linkedin", "email", "cv"):
        assert body.count(f"<!-- jsm:section {name} -->\n## ") == 1
        assert body.count(f"<!-- jsm:end {name} -->") == 1
    assert (
        "<!-- jsm:section letter -->\n## Lettre de motivation\n\n"
        "Madame, Monsieur,\n<!-- jsm:end letter -->"
    ) in body
    assert "## Accroche LinkedIn\n\nBonjour, votre travail" in body
    assert "## Email d'introduction\n\nObjet : Candidature\n\nBonjour,\n" in body
    assert "## Suggestions CV\n\n### Mots-clés à intégrer\n\n`Python`" in body
    assert body.index("jsm:end cv") < body.index("## Journal")
    generation = PersistedGeneration.model_validate_json(
        paths.generation_json(written.generation_id).read_text(encoding="utf-8")
    )
    assert generation.analysis_id == written.analysis_id
    assert generation.letter == "Madame, Monsieur,"
    assert generation.prompt_versions == {
        "analysis": "a1",
        "generation": "g1",
        "outreach": "o1",
    }
    assert not list(writer.apps_dir.rglob("*.lettre*"))


def test_candidature_round_trip_is_unchanged(tmp_path):
    """Invariant Linter : relire puis réécrire la note ne change aucun octet."""
    writer = _writer(tmp_path)
    written = _write(writer, cover_letter="Lettre", outreach=OUTREACH)
    path = written.candidature_path
    before = path.read_bytes()

    note, body = read_application_note(path)

    assert render_application_note(note, body).encode("utf-8") == before


def test_refresh_preserves_human_fields_and_body_and_archives_analysis(tmp_path):
    writer = _writer(tmp_path)
    first = _write(writer, company_context="# Fiche")
    paths = ApplicationPaths(writer.apps_dir, SLUG)
    # Édition à la main dans Obsidian : décision, statut, tag, note libre.
    note, body = read_application_note(paths.candidature_md)
    note = note.model_copy(
        update={
            "decision_humaine": "apply",
            "status": "to_prepare",
            "tags": ["priorite"],
            "next_action_at": date(2026, 12, 1),
        }
    )
    body = body.replace("## Journal", "## Mes notes\n\nÀ rappeler.\n\n## Journal")
    paths.candidature_md.write_text(
        render_application_note(note, body), encoding="utf-8"
    )
    old_analyse = paths.analyse_md.read_text(encoding="utf-8")
    offre_before = paths.offre_md.read_bytes()
    new_result = _make_result(decision=False, chance=3.0)

    second = writer.write_application(
        new_result,
        URL,
        offer_content="Texte",
        company_context="# Autre fiche",
        offer_date=date(2026, 12, 2),
        refresh=True,
    )

    assert second.application_id == first.application_id
    assert second.analysis_id != first.analysis_id
    assert second.candidature_path == paths.candidature_md
    new_note, new_body = read_application_note(paths.candidature_md)
    assert new_note.decision_humaine == "apply"
    assert new_note.status == "to_prepare"
    assert new_note.tags == ["priorite"]
    assert new_note.next_action_at == date(2026, 12, 1)
    assert new_note.decision_modele is False and new_note.score_chance == 3.0
    assert new_note.current_analysis_id == second.analysis_id
    assert new_note.company_revision_id == company_revision_id("# Autre fiche")
    assert new_body == body + "- 2026-12-02 : réanalyse.\n"
    assert (
        paths.analysis_md(first.analysis_id).read_text(encoding="utf-8") == old_analyse
    )
    assert paths.analysis_json(first.analysis_id).exists()
    assert paths.analysis_json(second.analysis_id).exists()
    assert _front(paths.analyse_md)["analysis_id"] == second.analysis_id
    assert paths.offre_md.read_bytes() == offre_before
    assert len([p for p in writer.apps_dir.iterdir() if p.is_dir()]) == 1


def test_refresh_keeps_existing_document_sections(tmp_path):
    writer = _writer(tmp_path)
    first = _write(writer, cover_letter="Lettre éditée", outreach=OUTREACH)
    before = read_application_note(first.candidature_path)

    second = writer.write_application(
        _make_result(),
        URL,
        cover_letter="Nouvelle lettre",
        outreach=OUTREACH,
        offer_date=TODAY,
        refresh=True,
    )

    note, body = read_application_note(first.candidature_path)
    assert second.generation_id is None
    assert note.current_generation_id == before[0].current_generation_id
    assert "Nouvelle lettre" not in body and "Lettre éditée" in body
    assert (
        len(list(ApplicationPaths(writer.apps_dir, SLUG).documents_dir.glob("*.json")))
        == 1
    )


def test_refresh_adds_documents_when_none_existed(tmp_path):
    writer = _writer(tmp_path)
    _write(writer)

    second = writer.write_application(
        _make_result(), URL, cover_letter="Lettre", offer_date=TODAY, refresh=True
    )

    note, body = read_application_note(second.candidature_path)
    assert note.current_generation_id == second.generation_id
    assert body.index("jsm:end letter") < body.index("## Journal")
    assert body.endswith("- 2026-11-25 : réanalyse.\n")


def test_url_index_sees_flat_offers_and_folders(tmp_path):
    layout = _make_layout(tmp_path)
    writer = ObsidianWriter(layout)
    writer.write(_make_result(company="Flat"), "https://x.com/flat", offer_date=TODAY)
    written = _write(writer)

    fresh = ObsidianWriter(layout)

    assert fresh.url_already_analyzed("https://x.com/flat")
    assert (
        fresh.indexed_slug("https://x.com/flat") == "Flat - Data Engineer - 2026-11-25"
    )
    assert fresh.indexed_application_id("https://x.com/flat") is None
    assert fresh.url_already_analyzed(URL)
    assert fresh.indexed_slug(URL) == SLUG
    assert fresh.indexed_application_id(URL) == written.application_id


def test_same_slug_other_url_gets_a_distinct_folder(tmp_path):
    writer = _writer(tmp_path)
    first = _write(writer)

    other = writer.write_application(
        _make_result(), "https://example.com/job/2", offer_date=TODAY
    )

    assert other.candidature_path.parent != first.candidature_path.parent
    assert other.application_id != first.application_id


def test_slug_cannot_traverse(tmp_path):
    writer = _writer(tmp_path)

    written = writer.write_application(
        _make_result(company="../../etc", position=".."), URL, offer_date=TODAY
    )

    assert written.candidature_path.resolve().is_relative_to(writer.apps_dir.resolve())
    assert not (tmp_path / "etc").exists()


def test_slug_with_dots_is_accepted(tmp_path):
    writer = _writer(tmp_path)

    written = writer.write_application(
        _make_result(position="Head of Data..."), URL, offer_date=TODAY
    )

    assert (
        written.candidature_path.parent.name
        == "Acme Corp - Head of Data... - 2026-11-25"
    )
    assert (
        json.loads(
            ApplicationPaths(writer.apps_dir, written.candidature_path.parent.name)
            .analysis_json(written.analysis_id)
            .read_text(encoding="utf-8")
        )["slug"]
        == written.candidature_path.parent.name
    )


@pytest.mark.parametrize("name", ["Offre", "Analyse", "Candidature"])
def test_slug_from_folder_note_names(name):
    path = Path(f"/v/{SLUG}/{SLUG} - {name}.md")
    assert ObsidianWriter.slug_from_path(path) == SLUG
