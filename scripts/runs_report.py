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


def report(runs: list[dict]) -> None:
    print(f"\n=== {len(runs)} runs\n")

    statuses = Counter(r.get("status", "?") for r in runs)
    for status, count in statuses.most_common():
        print(f"  {status:<14} {count}")

    ok = [r for r in runs if r.get("status") == "success"]
    if not ok:
        print("\nAucun run réussi — rien de plus à agréger.")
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

    print("\n--- Étapes best-effort")
    for field in ("pdf_captured", "letter_generated", "outreach_generated"):
        hits = sum(1 for r in ok if r.get(field))
        print(f"  {field:<20} {hits}/{len(ok)}")
    print(f"  company_step         {dict(Counter(r.get('company_step') for r in ok))}")

    sources = Counter(r.get("content_source") for r in ok)
    print(f"\n--- Source du contenu   {dict(sources)}")
    print()


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PATH
    report(load(path))
