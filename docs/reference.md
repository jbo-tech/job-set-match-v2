# Référentiel — Job Set & Match V2

> Ce que le code fait réellement (surface publique), et les **écarts** avec
> l'intention enregistrée (`.claude/context/decisions.md`). Carte pédagogique :
> [architecture.md](./architecture.md). Install/usage : [README](../README.md).
> Protocole de vérification manuelle et baseline : [test-protocol.md](./test-protocol.md).

## Drift — à arbitrer

Écarts entre intention enregistrée (`decisions.md`) et code/docs, + dette portée
par le code aujourd'hui. Liste = ta to-do d'arbitrage.

| # | Type | Quoi | Où regarder | Question |
|---|---|---|---|---|
| D6 | Choix non tracé (mineur) | `CompanyAnalyzer` utilise `temperatures.get("analysis", 0.2)` — pas de clé `company` ; réutilise la temp d'analyse sans décision dédiée. | [`app/pipeline.py:77`](../app/pipeline.py), `config.yaml` (`temperatures`) | Ajouter une clé `company`, ou documenter le partage ? |
| D7 | Dette cosmétique | Import mal rangé : `from app.models import OutreachResult` (ligne 24) isolé au milieu des imports `services`, au lieu d'être dans le groupe `app.models` ligne 19. Pas de doublon. | `app/pipeline.py:19,24` | Regrouper (sans impact fonctionnel). |
| **D9** | **Choix non tracé (structurant)** | La **porte de génération est inerte par défaut** : `score_threshold: 0.0` → `_should_generate_letter` ne regarde que `decision`, un booléen que le LLM s'attribue lui-même à partir d'un seuil de 7.1 **codé en dur dans le prompt**. Le seuil de config et le seuil du prompt vivent à deux endroits sans se parler. | [`app/prompts/analysis.py:70`](../app/prompts/analysis.py), `config.yaml` (`server.score_threshold`), `app/pipeline.py:347` | Le lot de référence tranchera : si `chanceRating` se tasse entre 7 et 8, la porte ne filtre rien. Remonter le seuil dans la config et le retirer du prompt ? |
| Dette | **Chaîne réelle vérifiable seulement à la main** | Plugin, LLM, Brave, Playwright et vault ne sont couverts que par des mocks ; aucun run réel validé à ce jour (0/8 chemins prouvés). Étapes : [test-protocol.md](./test-protocol.md). | [`docs/test-protocol.md`](./test-protocol.md) | Dérouler le protocole. |
| Dette | **Code mort** | `app/prompts/context.py` (77 lignes, `CONTEXT_PROMPT`) n'est **référencé nulle part** : absent de `app/prompts/__init__.py`, jamais importé, jamais chargé par `PromptLoader` (dont les fallbacks sont analysis/company/generation/outreach). | `app/prompts/context.py` | Supprimer, ou le brancher s'il avait un usage prévu ? |
| Dette | Journal non borné | `runs.jsonl` grossit indéfiniment (une ligne par analyse). `jobsetmatch.log` a un `RotatingFileHandler` (5 Mo × 3), pas le journal de run. | `app/utils/run_log.py` | Sans objet à court terme (quelques lignes/semaine) ; à revoir si le volume monte. |

**Corrigé depuis la passe précédente** : D7 décrivait un import en double ; il
s'agit en fait d'un import mal rangé (une seule occurrence). Le lot
d'instrumentation est commité (`264e530`) : docs et code sont de nouveau alignés
sur `HEAD`. D1–D5 et D8 restent résolus.

**Docs en place** — les trois fichiers de `docs/` gagnent leur place :
- `architecture.md` (carte) et ce référentiel : **possédés** par `/document`,
  régénérés en place, stamp `4798380`.
- `test-protocol.md` (renommé depuis son ancien nom de fichier, `baseline`,
  pour se retrouver par une recherche du même nom) : **adopté comme protocole
  de vérification manuelle**. Désormais aussi régénéré par `/document`, qui y
  **reporte les verdicts écrits à la main** et relit `runs.jsonl`. Seul fichier
  dont l'état change sans que le code change.

Hors de ces points, le code est **aligné** sur les décisions enregistrées. Deux
limites sont explicitement **assumées** et ne sont donc *pas* des drifts : la
non-couverture du DNS rebinding (décision « Anti-SSRF : revalidation par saut » +
docstring `_validate_url`) et l'aveuglement du check verbatim à la recomposition
(décision « Check verbatim par couverture de mots » + docstring `verbatim.py`).

---

## Surface par composant

### Points d'entrée HTTP (`app/main.py`)

| Route | Auth | Entrée → Sortie | Notes |
|---|---|---|---|
| `GET /health` | non | — → `{"status":"ok"}` | Chemin public (`PUBLIC_PATHS`). |
| `GET /stats` | oui | — → compteurs tokens/coût session | Stats process-globales (`token_logger`), pas par-requête. |
| `POST /analyze` | oui | `AnalyzeRequest` → `AnalyzeResponse` | Sérialisé par un `Semaphore(1)` : **une analyse à la fois**. Dédup URL en mémoire (fenêtre 30 s) avant le pipeline. |

`AnalyzeRequest` : `url: HttpUrl`, `title: str`, `content: str` (**max 50 000**,
verrouillé par test), `needs_fetch: bool`, `refresh: bool`.
`AnalyzeResponse` : `status` ∈ `success|deduplicated|error`, + champs synthèse
(`company`, `position`, `decision`, `score_total`, `chance_rating`, `cost_usd`,
`vault_path`, `error`).

**Gotcha** : `/stats` agrège la consommation depuis le démarrage du process ; le
coût d'une analyse isolée est calculé par diff dans `Pipeline.run` (`cost_before`).
`/stats` n'expose **aucune durée** — les latences vivent uniquement dans
`runs.jsonl` (voir « Journal de run »).

**Erreurs** : auth échouée → `401 {"error": "Unauthorized"}` (clé `error`, pas
`detail` — cohérent avec `AnalyzeResponse.error`, lu par le service worker du
plugin ; testé dans `tests/test_auth.py`). Les `OPTIONS` (préflight CORS) et les
`PUBLIC_PATHS` (`/health`, `/docs`, `/redoc`, `/openapi.json`) échappent à l'auth.

### Point d'entrée CLI (`python -m app.main`)

```
python -m app.main --serve [--reload]
python -m app.main <URL> [chemin/offre.txt] [--refresh] [--temperature 0.5]
echo "contenu" | python -m app.main <URL>
```
- `--serve` lance uvicorn sur `server.host` / `server.port` de `config.yaml`. Les
  deux modes sont exclusifs : un argument positionnel avec `--serve` sort en
  erreur. Lancer via le client `uvicorn` **ignore** ces deux clés — c'est
  l'échappatoire assumée pour forcer un port (`--port 8010`).
- Sans fichier → lit stdin. Contenu tronqué à `MAX_CLI_CONTENT` (50 000).
- Fichier d'offre introuvable, répertoire au lieu d'un fichier ou fichier
  illisible → une ligne sur stderr et code 1 (pas de trace d'exception).
- `--temperature` n'affecte que la **génération** (lettre) : il copie l'`AppConfig`
  en profondeur pour ne pas polluer le cache `lru_cache` (décision « Pipeline
  accepte `app_config` optionnel »).
- Sortie : `AnalyzeResponse` en JSON indenté sur stdout.

### Point d'entrée mesure (`scripts/runs_report.py`)

```
uv run python scripts/runs_report.py [chemin/runs.jsonl]
```
Agrège le journal de run (défaut : `runs.jsonl` à la racine) et imprime, dans
l'ordre : répartition des `status` ; **latence par étape**, triée par médiane
décroissante (l'étape la plus lourde en tête — celle à instrumenter plus finement) ;
coût analyse seule vs run complet ; dispersion des scores + écart-type ; contrat
verbatim par champ avec les 10 premiers `misses` lisibles ; **issue humaine**
(lit le `status` du frontmatter pointé par `vault_path` et le croise avec la
`decision` du modèle ; fichier absent → « introuvable », sans faire échouer le
rapport) ; taux de réussite des étapes best-effort ; **boucle entreprise**
(itérations, synthèse forcée, recherches sans résultat) ; répartition
`content_source`. Les cas de couverture (`case`) sont listés séparément, hors
agrégats. Dès que le lot porte plus d'une `prompt_version`, coût, scores et
verbatim sont affichés **par version** au lieu d'être fondus dans une médiane
commune. Aucun appel réseau, aucun coût.

### Orchestrateur (`app/pipeline.py`)

`Pipeline.run(request) -> AnalyzeResponse`. Enchaînement : fallback contenu →
(`gather` analyse offre ‖ capture PDF) → analyse entreprise (sauf fiche existante)
→ score gate → (lettre puis outreach, séquentiel si gate) → check verbatim →
écriture vault.

- **Best-effort** : PDF, entreprise, lettre, outreach échouent silencieusement
  (loggés, `None`). Seule une `AnalysisError` (analyse offre) renvoie
  `status="error"`.
- **Génération séquentielle** : `_generate_all` attend la lettre puis lance
  l'outreach — pas de `gather`. Les deux partagent le même préfixe de prompt
  (bloc document), mis en cache côté LLM ; lancés en parallèle, chacun écrit
  sa propre entrée de cache (`cache_create`) au lieu que le second lise celle
  du premier (`cache_read`, 0,1× le tarif contre 1,25× pour une écriture) —
  mesuré à 0,265 $ de surcoût sur un run de 0,346 $ (30/09/2026). Le gain de
  parallélisme était marginal (lettre 16 s, outreach 1,3 s, étape mesurée à
  17,63 s malgré le `gather`).
- **Dédup** : `_maybe_fetch_fallback` ne fetch que si `needs_fetch` ou contenu
  `< MIN_CONTENT_LENGTH` (200), et ne retient le résultat que s'il est **plus long**
  que le contenu plugin — le contenu du plugin n'est donc jamais perdu.
  `url_already_analyzed` / `company_exists` court-circuitent si `refresh` est faux.
- **Mesure** : un `RunRecorder` est ouvert en tête de `run()` et écrit en `finally`.
  `_analyze_and_capture(content, url, recorder)` chronomètre **chaque branche du
  `gather` séparément**.
- Helpers privés : `_score_fields` (les 4 notes + `decision`, pour lire leur
  *dispersion*), `_verbatim_report` (confronte `keyPointsInJobOffer`,
  `keyWordsToUse` et `suggestions_cv.mots_cles` au texte de l'offre).
- ⚠ drift D6 : `CompanyAnalyzer` est instancié avec la température `analysis`
  (pas de clé `company`).
- ⚠ drift D9 : `_should_generate_letter(result, threshold)` renvoie `sa.decision`
  tel quel quand `threshold <= 0` — le cas par défaut.
- ⚠ debt D7 : `OutreachResult` importé à part (ligne 24), hors du groupe `app.models` (ligne 19).

### Services (`app/services/`)

| Service | Méthode publique | Comportement / gotcha |
|---|---|---|
| `OfferAnalyzer` | `analyze(content, url) -> AnalysisResult` | Un appel LLM → JSON structuré. Lève `AnalysisError` si parsing/échec → **fait échouer le pipeline**. |
| `CompanyAnalyzer` | `analyze(company_name, *, job_title="", job_location="", offer_url="") -> tuple[str \| None, dict]` | Boucle tool-use (`MAX_TOOL_ITERATIONS=5`) + Brave Search. Si la limite est atteinte, **appel final sans tools** pour forcer une synthèse (décision dédiée). Candidat n°1 au temps de run : jusqu'à 5 × (1 appel Brave + 1 appel LLM). Les trois paramètres nommés portent le contexte du poste visé dans la requête utilisateur (chacun optionnel, absent du message si vide) : sans eux, les requêtes Brave remplissaient le gabarit du prompt (effectifs, levées, SWOT) sans rapport avec le poste. Retourne **aussi** les stats de la boucle (itérations, requêtes, forçage, résultats vides), y compris en échec — un échec ayant consommé 5 itérations est précisément ce qu'on veut voir. |
| `CoverLetterGenerator` | `generate(analysis, offer_content) -> str` | Best-effort dans le pipeline. `max_tokens=llm.max_tokens` (8192). |
| `OutreachGenerator` | `generate(analysis, offer_content) -> OutreachResult` | Accroche LinkedIn + email + suggestions CV. `max_tokens=llm.max_tokens_outreach` (4096, clé config dédiée). |
| `ContentFetcher` | `fetch_clean_text(url) -> str \| None` ; `capture_pdf(url) -> bytes \| None` | Anti-SSRF : `_validate_url` par **saut** (httpx `follow_redirects=False`, `MAX_REDIRECTS=5`) ; Playwright filtré par `_guard_route`. Limite DNS rebinding assumée. Browser Playwright lazy + persistant ; honore `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` (Chromium système) si défini. `capture_pdf` attend `load` (pas `networkidle`, jamais atteint sur une page à chargement continu) puis un court délai de stabilisation (`PDF_STABILIZATION_DELAY_MS`) ; si la navigation expire quand même, le PDF est tenté malgré tout plutôt que de renvoyer `None`. |
| `DocumentLoader` | `load() -> dict[str,str]` ; `build_system_blocks(instruction)` ; `build_system_text(instruction)` | Charge les docs perso du vault (glob) ; honore le flag `cache` par doc. **Ordre des blocs : docs cacheables (breakpoint), docs non cacheables, puis l'instruction du service — en dernier.** L'instruction diffère par service ; devant les documents, elle rompait le préfixe commun et chaque service payait sa propre écriture de cache (0,30 $ sur un run de 0,39 $, mesuré). Limite : le préfixe couvre outils + système, donc l'étape entreprise (qui a des outils) ne partage pas avec lettre/outreach. |
| `ObsidianWriter` | `write(..., analysis_meta=None) -> Path` (le **fichier `.analyse.md`** écrit, pas le dossier — c'est lui qui porte le `status` humain, donc la jointure run ↔ vérité terrain) ; `company_exists` ; `url_already_analyzed` | Slug `Entreprise - Poste - Date` ; suffixe hash si `unknown`. `ensure_within` garde-fou path traversal. `analysis_meta` (optionnel) → écrit `prompt_version`/`model`/`temperature`/`cost_usd` au frontmatter `.analyse.md` (attribution, cf. ci-dessous). |
| `BraveSearch` | (outil du CompanyAnalyzer) | Client REST httpx ; `BraveSearchError`. Désactivé si `BRAVE_API_KEY` vide. Émissions espacées d'au moins `MIN_INTERVAL_S` (1,1 s) : le plan gratuit tolère ~1 req/s, et deux recherches de la même itération partaient à 1 ms d'intervalle → `429`. Pas de reprise : un 429 remonte tel quel. |
| `PromptLoader` | `load(key) -> str` | Vault (override) sinon constante Python. Fallbacks disponibles : `analysis`, `company`, `generation`, `outreach` — **pas** `context` (cf. code mort). En pratique : constantes Python (section `prompts` vide). |

### Couche mesure (`app/utils/run_log.py`, `app/utils/verbatim.py`)

**`RunRecorder(url, *, path=None)`** — une instance **par run** (l'objet `Pipeline`
est partagé entre requêtes, les mesures non).

| Méthode | Effet |
|---|---|
| `set(**fields)` | Ajoute des champs à la ligne du run. |
| `stage(name)` | Context manager synchrone ; enregistre la durée **même si le bloc lève** (l'étape qui a échoué est justement celle dont on veut la durée). |
| `timed(name, coro)` | Variante pour une coroutine passée à `asyncio.gather`. |
| `write()` | Écrit la ligne JSONL, ajoute `durations_s.total`. **Ne lève jamais** : une `OSError` est loggée en warning. |

Destination : `DEFAULT_RUN_LOG` = `runs.jsonl` à la racine du repo (git-ignoré).
Surchargeable par le paramètre `path` — les tests s'appuient sur un fixture
`autouse` dans `tests/conftest.py` qui repointe `DEFAULT_RUN_LOG` vers `tmp_path`.

Champs de la ligne : `ts`, `url`, `status`, `error`, `refresh`, `prompt_version`,
`model`, `temperature`, `content_chars_in`, `content_chars_used`, `content_source`
(`plugin|fetch`), `analysis_cost_usd`, `run_cost_usd`, `company_name`, `position`,
`vault_path` (le fichier `.analyse.md`, pas le dossier), `company_step`
(`cached|ok|failed`), `company_iterations`,
`company_searches` (les requêtes Brave en clair), `company_forced_final`,
`company_empty_results`, `pdf_captured`, `letter_generated`,
`outreach_generated`, `gate_passed`, `scores`, `verbatim`, `durations_s`.

Deux champs facultatifs d'étiquetage, lus dans l'environnement du serveur au
moment d'écrire la ligne (absents si les variables ne sont pas définies) :
`lot` (`JSM_RUN_LOT`) et `case` (`JSM_RUN_CASE`). Un run portant un `case` est
un **cas de couverture** — délibérément aberrant — que `runs_report.py` liste à
part et exclut de tous les agrégats. Pas de flag CLI ni de champ API : le plugin
comme le CLI passent par le même serveur, déjà lancé avec son environnement.

**`check_items(items, source) -> dict`** — le check déterministe. Retourne
`{n, exact, coverage, misses, min_coverage}` :

- `exact` : part des éléments dont la forme normalisée est une **sous-chaîne** de
  la source. Normalisation = minuscules + ponctuation et espaces réduits ; les
  **accents sont conservés** (les retirer ferait matcher des mots différents).
- `coverage` : part moyenne des **mots** de chaque élément présents dans la source.
  Distingue « tronqué » (couverture haute, exact faux) d'« inventé » (les deux bas).
- `misses` : les éléments sous `MIN_COVERAGE` (0.8), avec leur couverture — lisibles,
  donc arbitrables.
- `min_coverage` : le seuil est **enregistré dans chaque rapport**. Deux rapports
  qui ne portent pas leur seuil ne sont pas comparables.
- Liste vide ou source vide → `n=0`, `exact`/`coverage` à `None` (pas de score
  inventé sur rien).

**⚠ Limite assumée** : la couverture par mots ne voit pas la recomposition. Une
phrase assemblée à partir de trois passages réels de l'offre passe le seuil sans
être un verbatim ; un détail faux glissé dans une phrase par ailleurs recopiée
passe aussi. Détecter ces cas demanderait un alignement de séquences.

### Couche LLM (`app/llm/`)

- `create_llm_client(model_id, api_keys) -> LLMClient` : route par **préfixe**
  (`_PROVIDER_REGISTRY`). `claude-*` → `AnthropicLLMClient` ; `gpt-/o1-/o3-/o4-/chatgpt-`,
  `mistral`, `deepseek`, `groq/`, `gemini` → `OpenAILLMClient` (base_url adaptée ;
  `groq/` strippé). Clé API manquante → `ValueError` au démarrage.
- `LLMClient` (Protocol) : `complete(...)`, `complete_with_tools(...)`,
  `format_assistant_message`, `format_tool_results`. Les deux derniers encapsulent
  les formats tool-use divergents Anthropic (content blocks) vs OpenAI
  (function calling) — décision « format_* sur le Protocol, pas dans les services ».
- `system_blocks` (cache_control Anthropic) : utilisés par le client Anthropic,
  aplatis en texte système par les autres.

### Config — clés qui comptent

Secrets (`.env`, via `Settings`) : `ANTHROPIC_API_KEY` (obligatoire), `AUTH_TOKEN`
(obligatoire, **ASCII** — en-têtes HTTP), `BRAVE_API_KEY` + clés providers optionnelles.

`PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` (optionnel) : chemin d'un Chromium système,
**lu directement via `os.environ`** par `content_fetcher` (pas un champ `Settings`).
Écrit par `install.sh` quand le build Playwright manque (OS récent).

Métier — le fichier actif est **`~/.config/jobset-match/config.yaml`** (et non un
`config.yaml` à la racine du repo : `config.example.yaml` en est le modèle,
`install.sh` fait la copie), via `AppConfig` :

| Section | Clé | Contrôle |
|---|---|---|
| `vault` | `vault_root`, `paths`, `personal_docs`, `prompts` | Racine vault, dossiers, docs perso (cacheables), override prompts. |
| `llm` | `models.{default,analysis,company,generation,outreach}` | Modèle par service ; vide → `default`. Préfixe → provider. |
| `llm` | `providers.<nom>.{base_url,api_key_env}` | Provider compatible OpenAI déclaré (passerelle, serveur local) ; un modèle s'y rattache par le préfixe `<nom>/`. Déclaré > registre intégré. `api_key_env` nomme la variable, ne porte pas la clé. |
| `llm` | `temperatures.{analysis,generation,outreach}` | Température par tâche. ⚠ D6 : pas de clé `company` (réutilise `analysis`). |
| `llm` | `max_tokens` | 8192 par défaut (offer/company/lettre). |
| `llm` | `max_tokens_outreach` | 4096 par défaut (sorties courtes : accroche + email). |
| `server` | `score_threshold` | Seuil sur `chanceRating` (**échelle 1-10**, cf. `prompts/analysis.py`). `0.0` = toujours générer. ⚠ D9. |
| `server` | `host`, `port` | Bind serveur (défaut `127.0.0.1:8000`), lus par `python -m app.main --serve`. Le client `uvicorn` ne les lit pas. |

**Résolution** : `LLMModelsConfig.resolve(service)` → override ou `default`.
`get_app_config()` est en `lru_cache` ; le mode CLI le copie pour l'override de
température.

### Attribution & comparaison de prompts (`.analyse.md`)

Pour optimiser les prompts depuis le vault, chaque `.analyse.md` porte en
frontmatter, en plus des scores : `prompt_version` (sha256[:8] **automatique** du
prompt `analysis`, via `app/utils/prompt_version.py`), `model`, `temperature`,
`cost_usd` (coût de l'analyse **seule**, capturé avant entreprise/lettre/outreach).

- **A/B** : ré-analyser une offre après avoir édité `app/prompts/analysis.py`
  (`--refresh`) crée `.analyse.vN.md` avec un nouveau `prompt_version` → comparaison
  côte à côte (Obsidian Bases : grouper par `prompt_version` / `model`).
  Le même `prompt_version` segmente aussi les lignes de `runs.jsonl`.
- **⚠ Piège** : ne pas optimiser sur les scores (`chanceRating`…) — ils sont
  **auto-attribués par le LLM**. Trois signaux, à ne pas confondre :

  | Signal | Nature | Où |
  |---|---|---|
  | Scores du modèle | Auto-évaluation — **pas** un signal de qualité | `.analyse.md`, `runs.jsonl:scores` |
  | Contrat verbatim | **Vérifiable** — mécanique, même réponse à chaque run | `runs.jsonl:verbatim` |
  | `status` humain | **Vérité terrain** — rare et différée | frontmatter `.analyse.md` |

  Cf. `anti-patterns.md` « métrique auto-attribuée » et « demander l'honnêteté
  dans le prompt ». Corollaire : avant d'optimiser un de ces nombres, en nommer
  un second à surveiller.

### Plugin Firefox (`plugin/`)

Permissions minimales : `activeTab` (agit au clic, sur l'onglet courant uniquement),
`scripting`, `storage`, et `host_permissions` = `http://127.0.0.1/*` seul.

- `extract.js` : nettoie la page (retire nav/footer/scripts), `body.innerText`,
  tronque à **50 000** (= `AnalyzeRequest.content`), `needsFetch` si `< 200` chars.
- `service_worker.js` : `POST {backendUrl}/analyze` avec `X-Auth-Token`. Default
  `http://127.0.0.1:8000`, timeout 120 s. Token relu **sans mutation**. Propage
  `refresh` reçu du popup dans le payload.
- `popup.js` : config `backendUrl` + `authToken` dans `storage.local`. Token
  **non-ASCII rejeté** à la saisie. Backend **loopback-only** : `isLoopbackUrl`
  rejette à l'enregistrement tout host ≠ `127.0.0.1` (le port reste libre).
  Sur statut `deduplicated`, bouton **« Ré-analyser quand même »** → renvoie
  `refresh:true` (force le bypass anti-doublon backend).
- `sign.sh` : signe l'extension en **unlisted** via `web-ext` (identifiants AMO
  dans `WEB_EXT_API_KEY`/`WEB_EXT_API_SECRET`, lus depuis l'env, jamais en argv).
  ⚠ Chaque signature exige une `version` unique dans `manifest.json`.

**Gotcha** : la validation loopback est côté UI ; la vraie barrière technique
reste `host_permissions` du manifeste. Modifier l'un sans l'autre crée une config
qui échoue silencieusement.
