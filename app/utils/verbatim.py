"""Vérification mécanique des extraits annoncés « verbatim ».

Plusieurs prompts demandent explicitement du verbatim (`analysis.py` :
« Key points in the job offer, find verbatim », « keywords to use […] find
verbatim » ; `outreach.py` : « mots_cles : verbatim de l'offre »). Rien ne
vérifiait que la sortie respectait ce contrat.

Ce module répond à la question sans LLM et sans humain : ces éléments
existent-ils dans le texte source ? C'est un *check vérifiable* — même
réponse à chaque exécution — par opposition aux scores auto-attribués par
le modèle, qui ne sont pas un signal de qualité (cf. anti-pattern
« Optimiser sur une métrique auto-attribuée par le LLM »).

Deux mesures complémentaires :
    - `exact`    : part des éléments présents mot pour mot dans la source.
                   Strict, sans faux positif.
    - `coverage` : part moyenne des mots de l'élément présents dans la
                   source. Tolère la troncature et la ponctuation, repère
                   quand même l'invention pure.

Limite assumée : la couverture par mots ne voit pas la recomposition. Une
phrase assemblée à partir de trois passages réels obtient une couverture
élevée alors qu'elle n'est pas un verbatim, et un détail faux glissé dans
une phrase par ailleurs recopiée passe. Détecter ces cas demanderait un
alignement de séquences ; ce n'est pas l'objectif ici.
"""

import re
import unicodedata

# Seuil en dessous duquel un élément est listé dans `misses`. Enregistré dans
# chaque rapport : un rapport qui ne porte pas son seuil n'est pas comparable
# à un autre.
MIN_COVERAGE = 0.8

_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)
_WHITESPACE = re.compile(r"\s+")


def _normalize(text: str) -> str:
    """Minuscule, ponctuation et espaces normalisés. Les accents sont conservés
    (les retirer ferait matcher des mots différents)."""
    text = unicodedata.normalize("NFC", text)
    text = _PUNCT.sub(" ", text.casefold())
    return _WHITESPACE.sub(" ", text).strip()


def _tokens(text: str) -> list[str]:
    return _normalize(text).split()


def check_items(items: list[str], source: str) -> dict:
    """Confronte une liste d'extraits au texte dont ils sont censés provenir.

    Retourne un rapport sérialisable : nombre d'éléments, taux d'exactitude,
    couverture moyenne, éléments sous le seuil, et le seuil appliqué.
    """
    report = {
        "n": 0,
        "exact": None,
        "coverage": None,
        "misses": [],
        "min_coverage": MIN_COVERAGE,
    }
    if not items or not source.strip():
        return report

    normalized_source = _normalize(source)
    source_tokens = set(normalized_source.split())

    exact_hits = 0
    coverages: list[float] = []
    misses: list[dict] = []

    for item in items:
        item_tokens = _tokens(item)
        if not item_tokens:
            continue
        report["n"] += 1

        if _normalize(item) in normalized_source:
            exact_hits += 1
            coverages.append(1.0)
            continue

        found = sum(1 for token in item_tokens if token in source_tokens)
        coverage = found / len(item_tokens)
        coverages.append(coverage)
        if coverage < MIN_COVERAGE:
            misses.append({"item": item, "coverage": round(coverage, 3)})

    if report["n"] == 0:
        return report

    report["exact"] = round(exact_hits / report["n"], 3)
    report["coverage"] = round(sum(coverages) / len(coverages), 3)
    report["misses"] = misses
    return report
