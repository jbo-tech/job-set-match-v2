# Job Set & Match V2

> https://github.com/jbo-tech/job-set-match-v2

## Stack
- Python 3.11+, FastAPI, multi-provider LLM (Anthropic SDK + OpenAI SDK)
- Appels Python directs : httpx + bs4 (fetch), Playwright (PDF), httpx REST (Brave Search)
- Plugin Firefox Manifest V3
- Output : vault Obsidian (fichiers Markdown + frontmatter)

## Commands
```bash
cp config.example.yaml ~/.config/jobset-match/config.yaml   # config métier (ou ./install.sh)
uv run python -m app.main --serve [--reload] # dev server (host/port depuis config.yaml)
uv run uvicorn app.main:app --reload --port 8010  # echappatoire : port force, config ignoree
./install.sh                                 # setup complet (idempotent)
uv run pytest                                # tests (276 tests)
uv run python -m app.main <URL> [fichier] [--refresh] [--temperature 0.5]  # mode CLI
uv run python scripts/runs_report.py         # agrège runs.jsonl (latence, coût, verbatim)
uv run playwright install chromium           # setup Playwright (si bundle dispo ; sinon fallback chromium système)
./plugin/sign.sh                             # signe l'extension (unlisted AMO ; WEB_EXT_API_KEY/SECRET requis)
```

## Endpoints
- `GET /health` — sante (sans auth)
- `GET /stats` — statistiques tokens/couts session (avec auth)
- `POST /analyze` — analyse d'offre (avec auth)

## Securite
- Auth : header `X-Auth-Token` verifie via `hmac.compare_digest`
- SSRF : `_validate_url()` dans content_fetcher bloque IPs privees, schemes non-HTTP, DNS resolution. Redirections revalidees par saut (httpx `follow_redirects=False` + boucle ; Playwright `_guard_route`). Limite assumee : DNS rebinding non couvert (cf. docstring)
- Path traversal : `ensure_within()` dans paths.py
- CORS : restreint aux extensions Firefox (`moz-extension://`)

## Conventions
- Commentaires et docstrings : français
- Noms de variables/fonctions : anglais
- Commits : anglais, conventional commits
- Secrets via `.env` (voir `.env.example`), config métier via `config.yaml` (voir `config.example.yaml`)

## Structure
```
app/               # backend FastAPI + logique metier
  config.py        # Pydantic Settings (.env)
  main.py          # FastAPI app + endpoint /analyze + mode CLI
  models.py        # schemas Pydantic (request/response/analysis)
  pipeline.py      # orchestrateur central
  vault_layout.py  # parse section vault de config.yaml (Pydantic)
  llm/             # abstraction multi-provider (protocol, anthropic_client,
                   # openai_client, factory)
  middleware/       # auth token
  prompts/         # graine des prompts LLM ; source de verite au runtime :
                   # les fichiers du vault declares dans vault.prompts
  services/        # offer_analyzer, company_analyzer, cover_letter, outreach_generator,
                   # content_fetcher, document_loader, obsidian_writer, brave_search,
                   # prompt_loader
  utils/           # dedup, paths (safe_slug + vault_slug), token_logger, pricing,
                   # run_log (durées par étape → runs.jsonl), verbatim (check déterministe)
scripts/           # runs_report.py — agrégation du journal de run
plugin/            # extension Firefox (manifest.json, extract.js, popup, service_worker)
tests/             # pytest + pytest-asyncio
_prompts_archive/  # prompts V1 (reference)
config.yaml        # config métier unique (vault + LLM + serveur)
```

## Pricing
Les couts tokens sont resolus dynamiquement via `pricing.json` (LiteLLM, partage avec `~/Wip/coding/mcp/llm-sparring/pricing.json`). Ne pas hardcoder de tarifs dans `config.py`.

## Context
Quand pertinent, lire :
- Travail en cours : `.claude/context/status.md`
- Erreurs passees : `.claude/context/anti-patterns.md`
- Decisions techniques : `.claude/context/decisions.md`
- Carte du systeme : `docs/architecture.md`
- Referentiel + drift : `docs/reference.md`
- Protocole de test E2E + baseline mesuree : `docs/test-protocol.md`

## Fin de session
Lancer `/retro` avant d'arreter pour mettre a jour les fichiers de contexte.
