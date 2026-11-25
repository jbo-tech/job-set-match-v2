"""Tests de la fiche entreprise dans l'analyse et du script de mesure du lot 2.

Le script rejoue des analyses payantes : il ne doit rien écrire dans le vault
ni dans runs.jsonl, sinon la mesure fausserait la baseline qu'elle compare.
"""

import importlib.util
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.llm.protocol import LLMResponse, Usage
from app.models import (
    AnalysisResult,
    CareerFitAnalysis,
    CompetitiveProfile,
    JobSummary,
    ProfileMatchAssessment,
    ShouldApply,
    StrategicRecommendations,
)
from app.pipeline import Pipeline
from app.services.obsidian_writer import ObsidianWriter
from app.services.offer_analyzer import OfferAnalyzer

_spec = importlib.util.spec_from_file_location(
    "measure_company_context",
    Path(__file__).resolve().parent.parent / "scripts" / "measure_company_context.py",
)
measure = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(measure)

_ANALYSIS_JSON = json.dumps(
    {
        "jobSummary": {
            "jobTitle": "Data Engineer",
            "jobCompany": "Acme",
            "jobLocation": "Paris",
            "jobOverview": "Plateforme data.",
        },
        "careerFitAnalysis": {"careerDevelopmentRating": 8},
        "profileMatchAssessment": {"matchCompatibilityRating": 7},
        "competitiveProfile": {"successProbabilityRating": 6},
        "strategicRecommendations": {
            "shouldApply": {"decision": True, "chanceRating": 7}
        },
    }
)


def _client(text: str = _ANALYSIS_JSON) -> MagicMock:
    client = MagicMock()
    client.model_id = "claude-test"
    client.provider = "anthropic"
    client.complete = AsyncMock(
        return_value=LLMResponse(
            text=text,
            usage=Usage(input_tokens=10, output_tokens=10),
            model="claude-test",
            stop_reason="end_turn",
        )
    )
    return client


def _doc_loader() -> MagicMock:
    loader = MagicMock()
    loader.build_system_blocks.return_value = [{"type": "text", "text": "SYSTEM"}]
    loader.build_system_text.return_value = "SYSTEM"
    return loader


async def test_user_message_unchanged_without_company_report():
    client = _client()
    analyzer = OfferAnalyzer(client, _doc_loader(), prompt="P")

    await analyzer.analyze("CONTENU", "https://x.test/1")

    sent = client.complete.call_args.kwargs["messages"][0]["content"]
    assert (
        sent
        == "URL de l'offre : https://x.test/1\n\nContenu de l'offre :\nCONTENU\n\nP"
    )


async def test_user_message_contains_company_section_before_prompt():
    client = _client()
    analyzer = OfferAnalyzer(client, _doc_loader(), prompt="P")

    await analyzer.analyze("CONTENU", "https://x.test/1", company_report="FICHE")

    sent = client.complete.call_args.kwargs["messages"][0]["content"]
    assert sent == (
        "URL de l'offre : https://x.test/1\n\nContenu de l'offre :\nCONTENU\n\n"
        "## Fiche entreprise\n\nFICHE\n\nP"
    )


def _snapshot(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def test_script_writes_report_and_leaves_vault_and_runs_untouched(
    monkeypatch, app_config, tmp_path
):
    client = _client()
    monkeypatch.setattr(
        "app.pipeline.create_llm_client", lambda model, keys, providers=None: client
    )
    monkeypatch.setattr(
        "app.pipeline.PromptLoader",
        lambda vl: MagicMock(load=lambda key: f"PROMPT_{key}"),
    )
    settings = SimpleNamespace(
        anthropic_api_key="k", brave_api_key="", api_keys={"anthropic": "k"}
    )
    pipeline = Pipeline(settings, app_config)

    # Vault d'octobre : `.offre.md` + fiche, sans `.analyse.json` (antérieur à sa persistance).
    writer = ObsidianWriter(app_config.vault)
    analysis = AnalysisResult(
        jobSummary=JobSummary(
            jobTitle="Data Engineer",
            jobCompany="Acme",
            jobLocation="Paris",
            jobOverview="O",
        ),
        careerFitAnalysis=CareerFitAnalysis(careerDevelopmentRating=8.0),
        profileMatchAssessment=ProfileMatchAssessment(matchCompatibilityRating=7.0),
        competitiveProfile=CompetitiveProfile(successProbabilityRating=6.0),
        strategicRecommendations=StrategicRecommendations(
            shouldApply=ShouldApply(decision=True, chanceRating=7.0)
        ),
    )
    vault_path = writer.write(
        analysis,
        "https://x.test/1",
        offer_content="Texte de l'offre",
        company_report="# Acme\n\nFiche entreprise.",
        offer_date=date(2026, 10, 20),
    )
    for json_file in writer.apps_dir.glob("*.analyse*.json"):
        json_file.unlink()
    assert not list(writer.apps_dir.glob("*.json"))
    runs = tmp_path / "lot-runs.jsonl"
    rows = [
        {
            "prompt_version": "3f2cb3b3",
            "status": "success",
            "company_name": "Acme",
            "url": "https://x.test/1",
            "vault_path": str(vault_path),
        },
        {
            "prompt_version": "autre",
            "status": "success",
            "vault_path": "/ailleurs/Z.analyse.md",
        },
        {
            "prompt_version": "3f2cb3b3",
            "action": "generate",
            "status": "success",
            "vault_path": "/ailleurs/G.analyse.md",
        },
        {"prompt_version": "3f2cb3b3", "status": "error"},
    ]
    runs.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

    vault_before = _snapshot(app_config.vault.vault_root)
    runs_before = runs.read_bytes()
    out = tmp_path / "out"

    measure.main(
        ["--out", str(out), "--limit", "1", "--runs", str(runs)], pipeline=pipeline
    )

    slug = ObsidianWriter.slug_from_path(vault_path)
    assert (out / "report.md").exists()
    assert (out / "analyses" / f"{slug}.without.json").exists()
    assert (out / "analyses" / f"{slug}.with.json").exists()
    report = (out / "report.md").read_text(encoding="utf-8")
    assert slug in report and "Flips de décision : 0" in report
    # Deux appels : le second porte la fiche, le premier non.
    sent = [c.kwargs["messages"][0]["content"] for c in client.complete.call_args_list]
    assert sum("## Fiche entreprise" in m for m in sent) == 1
    # Le contenu rejoué est l'offre d'origine : ni frontmatter ni en-têtes.
    assert all("Contenu de l'offre :\nTexte de l'offre\n\n" in m for m in sent)
    assert _snapshot(app_config.vault.vault_root) == vault_before
    assert runs.read_bytes() == runs_before
    assert not (tmp_path / "runs.jsonl").exists()


def test_load_rows_selects_by_prompt_version_and_ignores_generate(tmp_path):
    runs = tmp_path / "r.jsonl"
    rows = [
        {"prompt_version": "v1", "status": "success", "vault_path": "/a/A.analyse.md"},
        {"prompt_version": "v1", "status": "success", "vault_path": "/a/A.analyse.md"},
        {
            "prompt_version": "v1",
            "action": "analyze",
            "status": "success",
            "vault_path": "/a/B.analyse.md",
        },
        {
            "prompt_version": "v1",
            "action": "generate",
            "status": "success",
            "vault_path": "/a/C.analyse.md",
        },
        {"prompt_version": "v2", "status": "success", "vault_path": "/a/D.analyse.md"},
    ]
    runs.write_text("\n".join(json.dumps(r) for r in rows) + "\n")

    result = measure.load_lot_rows(runs, "v1")

    assert [r["slug"] for r in result] == ["A", "B"]


def test_script_fails_loudly_when_selection_is_empty(tmp_path):
    runs = tmp_path / "r.jsonl"
    runs.write_text(json.dumps({"prompt_version": "autre", "status": "success"}) + "\n")

    with pytest.raises(SystemExit) as exc:
        measure.load_lot_rows(runs, "3f2cb3b3")

    assert "3f2cb3b3" in str(exc.value)
