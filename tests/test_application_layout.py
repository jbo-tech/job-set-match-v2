"""Tests des chemins du dossier de candidature et de la note de suivi."""

import pytest

from app.application_layout import (
    ApplicationPaths,
    read_application_note,
    render_application_note,
)

SLUG = "Acme - Data Manager - 2026-11-01"

NOTE_TEXT = """---
type: candidature
schema_version: 1
application_id: 7f2e4f3d-1b2c-4d5e-8f90-a1b2c3d4e5f6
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
---

## Suivi

<!-- jsm:section letter -->
Bonjour,
  texte  avec espaces
<!-- jsm:end letter -->
"""


def test_expected_paths(tmp_path):
    p = ApplicationPaths(tmp_path, SLUG)
    assert p.folder == tmp_path / SLUG
    assert p.offre_md.name == f"{SLUG} - Offre.md"
    assert p.analyse_md.name == f"{SLUG} - Analyse.md"
    assert p.candidature_md.name == f"{SLUG} - Candidature.md"
    assert p.annexes == tmp_path / SLUG / "annexes"
    assert p.pdf == tmp_path / SLUG / "annexes" / "Offre.pdf"
    assert p.analyses_dir == tmp_path / SLUG / "annexes" / "analyses"
    assert p.documents_dir == tmp_path / SLUG / "annexes" / "documents"
    assert p.analysis_json("A1").name == "A1.json"
    assert p.analysis_md("A1").parent == p.analyses_dir
    assert p.generation_json("G1") == p.documents_dir / "G1.json"
    assert p.generation_md("G1") == p.documents_dir / "G1.md"


@pytest.mark.parametrize("bad", ["..", ".", "a/b", "a\\b", "../x", ""])
def test_bad_slug_rejected(tmp_path, bad):
    with pytest.raises(ValueError):
        ApplicationPaths(tmp_path, bad)


def test_dots_inside_a_slug_are_legitimate(tmp_path):
    slug = "Acme - Head of Data... - 2026-11-25"
    p = ApplicationPaths(tmp_path, slug)
    assert p.folder == tmp_path / slug
    assert p.candidature_md.parent == p.folder
    assert p.analysis_json("A..1").name == "A..1.json"


@pytest.mark.parametrize("bad", ["..", "a/b", "../../x", "a\\b"])
def test_bad_ids_rejected(tmp_path, bad):
    p = ApplicationPaths(tmp_path, SLUG)
    for method in (p.analysis_json, p.analysis_md, p.generation_json, p.generation_md):
        with pytest.raises(ValueError):
            method(bad)


def test_note_round_trip_preserves_body_and_empty_values(tmp_path):
    path = tmp_path / "note.md"
    path.write_bytes(NOTE_TEXT.encode("utf-8"))
    note, body = read_application_note(path)
    assert body == NOTE_TEXT.split("---\n", 2)[2]
    rendered = render_application_note(note, body)
    assert rendered.endswith(body)
    for line in ("sent_at:\n", "closed_reason:\n", "current_generation_id:\n"):
        assert f"\n{line}" in rendered
    assert "null" not in rendered
    path.write_bytes(rendered.encode("utf-8"))
    note2, body2 = read_application_note(path)
    assert note2 == note
    assert body2 == body


def test_note_without_frontmatter_rejected(tmp_path):
    path = tmp_path / "x.md"
    path.write_text("pas de frontmatter", encoding="utf-8")
    with pytest.raises(ValueError):
        read_application_note(path)
