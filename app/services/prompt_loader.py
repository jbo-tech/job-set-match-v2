"""Chargement des prompts depuis le vault Obsidian.

Source de vérité : config.yaml > vault.prompts.
Chaque prompt est un fichier Markdown dans le vault. Le loader lit le contenu,
strip le frontmatter YAML et les blocs de code englobants, et retourne le texte
brut. Une clé déclarée dont le fichier est inutilisable lève `PromptError` ; une
clé non déclarée utilise les constantes Python (app/prompts/).
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from app.vault_layout import VaultLayout

logger = logging.getLogger(__name__)


def _strip_frontmatter(text: str) -> str:
    """Retire le frontmatter YAML (--- ... ---) en tête de fichier."""
    return re.sub(r"\A---\s*\n.*?\n---\s*\n", "", text, count=1, flags=re.DOTALL)


def _strip_outer_code_fence(text: str) -> str:
    """Retire un éventuel bloc de code englobant (```...```)."""
    stripped = text.strip()
    match = re.match(
        r"^```[^\n]*\n(.*)\n```\s*$", stripped, re.DOTALL,
    )
    return match.group(1) if match else stripped


def _strip_heading(text: str) -> str:
    """Retire le premier heading Markdown (# ...) s'il est en première ligne."""
    stripped = text.lstrip()
    if stripped.startswith("#"):
        _, _, rest = stripped.partition("\n")
        return rest.lstrip()
    return text


def _clean_prompt(raw: str) -> str:
    """Pipeline de nettoyage : frontmatter → heading → code fence → strip."""
    text = _strip_frontmatter(raw)
    text = _strip_heading(text)
    text = _strip_outer_code_fence(text)
    return text.strip()


class PromptError(Exception):
    """Prompt déclaré dans `vault.prompts` mais inutilisable (absent, illisible, vide)."""


class PromptLoader:
    """Charge les prompts depuis le vault ; constantes Python pour les clés non déclarées.

    Une clé déclarée dans `vault.prompts` est une promesse : si son fichier est
    absent, illisible ou vide, `load` lève `PromptError` au lieu de retomber
    sur la constante, sans quoi le run tournerait avec un prompt que
    l'utilisateur croit avoir remplacé.
    """

    def __init__(self, vault_layout: VaultLayout) -> None:
        self.vault_layout = vault_layout
        # clé → (signature, texte). Signature = (chemin, mtime_ns, taille) pour
        # une clé du vault, None pour une constante Python.
        self._cache: dict[str, tuple[tuple | None, str]] = {}

    def load(self, key: str) -> str:
        """Retourne le prompt pour `key` (analysis, company, extraction, generation, outreach).

        Clé déclarée : le fichier est relu seulement si sa signature a changé
        (un `stat()` par appel). Clé non déclarée : constante Python.
        """
        if key not in self.vault_layout.prompts:
            cached = self._cache.get(key)
            if cached is not None:
                return cached[1]
            prompt = self._load_fallback(key)
            self._cache[key] = (None, prompt)
            return prompt

        path = self.vault_layout.resolve_prompt(key)
        try:
            st = path.stat()
        except OSError as e:
            self._cache.pop(key, None)
            raise PromptError(
                f"Prompt '{key}' déclaré dans vault.prompts mais fichier inaccessible : "
                f"{path} ({e.strerror or e})"
            ) from e
        signature = (str(path), st.st_mtime_ns, st.st_size)

        cached = self._cache.get(key)
        if cached is not None and cached[0] == signature:
            return cached[1]

        prompt = self._read_vault_prompt(key, path)
        self._cache[key] = (signature, prompt)
        return prompt

    @staticmethod
    def _read_vault_prompt(key: str, path: Path) -> str:
        """Lit et nettoie un fichier de prompt ; lève `PromptError` s'il est inutilisable."""
        try:
            raw = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            raise PromptError(
                f"Prompt '{key}' illisible : {path} ({e})"
            ) from e
        prompt = _clean_prompt(raw)
        if not prompt:
            raise PromptError(f"Prompt '{key}' vide après nettoyage : {path}")

        logger.info("Prompt '%s' chargé depuis le vault (%d chars)", key, len(prompt))
        return prompt

    def _load_fallback(self, key: str) -> str:
        """Charge depuis les constantes Python (app/prompts/)."""
        from app.prompts import (
            ANALYSIS_PROMPT,
            COMPANY_PROMPT,
            EXTRACTION_PROMPT,
            GENERATION_PROMPT,
            OUTREACH_PROMPT,
        )

        fallbacks = {
            "analysis": ANALYSIS_PROMPT,
            "company": COMPANY_PROMPT,
            "extraction": EXTRACTION_PROMPT,
            "generation": GENERATION_PROMPT,
            "outreach": OUTREACH_PROMPT,
        }
        if key not in fallbacks:
            raise KeyError(f"Prompt inconnu et pas de fallback : {key}")

        logger.info(
            "Prompt '%s' non déclaré dans vault.prompts : source = code (app/prompts/), "
            "pas le vault",
            key,
        )
        return fallbacks[key]

    def invalidate(self, key: str | None = None) -> None:
        """Vide le cache (tout ou une clé spécifique)."""
        if key:
            self._cache.pop(key, None)
        else:
            self._cache.clear()
