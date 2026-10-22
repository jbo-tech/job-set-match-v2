"""Tests pour DocumentLoader — l'ordre des blocs système porte le cache.

L'ordre vérifié ici n'est pas cosmétique : le cache Anthropic est indexé sur le
préfixe de la requête. Une instruction propre au service placée avant les
documents donne à chaque service sa propre entrée de cache — mesuré à 0,30 $ sur
un run de 0,39 $. Ces tests verrouillent la propriété qui évite ça.
"""

import os
from pathlib import Path

from app.services.document_loader import DocumentLoader
from app.vault_layout import PersonalDoc, VaultLayout, VaultPaths


def _loader(tmp_path, *, cacheable=True) -> DocumentLoader:
    vault = tmp_path / "vault"
    (vault / "01_Profilage").mkdir(parents=True)
    (vault / "01_Profilage" / "CV.md").write_text("contenu du CV", encoding="utf-8")
    (vault / "01_Profilage" / "Questions.md").write_text("questions clés", encoding="utf-8")
    layout = VaultLayout(
        vault_root=vault,
        paths=VaultPaths(),
        personal_docs={
            "cv": PersonalDoc(path="01_Profilage/CV.md", cache=cacheable),
            "questions": PersonalDoc(path="01_Profilage/Questions.md", cache=False),
        },
    )
    return DocumentLoader(layout)


def test_instruction_comes_last_and_docs_carry_the_breakpoint(tmp_path):
    blocks = _loader(tmp_path).build_system_blocks("INSTRUCTION DU SERVICE")

    assert blocks[0]["cache_control"] == {"type": "ephemeral"}
    assert "contenu du CV" in blocks[0]["text"]
    assert blocks[-1]["text"] == "INSTRUCTION DU SERVICE"
    assert "cache_control" not in blocks[-1]


def test_two_services_share_the_cached_prefix(tmp_path):
    """La propriété qui compte : le préfixe jusqu'au breakpoint est identique."""
    loader = _loader(tmp_path)

    analysis = loader.build_system_blocks("Tu analyses une offre.")
    letter = loader.build_system_blocks("Tu rédiges une lettre.")

    breakpoint_index = next(
        i for i, b in enumerate(analysis) if "cache_control" in b
    )
    assert analysis[: breakpoint_index + 1] == letter[: breakpoint_index + 1]
    # …et seule l'instruction diffère.
    assert analysis[-1] != letter[-1]


def test_non_cacheable_docs_sit_between_cache_and_instruction(tmp_path):
    blocks = _loader(tmp_path).build_system_blocks("INSTRUCTION")

    assert len(blocks) == 3
    assert "questions clés" in blocks[1]["text"]
    assert "cache_control" not in blocks[1]


def test_plain_text_prompt_keeps_the_same_order(tmp_path):
    """Un ordre différent selon le provider rendrait deux runs incomparables."""
    text = _loader(tmp_path).build_system_text("INSTRUCTION DU SERVICE")

    assert text.index("contenu du CV") < text.index("INSTRUCTION DU SERVICE")


def test_without_documents_only_the_instruction_remains(tmp_path):
    vault = tmp_path / "empty"
    vault.mkdir()
    loader = DocumentLoader(VaultLayout(vault_root=vault, paths=VaultPaths(), personal_docs={}))

    assert loader.build_system_blocks("INSTRUCTION") == [
        {"type": "text", "text": "INSTRUCTION"}
    ]
    assert loader.build_system_text("INSTRUCTION") == "INSTRUCTION"


# --- Rechargement quand les sources changent -------------------------------


def _bump_mtime(path, delta_ns=1_000_000_000):
    """Décale le mtime pour ne pas dépendre de la résolution du système de fichiers."""
    st = path.stat()
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + delta_ns))


def test_modified_file_is_reloaded_without_invalidate(tmp_path):
    loader = _loader(tmp_path)
    cv = loader.vault_layout.vault_root / "01_Profilage" / "CV.md"
    assert loader.load()["cv"] == "contenu du CV"

    cv.write_text("CV corrigé, version plus longue", encoding="utf-8")
    _bump_mtime(cv)

    assert loader.load()["cv"] == "CV corrigé, version plus longue"


def test_file_added_under_glob_is_picked_up(tmp_path):
    vault = tmp_path / "vault"
    (vault / "exp").mkdir(parents=True)
    (vault / "exp" / "a.md").write_text("poste A", encoding="utf-8")
    layout = VaultLayout(
        vault_root=vault,
        personal_docs={"exp": PersonalDoc(path="exp/*.md")},
    )
    loader = DocumentLoader(layout)
    assert loader.load()["exp"] == "poste A"

    (vault / "exp" / "b.md").write_text("poste B", encoding="utf-8")

    assert loader.load()["exp"] == "poste A\n\nposte B"


def test_unchanged_files_are_not_reread(tmp_path, monkeypatch):
    loader = _loader(tmp_path)
    reads = []
    original = Path.read_text

    def counting_read_text(self, *args, **kwargs):
        reads.append(self)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", counting_read_text)

    loader.load()
    first = len(reads)
    loader.load()

    assert first == 2
    assert len(reads) == first


def test_invalidate_still_forces_reload(tmp_path, monkeypatch):
    loader = _loader(tmp_path)
    loader.load()
    reads = []
    original = Path.read_text
    monkeypatch.setattr(
        Path, "read_text", lambda self, *a, **k: (reads.append(self), original(self, *a, **k))[1]
    )

    loader.invalidate()
    loader.load()

    assert len(reads) == 2


def test_log_not_repeated_when_nothing_changed(tmp_path, caplog):
    loader = _loader(tmp_path)
    with caplog.at_level("INFO", logger="app.services.document_loader"):
        loader.load()
        loader.load()
    assert sum("Documents perso chargés" in r.message for r in caplog.records) == 1


def test_fingerprint_is_stable_without_modification(tmp_path):
    loader = _loader(tmp_path)

    assert loader.fingerprint() == loader.fingerprint()


def test_fingerprint_follows_an_edit_without_invalidate(tmp_path):
    loader = _loader(tmp_path)
    before = loader.fingerprint()

    cv = tmp_path / "vault" / "01_Profilage" / "CV.md"
    cv.write_text("CV modifié", encoding="utf-8")
    os.utime(cv, ns=(1, 1))  # signature de cache sûrement différente

    assert loader.fingerprint() != before


def test_fingerprint_ignores_touch(tmp_path):
    loader = _loader(tmp_path)
    before = loader.fingerprint()

    cv = tmp_path / "vault" / "01_Profilage" / "CV.md"
    os.utime(cv, ns=(1, 1))
    # Le cache est bien invalidé (nouvelle mtime), le contenu est relu.
    assert loader.fingerprint() == before


def test_fingerprint_changes_when_text_moves_to_another_key(tmp_path):
    layout_a = _loader(tmp_path / "a")
    layout_b = _loader(tmp_path / "b")
    docs = tmp_path / "b" / "vault" / "01_Profilage"
    (docs / "CV.md").write_text("questions clés", encoding="utf-8")
    (docs / "Questions.md").write_text("contenu du CV", encoding="utf-8")

    assert layout_a.fingerprint() != layout_b.fingerprint()
