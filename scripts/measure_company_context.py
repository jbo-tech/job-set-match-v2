"""Mesure l'effet de la fiche entreprise sur l'analyse d'offre (lot 2).

Usage :
    uv run python scripts/measure_company_context.py --out DIR \
        [--limit N] [--concurrency N] [--letters slug1,slug2] \
        [--runs runs.jsonl] [--prompt-version 3f2cb3b3]

Rejoue l'analyse des offres du lot d'octobre (identifié par `prompt_version`)
deux fois, sans puis avec la
fiche entreprise, et écrit un rapport comparatif. Rien n'est écrit dans le
vault ni dans runs.jsonl : le vault n'est lu que (`.analyse.json` ou
`.offre.md`, fiche entreprise), et `RunRecorder` n'est pas utilisé.
"""

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from app.config import get_app_config, get_settings
from app.models import AnalysisResult
from app.pipeline import Pipeline
from app.services.obsidian_writer import _FRONTMATTER_RE, ObsidianWriter
from app.utils.token_logger import get_stats

DEFAULT_RUNS = Path(__file__).resolve().parent.parent / "runs.jsonl"
DEFAULT_PROMPT_VERSION = "3f2cb3b3"


@dataclass
class OfferCase:
    """Une offre du lot, avec ce qu'il faut pour la rejouer."""

    slug: str
    company: str
    url: str
    offer_content: str
    fiche: str | None
    without: AnalysisResult | None = None
    with_fiche: AnalysisResult | None = None
    error: str | None = None


def load_lot_rows(runs_path: Path, prompt_version: str) -> list[dict]:
    """Lignes d'analyse réussies du lot, dédoublonnées par slug (la dernière l'emporte).

    Le lot est identifié par `prompt_version`. Une ligne sans clé `action`
    (journal ancien) est une analyse ; les lignes `generate` sont exclues.
    """
    if not runs_path.exists():
        sys.exit(f"Journal introuvable : {runs_path}")
    by_slug: dict[str, dict] = {}
    for line in runs_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("prompt_version") != prompt_version:
            continue
        if row.get("status") != "success" or row.get("action") == "generate":
            continue
        if not row.get("vault_path"):
            continue
        by_slug[ObsidianWriter.slug_from_path(Path(row["vault_path"]))] = row
    if not by_slug:
        sys.exit(
            f"Aucune ligne réussie pour prompt_version « {prompt_version} » "
            f"dans {runs_path}"
        )
    return [{**row, "slug": slug} for slug, row in by_slug.items()]


def strip_offre_header(body: str) -> str:
    """Retire les deux en-têtes que `_write_offre_md` ajoute avant l'offre.

    Forme écrite : `# [{société}] {poste}`, ligne vide, `{lien} — {lieu}`,
    ligne vide. Si le corps n'a pas cette forme, il est rendu tel quel.
    """
    lines = body.split("\n")
    if (
        len(lines) >= 4
        and lines[0].startswith("# [")
        and lines[1] == ""
        and lines[2].startswith("[[")
        and " — " in lines[2]
        and lines[3] == ""
    ):
        return "\n".join(lines[4:])
    return body


def read_offer(writer: ObsidianWriter, slug: str, row: dict) -> tuple[str, str]:
    """Retourne (url, contenu de l'offre) ; `.analyse.json` d'abord, `.offre.md` sinon."""
    try:
        persisted = writer.read_analysis(slug)
        return persisted.url, persisted.offer_content
    except Exception:  # pas de JSON (lot antérieur à sa persistance) : repli
        pass
    path = writer.apps_dir / f"{slug}.offre.md"
    text = path.read_text(encoding="utf-8")  # absent : l'appelant le signale
    match = _FRONTMATTER_RE.match(text)
    body = text[match.end() :].lstrip("\n") if match else text
    return row.get("url", ""), strip_offre_header(body)


def build_cases(rows: list[dict], writer: ObsidianWriter) -> list[OfferCase]:
    """Relit offre et fiche depuis le vault (lecture seule)."""
    cases = []
    for row in rows:
        slug = row["slug"]
        company = row.get("company_name") or ""
        try:
            url, content = read_offer(writer, slug, row)
        except Exception as e:  # offre illisible : signalée dans le rapport
            cases.append(
                OfferCase(
                    slug,
                    company,
                    row.get("url", ""),
                    "",
                    None,
                    error=f"{type(e).__name__}: {e}",
                )
            )
            continue
        fiche = writer.read_company_report(company) if company else None
        cases.append(OfferCase(slug, company, url, content, fiche))
    return cases


async def _run_arms(
    pipeline: Pipeline, case: OfferCase, sem: asyncio.Semaphore
) -> None:
    """Analyse l'offre sans puis avec la fiche (les deux bras en parallèle)."""
    if case.error:
        return
    analyzer = pipeline.offer_analyzer
    async with sem:
        try:
            without, with_fiche = await asyncio.gather(
                analyzer.analyze(case.offer_content, case.url),
                analyzer.analyze(
                    case.offer_content, case.url, company_report=case.fiche
                ),
            )
            case.without, case.with_fiche = without, with_fiche
        except Exception as e:
            case.error = f"{type(e).__name__}: {e}"


def _decision(a: AnalysisResult | None) -> str:
    if a is None:
        return "-"
    return "oui" if a.strategicRecommendations.shouldApply.decision else "non"


def _score(a: AnalysisResult | None) -> str:
    return "-" if a is None else f"{a.score_total:g}"


def _flipped(case: OfferCase) -> bool:
    return (
        case.without is not None
        and case.with_fiche is not None
        and _decision(case.without) != _decision(case.with_fiche)
    )


def render_report(
    cases: list[OfferCase], total_cost: float, prompt_version: str
) -> str:
    """Tableau comparatif, une ligne par offre."""
    lines = [
        f"# Fiche entreprise dans l'analyse : prompt_version {prompt_version}",
        "",
        "| Slug | Entreprise | Fiche (car.) | Décision sans / avec | Scores sans / avec | Flip |",
        "|---|---|---|---|---|---|",
    ]
    for c in cases:
        chars = f"{len(c.fiche)}" if c.fiche else "pas de fiche"
        if c.error:
            lines.append(
                f"| {c.slug} | {c.company} | {chars} | erreur : {c.error} | | |"
            )
            continue
        lines.append(
            f"| {c.slug} | {c.company} | {chars} "
            f"| {_decision(c.without)} / {_decision(c.with_fiche)} "
            f"| {_score(c.without)} / {_score(c.with_fiche)} "
            f"| {'FLIP' if _flipped(c) else ''} |"
        )
    flips = sum(_flipped(c) for c in cases)
    errors = sum(1 for c in cases if c.error)
    lines += [
        "",
        f"- Offres : {len(cases)} (erreurs : {errors})",
        f"- Flips de décision : {flips}",
        f"- Coût total : {total_cost:.4f} USD",
        "",
    ]
    return "\n".join(lines)


def _safe_name(slug: str) -> str:
    """Nom de fichier sûr : le slug ne doit pas pouvoir sortir du dossier."""
    return slug.replace("/", "_").replace("\\", "_")


async def _write_letters(
    pipeline: Pipeline, cases: list[OfferCase], slugs: list[str], out: Path
) -> None:
    """Deux lettres par slug, sur la même analyse (celle sans fiche)."""
    by_slug = {c.slug: c for c in cases}
    unknown = [s for s in slugs if s not in by_slug]
    if unknown:
        sys.exit(f"--letters : slug(s) hors lot : {', '.join(unknown)}")
    (out / "letters").mkdir(parents=True, exist_ok=True)
    generator = pipeline.cover_letter_generator
    for slug in slugs:
        case = by_slug[slug]
        if case.without is None:
            print(
                f"[warn] pas d'analyse pour {slug}, lettres ignorées", file=sys.stderr
            )
            continue
        without, with_fiche = await asyncio.gather(
            generator.generate(case.without, case.offer_content),
            generator.generate(
                case.without, case.offer_content, company_report=case.fiche
            ),
        )
        name = _safe_name(slug)
        (out / "letters" / f"{name}.without.md").write_text(
            without + "\n", encoding="utf-8"
        )
        (out / "letters" / f"{name}.with.md").write_text(
            with_fiche + "\n", encoding="utf-8"
        )


async def measure(pipeline: Pipeline, args: argparse.Namespace) -> None:
    """Exécute la mesure et écrit rapport, analyses et lettres dans `args.out`."""
    writer = pipeline.obsidian_writer
    if not writer.apps_dir.exists():
        sys.exit(f"Dossier des candidatures introuvable : {writer.apps_dir}")
    rows = load_lot_rows(args.runs, args.prompt_version)
    if args.limit:
        rows = rows[: args.limit]
    cases = build_cases(rows, writer)

    sem = asyncio.Semaphore(args.concurrency)
    cost_before = get_stats().cost_usd
    await asyncio.gather(*(_run_arms(pipeline, c, sem) for c in cases))

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "analyses").mkdir(exist_ok=True)
    for c in cases:
        if c.without is None or c.with_fiche is None:
            continue
        name = _safe_name(c.slug)
        for arm, result in (("without", c.without), ("with", c.with_fiche)):
            (args.out / "analyses" / f"{name}.{arm}.json").write_text(
                json.dumps(
                    result.model_dump(mode="json"), ensure_ascii=False, indent=2
                ),
                encoding="utf-8",
            )

    if args.letters:
        await _write_letters(pipeline, cases, args.letters, args.out)

    total_cost = get_stats().cost_usd - cost_before
    (args.out / "report.md").write_text(
        render_report(cases, total_cost, args.prompt_version), encoding="utf-8"
    )
    print(f"Rapport : {args.out / 'report.md'}")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="dossier de sortie")
    parser.add_argument("--limit", type=int, default=0, help="nombre max d'offres")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument(
        "--letters",
        type=lambda v: [s for s in v.split(",") if s],
        default=[],
        help="slugs pour lesquels générer les lettres",
    )
    parser.add_argument("--runs", type=Path, default=DEFAULT_RUNS)
    parser.add_argument("--prompt-version", default=DEFAULT_PROMPT_VERSION)
    args = parser.parse_args(argv)
    if args.concurrency < 1:
        parser.error("--concurrency doit être >= 1")
    return args


def main(argv: list[str] | None = None, pipeline: Pipeline | None = None) -> None:
    args = parse_args(argv)
    pipeline = pipeline or Pipeline(get_settings(), get_app_config())
    asyncio.run(measure(pipeline, args))


if __name__ == "__main__":
    main()
