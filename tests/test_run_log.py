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
