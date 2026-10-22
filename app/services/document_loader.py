"""Chargement des documents personnels depuis le vault Obsidian.

Source de vérité : `config.yaml` > vault.personal_docs (§6 spec). Chaque entrée
peut pointer vers un fichier unique ou un motif glob (ex: split d'expériences
par poste). Le loader résout le glob en runtime, lit chaque fichier et
concatène le contenu sous une seule clé.

API :
    loader.load() -> dict[str, str]
        Retourne `{key: contenu concaténé}` pour chaque doc perso déclaré.

    loader.build_system_blocks(system_instruction) -> list[dict]
        Construit la liste system messages prête pour l'API Anthropic, en
        séparant les docs cacheables (cache_control ephemeral) des
        non-cacheables (renvoyés à chaque appel sans cache).
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from app.utils.prompt_version import prompt_fingerprint
from app.vault_layout import VaultLayout

logger = logging.getLogger(__name__)


def _xml_escape(text: str) -> str:
    """Échappement minimal pour insertion dans un bloc XML."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _wrap_documents_xml(docs: dict[str, str]) -> str:
    """Wrappe un dict {key: contenu} en bloc `<documents>...</documents>`."""
    parts = []
    for idx, (key, content) in enumerate(docs.items(), start=1):
        escaped = _xml_escape(content)
        parts.append(
            f'<document index="{idx}">'
            f"<source>{key}</source>"
            f"<document_content>{escaped}</document_content>"
            f"</document>"
        )
    return f"<documents>{''.join(parts)}</documents>"


class DocumentLoader:
    """Charge les documents perso depuis vault_layout. Cache invalidé si un fichier change."""

    def __init__(self, vault_layout: VaultLayout) -> None:
        self.vault_layout = vault_layout
        self._dict_cache: dict[str, str] | None = None
        self._signature: tuple | None = None

    def _resolve_all(self) -> dict[str, list[Path]]:
        """Résout les chemins de chaque clé déclarée (glob réévalué à chaque appel)."""
        return {
            key: self.vault_layout.resolve_doc(key)
            for key in self.vault_layout.personal_docs
        }

    @staticmethod
    def _compute_signature(resolved: dict[str, list[Path]]) -> tuple:
        """Signature (chemin, mtime_ns, taille) des fichiers ; `None` si absent."""
        entries = []
        for key, paths in resolved.items():
            for path in paths:
                try:
                    st = path.stat()
                except OSError:
                    entries.append((key, str(path), None, None))
                else:
                    entries.append((key, str(path), st.st_mtime_ns, st.st_size))
        return tuple(entries)

    def load(self) -> dict[str, str]:
        """Retourne `{key: contenu}` pour chaque doc perso déclaré.

        Pour les entrées glob, les fichiers matchés sont triés alphabétiquement
        et concaténés (séparateur `\\n\\n`). Les fichiers absents génèrent un
        warning sans interrompre le chargement.

        Le cache est validé à chaque appel : les chemins sont résolus de
        nouveau (un fichier ajouté sous un glob est vu) et comparés par
        signature (chemin, mtime, taille). Tant que rien ne change, les
        fichiers ne sont pas relus. Coût assumé : un `stat()` par fichier
        déclaré et par appel (de l'ordre de six).
        """
        resolved = self._resolve_all()
        signature = self._compute_signature(resolved)
        if self._dict_cache is not None and signature == self._signature:
            return self._dict_cache

        result: dict[str, str] = {}
        for key, paths in resolved.items():
            contents = []
            for path in paths:
                if not path.exists():
                    logger.warning("Doc perso manquant : %s (clé '%s')", path, key)
                    continue
                contents.append(path.read_text(encoding="utf-8"))
            result[key] = "\n\n".join(contents)

        logger.info(
            "Documents perso chargés : %d clés, %d non vides",
            len(result),
            sum(1 for v in result.values() if v),
        )
        self._dict_cache = result
        self._signature = signature
        return result

    def build_system_blocks(self, system_instruction: str) -> list[dict]:
        """Construit la liste system messages pour Anthropic API.

        Format :
        1. Docs cacheables (XML wrapper, `cache_control: ephemeral`)
        2. Docs non-cacheables (XML wrapper, sans cache — renvoyés à chaque
           appel ; ex: questions clés qui varient peu mais ne valent pas
           le cache breakpoint)
        3. SYSTEM_INSTRUCTION (texte fixe, propre à chaque service)

        **L'instruction de service vient en dernier, et c'est le point.** Le
        cache Anthropic est indexé sur le *préfixe* de la requête : tant que
        l'instruction — différente pour l'analyse, l'entreprise, la lettre et
        l'outreach — occupait le premier bloc, chaque service avait sa propre
        entrée de cache. Mesuré sur un run réel : lettre et outreach écrivaient
        ~35 000 jetons de cache chacune et n'en lisaient aucun, soit 0,30 $ sur
        les 0,39 $ du run (une écriture coûte 1,25× l'entrée, une lecture 0,1×).
        Documents d'abord, le préfixe devient commun aux quatre services.

        Limite assumée : le préfixe couvre **outils puis système**. L'analyse
        d'entreprise expose des outils, la lettre et l'outreach non — ces deux
        familles d'appels ne partageront donc jamais la même entrée.
        """
        docs = self.load()

        cacheable: dict[str, str] = {}
        non_cacheable: dict[str, str] = {}
        for key, content in docs.items():
            if not content:
                continue
            if self.vault_layout.personal_docs[key].cache:
                cacheable[key] = content
            else:
                non_cacheable[key] = content

        blocks: list[dict] = []

        if cacheable:
            blocks.append(
                {
                    "type": "text",
                    "text": _wrap_documents_xml(cacheable),
                    "cache_control": {"type": "ephemeral"},
                }
            )

        if non_cacheable:
            blocks.append(
                {
                    "type": "text",
                    "text": _wrap_documents_xml(non_cacheable),
                }
            )

        blocks.append({"type": "text", "text": system_instruction})

        return blocks

    def build_system_text(self, system_instruction: str) -> str:
        """Build a plain-text system prompt (for non-Anthropic providers).

        Concatenates all docs as XML + instruction, ignoring cache flags. Même
        ordre que `build_system_blocks` : deux ordres selon le provider
        rendraient incomparables deux runs du même prompt.
        """
        docs = self.load()
        non_empty = {k: v for k, v in docs.items() if v}
        if not non_empty:
            return system_instruction
        return f"{_wrap_documents_xml(non_empty)}\n\n{system_instruction}"

    def fingerprint(self) -> str:
        """Empreinte du contenu réellement envoyé au modèle.

        Porte sur les couples (clé, contenu) dans l'ordre de `personal_docs`,
        et non sur les dates de fichiers : un `touch` ou une réécriture sans
        changement de caractère laisse l'empreinte intacte. Les documents
        vides ne sont pas envoyés au modèle, ils sont donc ignorés. Passe par
        `load()` : l'empreinte suit une édition sans redémarrage.
        """
        sent = [[key, content] for key, content in self.load().items() if content]
        return prompt_fingerprint(json.dumps(sent, ensure_ascii=False))

    def get(self, key: str) -> str:
        """Raccourci pour `load()[key]`. Retourne `""` si la clé est inconnue."""
        return self.load().get(key, "")

    def invalidate(self) -> None:
        """Force le rechargement au prochain `load()`."""
        self._dict_cache = None
        self._signature = None
