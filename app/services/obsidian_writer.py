"""Écriture des résultats d'analyse dans le vault Obsidian.

Crée 5 artefacts plats dans `{vault_root}/{paths.applications}/` :
  {slug}.offre.md, {slug}.analyse.md, {slug}.analyse.json, {slug}.lettre.md, {slug}.pdf

Slug : `{Entreprise} - {Poste} - {YYYY-MM-DD}` (espaces et accents préservés).

Garde-fous :
- Slugification des segments (vault_slug)
- Vérification path traversal via Path.resolve()
- Cache anti-redondance par URL (scan des *.offre.md existants)
- Versioning analyse (.analyse.v2.md, .v3.md…)
"""

import hashlib
import logging
import re
from datetime import date
from pathlib import Path

import yaml

from app.models import AnalysisResult, OutreachResult, PersistedAnalysis
from app.utils.paths import ensure_within, vault_slug
from app.vault_layout import VaultLayout

logger = logging.getLogger(__name__)

# Clés de métadonnées acceptées dans le frontmatter du rapport d'entreprise.
_COMPANY_META_KEYS = ("secteur", "taille", "maturite_data", "score_culture")
_COMPANY_SIZES = ("TPE", "PME", "ETI", "grand groupe")
_FRONTMATTER_RE = re.compile(r"\A\s*---[ \t]*\n(.*?)\n---[ \t]*(?:\n|\Z)", re.DOTALL)


class MissingAnalysisError(Exception):
    """Aucun JSON d'analyse persisté pour ce slug."""


class ObsidianWriter:
    """Persiste les artefacts d'analyse dans le vault Obsidian."""

    def __init__(self, layout: VaultLayout) -> None:
        self.vault_root = layout.vault_root
        self.apps_dir = self.vault_root / layout.paths.applications
        self.companies_dir = self.vault_root / layout.paths.companies
        self._url_index: dict[str, Path] = {}
        self._build_url_index()

    def _build_url_index(self) -> None:
        """Construit l'index URL → fichier offre au démarrage (scan unique)."""
        if not self.apps_dir.exists():
            return
        for offre_file in self.apps_dir.glob("*.offre.md"):
            try:
                fm = self._read_frontmatter(offre_file)
                if fm and fm.get("url"):
                    self._url_index[fm["url"]] = offre_file
            except Exception:
                continue
        if self._url_index:
            logger.info("Index URL chargé : %d offres existantes", len(self._url_index))

    def company_exists(self, company_name: str) -> bool:
        """Vérifie si une fiche entité existe déjà pour cette entreprise."""
        if not self.companies_dir.exists():
            return False
        filename = f"{vault_slug(company_name)}.md"
        return (self.companies_dir / filename).exists()

    @staticmethod
    def slug_from_path(path: Path) -> str:
        """Dérive le slug d'un fichier `{slug}.offre.md` ou `{slug}.analyse[.vN].md`."""
        return re.sub(r"\.(offre|analyse)(\.v\d+)?\.(md|json)$", "", path.name)

    def indexed_slug(self, url: str) -> str | None:
        """Slug de l'offre déjà indexée pour cette URL, None si inconnue."""
        path = self._url_index.get(url)
        return self.slug_from_path(path) if path else None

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
        company = vault_slug(result.jobSummary.jobCompany, max_length=80)
        position = vault_slug(result.jobSummary.jobTitle, max_length=80)
        slug = f"{company} - {position} - {offer_date.isoformat()}"
        if company == "unknown" or position == "unknown":
            short_hash = hashlib.sha256(url.encode()).hexdigest()[:4]
            slug = f"{slug}-{short_hash}"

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
        self._write_md(target, frontmatter, body)
        self._url_index[url] = target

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
        body = _render_analyse_body(result)
        self._write_md(target, frontmatter, body)
        return target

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

    cv = outreach.suggestions_cv
    has_cv = (
        cv.mots_cles
        or cv.experiences_a_valoriser
        or cv.competences_a_mettre_en_avant
        or cv.ajustements_recommandes
    )
    if has_cv:
        parts.append("## Suggestions CV\n")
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


def _render_analyse_body(result: AnalysisResult) -> str:
    """Génère le corps Markdown de l'analyse (lecture humaine)."""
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
    parts.append(
        f"- [[{result.jobSummary.jobCompany} - {result.jobSummary.jobTitle}.offre]]\n"
    )

    parts.append(
        "<!-- ZONE LIBRE — annotations manuelles ci-dessous, jamais touchée par l'app -->\n"
    )

    return "\n".join(parts)
