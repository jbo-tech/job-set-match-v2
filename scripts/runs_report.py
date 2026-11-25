"""Agrège runs.jsonl en une baseline lisible.

Usage :
    uv run python scripts/runs_report.py [chemin/runs.jsonl]

Sort les chiffres à écrire dans la baseline avant toute optimisation :
répartition des issues, latence par étape, coût, dispersion des scores,
respect du contrat verbatim.
"""

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

DEFAULT_PATH = Path(__file__).resolve().parent.parent / "runs.jsonl"


def load(path: Path) -> list[dict]:
    if not path.exists():
        sys.exit(f"Aucun run enregistré : {path}")
    runs = []
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            runs.append(json.loads(line))
        except json.JSONDecodeError:
            print(f"[warn] ligne {line_no} illisible, ignorée", file=sys.stderr)
    return runs


def _quantiles(values: list[float]) -> str:
    """Médiane, min et max. Sur un lot de 10-15 runs, un p95 n'a pas de sens."""
    return (
        f"med {statistics.median(values):7.2f}   "
        f"min {min(values):7.2f}   max {max(values):7.2f}   n={len(values)}"
    )


def _print_generation_versions(runs: list[dict]) -> None:
    """Empreintes distinctes du prompt de génération, avec leur nombre de runs.

    Sans cette ligne, deux lettres produites par deux prompts différents
    seraient indiscernables dans un bloc groupé par `prompt_version`.
    """
    counts = Counter(r["generation_prompt_version"] for r in runs if r.get("generation_prompt_version"))
    if counts:
        listing = ", ".join(f"{v} ({n} runs)" for v, n in sorted(counts.items()))
        print(f"  generation_prompt_version  {listing}")


def _print_docs_versions(runs: list[dict]) -> None:
    """Empreintes distinctes des documents personnels, avec leur nombre de runs.

    Deux `docs_version` dans un bloc signalent des lignes non comparables :
    les documents envoyés au modèle ont changé entre deux runs.
    """
    counts = Counter(r["docs_version"] for r in runs if r.get("docs_version"))
    if counts:
        listing = ", ".join(f"{v} ({n} runs)" for v, n in sorted(counts.items()))
        print(f"  docs_version  {listing}")


def _print_quality(ok: list[dict]) -> None:
    """Coût, dispersion des scores et contrat verbatim d'un ensemble de runs.

    Extrait de `report` pour être appelé une fois par `prompt_version` quand le
    lot en contient plusieurs.
    """
    print("\n--- Coût (USD)")
    for field in ("analysis_cost_usd", "run_cost_usd"):
        values = [r[field] for r in ok if r.get(field) is not None]
        if values:
            print(f"  {field:<16} {_quantiles(values)}   total {sum(values):.4f}")

    print("\n--- Scores auto-attribués (dispersion, pas qualité)")
    for key in ("career", "match", "success", "chance", "total"):
        values = [r["scores"][key] for r in ok if r.get("scores", {}).get(key) is not None]
        if values:
            spread = f"écart-type {statistics.pstdev(values):.2f}" if len(values) > 1 else ""
            print(f"  {key:<16} {_quantiles(values)}   {spread}")
    decisions = Counter(r.get("scores", {}).get("decision") for r in ok)
    gates = Counter(r.get("gate_passed") for r in ok)
    print(f"  decision=True    {decisions.get(True, 0)}/{len(ok)}"
          f"   |   porte franchie {gates.get(True, 0)}/{len(ok)}")

    print("\n--- Contrat verbatim (part des extraits retrouvés dans l'offre)")
    fields: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for run in ok:
        for field, rep in (run.get("verbatim") or {}).items():
            if rep.get("exact") is not None:
                fields[field].append((rep["exact"], rep["coverage"]))
    for field, pairs in fields.items():
        exact = statistics.mean(p[0] for p in pairs)
        coverage = statistics.mean(p[1] for p in pairs)
        print(f"  {field:<18} exact {exact:.0%}   couverture {coverage:.0%}   n={len(pairs)}")
    misses = [
        (run.get("company_name", "?"), field, m)
        for run in ok
        for field, rep in (run.get("verbatim") or {}).items()
        for m in rep.get("misses", [])
    ]
    if misses:
        print(f"\n  {len(misses)} extraits sous le seuil — 10 premiers :")
        for company, field, m in misses[:10]:
            print(f"    [{company} / {field}] {m['coverage']:.2f}  {m['item'][:90]}")


def _read_status(vault_path: str | None) -> str:
    """Lit l'issue humaine dans le frontmatter du fichier pointé par un run.

    Dossier de candidature (`type: candidature`) : `status` y est le statut de
    suivi (to_review…), l'issue humaine est `decision_humaine`. Fichier à plat :
    `status` de l'analyse.

    Retourne `"introuvable"` quand le fichier n'existe pas : les runs antérieurs
    au 2026-10-06 enregistraient un dossier et non un fichier, et un vault peut
    avoir été déplacé. Un lot ne doit pas échouer pour ça.
    """
    if not vault_path:
        return "introuvable"
    path = Path(vault_path)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        # Absent, dossier, permissions, lien cassé, encodage invalide.
        return "introuvable"
    if not text.startswith("---"):
        return "sans frontmatter"
    _, _, rest = text.partition("---")
    raw, _, _ = rest.partition("\n---")
    try:
        front = yaml.safe_load(raw) or {}
    except yaml.YAMLError:
        return "frontmatter illisible"
    if front.get("type") == "candidature":
        return str(front.get("decision_humaine") or "sans decision_humaine")
    return str(front.get("status") or "sans status")


def _print_human_outcome(ok: list[dict]) -> None:
    """Croise la décision du modèle avec l'issue réelle, écrite à la main.

    Le `status` du frontmatter est le seul signal de qualité du projet : il est
    humain, différé de plusieurs semaines, et c'est le seul qui ne soit pas
    auto-attribué par le modèle. Tant qu'il reste à `pending` partout, cette
    section ne dit rien — c'est normal et attendu les premières semaines.
    """
    print("\n--- Issue humaine (frontmatter `status`, mis à jour à la main dans Obsidian)")
    # Chaque fichier n'est lu qu'une fois : le statut sert aux deux tableaux.
    run_statuses = [(r, _read_status(r.get("vault_path"))) for r in ok]
    statuses = Counter(status for _, status in run_statuses)
    print("  " + "   ".join(f"{status} {count}" for status, count in statuses.most_common()))

    crossed: dict[bool | None, Counter] = defaultdict(Counter)
    for run, status in run_statuses:
        crossed[run.get("scores", {}).get("decision")][status] += 1
    for decision, counts in sorted(crossed.items(), key=lambda kv: str(kv[0])):
        detail = ", ".join(f"{status} {n}" for status, n in counts.most_common())
        print(f"  decision={str(decision):<5} → {detail}")


def _print_generate_section(generate_runs: list[dict]) -> None:
    """Générations à la demande : comptées à part, hors des agrégats d'analyse."""
    success = sum(1 for r in generate_runs if r.get("status") == "success")
    costs = [r["run_cost_usd"] for r in generate_runs if r.get("run_cost_usd") is not None]
    print("\n--- Générations à la demande (hors agrégats d'analyse)")
    print(f"  runs {len(generate_runs)}   succès {success}   coût total {sum(costs):.4f}")


def report(all_runs: list[dict]) -> None:
    # Une ligne sans `action` (journal antérieur) est une analyse. Les lignes
    # `generate` ne portent ni scores ni étapes d'analyse : les agréger
    # fausserait dispersion, verbatim, porte et latences.
    generate_runs = [r for r in all_runs if r.get("action") == "generate"]
    runs = [r for r in all_runs if r.get("action") != "generate"]
    lots = sorted({r["lot"] for r in runs if r.get("lot")})
    if lots:
        print(f"\n=== Lot : {', '.join(lots)}")

    # Un run porteur d'un `case` est un cas de couverture (offre vide, offre
    # géante, page hors-sujet…) délibérément aberrant : il est listé à part et
    # exclu de tous les agrégats numériques ci-dessous, sous peine de fausser
    # médianes de coût/latence et dispersion des scores.
    case_runs = [r for r in runs if r.get("case") is not None]
    regular = [r for r in runs if r.get("case") is None]

    print(
        f"\n=== {len(runs)} runs  ({len(regular)} représentatifs, {len(case_runs)} cas de couverture)\n"
    )

    statuses = Counter(r.get("status", "?") for r in regular)
    for status, count in statuses.most_common():
        print(f"  {status:<14} {count}")

    not_offer = statuses.get("not_an_offer", 0)
    if not_offer:
        print(f"\n  {not_offer} page(s) hors offre (not_an_offer), distinctes des erreurs")

    if case_runs:
        print("\n--- Cas de couverture (hors agrégats)")
        for r in case_runs:
            cost = r.get("run_cost_usd")
            cost_str = f"{cost:.4f}" if cost is not None else "?"
            total = (r.get("durations_s") or {}).get("total")
            total_str = f"{total:.2f}s" if total is not None else "?"
            print(
                f"  cas {str(r.get('case')):<8} {r.get('status', '?'):<12} "
                f"durée {total_str:>8}   coût {cost_str}"
            )

    if generate_runs:
        _print_generate_section(generate_runs)

    ok = [r for r in regular if r.get("status") == "success"]
    if not ok:
        print("\nAucun run réussi (hors cas de couverture) — rien de plus à agréger.")
        return

    print("\n--- Latence par étape (s)")
    per_stage: dict[str, list[float]] = defaultdict(list)
    for run in ok:
        for stage, seconds in (run.get("durations_s") or {}).items():
            per_stage[stage].append(seconds)
    # Étape la plus lourde en tête : c'est celle à instrumenter plus finement.
    for stage, values in sorted(
        per_stage.items(), key=lambda kv: statistics.median(kv[1]), reverse=True
    ):
        print(f"  {stage:<16} {_quantiles(values)}")

    # Segmentation par version de prompt : dès que le lot en contient plusieurs,
    # les mélanger dans une médiane efface précisément ce qu'on voulait comparer.
    versions = sorted({r["prompt_version"] for r in ok if r.get("prompt_version")})
    if len(versions) > 1:
        for version in versions:
            subset = [r for r in ok if r.get("prompt_version") == version]
            print(f"\n═══ prompt_version {version} — {len(subset)} runs")
            _print_generation_versions(subset)
            _print_docs_versions(subset)
            _print_quality(subset)
    else:
        _print_generation_versions(ok)
        _print_docs_versions(ok)
        _print_quality(ok)

    print("\n--- Étapes best-effort")
    for field in ("pdf_captured", "letter_generated", "outreach_generated"):
        hits = sum(1 for r in ok if r.get(field))
        print(f"  {field:<20} {hits}/{len(ok)}")
    print(f"  company_step         {dict(Counter(r.get('company_step') for r in ok))}")

    # Le ratio dit combien d'étapes ont échoué, pas pourquoi : sur un lot, la
    # cause (parsing, timeout, refus) appelle des corrections différentes.
    for field in ("letter_error", "outreach_error"):
        causes = Counter(r[field] for r in ok if r.get(field))
        if causes:
            print(f"\n--- Causes d'échec : {field}")
            for cause, count in causes.most_common():
                short = cause if len(cause) <= 90 else cause[:89] + "…"
                print(f"  {count:>3} run(s)   {short}")

    # La boucle entreprise est l'étape la plus lourde du run : savoir si elle
    # converge (le modèle conclut en 2-3 tours) ou si elle sature (limite
    # atteinte puis synthèse forcée) appelle des corrections opposées.
    searched = [r for r in ok if r.get("company_iterations")]
    if searched:
        iters = [r["company_iterations"] for r in searched]
        forced = sum(1 for r in searched if r.get("company_forced_final"))
        empty = sum(r.get("company_empty_results", 0) for r in searched)
        errors = sum(r.get("company_search_errors", 0) for r in searched)
        queries = sum(len(r.get("company_searches") or []) for r in searched)
        print("\n--- Boucle entreprise")
        print(f"  itérations           {_quantiles([float(i) for i in iters])}")
        print(f"  synthèse forcée      {forced}/{len(searched)} (limite atteinte)")
        print(f"  recherches Brave     {queries} au total, {empty} sans résultat, {errors} en erreur")

    _print_human_outcome(ok)

    sources = Counter(r.get("content_source") for r in ok)
    print(f"\n--- Source du contenu   {dict(sources)}")
    print()


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH
    report(load(path))
