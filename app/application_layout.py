"""Chemins du dossier de candidature et lecture/écriture de `Candidature.md`.

Structure : voir docs/proposition-structure.md §5.1.
"""

import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from app.models import ApplicationNote
from app.utils.paths import ensure_within

_FRONTMATTER_RE = re.compile(r"\A\s*---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)

# Propriétés natives d'Obsidian : omises du frontmatter écrit quand elles sont absentes.
_OBSIDIAN_BUILTINS = ("tags", "aliases", "cssclasses")


def _check_component(value: str, label: str) -> str:
    """Refuse un composant vide, `.`, `..` ou contenant un séparateur.

    Un `..` inclus dans un nom (« Head of Data... ») est légitime : la
    traversée est bloquée par `ensure_within`, appliqué à chaque chemin.
    """
    if not value or value in (".", "..") or "/" in value or "\\" in value:
        raise ValueError(f"{label} invalide : {value!r}")
    return value


@dataclass(frozen=True)
class ApplicationPaths:
    """Chemins d'un dossier `{apps_dir}/{slug}/`, tous contenus dans `apps_dir`."""

    apps_dir: Path
    slug: str

    def __post_init__(self) -> None:
        _check_component(self.slug, "slug")

    def _within(self, path: Path) -> Path:
        return ensure_within(path, self.apps_dir)

    @property
    def folder(self) -> Path:
        return self._within(self.apps_dir / self.slug)

    @property
    def offre_md(self) -> Path:
        return self._within(self.folder / f"{self.slug} - Offre.md")

    @property
    def analyse_md(self) -> Path:
        return self._within(self.folder / f"{self.slug} - Analyse.md")

    @property
    def candidature_md(self) -> Path:
        return self._within(self.folder / f"{self.slug} - Candidature.md")

    @property
    def annexes(self) -> Path:
        return self._within(self.folder / "annexes")

    @property
    def pdf(self) -> Path:
        return self._within(self.annexes / "Offre.pdf")

    @property
    def analyses_dir(self) -> Path:
        return self._within(self.annexes / "analyses")

    @property
    def documents_dir(self) -> Path:
        return self._within(self.annexes / "documents")

    def analysis_json(self, analysis_id: str) -> Path:
        _check_component(analysis_id, "analysis_id")
        return self._within(self.analyses_dir / f"{analysis_id}.json")

    def analysis_md(self, analysis_id: str) -> Path:
        _check_component(analysis_id, "analysis_id")
        return self._within(self.analyses_dir / f"{analysis_id}.md")

    def generation_json(self, generation_id: str) -> Path:
        _check_component(generation_id, "generation_id")
        return self._within(self.documents_dir / f"{generation_id}.json")

    def generation_md(self, generation_id: str) -> Path:
        _check_component(generation_id, "generation_id")
        return self._within(self.documents_dir / f"{generation_id}.md")


class _EmptyNoneDumper(yaml.SafeDumper):
    """Dumper YAML qui écrit `None` comme une valeur vide (`sent_at:`), pas `null`."""


_EmptyNoneDumper.add_representer(
    type(None),
    lambda dumper, _: dumper.represent_scalar("tag:yaml.org,2002:null", ""),
)


def read_application_note(path: Path) -> tuple[ApplicationNote, str]:
    """Lit `Candidature.md` : (frontmatter validé, corps tel quel)."""
    text = path.read_text(encoding="utf-8")
    match = _FRONTMATTER_RE.match(text)
    if match is None:
        raise ValueError(f"Frontmatter absent : {path}")
    raw = yaml.safe_load(match.group(1))
    if not isinstance(raw, dict):
        raise ValueError(f"Frontmatter illisible : {path}")
    return ApplicationNote.model_validate(raw), text[match.end() :]


def render_application_note(note: ApplicationNote, body: str) -> str:
    """Produit le texte de `Candidature.md` ; `body` est écrit sans modification."""
    data = note.model_dump(mode="python")
    for key in _OBSIDIAN_BUILTINS:
        if data[key] is None:
            del data[key]
    front = yaml.dump(
        data,
        Dumper=_EmptyNoneDumper,
        allow_unicode=True,
        sort_keys=False,
    )
    return f"---\n{front}---\n{body}"
