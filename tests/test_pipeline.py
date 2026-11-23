"""Tests pour Pipeline — cache entité, flag refresh, flux principal."""

import json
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
    OutreachResult,
    ProfileMatchAssessment,
    ShouldApply,
    StrategicRecommendations,
)
from app.pipeline import Pipeline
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


def _make_request(refresh: bool = False) -> AnalyzeRequest:
    return AnalyzeRequest(
        url="https://example.com/job/1",
        title="Test Job",
        content="x" * 300,
        refresh=refresh,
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


async def test_vault_path_pointe_le_fichier_analyse(pipeline, tmp_path):
    """La ligne de run et la réponse portent le fichier .analyse.md, pas le dossier.

    C'est ce fichier qui porte le `status` mis à jour à la main dans Obsidian —
    la seule vérité terrain du projet. Un `vault_path` de dossier serait inutilisable
    pour la retrouver.
    """
    response = await pipeline.run(_make_request())

    assert response.vault_path is not None
    assert response.vault_path.endswith(".analyse.md")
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
    prompts = {k: f"V1_{k}" for k in ("analysis", "company", "generation", "outreach")}
    pipeline.prompt_loader.load = lambda key: prompts[key]

    await pipeline.run(_make_request(refresh=True))
    assert pipeline.offer_analyzer.prompt == "V1_analysis"

    prompts["analysis"] = "V2_analysis"
    prompts["generation"] = "V2_generation"
    await pipeline.run(_make_request(refresh=True))

    assert pipeline.offer_analyzer.prompt == "V2_analysis"
    assert pipeline.cover_letter_generator.prompt == "V2_generation"
    first, second = _run_records(tmp_path)
    assert first["prompt_version"] != second["prompt_version"]
    assert first["generation_prompt_version"] != second["generation_prompt_version"]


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
