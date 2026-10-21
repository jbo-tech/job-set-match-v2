"""Tests pour RunRecorder — durées, champs, robustesse de l'écriture."""

import asyncio
import json

import pytest

from app.utils.run_log import RunRecorder


def _read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_ecrit_une_ligne_json_avec_url_et_duree_totale(tmp_path):
    path = tmp_path / "runs.jsonl"
    recorder = RunRecorder("https://example.com/job/1", path=path)
    recorder.write()

    (record,) = _read(path)
    assert record["url"] == "https://example.com/job/1"
    assert "total" in record["durations_s"]
    assert "ts" in record


def test_stage_enregistre_une_duree(tmp_path):
    path = tmp_path / "runs.jsonl"
    recorder = RunRecorder("https://example.com", path=path)
    with recorder.stage("analysis"):
        pass
    recorder.write()

    (record,) = _read(path)
    assert record["durations_s"]["analysis"] >= 0


def test_stage_enregistre_la_duree_meme_en_cas_derreur(tmp_path):
    # Une étape qui échoue est justement celle dont on veut la durée.
    path = tmp_path / "runs.jsonl"
    recorder = RunRecorder("https://example.com", path=path)
    with pytest.raises(ValueError):
        with recorder.stage("company"):
            raise ValueError("boom")
    recorder.write()

    (record,) = _read(path)
    assert "company" in record["durations_s"]


def test_timed_chronometre_une_coroutine(tmp_path):
    path = tmp_path / "runs.jsonl"
    recorder = RunRecorder("https://example.com", path=path)

    async def scenario():
        async def work():
            return "ok"

        assert await recorder.timed("pdf_capture", work()) == "ok"

    asyncio.run(scenario())
    recorder.write()

    (record,) = _read(path)
    assert "pdf_capture" in record["durations_s"]


def test_les_runs_successifs_sappendent(tmp_path):
    path = tmp_path / "runs.jsonl"
    for i in range(3):
        recorder = RunRecorder(f"https://example.com/{i}", path=path)
        recorder.set(status="success")
        recorder.write()

    assert len(_read(path)) == 3


def test_une_ecriture_impossible_ne_leve_pas(tmp_path):
    # Le journal ne doit jamais faire échouer une analyse.
    recorder = RunRecorder("https://example.com", path=tmp_path / "absent" / "runs.jsonl")
    recorder.write()


def test_champ_non_serialisable_n_empeche_pas_l_ecriture(tmp_path):
    from datetime import date
    from pathlib import Path

    path = tmp_path / "runs.jsonl"
    recorder = RunRecorder("https://example.com", path=path)
    recorder.set(vault_path=Path("/tmp/x"), day=date(2026, 10, 21))
    recorder.write()

    (record,) = _read(path)
    assert record["vault_path"] == "/tmp/x"
    assert record["day"] == "2026-10-21"


def test_write_n_leve_jamais_meme_sur_erreur_inattendue(tmp_path, monkeypatch):
    import app.utils.run_log as run_log

    def boom(*a, **k):
        raise ValueError("inattendu")

    monkeypatch.setattr(run_log.json, "dumps", boom)
    RunRecorder("https://example.com", path=tmp_path / "runs.jsonl").write()


def test_etiquette_lot_et_cas_depuis_l_environnement(tmp_path, monkeypatch):
    """Le lot de mesure s'étiquette par l'environnement du serveur, pas par l'API."""
    monkeypatch.setenv("JSM_RUN_LOT", "baseline-2026-09")
    monkeypatch.setenv("JSM_RUN_CASE", "14")
    path = tmp_path / "runs.jsonl"

    RunRecorder("https://example.com", path=path).write()

    (record,) = _read(path)
    assert record["lot"] == "baseline-2026-09"
    assert record["case"] == "14"


def test_sans_environnement_les_champs_sont_absents(tmp_path, monkeypatch):
    """Absent plutôt que `null` : un run ordinaire ne porte pas de marqueur de lot."""
    monkeypatch.delenv("JSM_RUN_LOT", raising=False)
    monkeypatch.delenv("JSM_RUN_CASE", raising=False)
    path = tmp_path / "runs.jsonl"

    RunRecorder("https://example.com", path=path).write()

    (record,) = _read(path)
    assert "lot" not in record
    assert "case" not in record
