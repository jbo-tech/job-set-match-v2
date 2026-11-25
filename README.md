# Job Set & Match V2

Outil personnel de veille emploi : capture d'offre depuis Firefox, analyse Claude (offre + entreprise + profil), dossier structure ecrit dans un vault Obsidian, dashboard via Obsidian Bases.

## Stack

- **Backend** : Python 3.11+, FastAPI, multi-provider LLM (Anthropic SDK + OpenAI SDK)
- **Fetch** : httpx + BeautifulSoup (texte), Playwright (PDF)
- **Recherche** : Brave Search API
- **Plugin** : Firefox Manifest V3
- **Output** : vault Obsidian (Markdown + frontmatter YAML)

## Setup

### Quick setup

```bash
./install.sh
```

This creates the central API keys store, copies config to `~/.config/jobset-match/`, and installs dependencies.

### Manual setup

```bash
# Python 3.11+ requis
uv sync --extra dev
uv run playwright install chromium

# API keys — central store (shared with llm-sparring, claude-code-x)
mkdir -p ~/.config/llm-provider-keys
cp providers.env.example ~/.config/llm-provider-keys/providers.env  # or use existing
chmod 600 ~/.config/llm-provider-keys/providers.env
$EDITOR ~/.config/llm-provider-keys/providers.env

# Business config
mkdir -p ~/.config/jobset-match
cp config.example.yaml ~/.config/jobset-match/config.yaml
$EDITOR ~/.config/jobset-match/config.yaml

# Project-specific env (AUTH_TOKEN, vault path only — no API keys)
cp .env.example .env
chmod 600 .env
$EDITOR .env
```

## Usage

### Serveur (pour le plugin Firefox)

```bash
uv run python -m app.main --serve --reload
```

Lit `server.host` et `server.port` depuis `config.yaml`. Pour forcer un port sans
toucher a la config (port occupe, essai ponctuel), l'echappatoire reste :

```bash
uv run uvicorn app.main:app --reload --port 8010
```

### CLI

```bash
# Depuis un fichier (chemin relatif au répertoire courant, ou avec ~)
uv run python -m app.main https://example.com/offre chemin/offre.txt

# Depuis stdin
cat offre.txt | uv run python -m app.main https://example.com/offre

# Forcer la re-analyse (bypass caches)
uv run python -m app.main https://example.com/offre offre.txt --refresh

# Produire lettre et outreach meme si la decision du modele est NO-GO
uv run python -m app.main https://example.com/offre offre.txt --generate

# Override temperature pour la lettre de motivation
uv run python -m app.main https://example.com/offre offre.txt --temperature 0.5

# Generer lettre et outreach depuis une analyse deja faite
uv run python -m app.main generate "<slug>" [--regenerate] [--only letter|outreach]
```

`generate` produit la lettre et l'outreach depuis l'analyse persistee (`{slug}.analyse.json`), quelle que soit la decision du modele. Les analyses anterieures au 2026-11-24 n'ont pas de JSON et demandent une reanalyse `--refresh`. Sur un dossier de candidature, `generate` relit l'analyse courante (`current_analysis_id`) et ecrit dans `Candidature.md` section par section : un document deja present est conserve sans cout (sauf `--regenerate`), `--only` limite a la lettre ou a l'outreach. Remplacer une section modifiee a la main, ou d'un dossier envoye, archive d'abord son texte dans `annexes/documents/{generation_id}.md`. Si la fiche entreprise a change depuis l'analyse, les documents utilisent la fiche actuelle et `context_outdated` passe a `true`.

### Plugin Firefox

Permissions demandees : `activeTab` (agit seulement sur l'onglet courant, au clic),
`scripting`, `storage`, et acces reseau limite a `http://127.0.0.1/*` (le backend local).
Aucun acces large aux pages ni a l'historique.

**Voie dev (temporaire, disparait au redemarrage)**

1. Ouvrir `about:debugging#/runtime/this-firefox`
2. "Charger un module temporaire" → selectionner `plugin/manifest.json`
3. Cliquer l'icone → Parametres → renseigner l'URL backend et le token
4. Naviguer sur une offre d'emploi → cliquer "Analyser cette offre"

Apres un NO-GO, le bouton « Generer les documents quand meme » appelle `POST /generate` et produit la lettre et l'outreach malgre l'avis du modele.

**Voie permanente (extension signee)**

Firefox n'installe durablement que les extensions signees par Mozilla. La signature
*unlisted* (privee, automatique en quelques minutes) produit un `.xpi` que tu
distribues toi-meme :

1. Recuperer une cle API sur https://addons.mozilla.org/developers/addon/api/key/
2. Exporter les identifiants (sans les committer) :
   ```bash
   export WEB_EXT_API_KEY=user:xxxxx:123
   export WEB_EXT_API_SECRET=xxxxxxxx
   ```
3. Lancer la signature :
   ```bash
   ./plugin/sign.sh
   ```
4. Installer le `.xpi` genere (dans `plugin/web-ext-artifacts/`) via
   `about:addons` → roue crantee → "Installer un module depuis un fichier".

> Chaque nouvelle signature exige un numero de version unique : incrementer
> `version` dans `plugin/manifest.json` avant de re-signer.

### Playwright sur OS non supporte

Si `uv run playwright install chromium` echoue (OS trop recent, architecture inconnue), `install.sh` cherche un chromium systeme et configure automatiquement `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` dans `.env`. Sinon, installer manuellement :

```bash
sudo snap install chromium          # Ubuntu (recommandé)
# ou
sudo apt install chromium-browser   # Debian/Ubuntu (fallback)
```

Puis relancer `./install.sh`.

### Tests

```bash
uv run python -m pytest
```

### Mesures

Chaque analyse ecrit une ligne JSON dans `runs.jsonl` (racine du repo, git-ignore) :
duree par etape, cout de l'analyse seule et du run complet, version du prompt,
dispersion des scores, respect du contrat verbatim, issue de chaque etape
best-effort. Les runs en erreur sont enregistres aussi.

```bash
uv run python scripts/runs_report.py            # agrege runs.jsonl
uv run python scripts/runs_report.py autre.jsonl # ou un autre journal
```

Le protocole de test grandeur nature et la baseline mesuree vivent dans
[`docs/test-protocol.md`](docs/test-protocol.md).

## Configuration

Three layers, loaded in order (later overrides earlier):

1. **`~/.config/llm-provider-keys/providers.env`** — LLM provider API keys (shared across projects)
2. **`.env`** (project root) — project-specific secrets only (AUTH_TOKEN)
3. **`~/.config/jobset-match/config.yaml`** — business config (vault layout, models, server)

### `.env` — project-specific secrets

| Variable | Description | Defaut |
|----------|-------------|--------|
| `AUTH_TOKEN` | Token d'authentification pour le plugin | *requis* |

### `~/.config/llm-provider-keys/providers.env` — API keys

| Variable | Description | Defaut |
|----------|-------------|--------|
| `ANTHROPIC_API_KEY` | Cle API Anthropic | *requis* |
| `BRAVE_API_KEY` | Cle API Brave Search (analyse entreprise) | *(vide = desactive)* |
| `OPENAI_API_KEY` | Cle API OpenAI (si un modele gpt-* est configure) | *(vide)* |
| `MISTRAL_API_KEY` | Cle API Mistral | *(vide)* |
| `DEEPSEEK_API_KEY` | Cle API DeepSeek | *(vide)* |
| `GROQ_API_KEY` | Cle API Groq | *(vide)* |
| `GOOGLE_API_KEY` | Cle API Google (Gemini) | *(vide)* |

If you already have this file from another project (llm-sparring, claude-code-x), no extra setup needed.

### `~/.config/jobset-match/config.yaml` — config metier

| Section | Cle | Description | Defaut |
|---------|-----|-------------|--------|
| `vault` | `vault_root` | Chemin absolu vers le vault Obsidian | *requis* |
| `vault` | `paths` | Chemins relatifs (applications, companies) | voir fichier |
| `vault` | `prompts` | Fichiers de prompts du vault, une cle par prompt (`analysis`, `company`, `generation`, `outreach`). **Source de verite au runtime.** Une cle declaree sans fichier fait echouer le run ; une cle absente retombe sur la constante de `app/prompts/` | `{}` |
| `vault` | `personal_docs` | Docs perso injectes dans les prompts | voir fichier |
| `llm.models` | `default` | Modele par defaut | `claude-sonnet-4-20250514` |
| `llm.models` | `analysis` | Override modele analyse offre | `""` (fallback) |
| `llm.models` | `company` | Override modele analyse entreprise | `""` (fallback) |
| `llm.models` | `generation` | Override modele generation lettre | `""` (fallback) |
| `llm.models` | `outreach` | Override modele outreach | `""` (fallback) |
| `llm.models` | `extraction` | Override modele de la garde hors-offre | `""` (fallback) |
| `llm` | `temperatures` | Temperature par tache : `analysis` (scoring, ~0.2), `generation` (lettre, ~0.7), `outreach` (~0.5) | `0.2 / 0.7 / 0.5` |
| `llm` | `max_tokens` | Tokens max par reponse LLM | `16384` |
| `llm` | `max_tokens_outreach` | Tokens max pour l'outreach (sorties courtes) | `4096` |
| `server` | `score_threshold` | Seuil `chanceRating` (1-10) pour generer la lettre. `0.0` = toujours | `0.0` |
| `server` | `host` / `port` | Bind serveur, lu par `--serve` (le client `uvicorn` les ignore) | `127.0.0.1:8000` |

#### Modeles multi-provider

Le provider est determine par le **prefixe** du `model_id`. Ajouter la cle API correspondante dans `.env`.

| Prefixe | Provider | Cle API `.env` | Exemples |
|---------|----------|----------------|----------|
| `claude-*` | Anthropic | `ANTHROPIC_API_KEY` | `claude-sonnet-4-20250514`, `claude-haiku-4-20250514` |
| `gpt-*`, `o1-*`, `o3-*`, `o4-*`, `chatgpt-*` | OpenAI | `OPENAI_API_KEY` | `gpt-4o`, `gpt-4o-mini`, `o4-mini` |
| `mistral*` | Mistral | `MISTRAL_API_KEY` | `mistral-large-latest`, `mistral-small-latest` |
| `deepseek*` | DeepSeek | `DEEPSEEK_API_KEY` | `deepseek-chat`, `deepseek-reasoner` |
| `groq/*` | Groq | `GROQ_API_KEY` | `groq/llama-3.1-70b-versatile` |
| `gemini*` | Google | `GOOGLE_API_KEY` | `gemini-2.5-flash`, `gemini-2.5-pro` |

Exemple — utiliser GPT-4o par defaut, Mistral pour la lettre, et Claude pour l'analyse :
```yaml
llm:
  models:
    default: gpt-4o-mini
    analysis: claude-sonnet-4-20250514
    generation: mistral-large-latest
```

#### Passerelle ou serveur local (`llm.providers`)

Les prefixes ci-dessus couvrent les providers dont l'adresse d'API est connue.
Pour une **passerelle** (OpenRouter, opencode) ou un **serveur local**, declarer
le provider — l'API doit etre compatible OpenAI (`/v1/chat/completions`) :

```yaml
llm:
  providers:
    openrouter:
      base_url: https://openrouter.ai/api/v1
      api_key_env: OPENROUTER_API_KEY   # le NOM de la variable, jamais la cle
  models:
    generation: openrouter/anthropic/claude-sonnet-4
```

Le modele se rattache au provider par le prefixe `<nom>/`, qui est retire avant
l'appel — le reste part tel quel (les identifiants OpenRouter contiennent
eux-memes des `/`). La cle est lue dans la variable nommee par `api_key_env`
(`.env` ou le magasin central) ; absente, le demarrage echoue **en nommant la
variable a definir**. Un provider declare ici l'emporte sur un prefixe integre,
ce qui permet de router volontairement un prefixe connu vers la passerelle.

Toute cle inconnue dans `config.yaml` fait desormais echouer le demarrage
(schema strict) : une faute de frappe ne peut plus etre acceptee puis ignoree.

## Structure du projet

```
app/                          # Backend FastAPI + logique metier
  config.py                   # Pydantic Settings — charge .env (secrets) et config.yaml (métier)
  main.py                     # Point d'entree FastAPI (/analyze, POST /generate, /health) + mode CLI
  models.py                   # Schemas Pydantic — contrats partages (request, response, analyse)
  pipeline.py                 # Orchestrateur central — enchaine les etapes d'analyse
  vault_layout.py             # Parse section vault de config.yaml — structure du vault Obsidian

  middleware/
    auth.py                   # Middleware auth — verifie X-Auth-Token sur chaque requete

  prompts/
    __init__.py               # Re-exporte les constantes de prompts (graine : servent quand
                              # la cle n'est pas declaree dans vault.prompts)
    analysis.py               # ANALYSIS_PROMPT — grille d'evaluation offre/profil (JSON)
    company.py                # COMPANY_PROMPT — template rapport entreprise (Markdown)
    generation.py             # GENERATION_PROMPT — template lettre de motivation
    outreach.py               # OUTREACH_PROMPT — accroche LinkedIn, email intro, suggestions CV

  services/
    brave_search.py           # Client Brave Search API — recherche web pour CompanyAnalyzer
    company_analyzer.py       # Analyse entreprise via LLM + Brave Search (boucle tool_use)
    content_fetcher.py        # Fetch texte (httpx+bs4) et capture PDF (Playwright)
    cover_letter.py           # Generation lettre de motivation via LLM
    document_loader.py        # Charge les docs perso depuis le vault (CV, pitch, etc.)
    obsidian_writer.py        # Ecrit les artefacts dans le vault (offre, analyse, lettre, PDF)
    offer_analyzer.py         # Analyse offre via LLM (ANALYSIS_PROMPT + docs perso)
    outreach_generator.py     # Generation accroche LinkedIn, email intro, suggestions CV
    prompt_loader.py          # Charge les prompts du vault (source de verite ; releve a chaud,
                              # echoue si une cle declaree est absente ou vide)

  utils/
    dedup.py                  # Anti-doublon URL par fenetre temporelle (30s)
    paths.py                  # Slug vault (vault_slug) + protection path traversal
    pricing.py                # Resolution dynamique des couts tokens via pricing.json
    prompt_version.py         # Empreinte auto d'un prompt (attribution des analyses)
    run_log.py                # Journal de run — duree par etape, une ligne JSONL par analyse
    token_logger.py           # Log usage tokens + cout estime par appel Claude
    verbatim.py               # Check deterministe : les extraits annonces verbatim le sont-ils

scripts/
  runs_report.py              # Agrege runs.jsonl — latence, cout, dispersion des scores, verbatim

plugin/                       # Extension Firefox Manifest V3
  manifest.json               # Declaration extension (permissions, icones, scripts)
  icons/
    icon-48.png               # Icone toolbar 48px
    icon-96.png               # Icone haute resolution 96px
  background/
    service_worker.js         # Background script — extraction page, POST /analyze, gestion timeout
  content/
    extract.js                # Content script — extrait le texte propre de la page active
  popup/
    popup.html                # UI du popup (bouton, resultats, parametres)
    popup.js                  # Logique popup (analyse, config token/URL backend)
    popup.css                 # Styles du popup

tests/                        # pytest + pytest-asyncio
docs/                         # architecture.md, reference.md, test-protocol.md (protocole E2E)
config.example.yaml           # Modele de config metier (le fichier actif vit dans ~/.config/jobset-match/)
runs.jsonl                    # Journal de run (genere, git-ignore)
pyproject.toml                # Dependances et config projet (uv/hatch)
```

## Pipeline d'analyse

```
URL + contenu (plugin ou CLI)
  │
  ├─ Cache URL → deja analysee ? → skip (sauf --refresh)
  │
  ├─ Fetch fallback (si contenu < 200 chars)
  │
  ├─ Garde hors-offre (appel court, 6000 premiers caracteres)
  │    └─ page qui n'est pas une offre → statut `not_an_offer`, fin du run
  │
  ├─ [parallele]
  │    ├─ Analyse offre (Claude + docs perso) → AnalysisResult
  │    └─ Capture PDF (Playwright, best-effort)
  │
  ├─ Cache entite → fiche entreprise existe ? → skip (sauf --refresh)
  │    └─ sinon : CompanyAnalyzer (Claude + Brave Search) → rapport
  │
  ├─ Score gate → decision + chanceRating
  │    └─ si GO : [parallele]
  │         ├─ Generation lettre de motivation (LLM)
  │         └─ Generation outreach (LLM) → LinkedIn, email, suggestions CV
  │
  └─ Ecriture vault Obsidian : un dossier par candidature, 03_Applications/{slug}/
       ├─ {slug} - Offre.md        (contenu brut + frontmatter)
       ├─ {slug} - Analyse.md      (scoring + recommandations)
       ├─ {slug} - Candidature.md  (suivi : decision, statut, projections ;
       │                            lettre, accroche LinkedIn, email, suggestions CV
       │                            en sections balisees ; journal)
       ├─ annexes/Offre.pdf        (si capture reussie)
       ├─ annexes/analyses/{analysis_id}.json   (analyse persistee)
       ├─ annexes/documents/{generation_id}.json (si documents generes)
       └─ 02_Companies/{entreprise}.md (si nouvelle)
```

Une reanalyse (`--refresh`) d'un dossier existant archive l'ancienne `Analyse.md` dans `annexes/analyses/`, met a jour les seules projections de `Candidature.md` et conserve les champs et le texte saisis a la main. L'ancien format a plat (`{slug}.offre.md`, `.analyse.md`, `.lettre.md`) n'est plus ecrit ; il reste reconnu pour la deduplication, et `generate` le lit encore.

La garde utilise le prompt `extraction`, le modele `llm.models.extraction` (repli sur `default`) et la temperature `extraction`. Une page rejetee ne declenche ni analyse, ni recherche entreprise, ni generation, ni ecriture dans le vault.

## Caches

| Cache | Cle | Comportement |
|-------|-----|--------------|
| URL | `url` dans frontmatter `*.offre.md` | Skip total si deja analysee. Override : `--refresh` |
| Entite | `02_Companies/{slug}.md` | Skip CompanyAnalyzer si fichier existe. Override : `--refresh` |
| Docs perso | `cache_control: ephemeral` (API Anthropic) | Automatique selon flag `cache` dans `config.yaml` > vault.personal_docs |
