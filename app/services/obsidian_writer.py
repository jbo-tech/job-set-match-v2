"""Écriture des résultats d'analyse dans le vault Obsidian.

Une analyse écrit le dossier de candidature `{vault_root}/{paths.applications}/{slug}/`
(`write_application`, voir docs/proposition-structure.md §5) : Offre.md, Analyse.md,
Candidature.md (suivi + lettre et outreach) et `annexes/` (PDF, JSON d'analyse et de
génération). L'ancien format à plat (`write`, `write_documents`) n'est plus écrit
par une analyse ; il reste lu (index d'URL) et sert encore `Pipeline.generate`.

Slug : `{Entreprise} - {Poste} - {YYYY-MM-DD}` (espaces et accents préservés).

Garde-fous :
- Slugification des segments (vault_slug)
- Vérification path traversal via Path.resolve()
- Cache anti-redondance par URL (scan des *.offre.md à plat et des dossiers)
- Format à plat : versioning analyse (.analyse.v2.md, .v3.md…)
"""

import hashlib
import logging
import re
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

import yaml

from app.application_layout import (
    _FRONTMATTER_RE,
    ApplicationPaths,
    read_application_note,
    render_application_note,
)
from app.models import (
    AnalysisResult,
    ApplicationNote,
    CvSuggestions,
    OutreachResult,
    PersistedAnalysis,
    PersistedAnalysisV2,
    PersistedGeneration,
)
from app.utils.ids import company_revision_id, new_application_id, new_revision_id
from app.utils.paths import ensure_within, vault_slug
from app.vault_layout import VaultLayout

logger = logging.getLogger(__name__)

# Clés de métadonnées acceptées dans le frontmatter du rapport d'entreprise.
_COMPANY_META_KEYS = ("secteur", "taille", "maturite_data", "score_culture")
_COMPANY_SIZES = ("TPE", "PME", "ETI", "grand groupe")


# Début de tout marqueur de section de document dans `Candidature.md`.
SECTION_MARKER = "<!-- jsm:section "
_JOURNAL_RE = re.compile(r"^## Journal[ \t]*$", re.MULTILINE)


# Sections de documents, par document demandé (`letter`, `outreach`).
DOCUMENT_SECTIONS = {
    "letter": ("letter",),
    "outreach": ("linkedin", "email", "cv"),
}
_SECTION_MARKER_RE = re.compile(r"<!-- jsm:(section|end) (\w+) -->")
# Statuts de suivi à partir desquels un document est réputé envoyé.
_SENT_STATUSES = ("sent", "interview", "closed")


class MalformedSectionsError(ValueError):
    """Marqueurs de section incohérents dans `Candidature.md` : rien n'est écrit."""


class MissingAnalysisError(Exception):
    """Aucun JSON d'analyse persisté pour ce slug."""


@dataclass(frozen=True)
class _IndexedOffer:
    """Offre déjà présente au vault : à plat (`application_id` None) ou en dossier."""

    slug: str
    path: Path
    application_id: str | None = None


@dataclass(frozen=True)
class GeneratedDocumentsWrite:
    """Résultat de `write_generated_documents`."""

    candidature_path: Path
    generation_id: str
    regenerated: tuple[str, ...]
    archive_path: Path | None


@dataclass(frozen=True)
class ApplicationWrite:
    """Résultat de `write_application` : chemins et identifiants du dossier écrit."""

    candidature_path: Path
    application_id: str
    analysis_id: str
    company_revision_id: str | None
    generation_id: str | None


class ObsidianWriter:
    """Persiste les artefacts d'analyse dans le vault Obsidian."""

    def __init__(self, layout: VaultLayout) -> None:
        self.vault_root = layout.vault_root
        self.apps_dir = self.vault_root / layout.paths.applications
        self.companies_dir = self.vault_root / layout.paths.companies
        self._url_index: dict[str, _IndexedOffer] = {}
        self._build_url_index()

    def _build_url_index(self) -> None:
        """Construit l'index URL → offre au démarrage (scan unique).

        Voit l'ancien format à plat (`{slug}.offre.md`) et les dossiers
        (`{slug}/{slug} - Offre.md`) : une offre déjà analysée reste dédupliquée.
        """
        if not self.apps_dir.exists():
            return
        for offre_file in self.apps_dir.glob("*.offre.md"):
            self._index_offer(offre_file, self.slug_from_path(offre_file))
        for offre_file in self.apps_dir.glob("*/* - Offre.md"):
            slug = offre_file.parent.name
            if offre_file.name == f"{slug} - Offre.md":
                self._index_offer(offre_file, slug)
        if self._url_index:
            logger.info("Index URL chargé : %d offres existantes", len(self._url_index))

    def _index_offer(self, offre_file: Path, slug: str) -> None:
        """Indexe une offre par son URL ; un fichier illisible est ignoré."""
        try:
            fm = self._read_frontmatter(offre_file)
            if fm and fm.get("url"):
                folder = offre_file.name.endswith(" - Offre.md")
                application_id = fm.get("application_id") if folder else None
                self._url_index[fm["url"]] = _IndexedOffer(
                    slug, offre_file, application_id
                )
        except Exception:
            return

    def company_exists(self, company_name: str) -> bool:
        """Vérifie si une fiche entité existe déjà pour cette entreprise."""
        if not self.companies_dir.exists():
            return False
        filename = f"{vault_slug(company_name)}.md"
        return (self.companies_dir / filename).exists()

    @staticmethod
    def slug_from_path(path: Path) -> str:
        """Dérive le slug d'un fichier à plat (`{slug}.offre.md`, `{slug}.analyse[.vN].md`)
        ou d'une note de dossier (`{slug} - Offre|Analyse|Candidature.md`)."""
        name = re.sub(r"\.(offre|analyse)(\.v\d+)?\.(md|json)$", "", path.name)
        return re.sub(r" - (Offre|Analyse|Candidature)\.md$", "", name)

    def indexed_slug(self, url: str) -> str | None:
        """Slug de l'offre déjà indexée pour cette URL, None si inconnue."""
        entry = self._url_index.get(url)
        return entry.slug if entry else None

    def indexed_application_id(self, url: str) -> str | None:
        """`application_id` de l'offre indexée, None si inconnue ou à plat."""
        entry = self._url_index.get(url)
        return entry.application_id if entry else None

    def has_documents(self, url: str) -> bool:
        """Vrai si le dossier indexé pour cette URL porte déjà des sections de documents."""
        entry = self._url_index.get(url)
        if entry is None or entry.application_id is None:
            return False
        paths = ApplicationPaths(self.apps_dir, entry.slug)
        if not paths.candidature_md.exists():
            return False
        _, body = read_application_note(paths.candidature_md)
        return SECTION_MARKER in body

    def read_analysis(self, slug: str) -> PersistedAnalysis:
        """Relit le JSON d'analyse de plus haute version (v2 > base).

        Lève `MissingAnalysisError` si aucun JSON n'existe, et `ValueError` si
        le slug sort du dossier des candidatures.
        """
        ensure_within(self.apps_dir / slug, self.apps_dir)
        latest = self._latest_version(self.apps_dir / f"{slug}.analyse", ".json")
        if latest is None:
            raise MissingAnalysisError(
                f"Aucun JSON d'analyse pour « {slug} » : l'analyse est antérieure "
                "à la persistance JSON, relancer une analyse avec --refresh."
            )
        return PersistedAnalysis.model_validate_json(latest.read_text(encoding="utf-8"))

    def application_paths(self, slug: str) -> ApplicationPaths | None:
        """Chemins du dossier `{apps}/{slug}/` s'il existe, None sinon (slug à plat).

        Lève `ValueError` si le slug sort du dossier des candidatures.
        """
        paths = ApplicationPaths(self.apps_dir, slug)
        return paths if paths.candidature_md.is_file() else None

    def read_application_for_generation(
        self, slug: str
    ) -> tuple[ApplicationNote, PersistedAnalysisV2, set[str]]:
        """Note, analyse courante et sections présentes d'un dossier, avant tout appel LLM.

        Lève `MalformedSectionsError` si les marqueurs sont incohérents et
        `MissingAnalysisError` si le JSON de l'analyse courante est absent.
        """
        paths = ApplicationPaths(self.apps_dir, slug)
        note, body = read_application_note(paths.candidature_md)
        present = set(_find_sections(body))
        json_path = paths.analysis_json(note.current_analysis_id)
        if not json_path.is_file():
            raise MissingAnalysisError(
                f"JSON d'analyse introuvable : {json_path.name} "
                "(relancer une analyse avec --refresh)."
            )
        persisted = PersistedAnalysisV2.model_validate_json(
            json_path.read_text(encoding="utf-8")
        )
        return note, persisted, present

    def write_generated_documents(
        self,
        slug: str,
        cover_letter: str | None,
        outreach: OutreachResult | None,
        *,
        company_revision: str | None,
        context_outdated: bool,
        prompt_versions: dict[str, str],
        docs_version: str | None,
        today: date | None = None,
    ) -> GeneratedDocumentsWrite | None:
        """Remplace, section par section, les documents générés de `Candidature.md`.

        Un document sans contenu n'est pas remplacé. Le texte hors des sections
        remplacées est conservé octet pour octet. Une section modifiée à la
        main (`edited`) ou un dossier envoyé (`sent`) est archivé avant
        remplacement dans `annexes/documents/{current_generation_id}.md`.
        Retourne None si aucun document n'avait de contenu.
        """
        paths = ApplicationPaths(self.apps_dir, slug)
        note, body = read_application_note(paths.candidature_md)
        new_blocks = {
            _block_name(block): block
            for block in _render_document_sections(cover_letter, outreach)
        }
        groups = [
            doc
            for doc, names in DOCUMENT_SECTIONS.items()
            if any(name in new_blocks for name in names)
        ]
        if not groups:
            return None

        spans = _find_sections(body)
        previous = self._read_generation(paths, note.current_generation_id)
        previous_blocks: dict[str, str] = {}
        if previous is not None:
            previous_blocks = {
                _block_name(block): block
                for block in _render_document_sections(previous.letter, previous.outreach)
            }
        sent = note.sent_at is not None or note.status in _SENT_STATUSES
        replaced = [
            name for doc in groups for name in DOCUMENT_SECTIONS[doc] if name in spans
        ]
        edited = any(
            previous_blocks.get(name) != body[spans[name][0] : spans[name][1]]
            for name in replaced
        )

        archive_path = None
        archive_text = ""
        if replaced and (edited or sent):
            archive_text = "\n\n".join(
                body[spans[name][0] : spans[name][1]] for name in replaced
            )
            archive_path = self._free_archive_path(paths, note.current_generation_id)
        new_body = _replace_sections(body, spans, new_blocks, groups)

        generation_id = new_revision_id()
        # Un document non régénéré garde le contenu de la génération précédente.
        generation = PersistedGeneration(
            generation_id=generation_id,
            application_id=note.application_id,
            analysis_id=note.current_analysis_id,
            company_revision_id=company_revision,
            letter=cover_letter if "letter" in groups else (previous.letter if previous else None),
            outreach=outreach if "outreach" in groups else (previous.outreach if previous else None),
            prompt_versions=prompt_versions,
            docs_version=docs_version,
            generated_at=datetime.now(),
        )
        paths.documents_dir.mkdir(parents=True, exist_ok=True)
        if archive_path is not None:
            archive_path.write_text(archive_text + "\n", encoding="utf-8")
        paths.generation_json(generation_id).write_text(
            generation.model_dump_json(indent=2), encoding="utf-8"
        )

        updates: dict = {"current_generation_id": generation_id}
        if context_outdated:
            updates["context_outdated"] = True
        day = today or date.today()
        new_body = _append_journal_line(
            new_body, f"- {day:%Y-%m-%d} : documents générés ({', '.join(groups)})."
        )
        paths.candidature_md.write_text(
            render_application_note(note.model_copy(update=updates), new_body),
            encoding="utf-8",
        )
        return GeneratedDocumentsWrite(
            candidature_path=paths.candidature_md,
            generation_id=generation_id,
            regenerated=tuple(groups),
            archive_path=archive_path,
        )

    @staticmethod
    def _read_generation(
        paths: ApplicationPaths, generation_id: str | None
    ) -> PersistedGeneration | None:
        """JSON de la génération courante, None s'il n'existe pas."""
        if generation_id is None:
            return None
        path = paths.generation_json(generation_id)
        if not path.is_file():
            return None
        return PersistedGeneration.model_validate_json(path.read_text(encoding="utf-8"))

    @staticmethod
    def _free_archive_path(paths: ApplicationPaths, generation_id: str | None) -> Path:
        """`{generation_id}.md`, ou `-2`, `-3`… si l'archive existe déjà (jamais écrasée)."""
        base = generation_id or "sans-generation"
        candidate = paths.generation_md(base)
        number = 2
        while candidate.exists():
            candidate = paths.generation_md(f"{base}-{number}")
            number += 1
        return candidate

    def read_company_report(self, company_name: str) -> str | None:
        """Corps (sans frontmatter) de la dernière fiche entité, None si absente."""
        latest = self._latest_version(
            self.companies_dir / vault_slug(company_name), ".md"
        )
        if latest is None:
            return None
        text = latest.read_text(encoding="utf-8")
        match = _FRONTMATTER_RE.match(text)
        return text[match.end() :].lstrip("\n") if match else text

    @staticmethod
    def _latest_version(base: Path, suffix: str) -> Path | None:
        """Fichier existant de plus haute version : `{base}.vN{suffix}` (N max) puis `{base}{suffix}`."""
        for i in range(99, 1, -1):
            candidate = base.with_name(f"{base.name}.v{i}{suffix}")
            if candidate.exists():
                return candidate
        plain = base.with_name(f"{base.name}{suffix}")
        return plain if plain.exists() else None

    def url_already_analyzed(self, url: str) -> bool:
        """Vérifie si une offre avec cette URL existe déjà dans le vault (O(1))."""
        return url in self._url_index

    def write(
        self,
        result: AnalysisResult,
        url: str,
        offer_content: str = "",
        company_report: str | None = None,
        cover_letter: str | None = None,
        outreach: OutreachResult | None = None,
        pdf_bytes: bytes | None = None,
        offer_date: date | None = None,
        analysis_meta: dict | None = None,
        refresh: bool = False,
    ) -> Path:
        """Écrit les artefacts dans le vault. Retourne le chemin du fichier `.analyse.md`.

        C'est ce fichier, et non le dossier applications, qui porte le seul
        signal de qualité réel : le `status` mis à jour à la main dans Obsidian
        (`pending` → `applied`/`interview`/`rejected`…). Le relier au run permet
        de retrouver cette vérité terrain depuis `runs.jsonl`.

        `analysis_meta` (optionnel) : attribution de l'analyse — `prompt_version`,
        `model`, `temperature`, `cost_usd` — écrite dans le frontmatter `.analyse.md`.

        `refresh` : sur un run de rafraîchissement, une fiche entité déjà présente
        n'est pas écrasée (annotations manuelles possibles) ; le nouveau rapport
        est écrit en version (`{Entreprise}.v2.md`, `.v3.md`…).
        """
        offer_date = offer_date or date.today()
        slug = _make_slug(result, url, offer_date)

        self.apps_dir.mkdir(parents=True, exist_ok=True)
        ensure_within(self.apps_dir / slug, self.vault_root)

        self._write_offre_md(slug, result, url, offer_content, offer_date)
        analyse_path = self._write_analyse_md(
            slug, result, url, offer_date, analysis_meta
        )
        self._write_analyse_json(
            analyse_path, slug, result, url, offer_content, offer_date, analysis_meta
        )

        if cover_letter or outreach:
            self._write_lettre_md(
                slug, result, cover_letter, outreach, offer_date, refresh=refresh
            )

        if pdf_bytes:
            (self.apps_dir / f"{slug}.pdf").write_bytes(pdf_bytes)

        if company_report:
            self._write_company_md(
                result.jobSummary.jobCompany,
                company_report,
                offer_date,
                refresh=refresh,
            )

        logger.info("Écriture vault : %s", analyse_path)
        return analyse_path

    def write_application(
        self,
        result: AnalysisResult,
        url: str,
        offer_content: str = "",
        company_report: str | None = None,
        company_context: str | None = None,
        cover_letter: str | None = None,
        outreach: OutreachResult | None = None,
        pdf_bytes: bytes | None = None,
        offer_date: date | None = None,
        analysis_meta: dict | None = None,
        prompt_versions: dict[str, str] | None = None,
        refresh: bool = False,
        origin: str = "plugin",
        analysis_partial: bool = False,
    ) -> ApplicationWrite:
        """Écrit le dossier de candidature `{apps}/{slug}/` (§5, §6, §9).

        Nouvelle offre : Offre.md, Analyse.md, Candidature.md, JSON d'analyse,
        PDF, et sections de documents (+ JSON de génération) si fournis.

        `refresh` sur un dossier existant (retrouvé par son URL) : nouvelle
        analyse (l'ancienne `Analyse.md` est archivée sous son identifiant),
        mise à jour des seules projections de `Candidature.md`, une ligne de
        journal ajoutée ; champs humains et corps sont conservés, `Offre.md`
        aussi. Si `Candidature.md` porte déjà des sections de documents, les
        documents fournis sont ignorés (la régénération est une autre étape).

        `company_report` : fiche fraîche à écrire dans 02_Companies.
        `company_context` : fiche réellement utilisée (fraîche ou du vault),
        dont l'empreinte devient `company_revision_id`.
        `analysis_partial` : l'étape entreprise a échoué.
        """
        today = offer_date or date.today()
        known = self._url_index.get(url) if refresh else None
        known_slug = known.slug if known and known.application_id else None
        slug = known_slug or _make_slug(result, url, today)
        self.apps_dir.mkdir(parents=True, exist_ok=True)
        paths = ApplicationPaths(self.apps_dir, slug)
        if known_slug is None and paths.candidature_md.exists():
            # Autre offre, même entreprise, même poste, même jour.
            slug = f"{slug}-{hashlib.sha256(url.encode()).hexdigest()[:4]}"
            paths = ApplicationPaths(self.apps_dir, slug)
            if paths.candidature_md.exists():
                raise FileExistsError(f"Dossier déjà existant : {paths.folder}")

        previous: tuple[ApplicationNote, str] | None = None
        if paths.candidature_md.exists():
            previous = read_application_note(paths.candidature_md)
        application_id = previous[0].application_id if previous else new_application_id()
        analysis_id = new_revision_id()
        # Une seule définition de « la fiche utilisée » : le corps stocké dans le vault
        # (celui que relira `generate`), pas le rapport brut du LLM (frontmatter YAML éventuel).
        if company_report:
            self._write_company_md(
                result.jobSummary.jobCompany, company_report, today, refresh=refresh
            )
        stored_company = self.read_company_report(result.jobSummary.jobCompany)
        company_used = stored_company or company_context
        company_revision = company_revision_id(company_used) if company_used else None

        paths.analyses_dir.mkdir(parents=True, exist_ok=True)
        if previous is not None and paths.analyse_md.exists():
            archive = paths.analysis_md(previous[0].current_analysis_id)
            if archive.exists():
                raise FileExistsError(f"Archive d'analyse déjà existante : {archive}")
            paths.analyse_md.replace(archive)

        meta = analysis_meta or {}
        persisted = PersistedAnalysisV2(
            application_id=application_id,
            analysis_id=analysis_id,
            company_revision_id=company_revision,
            slug=slug,
            url=url,
            analyzed_at=today,
            prompt_version=meta.get("prompt_version"),
            docs_version=meta.get("docs_version"),
            analysis=result,
            offer_content=offer_content or result.offerContent,
        )
        paths.analysis_json(analysis_id).write_text(
            persisted.model_dump_json(indent=2), encoding="utf-8"
        )
        frontmatter = {
            **self._analyse_frontmatter(slug, result, today, analysis_meta),
            "application_id": application_id,
            "analysis_id": analysis_id,
            "company_revision_id": company_revision,
        }
        self._write_md(
            paths.analyse_md,
            frontmatter,
            _render_analyse_body(result, offer_note=f"{slug} - Offre"),
        )

        if pdf_bytes and not paths.pdf.exists():
            paths.annexes.mkdir(parents=True, exist_ok=True)
            paths.pdf.write_bytes(pdf_bytes)

        sections = _render_document_sections(cover_letter, outreach)
        if sections and previous is not None and SECTION_MARKER in previous[1]:
            logger.warning(
                "Documents déjà présents dans %s : non régénérés (réanalyse)",
                paths.candidature_md.name,
            )
            sections = []
        generation_id = None
        if sections:
            generation_id = new_revision_id()
            generation = PersistedGeneration(
                generation_id=generation_id,
                application_id=application_id,
                analysis_id=analysis_id,
                company_revision_id=company_revision,
                letter=cover_letter,
                outreach=outreach,
                prompt_versions=prompt_versions or {},
                docs_version=meta.get("docs_version"),
                generated_at=datetime.now(),
            )
            paths.documents_dir.mkdir(parents=True, exist_ok=True)
            paths.generation_json(generation_id).write_text(
                generation.model_dump_json(indent=2), encoding="utf-8"
            )

        js = result.jobSummary
        should_apply = result.strategicRecommendations.shouldApply
        projections = {
            "decision_modele": should_apply.decision,
            "score_chance": should_apply.chanceRating,
            "current_analysis_id": analysis_id,
            "company_revision_id": company_revision,
            "analysis_completeness": "partial" if analysis_partial else "complete",
        }
        if previous is None:
            note = ApplicationNote(
                application_id=application_id,
                entreprise=js.jobCompany,
                poste=js.jobTitle,
                source_url=url,
                current_generation_id=generation_id,
                **projections,
            )
            body = f"\n# Candidature : {js.jobCompany}, {js.jobTitle}\n\n"
            if sections:
                body += "\n\n".join(sections) + "\n\n"
            origin_label = "en ligne de commande" if origin == "cli" else "depuis Firefox"
            body += f"## Journal\n\n- {today:%Y-%m-%d} : offre capturée {origin_label}.\n"
        else:
            note, body = previous
            if generation_id is not None:
                projections["current_generation_id"] = generation_id
                body = _insert_before_journal(body, "\n\n".join(sections))
            note = note.model_copy(update=projections)
            body = _append_journal_line(body, f"- {today:%Y-%m-%d} : réanalyse.")
        paths.candidature_md.write_text(
            render_application_note(note, body), encoding="utf-8"
        )

        # Offre.md en dernier : c'est lui qui alimente l'index d'URL.
        if not paths.offre_md.exists():
            offre_fm, offre_body = self._offre_note(slug, result, url, offer_content, today)
            self._write_md(
                paths.offre_md, {**offre_fm, "application_id": application_id}, offre_body
            )
        self._url_index[url] = _IndexedOffer(slug, paths.offre_md, application_id)

        logger.info("Écriture dossier : %s", paths.folder)
        return ApplicationWrite(
            candidature_path=paths.candidature_md,
            application_id=application_id,
            analysis_id=analysis_id,
            company_revision_id=company_revision,
            generation_id=generation_id,
        )

    def _write_offre_md(
        self,
        slug: str,
        result: AnalysisResult,
        url: str,
        offer_content: str,
        offer_date: date,
    ) -> None:
        target = self.apps_dir / f"{slug}.offre.md"
        if target.exists():
            logger.info("offre.md déjà existant, skip : %s", target.name)
            return

        frontmatter, body = self._offre_note(slug, result, url, offer_content, offer_date)
        self._write_md(target, frontmatter, body)
        self._url_index[url] = _IndexedOffer(slug, target)

    def _offre_note(
        self,
        slug: str,
        result: AnalysisResult,
        url: str,
        offer_content: str,
        offer_date: date,
    ) -> tuple[dict, str]:
        """Frontmatter et corps de l'offre, communs au format à plat et au dossier."""
        js = result.jobSummary
        company_link = f"[[{self.companies_dir.name}/{vault_slug(js.jobCompany)}]]"
        frontmatter = {
            "type": "offre",
            "slug": slug,
            "url": url,
            "source": _extract_domain(url),
            "extracted_at": offer_date,
            "entreprise": company_link,
            "poste": js.jobTitle,
            "localisation": js.jobLocation,
        }
        body = f"# [{js.jobCompany}] {js.jobTitle}\n\n"
        body += f"{company_link} — {js.jobLocation}\n\n"
        body += offer_content or result.offerContent or ""
        return frontmatter, body

    def _write_analyse_md(
        self,
        slug: str,
        result: AnalysisResult,
        url: str,
        offer_date: date,
        analysis_meta: dict | None = None,
    ) -> Path:
        target = self.apps_dir / f"{slug}.analyse.md"
        if target.exists():
            target = self._next_version(self.apps_dir / f"{slug}.analyse")

        frontmatter = self._analyse_frontmatter(slug, result, offer_date, analysis_meta)
        self._write_md(target, frontmatter, _render_analyse_body(result))
        return target

    def _analyse_frontmatter(
        self,
        slug: str,
        result: AnalysisResult,
        offer_date: date,
        analysis_meta: dict | None,
    ) -> dict:
        """Frontmatter de l'analyse, commun au format à plat et au dossier."""
        js = result.jobSummary
        sr = result.strategicRecommendations
        company_link = f"[[{self.companies_dir.name}/{vault_slug(js.jobCompany)}]]"
        frontmatter = {
            "type": "analyse",
            "slug": slug,
            "entreprise": company_link,
            "poste": js.jobTitle,
            "analyzed_at": offer_date,
            "status": "pending",
            "score_total": result.score_total,
            "score_chance": sr.shouldApply.chanceRating,
            "score_interet": result.careerFitAnalysis.careerDevelopmentRating,
            "score_adequation": result.profileMatchAssessment.matchCompatibilityRating,
            "score_succes": result.competitiveProfile.successProbabilityRating,
            "decision": sr.shouldApply.decision,
        }
        # Attribution (optionnelle) : version de prompt + modèle + température + coût,
        # pour comparer les versions de prompt depuis le vault (Obsidian Bases).
        if analysis_meta:
            for key in ("prompt_version", "model", "temperature", "cost_usd"):
                if analysis_meta.get(key) is not None:
                    frontmatter[key] = analysis_meta[key]
        return frontmatter

    @staticmethod
    def _write_analyse_json(
        analyse_path: Path,
        slug: str,
        result: AnalysisResult,
        url: str,
        offer_content: str,
        offer_date: date,
        analysis_meta: dict | None,
    ) -> None:
        """Écrit `{slug}.analyse[.vN].json`, même racine que le `.analyse.md` écrit."""
        meta = analysis_meta or {}
        persisted = PersistedAnalysis(
            slug=slug,
            url=url,
            analyzed_at=offer_date,
            prompt_version=meta.get("prompt_version"),
            docs_version=meta.get("docs_version"),
            analysis=result,
            offer_content=offer_content or result.offerContent,
        )
        target = analyse_path.with_suffix(".json")
        target.write_text(persisted.model_dump_json(indent=2), encoding="utf-8")

    def _write_lettre_md(
        self,
        slug: str,
        result: AnalysisResult,
        cover_letter: str | None,
        outreach: OutreachResult | None,
        offer_date: date,
        refresh: bool = False,
    ) -> Path:
        target = self.apps_dir / f"{slug}.lettre.md"
        # `lettre_status` et `sent_at` sont tenus à la main : sur un refresh,
        # la lettre existante reste intacte et le nouveau brouillon est versionné.
        if refresh and target.exists():
            target = self._next_version(self.apps_dir / f"{slug}.lettre")
        js = result.jobSummary
        company_link = f"[[{self.companies_dir.name}/{vault_slug(js.jobCompany)}]]"
        frontmatter = {
            "type": "lettre",
            "slug": slug,
            "entreprise": company_link,
            "poste": js.jobTitle,
            "generated_at": offer_date,
            "lettre_status": "draft",
            "sent_at": None,
        }
        body = f"# Candidature — {js.jobTitle} @ {company_link}\n\n"

        if cover_letter:
            body += f"## Lettre de motivation\n\n{cover_letter}\n\n"

        if outreach:
            body += _render_outreach(outreach)

        self._write_md(target, frontmatter, body)
        return target

    def write_documents(
        self,
        slug: str,
        result: AnalysisResult,
        cover_letter: str | None,
        outreach: OutreachResult | None,
        offer_date: date,
    ) -> Path | None:
        """Écrit lettre et outreach d'une offre déjà analysée, sans toucher au reste.

        Chemin non destructif : une `.lettre.md` existante peut porter un
        `lettre_status` ou un `sent_at` tenus à la main, le nouveau brouillon
        est donc toujours versionné (`.lettre.v2.md`…). Retourne le fichier
        écrit, None si rien n'était à écrire.
        """
        if not (cover_letter or outreach):
            return None
        ensure_within(self.apps_dir / slug, self.apps_dir)
        return self._write_lettre_md(
            slug, result, cover_letter, outreach, offer_date, refresh=True
        )

    def _write_company_md(
        self,
        company_name: str,
        report: str,
        offer_date: date,
        refresh: bool = False,
    ) -> None:
        """Écrit la fiche entité dans 02_Companies/.

        Fiche absente : création. Fiche présente : skip, sauf `refresh` où le
        rapport est écrit en nouvelle version, l'originale restant intacte.

        Le frontmatter porte type, nom, slug, analyzed_at (écrits par le code,
        jamais écrasés) puis secteur, taille, maturite_data, score_culture
        extraits du bloc YAML qui ouvre le rapport, s'il est présent et valide.
        """
        self.companies_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{vault_slug(company_name)}.md"
        target = self.companies_dir / filename
        frontmatter = {
            "type": "entreprise",
            "nom": company_name,
            "slug": vault_slug(company_name),
            "analyzed_at": offer_date,
        }
        is_new = not target.exists()
        if not is_new:
            if not refresh:
                logger.info("Fiche entité existante, skip : %s", target.name)
                return
            target = self._next_version(self.companies_dir / vault_slug(company_name))
        meta, report = self._split_company_report(report)
        self._write_md(target, {**meta, **frontmatter}, report)
        if not is_new:
            return
        logger.info("Fiche entité créée : %s", target.name)

    @staticmethod
    def _split_company_report(report: str) -> tuple[dict, str]:
        """Sépare le bloc frontmatter du rapport et valide ses métadonnées.

        Retourne (métadonnées retenues, corps). Sans bloc exploitable, retourne
        ({}, rapport inchangé) : cette étape ne doit jamais faire échouer l'écriture.
        """
        match = _FRONTMATTER_RE.match(report)
        if match is None:
            logger.info(
                "Rapport d'entreprise sans métadonnées (pas de bloc frontmatter)"
            )
            return {}, report
        try:
            raw = yaml.safe_load(match.group(1))
        except yaml.YAMLError as exc:
            logger.info(
                "Rapport d'entreprise sans métadonnées (YAML illisible : %s)", exc
            )
            return {}, report
        if not isinstance(raw, dict):
            logger.info("Rapport d'entreprise sans métadonnées (bloc non mappé)")
            return {}, report

        meta: dict = {}
        for key, value in raw.items():
            if key not in _COMPANY_META_KEYS:
                logger.warning(
                    "Clé de métadonnées ignorée (hors liste blanche) : %s", key
                )
                continue
            if key == "taille":
                value = _canonical_company_size(value)
            if value is not None and not _is_valid_company_meta(key, value):
                logger.warning(
                    "Métadonnée hors domaine, remplacée par null : %s=%r", key, value
                )
                value = None
            meta[key] = value
        return meta, report[match.end() :].lstrip("\n")

    @staticmethod
    def _next_version(base: Path) -> Path:
        """Trouve le prochain fichier libre `{base}.vN.md` (N >= 2).

        `base` est le chemin sans suffixe de version ni extension
        (`.../{slug}.analyse` ou `.../{Entreprise}`).
        """
        for i in range(2, 100):
            candidate = base.with_name(f"{base.name}.v{i}.md")
            if not candidate.exists():
                logger.warning(
                    "Fichier déjà existant — versioning : %s", candidate.name
                )
                return candidate
        raise RuntimeError(f"Trop de versions pour {base.name}")

    @staticmethod
    def _read_frontmatter(path: Path) -> dict | None:
        """Extrait le frontmatter YAML d'un fichier Markdown."""
        text = path.read_text(encoding="utf-8", errors="replace")
        if not text.startswith("---\n"):
            return None
        end = text.find("\n---\n", 4)
        if end == -1:
            return None
        return yaml.safe_load(text[4:end])

    @staticmethod
    def _write_md(path: Path, frontmatter: dict, body: str) -> None:
        content = (
            "---\n"
            + yaml.safe_dump(frontmatter, allow_unicode=True, sort_keys=False)
            + "---\n\n"
            + body
        )
        path.write_text(content, encoding="utf-8")


def _make_slug(result: AnalysisResult, url: str, offer_date: date) -> str:
    """Slug `{Entreprise} - {Poste} - {YYYY-MM-DD}` ; suffixe d'URL si un segment est inconnu."""
    company = vault_slug(result.jobSummary.jobCompany, max_length=80)
    position = vault_slug(result.jobSummary.jobTitle, max_length=80)
    slug = f"{company} - {position} - {offer_date.isoformat()}"
    if company == "unknown" or position == "unknown":
        short_hash = hashlib.sha256(url.encode()).hexdigest()[:4]
        slug = f"{slug}-{short_hash}"
    return slug


def _section(name: str, heading: str, content: str) -> str:
    """Section de document délimitée par des marqueurs stables (§9.2)."""
    return (
        f"{SECTION_MARKER}{name} -->\n## {heading}\n\n{content.strip()}\n"
        f"<!-- jsm:end {name} -->"
    )


def _render_document_sections(
    cover_letter: str | None, outreach: OutreachResult | None
) -> list[str]:
    """Sections `letter`, `linkedin`, `email`, `cv` de `Candidature.md` (celles qui ont un contenu)."""
    sections: list[str] = []
    if cover_letter:
        sections.append(_section("letter", "Lettre de motivation", cover_letter))
    if outreach is None:
        return sections
    if outreach.accroche_linkedin:
        sections.append(_section("linkedin", "Accroche LinkedIn", outreach.accroche_linkedin))
    email = outreach.email_introduction
    if email.objet or email.corps:
        text = (f"Objet : {email.objet}\n\n" if email.objet else "") + email.corps
        sections.append(_section("email", "Email d'introduction", text))
    cv = _render_cv_suggestions(outreach.suggestions_cv)
    if cv:
        sections.append(_section("cv", "Suggestions CV", cv))
    return sections


def _block_name(block: str) -> str:
    """Nom de la section d'un bloc produit par `_section`."""
    match = _SECTION_MARKER_RE.match(block)
    assert match is not None
    return match.group(2)


def _find_sections(body: str) -> dict[str, tuple[int, int]]:
    """Position (début, fin) de chaque section de document du corps, marqueurs inclus.

    Lève `MalformedSectionsError` sur un marqueur de fin manquant ou sans début,
    une section dupliquée ou un nom inconnu.
    """
    known = {name for names in DOCUMENT_SECTIONS.values() for name in names}
    spans: dict[str, tuple[int, int]] = {}
    open_name: str | None = None
    open_start = 0
    for match in _SECTION_MARKER_RE.finditer(body):
        kind, name = match.groups()
        if kind == "section":
            if open_name is not None:
                raise MalformedSectionsError(
                    f"Section « {open_name} » sans marqueur de fin avant « {name} »."
                )
            if name not in known:
                raise MalformedSectionsError(f"Section inconnue : « {name} ».")
            if name in spans:
                raise MalformedSectionsError(f"Section « {name} » en double.")
            open_name, open_start = name, match.start()
        else:
            if open_name != name:
                raise MalformedSectionsError(
                    f"Marqueur de fin « {name} » sans début correspondant."
                )
            spans[name] = (open_start, match.end())
            open_name = None
    if open_name is not None:
        raise MalformedSectionsError(f"Section « {open_name} » sans marqueur de fin.")
    return spans


def _replace_sections(
    body: str,
    spans: dict[str, tuple[int, int]],
    new_blocks: dict[str, str],
    groups: list[str],
) -> str:
    """Remplace les sections des documents `groups`, le reste du corps est inchangé.

    Une section existante est remplacée sur place, ou supprimée si la nouvelle
    version n'en a plus ; une section nouvelle est insérée avant le Journal.
    """
    names = [name for doc in groups for name in DOCUMENT_SECTIONS[doc]]
    edits = []
    for name in names:
        if name not in spans:
            continue
        start, end = spans[name]
        if name in new_blocks:
            edits.append((start, end, new_blocks[name]))
        else:
            # Supprime aussi la ligne vide qui suit, pour ne pas laisser de trou.
            edits.append((start, end + 2 if body[end : end + 2] == "\n\n" else end, ""))
    for start, end, text in sorted(edits, reverse=True):
        body = body[:start] + text + body[end:]
    added = [new_blocks[name] for name in names if name in new_blocks and name not in spans]
    return _insert_before_journal(body, "\n\n".join(added)) if added else body


def _insert_before_journal(body: str, block: str) -> str:
    """Insère `block` avant la section Journal, ou à la fin du corps sans Journal."""
    match = _JOURNAL_RE.search(body)
    if match is None:
        return body.rstrip("\n") + "\n\n" + block + "\n"
    return body[: match.start()] + block + "\n\n" + body[match.start() :]


def _append_journal_line(body: str, line: str) -> str:
    """Ajoute une ligne en fin de corps (crée la section Journal si elle manque).

    Le reste du corps est conservé octet pour octet.
    """
    if _JOURNAL_RE.search(body) is None:
        return body.rstrip("\n") + f"\n\n## Journal\n\n{line}\n"
    if not body.endswith("\n"):
        body += "\n"
    return f"{body}{line}\n"


def _canonical_company_size(value: object) -> object:
    """Ramène une taille à sa forme canonique (espaces de bord, casse).

    Une valeur hors domaine est rendue telle quelle : la validation la refusera.
    """
    if not isinstance(value, str):
        return value
    wanted = value.strip().casefold()
    for size in _COMPANY_SIZES:
        if size.casefold() == wanted:
            return size
    return value


def _is_valid_company_meta(key: str, value: object) -> bool:
    """Vérifie qu'une valeur non nulle appartient au domaine de sa clé."""
    if key == "secteur":
        return isinstance(value, str) and bool(value.strip())
    if key == "taille":
        return value in _COMPANY_SIZES
    if isinstance(value, bool):
        return False
    if key == "maturite_data":
        return isinstance(value, int) and 1 <= value <= 5
    if key == "score_culture":
        return isinstance(value, (int, float)) and 1 <= value <= 5
    return False


def _extract_domain(url: str) -> str:
    """Extrait le domaine d'une URL."""
    from urllib.parse import urlparse

    try:
        return urlparse(url).netloc
    except Exception:
        return ""


def _render_outreach(outreach: OutreachResult) -> str:
    """Génère les sections Markdown pour les artefacts d'approche."""
    parts: list[str] = []

    if outreach.accroche_linkedin:
        parts.append("## Accroche LinkedIn\n")
        parts.append(f"> {outreach.accroche_linkedin}\n")

    email = outreach.email_introduction
    if email.objet or email.corps:
        parts.append("## Email d'introduction\n")
        if email.objet:
            parts.append(f"**Objet** : {email.objet}\n")
        if email.corps:
            parts.append(f"{email.corps}\n")

    cv = _render_cv_suggestions(outreach.suggestions_cv)
    if cv:
        parts.append("## Suggestions CV\n")
        parts.append(cv)

    return "\n".join(parts)


def _render_cv_suggestions(cv: CvSuggestions) -> str:
    """Sous-sections des suggestions CV (sans titre) ; chaîne vide s'il n'y en a aucune."""
    parts: list[str] = []
    if cv.mots_cles:
        parts.append("### Mots-clés à intégrer\n")
        parts.append(", ".join(f"`{k}`" for k in cv.mots_cles) + "\n")
    if cv.competences_a_mettre_en_avant:
        parts.append("### Compétences à mettre en avant\n")
        parts.extend(f"- {c}" for c in cv.competences_a_mettre_en_avant)
        parts.append("")
    if cv.experiences_a_valoriser:
        parts.append("### Expériences à valoriser\n")
        parts.extend(f"- {e}" for e in cv.experiences_a_valoriser)
        parts.append("")
    if cv.ajustements_recommandes:
        parts.append("### Ajustements recommandés\n")
        parts.extend(f"- {a}" for a in cv.ajustements_recommandes)
        parts.append("")
    return "\n".join(parts)


def _render_analyse_body(result: AnalysisResult, offer_note: str | None = None) -> str:
    """Génère le corps Markdown de l'analyse (lecture humaine).

    `offer_note` : nom de la note d'offre à lier dans « Sources » (dossier) ; par
    défaut, le lien de l'ancien format à plat.
    """
    js = result.jobSummary
    sr = result.strategicRecommendations
    parts: list[str] = []

    parts.append(f"# Analyse — {js.jobTitle} @ {js.jobCompany}\n")

    parts.append("## Résumé de l'offre\n")
    parts.append(f"{js.jobOverview}\n")

    if js.jobPainPointsAnalysis:
        parts.append("### Pain points identifiés\n")
        parts.extend(f"- {p}" for p in js.jobPainPointsAnalysis)
        parts.append("")

    if js.jobFailureFactors:
        parts.append("### Facteurs d'échec potentiels\n")
        parts.extend(f"- {f}" for f in js.jobFailureFactors)
        parts.append("")

    parts.append("## Intérêt pour la carrière\n")
    parts.append(f"**Note** : {result.careerFitAnalysis.careerDevelopmentRating}/10\n")
    parts.extend(f"- {c}" for c in result.careerFitAnalysis.careerAnalysis)
    parts.append("")

    parts.append("## Adéquation du profil\n")
    parts.append(
        f"**Note** : {result.profileMatchAssessment.matchCompatibilityRating}/10\n"
    )
    parts.extend(f"- {c}" for c in result.profileMatchAssessment.profileMatchAnalysis)
    parts.append("")

    parts.append("## Probabilité de succès\n")
    parts.append(
        f"**Note** : {result.competitiveProfile.successProbabilityRating}/10\n"
    )
    parts.extend(f"- {c}" for c in result.competitiveProfile.competitiveAnalysis)
    parts.append("")

    parts.append("## Décision\n")
    decision_text = "GO" if sr.shouldApply.decision else "NO-GO"
    parts.append(f"**Score total** : {result.score_total}/40 — **{decision_text}**\n")
    parts.append(f"{sr.shouldApply.explanation}\n")

    if sr.keyPointsInJobOffer:
        parts.append("### Points clés de l'offre\n")
        parts.extend(f"- {p}" for p in sr.keyPointsInJobOffer)
        parts.append("")

    if sr.matchingPointsWithProfile:
        parts.append("### Points de match avec mon profil\n")
        parts.extend(f"- {p}" for p in sr.matchingPointsWithProfile)
        parts.append("")

    if sr.keyWordsToUse:
        parts.append("### Mots-clés à utiliser\n")
        parts.append(", ".join(f"`{k}`" for k in sr.keyWordsToUse) + "\n")

    if sr.preparationSteps:
        parts.append("### Étapes de préparation\n")
        parts.append(f"{sr.preparationSteps}\n")

    if sr.interviewFocusAreas:
        parts.append("### Points d'attention en entretien\n")
        parts.append(f"{sr.interviewFocusAreas}\n")

    parts.append("## Sources\n")
    source = offer_note or (
        f"{result.jobSummary.jobCompany} - {result.jobSummary.jobTitle}.offre"
    )
    parts.append(f"- [[{source}]]\n")

    parts.append(
        "<!-- ZONE LIBRE — annotations manuelles ci-dessous, jamais touchée par l'app -->\n"
    )

    return "\n".join(parts)
