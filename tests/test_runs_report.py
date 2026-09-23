"""Tests pour scripts/runs_report.py — la séparation cas de couverture / runs représentatifs.

Le lot de référence mélange délibérément des offres normales et des cas
aberrants (offre vide, page hors sujet). Les agréger ensemble ferait mesurer
une distribution sur un échantillon construit pour être atypique.
"""

import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "runs_report", Path(__file__).resolve().parent.parent / "scripts" / "runs_report.py"
)
runs_report = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(runs_report)


def _run(**overrides) -> dict:
    """Une ligne de run réussie, minimale mais de la forme réellement écrite."""
    record = {
        "status": "success",
        "run_cost_usd": 0.10,
        "analysis_cost_usd": 0.05,
        "scores": {"chance": 8, "decision": True},
        "gate_passed": True,
        "durations_s": {"analysis": 10.0, "total": 20.0},
    }
    record.update(overrides)
    return record


def test_les_cas_de_couverture_sont_exclus_des_agregats(capsys):
    runs = [
        _run(lot="baseline-2026-09"),
        _run(lot="baseline-2026-09"),
        # Un cas aberrant, coûteux et lent : il ne doit tirer aucune médiane.
        _run(lot="baseline-2026-09", case="14", run_cost_usd=9.99,
             durations_s={"analysis": 500.0, "total": 900.0}),
    ]

    runs_report.report(runs)
    out = capsys.readouterr().out

    assert "2 représentatifs, 1 cas de couverture" in out
    assert "baseline-2026-09" in out
    assert "cas 14" in out
    # Ni la durée ni le coût du cas aberrant n'apparaissent dans les agrégats.
    assert "900.00" not in out.split("--- Cas de couverture")[-1].split("--- Latence")[-1]
    assert "9.99" not in out.split("--- Latence")[-1]


def test_sans_cas_de_couverture_le_rapport_reste_inchange(capsys):
    runs_report.report([_run(), _run()])
    out = capsys.readouterr().out

    assert "cas de couverture" in out  # l'en-tête compte 0
    assert "--- Cas de couverture" not in out
    assert "--- Latence par étape" in out


def test_un_lot_de_cas_de_couverture_seuls_n_invente_aucun_agregat(capsys):
    runs_report.report([_run(case="8"), _run(case="14")])
    out = capsys.readouterr().out

    assert "cas 8" in out
    assert "cas 14" in out
    assert "Aucun run réussi (hors cas de couverture)" in out
    assert "--- Latence par étape" not in out


def test_la_boucle_entreprise_est_resumee(capsys):
    """Converger en 2 tours ou saturer à 5 appelle des corrections opposées."""
    runs = [
        _run(company_iterations=2, company_searches=["q1", "q2"],
             company_forced_final=False, company_empty_results=0),
        _run(company_iterations=5, company_searches=["q1", "q2", "q3", "q4", "q5"],
             company_forced_final=True, company_empty_results=2),
    ]

    runs_report.report(runs)
    out = capsys.readouterr().out

    assert "--- Boucle entreprise" in out
    assert "synthèse forcée      1/2" in out
    assert "7 au total, 2 sans résultat" in out


def test_sans_boucle_entreprise_aucune_section_vide(capsys):
    """Un lot où l'entreprise est toujours en cache ne doit pas afficher de section creuse."""
    runs_report.report([_run(company_step="cached"), _run(company_step="cached")])

    assert "--- Boucle entreprise" not in capsys.readouterr().out
