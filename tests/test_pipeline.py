"""Tests pour Pipeline — cache entité, flag refresh, flux principal."""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models import (
    AnalysisResult,
    AnalyzeRequest,
    CareerFitAnalysis,
    CompetitiveProfile,
    JobSummary,
    OfferMetadata,
    OutreachResult,
    ProfileMatchAssessment,
    ShouldApply,
    StrategicRecommendations,
)
from app.llm.protocol import Usage
from app.pipeline import Pipeline
from app.services.obsidian_writer import ObsidianWriter
from app.services.offer_analyzer import AnalysisError


def _make_analysis(
    company: str = "Acme Corp", decision: bool = False
) -> AnalysisResult:
    return AnalysisResult(
        jobSummary=JobSummary(
            jobTitle="Data Engineer",
            jobCompany=company,
            jobLocation="Paris",
            jobOverview="Overview",
        ),
        careerFitAnalysis=CareerFitAnalysis(careerDevelopmentRating=8.0),
        profileMatchAssessment=ProfileMatchAssessment(matchCompatibilityRating=7.5),
        competitiveProfile=CompetitiveProfile(successProbabilityRating=7.0),
        strategicRecommendations=StrategicRecommendations(
            shouldApply=ShouldApply(decision=decision, chanceRating=5.0),
        ),
    )


def _make_request(refresh: bool = False, force_generation: bool = False) -> AnalyzeRequest:
    return AnalyzeRequest(
        url="https://example.com/job/1",
        title="Test Job",
        content="x" * 300,
        refresh=refresh,
        force_generation=force_generation,
    )


def _mock_llm_client() -> MagicMock:
    client = MagicMock()
    client.model_id = "claude-test"
    client.complete = AsyncMock()
    client.complete_with_tools = AsyncMock()
    client.format_assistant_message = MagicMock(
        return_value={"role": "assistant", "content": []}
    )
    client.format_tool_results = MagicMock(
        return_value=[{"role": "user", "content": []}]
    )
    return client


@pytest.fixture()
def pipeline(monkeypatch, app_config):
    """Pipeline avec tous les sous-services mockés."""
    settings = SimpleNamespace(
        anthropic_api_key="fake-key",
        brave_api_key="brave-fake",
        api_keys={"anthropic": "fake-key"},
    )

    monkeypatch.setattr(
        "app.pipeline.create_llm_client",
        lambda model, keys, providers=None: _mock_llm_client(),
    )
    monkeypatch.setattr(
        "app.pipeline.PromptLoader",
        lambda vl: MagicMock(load=lambda key: f"PROMPT_{key}"),
    )

    p = Pipeline(settings, app_config)
    p.offer_extractor.extract = AsyncMock(
        return_value=OfferMetadata(
            est_une_offre=True,
            raison="Offre de poste détaillée",
            entreprise="Acme Corp",
            poste="Data Engineer",
            localisation="Paris",
        )
    )
    p.offer_analyzer.analyze = AsyncMock(return_value=_make_analysis())
    p.content_fetcher.fetch_clean_text = AsyncMock(return_value=None)
    p.content_fetcher.capture_pdf = AsyncMock(return_value=None)
    p.company_analyzer.analyze = AsyncMock(
        return_value=(
            "# Rapport Acme",
            {
                "company_iterations": 2,
                "company_searches": ["Acme entreprise"],
                "company_forced_final": False,
                "company_empty_results": 0,
            },
        )
    )
    p.cover_letter_generator.generate = AsyncMock(return_value=None)
    p.outreach_generator.generate = AsyncMock(return_value=None)
    return p


async def test_company_cache_skips_analyzer(pipeline):
    companies = pipeline.obsidian_writer.companies_dir
    companies.mkdir(parents=True)
    (companies / "Acme Corp.md").write_text("# Acme Corp existant")

    response = await pipeline.run(_make_request())

    assert response.status == "success"
    pipeline.company_analyzer.analyze.assert_not_called()


async def test_company_cache_miss_calls_analyzer(pipeline):
    response = await pipeline.run(_make_request())

    assert response.status == "success"
    pipeline.company_analyzer.analyze.assert_awaited_once_with(
        "Acme Corp",
        job_title="Data Engineer",
        job_location="Paris",
        offer_url="https://example.com/job/1",
    )


async def test_url_cache_returns_deduplicated(pipeline):
    await pipeline.run(_make_request())

    response = await pipeline.run(_make_request())

    assert response.status == "deduplicated"


async def test_refresh_bypasses_url_cache(pipeline):
    await pipeline.run(_make_request())

    response = await pipeline.run(_make_request(refresh=True))

    assert response.status == "success"


async def test_refresh_bypasses_company_cache(pipeline):
    companies = pipeline.obsidian_writer.companies_dir
    companies.mkdir(parents=True)
    (companies / "Acme Corp.md").write_text("# Ancien rapport")

    response = await pipeline.run(_make_request(refresh=True))

    assert response.status == "success"
    pipeline.company_analyzer.analyze.assert_awaited_once()


async def test_refresh_writes_company_report_as_new_version(pipeline):
    companies = pipeline.obsidian_writer.companies_dir
    companies.mkdir(parents=True)
    (companies / "Acme Corp.md").write_text("# Ancien rapport")

    await pipeline.run(_make_request(refresh=True))

    assert (companies / "Acme Corp.md").read_text() == "# Ancien rapport"
    assert (companies / "Acme Corp.v2.md").exists()


async def test_url_cache_checked_before_analysis(pipeline):
    await pipeline.run(_make_request())
    pipeline.offer_analyzer.analyze.reset_mock()

    response = await pipeline.run(_make_request())

    assert response.status == "deduplicated"
    pipeline.offer_analyzer.analyze.assert_not_called()


# --- Journal de run ---------------------------------------------------------


def _run_records(tmp_path) -> list[dict]:
    return [
        json.loads(line)
        for line in (tmp_path / "runs.jsonl").read_text(encoding="utf-8").splitlines()
    ]


async def test_run_reussi_ecrit_une_ligne_mesuree(pipeline, tmp_path):
    await pipeline.run(_make_request())

    (record,) = _run_records(tmp_path)
    assert record["status"] == "success"
    assert record["company_name"] == "Acme Corp"
    assert record["prompt_version"] and record["model"] == "claude-test"
    assert record["scores"]["chance"] == 5.0
    assert {"analysis", "pdf_capture", "company", "vault_write", "total"} <= set(
        record["durations_s"]
    )
    assert "key_points" in record["verbatim"]
    assert record["company_iterations"] == 2
    assert record["company_searches"] == ["Acme entreprise"]
    assert record["company_forced_final"] is False
    assert record["company_empty_results"] == 0


async def test_vault_path_pointe_candidature_md(pipeline, tmp_path):
    """La ligne de run et la réponse portent `Candidature.md`, pas le dossier.

    C'est la note de suivi (`status`, `decision_humaine`) : la vérité terrain
    du projet se retrouve depuis `runs.jsonl` par ce chemin.
    """
    response = await pipeline.run(_make_request())

    assert response.vault_path is not None
    assert response.vault_path.endswith(" - Candidature.md")
    assert Path(response.vault_path).exists()

    (record,) = _run_records(tmp_path)
    assert record["vault_path"] == response.vault_path


async def test_run_company_echec_conserve_les_stats_de_boucle(pipeline, tmp_path):
    # Un échec qui a consommé 5 itérations est précisément ce qu'on veut voir.
    pipeline.company_analyzer.analyze = AsyncMock(
        return_value=(
            None,
            {
                "company_iterations": 5,
                "company_searches": ["q1", "q2", "q3", "q4", "q5"],
                "company_forced_final": True,
                "company_empty_results": 2,
            },
        )
    )

    await pipeline.run(_make_request())

    (record,) = _run_records(tmp_path)
    assert record["company_step"] == "failed"
    assert record["company_iterations"] == 5
    assert record["company_forced_final"] is True
    assert record["company_empty_results"] == 2
    assert record["company_searches"] == ["q1", "q2", "q3", "q4", "q5"]


async def test_run_en_erreur_est_mesure_aussi(pipeline, tmp_path):
    pipeline.offer_analyzer.analyze = AsyncMock(side_effect=AnalysisError("LLM KO"))

    response = await pipeline.run(_make_request())

    assert response.status == "error"
    (record,) = _run_records(tmp_path)
    assert record["status"] == "error"
    # La durée de l'étape qui a échoué est justement celle qui intéresse.
    assert "analysis" in record["durations_s"]


async def test_run_deduplique_est_mesure(pipeline, tmp_path):
    await pipeline.run(_make_request())
    await pipeline.run(_make_request())

    statuses = [r["status"] for r in _run_records(tmp_path)]
    assert statuses == ["success", "deduplicated"]


# --- Génération lettre + outreach (séquentielle) ----------------------------


async def test_generation_echec_lettre_laisse_outreach_se_generer(pipeline, tmp_path):
    pipeline.offer_analyzer.analyze = AsyncMock(
        return_value=_make_analysis(decision=True)
    )
    pipeline.cover_letter_generator.generate = AsyncMock(
        side_effect=RuntimeError("LLM KO")
    )
    pipeline.outreach_generator.generate = AsyncMock(return_value=OutreachResult())

    response = await pipeline.run(_make_request())

    assert response.status == "success"
    pipeline.outreach_generator.generate.assert_awaited_once()
    (record,) = _run_records(tmp_path)
    assert record["letter_generated"] is False
    assert record["outreach_generated"] is True


async def test_generation_echec_outreach_laisse_la_lettre_se_generer(
    pipeline, tmp_path
):
    pipeline.offer_analyzer.analyze = AsyncMock(
        return_value=_make_analysis(decision=True)
    )
    pipeline.cover_letter_generator.generate = AsyncMock(return_value="Lettre générée")
    pipeline.outreach_generator.generate = AsyncMock(side_effect=RuntimeError("LLM KO"))

    response = await pipeline.run(_make_request())

    assert response.status == "success"
    pipeline.cover_letter_generator.generate.assert_awaited_once()
    (record,) = _run_records(tmp_path)
    assert record["letter_generated"] is True
    assert record["outreach_generated"] is False


async def test_generation_nominale_produit_lettre_et_outreach(pipeline, tmp_path):
    pipeline.offer_analyzer.analyze = AsyncMock(
        return_value=_make_analysis(decision=True)
    )
    pipeline.cover_letter_generator.generate = AsyncMock(return_value="Lettre générée")
    pipeline.outreach_generator.generate = AsyncMock(return_value=OutreachResult())

    response = await pipeline.run(_make_request())

    assert response.status == "success"
    (record,) = _run_records(tmp_path)
    assert record["letter_generated"] is True
    assert record["outreach_generated"] is True


async def test_generation_est_sequentielle_lettre_avant_outreach(pipeline):
    """La lettre doit être appelée — et donc terminée, `await` étant bloquant —
    avant que l'outreach ne démarre, pour que le second lise le cache écrit
    par le premier."""
    order = []

    async def _fake_letter(*args, **kwargs):
        order.append("letter")
        return "Lettre générée"

    async def _fake_outreach(*args, **kwargs):
        order.append("outreach")
        return OutreachResult()

    pipeline.offer_analyzer.analyze = AsyncMock(
        return_value=_make_analysis(decision=True)
    )
    pipeline.cover_letter_generator.generate = AsyncMock(side_effect=_fake_letter)
    pipeline.outreach_generator.generate = AsyncMock(side_effect=_fake_outreach)

    await pipeline.run(_make_request())

    assert order == ["letter", "outreach"]


async def test_echec_outreach_consigne_la_cause_dans_la_ligne_de_run(pipeline, tmp_path):
    pipeline.offer_analyzer.analyze = AsyncMock(
        return_value=_make_analysis(decision=True)
    )
    pipeline.cover_letter_generator.generate = AsyncMock(return_value="Lettre générée")
    pipeline.outreach_generator.generate = AsyncMock(
        side_effect=ValueError("JSON invalide à la ligne 3")
    )

    await pipeline.run(_make_request())

    (record,) = _run_records(tmp_path)
    assert record["outreach_generated"] is False
    assert "ValueError" in record["outreach_error"]
    assert "JSON invalide" in record["outreach_error"]
    assert "letter_error" not in record


async def test_generation_reussie_n_ecrit_aucun_champ_d_erreur(pipeline, tmp_path):
    pipeline.offer_analyzer.analyze = AsyncMock(
        return_value=_make_analysis(decision=True)
    )
    pipeline.cover_letter_generator.generate = AsyncMock(return_value="Lettre générée")
    pipeline.outreach_generator.generate = AsyncMock(return_value=OutreachResult())

    await pipeline.run(_make_request())

    (record,) = _run_records(tmp_path)
    assert "letter_error" not in record
    assert "outreach_error" not in record


async def test_cause_d_echec_est_tronquee_a_300_caracteres(pipeline, tmp_path):
    pipeline.offer_analyzer.analyze = AsyncMock(
        return_value=_make_analysis(decision=True)
    )
    pipeline.cover_letter_generator.generate = AsyncMock(
        side_effect=RuntimeError("x" * 1000)
    )
    pipeline.outreach_generator.generate = AsyncMock(return_value=OutreachResult())

    await pipeline.run(_make_request())

    (record,) = _run_records(tmp_path)
    assert len(record["letter_error"]) == 300
    assert record["letter_error"].startswith("RuntimeError: xxx")


@pytest.mark.parametrize(
    ("origin", "content", "fetched", "expected"),
    [
        (None, "x" * 300, None, "plugin"),
        ("cli", "x" * 300, None, "cli"),
        (None, "court", "y" * 500, "fetch"),
    ],
    ids=["plugin", "cli", "fetch"],
)
async def test_content_source_nomme_la_provenance(
    pipeline, tmp_path, origin, content, fetched, expected
):
    extra = {"origin": origin} if origin else {}
    request = AnalyzeRequest(
        url="https://example.com/job/1", title="T", content=content, **extra
    )
    pipeline.content_fetcher.fetch_clean_text = AsyncMock(return_value=fetched)

    await pipeline.run(request)

    (record,) = _run_records(tmp_path)
    assert record["content_source"] == expected


async def test_prompt_modifie_entre_deux_runs_atteint_le_service(pipeline, tmp_path):
    prompts = {k: f"V1_{k}" for k in ("analysis", "company", "extraction", "generation", "outreach")}
    pipeline.prompt_loader.load = lambda key: prompts[key]

    await pipeline.run(_make_request(refresh=True))
    assert pipeline.offer_analyzer.prompt == "V1_analysis"

    prompts["analysis"] = "V2_analysis"
    prompts["generation"] = "V2_generation"
    prompts["extraction"] = "V2_extraction"
    await pipeline.run(_make_request(refresh=True))

    assert pipeline.offer_analyzer.prompt == "V2_analysis"
    assert pipeline.cover_letter_generator.prompt == "V2_generation"
    first, second = _run_records(tmp_path)
    assert first["prompt_version"] != second["prompt_version"]
    assert first["generation_prompt_version"] != second["generation_prompt_version"]
    assert first["extraction_prompt_version"] != second["extraction_prompt_version"]
    assert pipeline.offer_extractor.prompt == "V2_extraction"


async def test_docs_version_is_recorded_in_the_run_line(pipeline, tmp_path):
    pipeline.doc_loader.fingerprint = lambda: "docs1234"

    await pipeline.run(_make_request(refresh=True))

    (record,) = _run_records(tmp_path)
    assert record["docs_version"] == "docs1234"


async def test_response_carries_slug_on_success_and_deduplicated(pipeline):
    first = await pipeline.run(_make_request())
    second = await pipeline.run(_make_request())

    assert first.status == "success"
    assert first.slug and first.slug.startswith("Acme Corp - Data Engineer - ")
    assert second.status == "deduplicated"
    assert second.slug == first.slug


async def _run_with_generation(pipeline):
    pipeline.offer_analyzer.analyze = AsyncMock(return_value=_make_analysis(decision=True))
    pipeline.cover_letter_generator.generate = AsyncMock(return_value="Lettre")
    pipeline.outreach_generator.generate = AsyncMock(return_value=OutreachResult())
    return await pipeline.run(_make_request())


async def test_fresh_company_report_reaches_both_generators(pipeline, tmp_path):
    await _run_with_generation(pipeline)

    pipeline.cover_letter_generator.generate.assert_awaited_once()
    pipeline.outreach_generator.generate.assert_awaited_once()
    assert pipeline.cover_letter_generator.generate.await_args.args[2] == "# Rapport Acme"
    assert pipeline.outreach_generator.generate.await_args.args[2] == "# Rapport Acme"
    (record,) = _run_records(tmp_path)
    assert record["company_context_chars"] == len("# Rapport Acme")


async def test_vault_company_report_reaches_generators_without_rewrite(pipeline, tmp_path):
    companies = pipeline.obsidian_writer.companies_dir
    companies.mkdir(parents=True)
    fiche = companies / "Acme Corp.md"
    fiche.write_text("# Acme Corp existant")

    await _run_with_generation(pipeline)

    pipeline.company_analyzer.analyze.assert_not_called()
    assert pipeline.cover_letter_generator.generate.await_args.args[2] == "# Acme Corp existant"
    assert pipeline.outreach_generator.generate.await_args.args[2] == "# Acme Corp existant"
    assert fiche.read_text() == "# Acme Corp existant"
    assert not (companies / "Acme Corp.v2.md").exists()
    (record,) = _run_records(tmp_path)
    assert record["company_context_chars"] > 0


async def test_no_company_report_records_zero_context(pipeline, tmp_path):
    pipeline.company_analyzer.analyze = AsyncMock(return_value=(None, {}))

    await _run_with_generation(pipeline)

    assert pipeline.cover_letter_generator.generate.await_args.args[2] is None
    (record,) = _run_records(tmp_path)
    assert record["company_context_chars"] == 0


# --- generate : documents à la demande, sans réanalyse -----------------------


async def _analyse_gate_closed(pipeline):
    """Analyse dont la porte est fermée, dans l'ancien format à plat.

    `Pipeline.generate` (v1) ne lit que le JSON à plat, que le run n'écrit plus :
    le fichier à plat est donc posé à la main. Le dossier écrit par le run est
    retiré : `generate` préfère le dossier au format à plat quand il existe.
    """
    response = await pipeline.run(_make_request())
    assert response.status == "success"
    shutil.rmtree(pipeline.obsidian_writer.apps_dir / response.slug)
    flat = pipeline.obsidian_writer.write(
        _make_analysis(), url="https://example.com/job/1", offer_content="x" * 300
    )
    assert ObsidianWriter.slug_from_path(flat) == response.slug
    assert not list(pipeline.obsidian_writer.apps_dir.glob("*.lettre*.md"))
    return response.slug


def _arm_generators(pipeline):
    pipeline.cover_letter_generator.generate = AsyncMock(return_value="Lettre")
    pipeline.outreach_generator.generate = AsyncMock(return_value=OutreachResult())


async def test_generate_ecrit_la_lettre_porte_fermee_sans_rappeler_l_analyse(
    pipeline, tmp_path
):
    slug = await _analyse_gate_closed(pipeline)
    apps = pipeline.obsidian_writer.apps_dir
    json_before = (apps / f"{slug}.analyse.json").read_text(encoding="utf-8")
    analyse_md_before = (apps / f"{slug}.analyse.md").read_text(encoding="utf-8")
    pipeline.offer_analyzer.analyze.reset_mock()
    pipeline.company_analyzer.analyze.reset_mock()
    _arm_generators(pipeline)

    response = await pipeline.generate(slug)

    assert response.status == "success"
    assert response.letter_generated and response.outreach_generated
    assert (apps / f"{slug}.lettre.md").exists()
    assert response.vault_path == str(apps / f"{slug}.lettre.md")
    pipeline.offer_analyzer.analyze.assert_not_called()
    pipeline.company_analyzer.analyze.assert_not_called()
    assert (apps / f"{slug}.analyse.json").read_text(encoding="utf-8") == json_before
    assert (apps / f"{slug}.analyse.md").read_text(encoding="utf-8") == analyse_md_before
    run_line, generate_line = _run_records(tmp_path)
    assert run_line["action"] == "analyze"
    assert "generation_reason" not in run_line
    assert generate_line["action"] == "generate"
    assert generate_line["generation_reason"] == "human_request"
    assert generate_line["slug"] == slug
    assert generate_line["status"] == "success"
    assert generate_line["letter_generated"] is True
    assert generate_line["docs_version"] == run_line["docs_version"]
    assert "scores" not in generate_line


async def test_generate_recoit_la_fiche_entreprise_du_vault(pipeline, tmp_path):
    slug = await _analyse_gate_closed(pipeline)
    _arm_generators(pipeline)
    companies = pipeline.obsidian_writer.companies_dir
    companies.mkdir(parents=True, exist_ok=True)
    (companies / "Acme Corp.md").write_text("# Fiche vault", encoding="utf-8")

    await pipeline.generate(slug)

    assert pipeline.cover_letter_generator.generate.await_args.args[2] == "# Fiche vault"
    assert _run_records(tmp_path)[-1]["company_context_chars"] == len("# Fiche vault")


async def test_generate_ne_remplace_pas_une_lettre_existante(pipeline):
    slug = await _analyse_gate_closed(pipeline)
    apps = pipeline.obsidian_writer.apps_dir
    existing = apps / f"{slug}.lettre.md"
    existing.write_text("---\nlettre_status: sent\n---\nmain", encoding="utf-8")
    _arm_generators(pipeline)

    response = await pipeline.generate(slug)

    assert existing.read_text(encoding="utf-8") == "---\nlettre_status: sent\n---\nmain"
    assert (apps / f"{slug}.lettre.v2.md").exists()
    assert response.vault_path == str(apps / f"{slug}.lettre.v2.md")


async def test_generate_sans_json_demande_une_reanalyse_sans_appel_llm(pipeline, tmp_path):
    _arm_generators(pipeline)

    response = await pipeline.generate("Inconnu - Poste - 2026-01-01")

    assert response.status == "error"
    assert "--refresh" in response.error
    pipeline.cover_letter_generator.generate.assert_not_called()
    pipeline.outreach_generator.generate.assert_not_called()
    pipeline.offer_analyzer.analyze.assert_not_called()
    (record,) = _run_records(tmp_path)
    assert record["status"] == "error" and record["action"] == "generate"


async def test_generate_refuse_un_slug_hors_du_dossier(pipeline, tmp_path):
    _arm_generators(pipeline)

    response = await pipeline.generate("../x")

    assert response.status == "error"
    pipeline.cover_letter_generator.generate.assert_not_called()
    assert not list(tmp_path.rglob("x.lettre*"))


async def test_generate_sans_aucun_document_est_une_erreur(pipeline, tmp_path):
    slug = await _analyse_gate_closed(pipeline)
    pipeline.cover_letter_generator.generate = AsyncMock(side_effect=RuntimeError("boom"))
    pipeline.outreach_generator.generate = AsyncMock(side_effect=RuntimeError("boom"))

    response = await pipeline.generate(slug)

    assert response.status == "error"
    assert "boom" in response.error
    assert not list(pipeline.obsidian_writer.apps_dir.glob("*.lettre*.md"))
    assert _run_records(tmp_path)[-1]["status"] == "error"


async def test_run_porte_ouverte_consigne_model_gate(pipeline, tmp_path):
    await _run_with_generation(pipeline)

    (record,) = _run_records(tmp_path)
    assert record["action"] == "analyze"
    assert record["generation_reason"] == "model_gate"


async def test_run_force_generation_porte_fermee_ecrit_la_lettre(pipeline, tmp_path):
    _arm_generators(pipeline)

    response = await pipeline.run(_make_request(force_generation=True))

    assert response.status == "success"
    assert response.letter_generated is True
    assert response.outreach_generated is True
    (candidature,) = pipeline.obsidian_writer.apps_dir.glob("*/* - Candidature.md")
    assert "<!-- jsm:section letter -->" in candidature.read_text(encoding="utf-8")
    (record,) = _run_records(tmp_path)
    assert record["gate_passed"] is False
    assert record["generation_reason"] == "human_request"
    assert record["force_generation"] is True


async def test_run_force_generation_porte_ouverte_reste_model_gate(pipeline, tmp_path):
    pipeline.offer_analyzer.analyze = AsyncMock(return_value=_make_analysis(decision=True))
    _arm_generators(pipeline)

    await pipeline.run(_make_request(force_generation=True))

    (record,) = _run_records(tmp_path)
    assert record["gate_passed"] is True
    assert record["generation_reason"] == "model_gate"
    assert record["force_generation"] is True


async def test_run_porte_fermee_sans_force_ne_genere_pas(pipeline, tmp_path):
    response = await pipeline.run(_make_request())

    assert response.letter_generated is False
    assert not list(pipeline.obsidian_writer.apps_dir.glob("*.lettre*.md"))
    (record,) = _run_records(tmp_path)
    assert "generation_reason" not in record
    assert record["force_generation"] is False


# ------------------------------------------------------------ garde « offre ? »


def _not_an_offer() -> OfferMetadata:
    return OfferMetadata(est_une_offre=False, raison="Article de blog Tekkit")


async def test_page_hors_offre_arrete_le_run_sans_ecriture(pipeline, tmp_path):
    pipeline.offer_extractor.extract = AsyncMock(return_value=_not_an_offer())

    response = await pipeline.run(_make_request())

    assert response.status == "not_an_offer"
    assert response.error == "Article de blog Tekkit"
    pipeline.offer_analyzer.analyze.assert_not_called()
    pipeline.company_analyzer.analyze.assert_not_called()
    pipeline.cover_letter_generator.generate.assert_not_called()
    pipeline.outreach_generator.generate.assert_not_called()
    assert not pipeline.obsidian_writer.url_already_analyzed("https://example.com/job/1")
    assert not pipeline.obsidian_writer.companies_dir.exists()
    row = _run_records(tmp_path)[0]
    assert row["status"] == "not_an_offer"
    assert row["extraction_is_offer"] is False
    assert row["extraction_reason"] == "Article de blog Tekkit"


async def test_offre_consigne_les_champs_extraction(pipeline, tmp_path):
    response = await pipeline.run(_make_request())

    assert response.status == "success"
    row = _run_records(tmp_path)[0]
    assert row["extraction_is_offer"] is True
    assert row["extraction_company"] == "Acme Corp"
    assert row["extraction_title"] == "Data Engineer"
    assert row["extraction_location"] == "Paris"
    assert row["extraction_prompt_version"]
    assert "extraction" in row["durations_s"]


async def test_extraction_json_invalide_donne_une_erreur_explicite(pipeline, tmp_path):
    pipeline.offer_extractor.client.complete = AsyncMock(
        return_value=SimpleNamespace(
            text='{"est_une_offre": true, "raison": "ok", "inconnu": 1}',
            stop_reason="end_turn",
            usage=Usage(),
            model="claude-test",
        )
    )
    # Retire le mock d'instance : l'extracteur réel reprend la main.
    del pipeline.offer_extractor.extract

    response = await pipeline.run(_make_request())

    assert response.status == "error"
    assert "Garde" in response.error
    pipeline.offer_analyzer.analyze.assert_not_called()
    assert _run_records(tmp_path)[0]["status"] == "error"
async def test_run_journalise_pdf_source_tab_quand_html_fourni(pipeline, tmp_path):
    request = _make_request()
    request.page_html = "<html><body>offre</body></html>"

    await pipeline.run(request)

    pipeline.content_fetcher.capture_pdf.assert_called_once_with(
        "https://example.com/job/1", request.page_html
    )
    (record,) = _run_records(tmp_path)
    assert record["pdf_source"] == "tab"


async def test_run_journalise_pdf_source_url_sans_html(pipeline, tmp_path):
    await pipeline.run(_make_request())

    pipeline.content_fetcher.capture_pdf.assert_called_once_with(
        "https://example.com/job/1", None
    )
    (record,) = _run_records(tmp_path)
    assert record["pdf_source"] == "url"


# ------------------------------------------------------------ dossier de candidature


def _dossier(pipeline) -> Path:
    (candidature,) = pipeline.obsidian_writer.apps_dir.glob("*/* - Candidature.md")
    return candidature


async def test_run_ecrit_le_dossier_et_journalise_les_identifiants(pipeline, tmp_path):
    response = await pipeline.run(_make_request())

    candidature = _dossier(pipeline)
    folder = candidature.parent
    assert response.vault_path == str(candidature)
    assert response.slug == folder.name
    assert {p.name for p in folder.iterdir()} == {
        f"{folder.name} - Offre.md",
        f"{folder.name} - Analyse.md",
        f"{folder.name} - Candidature.md",
        "annexes",
    }
    assert not list(pipeline.obsidian_writer.apps_dir.glob("*.md"))
    (record,) = _run_records(tmp_path)
    assert record["application_id"] == response.application_id
    assert record["analysis_id"] and record["company_revision_id"]
    assert "generation_id" not in record
    assert (folder / "annexes" / "analyses" / f"{record['analysis_id']}.json").exists()


async def test_run_company_en_echec_marque_l_analyse_partielle(pipeline, tmp_path):
    pipeline.company_analyzer.analyze = AsyncMock(return_value=(None, {}))

    await pipeline.run(_make_request())

    assert "analysis_completeness: partial" in _dossier(pipeline).read_text(encoding="utf-8")
    (record,) = _run_records(tmp_path)
    assert record["company_revision_id"] is None


async def test_run_generation_ecrit_les_sections_et_le_json(pipeline, tmp_path):
    response = await _run_with_generation(pipeline)

    text = _dossier(pipeline).read_text(encoding="utf-8")
    assert "<!-- jsm:section letter -->" in text
    (record,) = _run_records(tmp_path)
    assert f"current_generation_id: {record['generation_id']}" in text
    documents = _dossier(pipeline).parent / "annexes" / "documents"
    generation = json.loads(
        (documents / f"{record['generation_id']}.json").read_text(encoding="utf-8")
    )
    assert set(generation["prompt_versions"]) == {"analysis", "generation", "outreach"}
    assert response.application_id == record["application_id"]


async def test_dedup_voit_une_offre_a_plat(pipeline):
    pipeline.obsidian_writer.write(
        _make_analysis(), url="https://example.com/job/1", offer_content="x" * 300
    )
    pipeline.obsidian_writer = ObsidianWriter(pipeline.vault_layout)

    response = await pipeline.run(_make_request())

    assert response.status == "deduplicated"
    assert response.slug and response.application_id is None
    pipeline.offer_analyzer.analyze.assert_not_called()


async def test_dedup_d_un_dossier_porte_l_application_id(pipeline):
    first = await pipeline.run(_make_request())
    pipeline.obsidian_writer = ObsidianWriter(pipeline.vault_layout)

    second = await pipeline.run(_make_request())

    assert second.status == "deduplicated"
    assert second.application_id == first.application_id


async def test_refresh_conserve_les_documents_existants_sans_les_regenerer(pipeline, tmp_path):
    await _run_with_generation(pipeline)
    pipeline.cover_letter_generator.generate.reset_mock()
    pipeline.outreach_generator.generate.reset_mock()
    before = _dossier(pipeline).read_text(encoding="utf-8")

    response = await pipeline.run(_make_request(refresh=True))

    assert response.status == "success"
    pipeline.cover_letter_generator.generate.assert_not_called()
    pipeline.outreach_generator.generate.assert_not_called()
    after = _dossier(pipeline).read_text(encoding="utf-8")
    assert "jsm:section letter" in after
    assert after.count("réanalyse.") == 1 and before.count("réanalyse.") == 0
    assert _run_records(tmp_path)[-1]["generation_skipped"] == "documents_exist"


async def test_page_hors_offre_n_ecrit_aucun_dossier(pipeline):
    pipeline.offer_extractor.extract = AsyncMock(return_value=_not_an_offer())

    await pipeline.run(_make_request())

    assert not pipeline.obsidian_writer.apps_dir.exists()
