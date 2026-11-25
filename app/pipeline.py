"""Orchestrateur central — exécute le pipeline d'analyse complet.

Étapes :
    1. Fetch fallback si contenu plugin trop court (Phase 3)
    2. En parallèle :
        - Analyse offre via LLM (OfferAnalyzer)
        - Capture PDF via Playwright (best-effort)
    3. Analyse entreprise via LLM + Brave Search (séquentielle, dépend du nom)
    4. Score gate (chance rating)
    5. (Phase 4) génération lettre si decision == True
    6. Écriture vault Obsidian
"""

import asyncio
import logging
from collections.abc import Sequence

from app.config import AppConfig, Settings, get_app_config, resolve_api_keys
from app.llm import create_llm_client
from app.models import AnalysisResult, AnalyzeRequest, AnalyzeResponse, GenerateResponse
from app.services.company_analyzer import CompanyAnalyzer
from app.services.content_fetcher import ContentFetcher
from app.services.cover_letter import CoverLetterGenerator
from app.services.document_loader import DocumentLoader
from app.models import OutreachResult
from app.services.obsidian_writer import (
    DOCUMENT_SECTIONS,
    MissingAnalysisError,
    ObsidianWriter,
)
from app.services.offer_analyzer import AnalysisError, OfferAnalyzer
from app.services.offer_extractor import OfferExtractionError, OfferExtractor
from app.services.outreach_generator import OutreachGenerator
from app.services.prompt_loader import PromptLoader
from app.utils.ids import company_revision_id
from app.utils.prompt_version import prompt_fingerprint
from app.utils.run_log import RunRecorder
from app.utils.token_logger import get_stats
from app.utils.verbatim import check_items

logger = logging.getLogger(__name__)

MIN_CONTENT_LENGTH = 200
ERROR_CAUSE_MAX_CHARS = 300


class Pipeline:
    """Pipeline d'analyse réutilisable (instancié une fois au démarrage)."""

    def __init__(self, settings: Settings, app_config: AppConfig | None = None) -> None:
        self.settings = settings
        self.app_config = app_config or get_app_config()
        self.vault_layout = self.app_config.vault
        self.doc_loader = DocumentLoader(self.vault_layout)
        self.prompt_loader = PromptLoader(self.vault_layout)

        llm = self.app_config.llm
        api_keys = resolve_api_keys(settings, llm)

        analysis_client = create_llm_client(
            llm.models.resolve("analysis"), api_keys, llm.providers
        )
        company_client = create_llm_client(llm.models.resolve("company"), api_keys, llm.providers)
        generation_client = create_llm_client(
            llm.models.resolve("generation"), api_keys, llm.providers
        )
        extraction_client = create_llm_client(
            llm.models.resolve("extraction"), api_keys, llm.providers
        )

        analysis_prompt = self.prompt_loader.load("analysis")
        analysis_temperature = llm.temperatures.get("analysis", 0.2)
        self.offer_analyzer = OfferAnalyzer(
            analysis_client,
            self.doc_loader,
            prompt=analysis_prompt,
            max_tokens=llm.max_tokens,
            temperature=analysis_temperature,
        )
        # Attribution : rattache chaque analyse à sa config (version prompt + modèle
        # + température), pour comparer les versions de prompt depuis le vault.
        self.analysis_prompt_version = prompt_fingerprint(analysis_prompt)
        self.generation_prompt_version = prompt_fingerprint(
            self.prompt_loader.load("generation")
        )
        self.analysis_model = analysis_client.model_id
        self.analysis_temperature = analysis_temperature
        extraction_prompt = self.prompt_loader.load("extraction")
        self.offer_extractor = OfferExtractor(
            extraction_client,
            prompt=extraction_prompt,
            temperature=llm.temperatures.get("extraction", 0.0),
        )
        # Empreinte propre à la garde : elle ne touche pas `prompt_version` (analyse).
        self.extraction_prompt_version = prompt_fingerprint(extraction_prompt)
        self.content_fetcher = ContentFetcher()
        self.company_analyzer = CompanyAnalyzer(
            company_client,
            self.doc_loader,
            prompt=self.prompt_loader.load("company"),
            brave_api_key=settings.brave_api_key,
            max_tokens=llm.max_tokens,
            temperature=llm.temperatures.get("analysis", 0.2),
        )
        self.cover_letter_generator = CoverLetterGenerator(
            generation_client,
            self.doc_loader,
            prompt=self.prompt_loader.load("generation"),
            max_tokens=llm.max_tokens,
            temperature=llm.temperatures.get("generation", 0.7),
        )
        self.outreach_generator = OutreachGenerator(
            generation_client,
            self.doc_loader,
            prompt=self.prompt_loader.load("outreach"),
            max_tokens=llm.max_tokens_outreach,
            temperature=llm.temperatures.get("outreach", 0.5),
        )
        self.obsidian_writer = ObsidianWriter(self.vault_layout)

    def _refresh_prompts(self) -> None:
        """Relit les cinq prompts et recalcule les empreintes.

        Appelé au début de chaque run : une édition de prompt dans le vault
        prend effet sans redémarrage, et l'empreinte enregistrée correspond au
        texte réellement utilisé. Lève `PromptError` si un prompt déclaré est
        inutilisable.
        """
        analysis = self.prompt_loader.load("analysis")
        generation = self.prompt_loader.load("generation")
        extraction = self.prompt_loader.load("extraction")
        self.offer_analyzer.prompt = analysis
        self.offer_extractor.prompt = extraction
        self.company_analyzer.prompt = self.prompt_loader.load("company")
        self.cover_letter_generator.prompt = generation
        self.outreach_generator.prompt = self.prompt_loader.load("outreach")
        self.analysis_prompt_version = prompt_fingerprint(analysis)
        self.generation_prompt_version = prompt_fingerprint(generation)
        self.extraction_prompt_version = prompt_fingerprint(extraction)

    async def run(self, request: AnalyzeRequest) -> AnalyzeResponse:
        """Exécute le pipeline complet sur une requête d'analyse."""
        url_str = str(request.url)
        recorder = RunRecorder(url_str)
        try:
            self._refresh_prompts()
            cost_before = get_stats().cost_usd
            refresh = request.refresh
            logger.info("Analyse démarrée : %s (refresh=%s)", url_str, refresh)
            recorder.set(
                action="analyze",
                refresh=refresh,
                force_generation=request.force_generation,
                prompt_version=self.analysis_prompt_version,
                generation_prompt_version=self.generation_prompt_version,
                extraction_prompt_version=self.extraction_prompt_version,
                docs_version=self.doc_loader.fingerprint(),
                model=self.analysis_model,
                temperature=self.analysis_temperature,
                content_chars_in=len(request.content),
            )

            with recorder.stage("fetch_fallback"):
                content = await self._maybe_fetch_fallback(request, url_str)
            # Identité et non longueur : `_maybe_fetch_fallback` renvoie l'objet
            # d'origine quand le fetch n'a pas servi.
            recorder.set(
                content_chars_used=len(content),
                content_source="fetch" if content is not request.content else request.origin,
            )

            if not refresh and self.obsidian_writer.url_already_analyzed(url_str):
                logger.info("URL déjà analysée dans le vault, skip : %s", url_str)
                recorder.set(status="deduplicated")
                return AnalyzeResponse(
                    status="deduplicated",
                    slug=self.obsidian_writer.indexed_slug(url_str),
                    application_id=self.obsidian_writer.indexed_application_id(url_str),
                )

            # Garde : une page qui n'est pas une offre s'arrête ici, avant tout
            # appel coûteux (analyse, entreprise, génération) et toute écriture.
            with recorder.stage("extraction"):
                metadata = await self.offer_extractor.extract(content, url_str)
            recorder.set(
                extraction_is_offer=metadata.est_une_offre,
                extraction_reason=metadata.raison,
                extraction_company=metadata.entreprise,
                extraction_title=metadata.poste,
                extraction_location=metadata.localisation,
            )
            if not metadata.est_une_offre:
                logger.info("Page hors offre, run arrêté : %s", metadata.raison)
                recorder.set(
                    status="not_an_offer",
                    run_cost_usd=round(get_stats().cost_usd - cost_before, 6),
                )
                return AnalyzeResponse(status="not_an_offer", error=metadata.raison)

            analysis, pdf_bytes = await self._analyze_and_capture(
                content, url_str, recorder, request.page_html
            )
            # À ce stade, seule l'analyse d'offre a coûté (capture PDF gratuite,
            # entreprise/lettre/outreach pas encore lancées) → coût analyse isolé.
            analysis_cost = round(get_stats().cost_usd - cost_before, 6)
            recorder.set(
                analysis_cost_usd=analysis_cost,
                pdf_captured=pdf_bytes is not None,
                pdf_source="tab" if request.page_html is not None else "url",
                scores=_score_fields(analysis),
            )

            company_name = analysis.jobSummary.jobCompany
            if not refresh and self.obsidian_writer.company_exists(company_name):
                logger.info("Fiche entité existante, skip CompanyAnalyzer : %s", company_name)
                company_report = None
                company_failed = False
                recorder.set(company_step="cached")
            else:
                with recorder.stage("company"):
                    company_report, company_stats = await self._analyze_company(
                        company_name,
                        job_title=analysis.jobSummary.jobTitle,
                        job_location=analysis.jobSummary.jobLocation,
                        offer_url=url_str,
                    )
                company_failed = not company_report
                recorder.set(
                    company_step="failed" if company_failed else "ok",
                    **company_stats,
                )

            # Fiche fraîche ou déjà au vault : les générateurs la reçoivent dans les deux cas.
            # `company_report` reste inchangé pour l'écriture (une fiche en cache n'est pas réécrite).
            company_context = company_report or self.obsidian_writer.read_company_report(
                company_name
            )
            recorder.set(company_context_chars=len(company_context or ""))

            gate_passed = _should_generate_letter(
                analysis, self.app_config.server.score_threshold
            )
            # La demande humaine ouvre la génération sans changer la porte du modèle.
            should_generate = gate_passed or request.force_generation
            logger.info(
                "Décision : %s (chance=%s, generate_letter=%s)",
                analysis.strategicRecommendations.shouldApply.decision,
                analysis.strategicRecommendations.shouldApply.chanceRating,
                should_generate,
            )

            cover_letter = None
            outreach = None
            if should_generate and refresh and self.obsidian_writer.has_documents(url_str):
                # Documents déjà dans Candidature.md : leur régénération est une
                # autre étape (sections ciblées), une réanalyse ne les touche pas.
                logger.info("Réanalyse : documents existants conservés, non régénérés")
                recorder.set(generation_skipped="documents_exist")
                should_generate = False
            if should_generate:
                with recorder.stage("generation"):
                    cover_letter, outreach, generation_errors = await self._generate_all(
                        analysis, content, company_context
                    )
                recorder.set(**generation_errors)
            if should_generate:
                recorder.set(
                    generation_reason="model_gate" if gate_passed else "human_request"
                )
            recorder.set(
                letter_generated=cover_letter is not None,
                outreach_generated=outreach is not None,
                gate_passed=gate_passed,
                verbatim=_verbatim_report(analysis, outreach, content),
            )

            with recorder.stage("vault_write"):
                written = self.obsidian_writer.write_application(
                    result=analysis,
                    url=url_str,
                    offer_content=content,
                    company_report=company_report,
                    company_context=company_context,
                    cover_letter=cover_letter,
                    outreach=outreach,
                    pdf_bytes=pdf_bytes,
                    analysis_meta={
                        "prompt_version": self.analysis_prompt_version,
                        "model": self.analysis_model,
                        "temperature": self.analysis_temperature,
                        "cost_usd": analysis_cost,
                        "docs_version": self.doc_loader.fingerprint(),
                    },
                    prompt_versions={
                        "analysis": self.analysis_prompt_version,
                        "generation": self.generation_prompt_version,
                        "outreach": prompt_fingerprint(self.outreach_generator.prompt),
                    },
                    refresh=refresh,
                    origin=request.origin,
                    analysis_partial=company_failed,
                )
                vault_path = written.candidature_path

            run_cost = round(get_stats().cost_usd - cost_before, 6)
            recorder.set(
                status="success",
                company_name=analysis.jobSummary.jobCompany,
                position=analysis.jobSummary.jobTitle,
                run_cost_usd=run_cost,
                vault_path=str(vault_path),
                application_id=written.application_id,
                analysis_id=written.analysis_id,
                company_revision_id=written.company_revision_id,
                **({"generation_id": written.generation_id} if written.generation_id else {}),
            )

            return AnalyzeResponse(
                status="success",
                company=analysis.jobSummary.jobCompany,
                position=analysis.jobSummary.jobTitle,
                decision=analysis.strategicRecommendations.shouldApply.decision,
                score_total=analysis.score_total,
                chance_rating=analysis.strategicRecommendations.shouldApply.chanceRating,
                cost_usd=run_cost,
                vault_path=str(vault_path),
                slug=ObsidianWriter.slug_from_path(vault_path),
                application_id=written.application_id,
                letter_generated=cover_letter is not None,
                outreach_generated=outreach is not None,
            )

        except AnalysisError as e:
            logger.exception("Échec analyse LLM")
            recorder.set(status="error", error=f"AnalysisError: {e}")
            return AnalyzeResponse(status="error", error=str(e))
        except OfferExtractionError as e:
            logger.exception("Échec de la garde offre")
            recorder.set(status="error", error=f"OfferExtractionError: {e}")
            return AnalyzeResponse(status="error", error=f"Garde « est-ce une offre ? » : {e}")
        except Exception as e:  # pragma: no cover - filet de sécurité
            logger.exception("Erreur pipeline inattendue")
            recorder.set(status="error", error=f"{type(e).__name__}: {e}")
            return AnalyzeResponse(status="error", error=f"{type(e).__name__}: {e}")
        finally:
            # Un run non mesuré est un run perdu : on écrit la ligne quelle que
            # soit l'issue, y compris en erreur (le taux d'échec est une mesure).
            recorder.write()

    async def generate(
        self,
        slug: str,
        documents: Sequence[str] = ("letter", "outreach"),
        regenerate: bool = False,
    ) -> GenerateResponse:
        """Génère lettre et outreach d'une offre déjà analysée, sur demande humaine.

        Quelle que soit la décision du modèle : ni `OfferAnalyzer` ni
        `CompanyAnalyzer` ne sont rappelés. Un dossier de candidature
        (`{apps}/{slug}/`) est lu depuis son analyse courante et écrit section
        par section ; sans dossier, l'ancien format à plat est utilisé (la
        lettre y est écrite en version, `regenerate` n'a pas d'effet).
        """
        documents = list(dict.fromkeys(documents))
        recorder = RunRecorder("")
        recorder.set(action="generate", generation_reason="human_request", slug=slug)
        try:
            self._refresh_prompts()
            cost_before = get_stats().cost_usd
            recorder.set(
                prompt_version=self.analysis_prompt_version,
                generation_prompt_version=self.generation_prompt_version,
                docs_version=self.doc_loader.fingerprint(),
            )
            if self.obsidian_writer.application_paths(slug) is not None:
                return await self._generate_application(
                    slug, documents, regenerate, recorder, cost_before
                )
            return await self._generate_flat(slug, documents, recorder, cost_before)
        except (MissingAnalysisError, ValueError) as e:
            logger.warning("Génération impossible pour « %s » : %s", slug, e)
            recorder.set(status="error", error=str(e))
            return GenerateResponse(status="error", error=str(e))
        except Exception as e:  # pragma: no cover - filet de sécurité
            logger.exception("Erreur inattendue à la génération")
            recorder.set(status="error", error=f"{type(e).__name__}: {e}")
            return GenerateResponse(status="error", error=f"{type(e).__name__}: {e}")
        finally:
            recorder.write()

    async def _generate_application(
        self,
        slug: str,
        documents: list[str],
        regenerate: bool,
        recorder: RunRecorder,
        cost_before: float,
    ) -> GenerateResponse:
        """Génération sur un dossier : documents manquants (ou tous si `regenerate`)."""
        writer = self.obsidian_writer
        note, persisted, present = writer.read_application_for_generation(slug)
        analysis = persisted.analysis
        recorder.set(
            url=persisted.url,
            company_name=analysis.jobSummary.jobCompany,
            position=analysis.jobSummary.jobTitle,
            application_id=note.application_id,
            analysis_id=note.current_analysis_id,
        )
        path = writer.apps_dir / slug / f"{slug} - Candidature.md"

        def has_document(document: str) -> bool:
            return any(name in present for name in DOCUMENT_SECTIONS[document])

        kept = [] if regenerate else [d for d in documents if has_document(d)]
        wanted = [d for d in documents if d not in kept]
        recorder.set(documents_kept=kept, documents_regenerated=[])
        if not wanted:
            recorder.set(status="success", run_cost_usd=0.0, vault_path=str(path))
            return GenerateResponse(
                status="success",
                vault_path=str(path),
                cost_usd=0.0,
                application_id=note.application_id,
                kept=kept,
            )

        company_context = writer.read_company_report(analysis.jobSummary.jobCompany)
        revision = company_revision_id(company_context) if company_context else None
        outdated = revision is not None and revision != persisted.company_revision_id
        warnings = []
        if outdated:
            warnings.append(
                "La fiche entreprise a changé depuis l'analyse : documents générés "
                "avec la fiche actuelle (context_outdated: true)."
            )
        recorder.set(company_context_chars=len(company_context or ""))

        with recorder.stage("generation"):
            cover_letter, outreach, generation_errors = await self._generate_all(
                analysis,
                persisted.offer_content,
                company_context,
                letter="letter" in wanted,
                outreach="outreach" in wanted,
            )
        recorder.set(**generation_errors)
        warnings += [f"{key}: {cause}" for key, cause in generation_errors.items()]

        with recorder.stage("vault_write"):
            written = writer.write_generated_documents(
                slug,
                cover_letter,
                outreach,
                company_revision=revision,
                context_outdated=outdated,
                prompt_versions={
                    "generation": self.generation_prompt_version,
                    "outreach": prompt_fingerprint(self.outreach_generator.prompt),
                },
                docs_version=self.doc_loader.fingerprint(),
            )
        run_cost = round(get_stats().cost_usd - cost_before, 6)
        recorder.set(run_cost_usd=run_cost)
        if written is None:
            message = "Aucun document généré : " + (
                "; ".join(generation_errors.values()) or "réponses vides"
            )
            recorder.set(status="error", error=message)
            return GenerateResponse(
                status="error",
                cost_usd=run_cost,
                error=message,
                application_id=note.application_id,
                kept=kept,
                warnings=warnings,
            )

        recorder.set(
            status="success",
            vault_path=str(written.candidature_path),
            generation_id=written.generation_id,
            documents_regenerated=list(written.regenerated),
            letter_generated="letter" in written.regenerated,
            outreach_generated="outreach" in written.regenerated,
        )
        return GenerateResponse(
            status="success",
            letter_generated="letter" in written.regenerated,
            outreach_generated="outreach" in written.regenerated,
            vault_path=str(written.candidature_path),
            cost_usd=run_cost,
            application_id=note.application_id,
            kept=kept,
            warnings=warnings,
        )

    async def _generate_flat(
        self,
        slug: str,
        documents: list[str],
        recorder: RunRecorder,
        cost_before: float,
    ) -> GenerateResponse:
        """Génération depuis l'ancien JSON d'analyse à plat (format v1)."""
        persisted = self.obsidian_writer.read_analysis(slug)
        analysis = persisted.analysis
        recorder.set(
            url=persisted.url,
            company_name=analysis.jobSummary.jobCompany,
            position=analysis.jobSummary.jobTitle,
        )
        company_context = self.obsidian_writer.read_company_report(
            analysis.jobSummary.jobCompany
        )
        recorder.set(company_context_chars=len(company_context or ""))

        with recorder.stage("generation"):
            cover_letter, outreach, generation_errors = await self._generate_all(
                analysis,
                persisted.offer_content,
                company_context,
                letter="letter" in documents,
                outreach="outreach" in documents,
            )
        recorder.set(
            letter_generated=cover_letter is not None,
            outreach_generated=outreach is not None,
            **generation_errors,
        )

        with recorder.stage("vault_write"):
            vault_path = self.obsidian_writer.write_documents(
                slug, analysis, cover_letter, outreach, persisted.analyzed_at
            )

        run_cost = round(get_stats().cost_usd - cost_before, 6)
        recorder.set(run_cost_usd=run_cost)
        if vault_path is None:
            message = "Aucun document généré : " + (
                "; ".join(generation_errors.values()) or "réponses vides"
            )
            recorder.set(status="error", error=message)
            return GenerateResponse(status="error", cost_usd=run_cost, error=message)

        recorder.set(status="success", vault_path=str(vault_path))
        return GenerateResponse(
            status="success",
            letter_generated=cover_letter is not None,
            outreach_generated=outreach is not None,
            vault_path=str(vault_path),
            cost_usd=run_cost,
        )

    # ------------------------------------------------------------------ étapes

    async def _maybe_fetch_fallback(self, request: AnalyzeRequest, url: str) -> str:
        """Si le contenu plugin est trop court, tenter un fetch HTTP direct."""
        content = request.content
        needs_fetch = request.needs_fetch or len(content) < MIN_CONTENT_LENGTH
        if not needs_fetch:
            return content

        logger.info("Contenu plugin trop court (%d chars) — fetch fallback", len(content))
        fetched = await self.content_fetcher.fetch_clean_text(url)
        if fetched and len(fetched) > len(content):
            logger.info("Fetch fallback OK : %d chars", len(fetched))
            return fetched
        logger.warning("Fetch fallback indisponible — utilisation contenu plugin")
        return content

    async def _analyze_and_capture(
        self,
        content: str,
        url: str,
        recorder: RunRecorder,
        page_html: str | None = None,
    ) -> tuple[AnalysisResult, bytes | None]:
        """Lance analyse offre et capture PDF en parallèle.

        Les deux branches sont chronométrées séparément : lancées ensemble,
        seule la plus lente compte, encore faut-il savoir laquelle.
        """
        results = await asyncio.gather(
            recorder.timed("analysis", self.offer_analyzer.analyze(content, url)),
            recorder.timed("pdf_capture", self.content_fetcher.capture_pdf(url, page_html)),
            return_exceptions=True,
        )
        analysis_result, pdf_result = results

        if isinstance(analysis_result, BaseException):
            if isinstance(analysis_result, AnalysisError):
                raise analysis_result
            raise AnalysisError(f"Erreur analyse offre : {analysis_result}") from analysis_result

        if isinstance(pdf_result, BaseException):
            logger.warning("Capture PDF échec : %s", pdf_result)
            pdf_bytes: bytes | None = None
        else:
            pdf_bytes = pdf_result

        return analysis_result, pdf_bytes

    async def _analyze_company(
        self,
        company_name: str,
        *,
        job_title: str = "",
        job_location: str = "",
        offer_url: str = "",
    ) -> tuple[str | None, dict]:
        """Analyse l'entreprise (best-effort).

        `job_title`, `job_location` et `offer_url` transmettent le contexte du
        poste visé à `CompanyAnalyzer.analyze`, pour que les requêtes Brave
        portent sur ce poste plutôt que sur un portrait d'entreprise générique.

        Retourne aussi les stats de la boucle tool-use (itérations, requêtes
        Brave, forçage éventuel) même en cas d'échec : `CompanyAnalyzer.analyze`
        les fournit déjà pour cette raison.
        """
        try:
            return await self.company_analyzer.analyze(
                company_name,
                job_title=job_title,
                job_location=job_location,
                offer_url=offer_url,
            )
        except Exception as e:
            logger.warning("CompanyAnalyzer échec : %s", e)
            return None, {
                "company_iterations": 0,
                "company_searches": [],
                "company_forced_final": False,
                "company_empty_results": 0,
                "company_search_errors": 0,
            }

    async def _generate_all(
        self,
        analysis: AnalysisResult,
        offer_content: str,
        company_report: str | None = None,
        *,
        letter: bool = True,
        outreach: bool = True,
    ) -> tuple[str | None, OutreachResult | None, dict[str, str]]:
        """Génère lettre puis outreach, l'une après l'autre (best-effort).

        Séquentiel et non parallèle : les deux appels partagent le même
        préfixe de prompt (le bloc document), mis en cache côté LLM. Le
        cache ne se lit qu'après avoir été écrit — lancer les deux en même
        temps (`asyncio.gather`) fait payer deux écritures de cache au lieu
        d'une écriture suivie d'une lecture. La lettre part donc en premier
        pour que l'outreach, ensuite, lise le cache qu'elle vient d'écrire.

        Le dernier élément porte la cause des échecs pour la ligne de run
        (`letter_error`, `outreach_error`) : une clé n'est présente que si
        l'étape a échoué.
        """
        cover_letter, letter_error = None, None
        if letter:
            cover_letter, letter_error = await self._generate_cover_letter(
                analysis, offer_content, company_report
            )
        outreach_result, outreach_error = None, None
        if outreach:
            outreach_result, outreach_error = await self._generate_outreach(
                analysis, offer_content, company_report
            )

        errors: dict[str, str] = {}
        if letter_error:
            errors["letter_error"] = letter_error
        if outreach_error:
            errors["outreach_error"] = outreach_error
        return cover_letter, outreach_result, errors

    async def _generate_cover_letter(
        self,
        analysis: AnalysisResult,
        offer_content: str,
        company_report: str | None = None,
    ) -> tuple[str | None, str | None]:
        """Génère la lettre de motivation (best-effort).

        Retourne (lettre, cause de l'échec) : la cause est None si tout va bien.
        """
        try:
            letter = await self.cover_letter_generator.generate(
                analysis, offer_content, company_report
            )
            return letter, None
        except Exception as e:
            logger.warning("CoverLetterGenerator échec : %s", e)
            return None, _error_cause(e)

    async def _generate_outreach(
        self,
        analysis: AnalysisResult,
        offer_content: str,
        company_report: str | None = None,
    ) -> tuple[OutreachResult | None, str | None]:
        """Génère les artefacts d'approche (best-effort).

        Retourne (outreach, cause de l'échec) : la cause est None si tout va bien.
        """
        try:
            outreach = await self.outreach_generator.generate(
                analysis, offer_content, company_report
            )
            return outreach, None
        except Exception as e:
            logger.warning("OutreachGenerator échec : %s", e)
            return None, _error_cause(e)


def _error_cause(error: Exception) -> str:
    """Type et message de l'exception, tronqués : le message de parsing JSON est long."""
    return f"{type(error).__name__}: {error}"[:ERROR_CAUSE_MAX_CHARS]


def _score_fields(result: AnalysisResult) -> dict:
    """Les 4 notes + le total, pour lire leur dispersion sur un lot de runs.

    Ces notes sont auto-attribuées par le LLM : elles ne mesurent pas la qualité
    (cf. anti-pattern). On les enregistre pour vérifier qu'elles *discriminent*
    — si tout se tasse entre 7 et 8, la porte `_should_generate_letter` ne
    filtre rien.
    """
    sa = result.strategicRecommendations.shouldApply
    return {
        "career": result.careerFitAnalysis.careerDevelopmentRating,
        "match": result.profileMatchAssessment.matchCompatibilityRating,
        "success": result.competitiveProfile.successProbabilityRating,
        "chance": sa.chanceRating,
        "total": result.score_total,
        "decision": sa.decision,
    }


def _verbatim_report(
    result: AnalysisResult, outreach: OutreachResult | None, offer_content: str
) -> dict:
    """Confronte au texte de l'offre les champs que les prompts exigent verbatim."""
    sr = result.strategicRecommendations
    report = {
        "key_points": check_items(sr.keyPointsInJobOffer, offer_content),
        "keywords": check_items(sr.keyWordsToUse, offer_content),
    }
    if outreach is not None:
        report["outreach_keywords"] = check_items(
            outreach.suggestions_cv.mots_cles, offer_content
        )
    return report


def _should_generate_letter(result: AnalysisResult, threshold: float) -> bool:
    """Détermine si la lettre doit être générée."""
    sa = result.strategicRecommendations.shouldApply
    if threshold <= 0:
        return sa.decision
    return sa.decision and sa.chanceRating >= threshold
