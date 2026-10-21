"""Tests pour PromptLoader (vault → fallback Python)."""

import os
from pathlib import Path

import pytest

from app.services.prompt_loader import PromptError, PromptLoader, _clean_prompt
from app.vault_layout import VaultLayout, VaultPaths


def _make_layout(tmp_path: Path, prompts: dict[str, str] | None = None) -> VaultLayout:
    vault = tmp_path / "vault"
    vault.mkdir()
    return VaultLayout(
        vault_root=vault,
        paths=VaultPaths(),
        personal_docs={},
        prompts=prompts or {},
    )


class TestCleanPrompt:

    def test_strips_frontmatter(self):
        raw = "---\ncreated: 2026-01-01\n---\n\nContenu du prompt"
        assert _clean_prompt(raw) == "Contenu du prompt"

    def test_strips_heading_after_frontmatter(self):
        raw = "---\nkey: val\n---\n\n# Mon titre\n\nContenu"
        assert _clean_prompt(raw) == "Contenu"

    def test_strips_code_fence(self):
        raw = "---\nkey: val\n---\n\n# Titre\n\n```bash\nContenu dans code\n```"
        assert _clean_prompt(raw) == "Contenu dans code"

    def test_preserves_inner_code_fences(self):
        raw = "Instruction\n\n```json\n{\"key\": 1}\n```\n\nSuite"
        assert "```json" in _clean_prompt(raw)
        assert "Suite" in _clean_prompt(raw)

    def test_no_frontmatter(self):
        assert _clean_prompt("Just text") == "Just text"


class TestPromptLoader:

    def test_loads_from_vault(self, tmp_path):
        layout = _make_layout(tmp_path, {"generation": "prompts/gen.md"})
        prompt_dir = layout.vault_root / "prompts"
        prompt_dir.mkdir()
        (prompt_dir / "gen.md").write_text(
            "---\ncreated: 2026-01-01\n---\n\n# Prompt lettre\n\nContenu du prompt vault"
        )

        loader = PromptLoader(layout)
        result = loader.load("generation")

        assert result == "Contenu du prompt vault"

    def test_invalidate_clears_cache(self, tmp_path):
        layout = _make_layout(tmp_path, {"generation": "prompts/gen.md"})
        prompt_dir = layout.vault_root / "prompts"
        prompt_dir.mkdir()
        (prompt_dir / "gen.md").write_text("---\nk: v\n---\n\n# T\n\nOriginal")

        loader = PromptLoader(layout)
        loader.load("generation")

        (prompt_dir / "gen.md").write_text("---\nk: v\n---\n\n# T\n\nModifié")
        loader.invalidate("generation")
        result = loader.load("generation")

        assert result == "Modifié"

    def test_falls_back_when_key_not_in_prompts(self, tmp_path):
        layout = _make_layout(tmp_path)
        loader = PromptLoader(layout)
        result = loader.load("analysis")

        assert len(result) > 0
        assert "JSON" in result

    def test_unknown_key_raises(self, tmp_path):
        layout = _make_layout(tmp_path)
        loader = PromptLoader(layout)

        with pytest.raises(KeyError, match="inconnu"):
            loader.load("nonexistent")

    def test_vault_prompt_with_code_fence(self, tmp_path):
        layout = _make_layout(tmp_path, {"analysis": "p.md"})
        (layout.vault_root / "p.md").write_text(
            "---\nk: v\n---\n\n# Titre\n\n```bash,python\nContenu prompt\n```"
        )

        loader = PromptLoader(layout)
        assert loader.load("analysis") == "Contenu prompt"

    def test_edit_is_seen_without_invalidate(self, tmp_path):
        layout = _make_layout(tmp_path, {"generation": "gen.md"})
        path = layout.vault_root / "gen.md"
        path.write_text("Original")
        loader = PromptLoader(layout)
        assert loader.load("generation") == "Original"

        # Taille et mtime varient tous deux : le test ne dépend pas de la
        # résolution de l'horloge du système de fichiers.
        before = path.stat()
        path.write_text("Modifié, plus long")
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 5_000_000_000))

        assert loader.load("generation") == "Modifié, plus long"

    def test_unchanged_file_is_not_reread(self, tmp_path, monkeypatch):
        layout = _make_layout(tmp_path, {"generation": "gen.md"})
        (layout.vault_root / "gen.md").write_text("Original")
        loader = PromptLoader(layout)
        reads = []
        original = Path.read_text

        def counting_read(self, *args, **kwargs):
            reads.append(self)
            return original(self, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", counting_read)

        loader.load("generation")
        loader.load("generation")

        assert len(reads) == 1

    def test_declared_key_with_missing_file_raises(self, tmp_path):
        layout = _make_layout(tmp_path, {"generation": "missing/gen.md"})
        loader = PromptLoader(layout)

        with pytest.raises(PromptError, match="generation.*missing/gen.md"):
            loader.load("generation")

    def test_declared_key_with_empty_file_raises(self, tmp_path):
        layout = _make_layout(tmp_path, {"generation": "empty.md"})
        (layout.vault_root / "empty.md").write_text("---\nk: v\n---\n\n# Titre\n\n")
        loader = PromptLoader(layout)

        with pytest.raises(PromptError, match="vide"):
            loader.load("generation")

    def test_file_deleted_after_load_raises(self, tmp_path):
        layout = _make_layout(tmp_path, {"generation": "gen.md"})
        path = layout.vault_root / "gen.md"
        path.write_text("Original")
        loader = PromptLoader(layout)
        loader.load("generation")
        path.unlink()

        with pytest.raises(PromptError):
            loader.load("generation")

    def test_undeclared_key_uses_python_constant(self, tmp_path, caplog):
        from app.prompts import ANALYSIS_PROMPT

        loader = PromptLoader(_make_layout(tmp_path))
        with caplog.at_level("INFO"):
            result = loader.load("analysis")

        assert result == ANALYSIS_PROMPT
        assert "source = code" in caplog.text
