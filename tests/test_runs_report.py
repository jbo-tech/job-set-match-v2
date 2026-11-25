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
    assert "7 au total, 2 sans résultat, 0 en erreur" in out


def test_les_erreurs_brave_sont_distinguees_des_resultats_vides(capsys):
    runs = [_run(company_iterations=2, company_searches=["q1", "q2"],
                 company_empty_results=0, company_search_errors=2)]

    runs_report.report(runs)

    assert "2 au total, 0 sans résultat, 2 en erreur" in capsys.readouterr().out


def test_sans_boucle_entreprise_aucune_section_vide(capsys):
    """Un lot où l'entreprise est toujours en cache ne doit pas afficher de section creuse."""
    runs_report.report([_run(company_step="cached"), _run(company_step="cached")])

    assert "--- Boucle entreprise" not in capsys.readouterr().out


def _analyse_file(tmp_path, status: str):
    """Un `.analyse.md` comme en écrit ObsidianWriter, avec son frontmatter."""
    path = tmp_path / f"Acme - Poste - 2026-10-06-{status}.analyse.md"
    path.write_text(
        f"---\ntype: analyse\nstatus: {status}\nscore_total: 27.2\n---\n\n## Analyse\n",
        encoding="utf-8",
    )
    return str(path)


def test_segmente_par_version_de_prompt(capsys):
    """Deux versions mélangées dans une médiane effacent ce qu'on voulait comparer."""
    runs = [
        _run(prompt_version="aaaa1111", run_cost_usd=0.40),
        _run(prompt_version="bbbb2222", run_cost_usd=0.10),
    ]

    runs_report.report(runs)
    out = capsys.readouterr().out

    assert "prompt_version aaaa1111" in out
    assert "prompt_version bbbb2222" in out
    assert out.count("--- Coût (USD)") == 2


def test_une_seule_version_ne_change_rien(capsys):
    runs_report.report([_run(prompt_version="aaaa1111"), _run(prompt_version="aaaa1111")])
    out = capsys.readouterr().out

    assert "prompt_version" not in out
    assert out.count("--- Coût (USD)") == 1


def test_issue_humaine_lit_le_status_du_frontmatter(capsys, tmp_path):
    runs = [
        _run(vault_path=_analyse_file(tmp_path, "applied")),
        _run(vault_path=_analyse_file(tmp_path, "rejected")),
    ]

    runs_report.report(runs)
    out = capsys.readouterr().out

    assert "applied 1" in out
    assert "rejected 1" in out
    assert "decision=True" in out


def test_issue_humaine_d_une_candidature_lit_decision_humaine(capsys, tmp_path):
    """Dans Candidature.md, `status` est le suivi : l'issue humaine est `decision_humaine`."""
    path = tmp_path / "Acme - Poste - 2026-11-25 - Candidature.md"
    path.write_text(
        "---\ntype: candidature\nstatus: to_review\ndecision_humaine: apply\n---\n\n# Acme\n",
        encoding="utf-8",
    )

    assert runs_report._read_status(str(path)) == "apply"
    runs_report.report([_run(vault_path=str(path))])
    out = capsys.readouterr().out

    assert "apply 1" in out
    assert "to_review" not in out


def test_issue_humaine_tolere_un_fichier_illisible(capsys, tmp_path):
    """Encodage invalide ou fichier non lisible : le rapport ne perd pas ses agrégats."""
    bad = tmp_path / "bad.analyse.md"
    bad.write_bytes(b"---\nstatus: \xff\xfe\n---\n")
    directory = tmp_path / "dossier.analyse.md"
    directory.mkdir()
    runs = [_run(vault_path=str(bad)), _run(vault_path=str(directory))]

    runs_report.report(runs)
    out = capsys.readouterr().out

    assert "introuvable 2" in out


def test_chaque_fichier_de_statut_n_est_lu_qu_une_fois(capsys, tmp_path, monkeypatch):
    calls = []
    original = runs_report._read_status
    monkeypatch.setattr(runs_report, "_read_status",
                        lambda p: calls.append(p) or original(p))
    runs_report.report([_run(vault_path=_analyse_file(tmp_path, "applied"))])

    assert len(calls) == 1


def test_issue_humaine_tolere_un_chemin_introuvable(capsys, tmp_path):
    """Les runs antérieurs enregistraient un dossier : le rapport ne doit pas lever."""
    runs = [
        _run(vault_path=str(tmp_path / "absent.analyse.md")),
        _run(vault_path=None),
        _run(vault_path=_analyse_file(tmp_path, "pending")),
    ]

    runs_report.report(runs)
    out = capsys.readouterr().out

    assert "introuvable 2" in out
    assert "pending 1" in out


def test_empreintes_du_prompt_de_generation_sont_listees(capsys):
    runs = [
        _run(prompt_version="aaa", generation_prompt_version="g1"),
        _run(prompt_version="aaa", generation_prompt_version="g1"),
        _run(prompt_version="aaa", generation_prompt_version="g2"),
    ]

    runs_report.report(runs)
    out = capsys.readouterr().out

    assert "g1 (2 runs)" in out
    assert "g2 (1 runs)" in out


def test_sans_empreinte_de_generation_la_ligne_est_absente(capsys):
    runs_report.report([_run(prompt_version="aaa")])

    assert "generation_prompt_version" not in capsys.readouterr().out


def test_docs_versions_distinctes_sont_listees(capsys):
    runs = [
        _run(prompt_version="aaa", docs_version="d1"),
        _run(prompt_version="aaa", docs_version="d1"),
        _run(prompt_version="aaa", docs_version="d2"),
    ]

    runs_report.report(runs)
    out = capsys.readouterr().out

    assert "d1 (2 runs)" in out
    assert "d2 (1 runs)" in out


def test_sans_docs_version_la_ligne_est_absente(capsys):
    runs_report.report([_run(prompt_version="aaa")])

    assert "docs_version" not in capsys.readouterr().out


def test_les_lignes_generate_n_entrent_pas_dans_les_agregats(capsys):
    analyses = [_run(), _run(action="analyze"), _run(run_cost_usd=0.2)]
    generations = [
        {"action": "generate", "status": "success", "run_cost_usd": 0.03},
        {"action": "generate", "status": "error"},
    ]

    runs_report.report(analyses)
    baseline = capsys.readouterr().out
    runs_report.report(analyses + generations)
    mixed = capsys.readouterr().out

    assert "Générations à la demande" not in baseline
    assert "runs 2   succès 1   coût total 0.0300" in mixed
    # Les agrégats d'analyse (scores, coûts, porte) sont ceux des seules analyses.
    assert "decision=True    3/3" in mixed
    assert "n=3" in mixed
    assert "n=5" not in mixed


def test_not_an_offer_est_compte_a_part_des_erreurs(capsys):
    runs = [
        _run(),
        {"status": "not_an_offer", "extraction_is_offer": False, "durations_s": {"total": 1.0}},
        {"status": "error", "error": "x", "durations_s": {"total": 1.0}},
    ]

    runs_report.report(runs)

    out = capsys.readouterr().out
    assert "1 page(s) hors offre" in out
    assert "error" in out
