"""Tests pour la vérification verbatim — exactitude, couverture, limites."""

from app.utils.verbatim import MIN_COVERAGE, check_items

OFFER = (
    "Nous recherchons un Data Engineer confirmé pour bâtir nos pipelines "
    "d'ingestion temps réel. Stack : Python, dbt, Snowflake, Airflow. "
    "Le poste est basé à Paris, avec deux jours de télétravail par semaine."
)


def test_extrait_exact_est_reconnu():
    report = check_items(["pipelines d'ingestion temps réel"], OFFER)
    assert report["exact"] == 1.0
    assert report["coverage"] == 1.0
    assert report["misses"] == []


def test_casse_et_ponctuation_ignorees():
    report = check_items(["PYTHON, DBT, SNOWFLAKE"], OFFER)
    assert report["exact"] == 1.0


def test_invention_pure_est_signalee():
    report = check_items(["expertise Kubernetes et Terraform exigée"], OFFER)
    assert report["exact"] == 0.0
    assert report["coverage"] < MIN_COVERAGE
    assert len(report["misses"]) == 1


def test_reformulation_partielle_compte_en_couverture_pas_en_exact():
    # Tous les mots viennent de l'offre, l'ordre non → pas un verbatim.
    report = check_items(["Airflow Snowflake dbt Python"], OFFER)
    assert report["exact"] == 0.0
    assert report["coverage"] == 1.0


def test_liste_mixte_moyenne_les_deux_mesures():
    report = check_items(["Python", "Rust", "Airflow", "Cobol"], OFFER)
    assert report["n"] == 4
    assert report["exact"] == 0.5
    assert len(report["misses"]) == 2


def test_liste_vide_ou_source_vide_ne_produit_pas_de_score():
    for report in (check_items([], OFFER), check_items(["Python"], "   ")):
        assert report["n"] == 0
        assert report["exact"] is None
        assert report["coverage"] is None


def test_le_rapport_porte_son_seuil():
    # Un rapport sans son seuil n'est pas comparable à un autre.
    assert check_items(["Python"], OFFER)["min_coverage"] == MIN_COVERAGE
