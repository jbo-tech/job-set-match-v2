---
generated_from_commit: 19653a4
generated_on: 2026-11-23
---

# Architecture — Job Set & Match V2

> Documentation d'orientation (carte du système). Pour l'installation et l'usage,
> voir le [README](../README.md). Pour le référentiel détaillé + les écarts à
> arbitrer, voir [reference.md](./reference.md). Pour le protocole de vérification
> manuelle (E2E réel) et la baseline mesurée, voir [test-protocol.md](./test-protocol.md).

## Quoi & pourquoi

Outil **personnel** de veille emploi. Une offre ouverte dans Firefox est capturée
par un plugin, envoyée à un backend FastAPI local, analysée par un (ou plusieurs)
LLM — scoring de l'offre, recherche sur l'entreprise, lettre de motivation,
artefacts d'approche — puis écrite sous forme de dossier Markdown structuré dans
un vault Obsidian. Obsidian sert à la fois de **stockage** et d'**UI** (dashboard
via Bases).

Idée centrale : *capture → analyse LLM multi-étapes → dossier vault*, le tout en
local, un seul utilisateur, une analyse à la fois.

Un second fil traverse tout le système : **chaque run se mesure lui-même**. Durée
par étape, coût, version de prompt et respect des contrats de prompt sont écrits
dans un journal local. Sans ces mesures, aucune optimisation ne serait prouvable
— seulement affirmée.

## Ordre de lecture

Pour comprendre le système, lire dans cet ordre :

1. **[README](../README.md)** — ce que fait l'outil, comment l'installer/lancer.
2. **`app/models.py`** — les contrats. Tout transite par `AnalyzeRequest` /
   `AnalyzeResponse` ; le résultat LLM est `AnalysisResult` (+ `OutreachResult`).
   Lire les schémas avant le reste rend la suite évidente.
3. **`app/main.py`** — les deux points d'entrée (HTTP `POST /analyze` + mode CLI),
   le middleware d'auth, le sémaphore « une analyse à la fois », la déduplication
   d'URL.
4. **`app/pipeline.py`** — la colonne vertébrale. `Pipeline.run()` enchaîne toutes
   les étapes ; tout le reste est appelé d'ici. **C'est le fichier à maîtriser.**
5. **`app/services/*`** — une étape par service (voir tableau).
6. **`app/llm/*`** — l'abstraction multi-provider (Protocol + factory). À lire
   quand on veut comprendre comment un `model_id` devient un appel API.
7. **`config.yaml` + `app/config.py`** — la config métier (vault, modèles,
   températures, serveur) vs les secrets (`.env`). Tous les modèles sont en
   `extra="forbid"` : une clé inconnue fait échouer le démarrage au lieu d'être
   ignorée.
8. **`app/services/prompt_loader.py`** — où vivent les prompts. Depuis le
   2026-10-21, la source de vérité est le fichier du vault déclaré dans
   `vault.prompts` ; les constantes de `app/prompts/` ne sont qu'une graine.
9. **`app/utils/run_log.py` + `app/utils/verbatim.py`** — la couche de mesure.
   À lire en dernier : elle ne change rien au comportement, elle l'observe.

## Composants

| Module | Responsabilité (une ligne) |
|---|---|
| `app/main.py` | App FastAPI : endpoints `/health` `/stats` `/analyze`, mode CLI, logging rotatif, lifespan, sémaphore, dédup URL en mémoire. |
| `app/pipeline.py` | Orchestrateur central : enchaîne fetch → analyse → entreprise → score gate → lettre/outreach → écriture vault, et mesure chaque étape. |
| `app/config.py` | `Settings` (secrets `.env`) + `AppConfig` (métier `config.yaml`) ; `LLMModelsConfig.resolve()` mappe service→modèle. |
| `app/models.py` | Schémas Pydantic : requête/réponse plugin, `AnalysisResult` (scoring), `OutreachResult`. |
| `app/vault_layout.py` | Parse la section `vault` de `config.yaml` (chemins, docs perso cacheables, fichiers de prompts). `extra="forbid"` : une clé inconnue est refusée. |
| `app/llm/` | Abstraction provider-agnostique : `protocol.py` (interface), `factory.py` (prefix→provider), clients Anthropic & OpenAI-compat. Les adaptateurs **normalisent la sémantique** de `Usage` : `input_tokens` ne porte que l'entrée non mise en cache, quelle que soit la convention du fournisseur. |
| `app/middleware/auth.py` | Vérifie `X-Auth-Token` (hmac.compare_digest) sauf chemins publics. |
| `app/prompts/` | **Graine** des prompts LLM (analysis, company, generation, outreach). La source de vérité au runtime est le fichier du vault déclaré dans `vault.prompts` ; les constantes ne servent que pour une clé non déclarée. |
| `app/services/offer_analyzer.py` | Scoring de l'offre via LLM → `AnalysisResult` (JSON structuré). |
| `app/services/company_analyzer.py` | Recherche entreprise via boucle tool-use + Brave Search → rapport Markdown. |
| `app/services/cover_letter.py` | Génère la lettre de motivation (best-effort). |
| `app/services/outreach_generator.py` | Génère accroche LinkedIn + email + suggestions CV → `OutreachResult`. |
| `app/services/content_fetcher.py` | Fallback contenu (httpx+bs4) et capture PDF (Playwright). Validation anti-SSRF. |
| `app/services/document_loader.py` | Charge les docs perso déclarés dans `vault.personal_docs` (expériences, pitch, profil, personnalité) en blocs système cacheables. Recharge ce qui a changé sur disque (signature chemin/mtime/taille) : éditer un document ne demande pas de redémarrage. `fingerprint()` donne l'empreinte du contenu réellement envoyé — indifférente à un `touch` — enregistrée comme `docs_version` dans le journal. |
| `app/services/obsidian_writer.py` | Écrit le dossier d'offre dans le vault ; dédup par URL et par entité ; frontmatter sur les quatre artefacts ; sur `refresh`, versionne (`.vN.md`) au lieu d'écraser analyse, lettre et fiche entité. |
| `app/services/brave_search.py` | Client REST Brave Search (outil du CompanyAnalyzer). |
| `app/services/prompt_loader.py` | Charge un prompt depuis le fichier du vault déclaré (**source de vérité**), relu quand il change ; `PromptError` si une clé déclarée est absente ou vide ; constante Python pour une clé non déclarée. |
| `app/utils/` | `dedup` (fenêtre anti-doublon), `paths` (`vault_slug` + `ensure_within`), `token_logger` (coût par opération), `pricing` (coûts dynamiques), `prompt_version` (empreinte auto d'un prompt), **`run_log`** (durée par étape → `runs.jsonl`), **`verbatim`** (check déterministe des contrats de prompt). |
| `scripts/runs_report.py` | Agrège `runs.jsonl` : issues, latence par étape, coût, dispersion des scores, contrat verbatim, étapes best-effort. |
| `plugin/` | Extension Firefox MV3 : `extract.js` (contenu page), `service_worker.js` (injection dans l'onglet, POST backend, propage `refresh`), `popup` (UI + ré-analyse + config token, backend **loopback-only**). `sign.sh` signe l'extension (canal unlisted AMO) ; installée depuis le `.xpi` signé, elle survit au redémarrage de Firefox, ce que ne fait pas un module temporaire. |

## Comment ça s'imbrique

Flux de contrôle d'une analyse (`POST /analyze`) :

```mermaid
flowchart TD
    P[Plugin Firefox<br/>extract.js] -->|POST /analyze + X-Auth-Token| A[AuthMiddleware]
    A -->|401 si token KO| P
    A --> S{Sémaphore<br/>1 à la fois}
    S --> D0[Dédup URL en mémoire<br/>fenêtre 30s]
    D0 --> R[Pipeline.run<br/>ouvre un RunRecorder]

    R --> RP[_refresh_prompts<br/>relit les 4 prompts du vault<br/>PromptError si cassé]
    RP --> F[_maybe_fetch_fallback<br/>contenu trop court ?]
    F -->|oui| CF[ContentFetcher.fetch_clean_text<br/>httpx + bs4, anti-SSRF]
    F --> DV[Dédup vault<br/>url_already_analyzed]

    DV --> PAR1[asyncio.gather<br/>chaque branche chronométrée]
    PAR1 --> OA[OfferAnalyzer.analyze<br/>LLM → AnalysisResult]
    PAR1 --> PDF[ContentFetcher.capture_pdf<br/>Playwright, best-effort]

    OA --> CE{Fiche entité<br/>existe ?}
    CE -->|non| CA[CompanyAnalyzer.analyze<br/>boucle tool-use + Brave]
    CE -->|oui| SKIP[skip]

    CA --> GATE{score gate<br/>_should_generate_letter}
    CA -.->|rapport entreprise<br/>écrit seulement| W
    SKIP --> GATE
    GATE -->|decision &amp;&amp; seuil| CL[CoverLetterGenerator]
    CL --> OG[OutreachGenerator<br/>séquentiel, lit le cache écrit par CL]

    GATE --> VB[_verbatim_report<br/>check déterministe, sans LLM]
    OG --> VB
    VB --> W[ObsidianWriter.write]
    PDF --> W
    W --> V[(Vault Obsidian<br/>Markdown + PDF)]
    W -->|AnalyzeResponse| P

    R -.->|finally, quelle que soit l'issue| RL[(runs.jsonl<br/>durées + coûts + scores + verbatim)]
    RL --> RR[scripts/runs_report.py]
```

Points clés du flux :
- **Parallélisme** : l'analyse d'offre et la capture PDF tournent ensemble
  (`gather`). Lettre et outreach, elles, sont générées l'une après l'autre —
  elles partagent le même préfixe de prompt (cache LLM), que le second appel
  ne peut lire que si le premier l'a déjà écrit. Les erreurs PDF/lettre/outreach
  sont *best-effort* (loggées, n'avortent pas l'analyse) ; seule l'erreur
  d'analyse d'offre fait échouer le pipeline.
- **Deux niveaux de dédup** : en mémoire (`UrlDeduplicator`, fenêtre 30 s, dans
  `main.py`) puis sur le vault (`url_already_analyzed`, `company_exists`).
  `--refresh` / `refresh=true` bypasse les deux.
- **Score gate** : la lettre et l'outreach ne sont générés que si
  `decision == true` (et `chanceRating >= score_threshold` si seuil > 0).
  Aucun autre chemin ne produit les documents : après un NO-GO, il faut
  relancer toute l'analyse.
- **Le rapport entreprise ne nourrit aucun appel** : il part seulement vers
  `ObsidianWriter`. L'analyse d'offre tourne avant lui, et les générateurs ne
  reçoivent que l'analyse et le texte de l'offre. C'est l'étape la plus longue
  du run (64 % du temps médian sur le lot d'octobre).
- **Provider résolu par modèle** : chaque service reçoit un client LLM créé
  d'après le préfixe du `model_id` (voir `factory.py`). Un même provider peut
  servir plusieurs services ; un champ modèle vide retombe sur `default`.
- **Prompts relus à chaque run** : `_refresh_prompts()` recharge les quatre
  prompts et recalcule `prompt_version` / `generation_prompt_version`. Une
  édition dans le vault prend donc effet sans redémarrage, et l'empreinte
  enregistrée est celle du texte réellement envoyé — pas celle lue au démarrage.
- **Mesure hors-bande** : le `RunRecorder` est ouvert en début de `run()` et
  écrit en `finally`. Un run dédupliqué ou en erreur produit donc une ligne lui
  aussi — le taux d'échec et la durée de l'étape qui a échoué sont des mesures.
  Dans un `gather`, **chaque branche est chronométrée séparément** : lancées
  ensemble, seule la plus lente compte, encore faut-il savoir laquelle.
- **Ce qui a été envoyé est daté** : la ligne porte `prompt_version`,
  `generation_prompt_version` et `docs_version` — l'empreinte des documents
  personnels injectés. Deux lignes qui ne partagent pas ces trois empreintes ne
  sont pas comparables, et c'est le rapport qui le dit, pas la mémoire.

## Frontières & points d'extension

- **Ajouter un provider LLM** → deux voies. Sans toucher au code : déclarer
  `llm.providers` dans `config.yaml` (passerelle ou serveur local compatible
  OpenAI) — c'est la voie par défaut. Pour un provider intégré de plus :
  `app/llm/factory.py` (`_PROVIDER_REGISTRY`) + clé API dans `Settings`
  (`config.py`). Ne pas toucher aux services : ils sont provider-agnostiques
  (ils ne voient que `LLMClient`).
- **Changer un prompt** → le fichier du vault déclaré dans `vault.prompts`
  (`05_Resources/Prompts/*.md`). Les constantes de `app/prompts/` sont la graine
  d'une installation neuve, pas le texte exécuté.
- **Changer le style des lettres** → le document `personnalite` du vault, pas le
  prompt. Depuis le 2026-10-22, `generation.md` ne recopie plus le guide de
  rédaction : il renvoie à ses quatre sections (« Deux voix »,
  « Caractéristiques communes », « Ancres narratives récurrentes », « Guide de
  rédaction »), chargées dans le contexte à chaque appel. Une table d'ancres
  recopiée dans le prompt avait déjà dérivé du vault, et c'est la copie que le
  modèle suivait. Deux précautions : le dossier
  doit rester **exclu du formateur Obsidian** (le plugin Linter renumérote les
  listes ordonnées et réécrit silencieusement un prompt), et avant de toucher au
  prompt, nommer la métrique optimisée **et** celle qu'on surveille (cf.
  anti-pattern « optimiser un nombre sans en surveiller un second »).
- **Ajouter une étape pipeline** → `app/pipeline.py`. Injecter les dépendances
  par le constructeur (pattern existant), garder le best-effort pour le non-critique,
  et **l'envelopper dans un `recorder.stage()`** — une étape non chronométrée ne se
  diagnostique pas.
- **Ajouter une mesure** → `app/utils/run_log.py` pour un champ transversal,
  `app/utils/verbatim.py` pour un nouveau contrat vérifiable, puis afficher dans
  `scripts/runs_report.py`. Règle : pousser un maximum de questions du côté
  **vérifiable** (calculable sans LLM ni humain) ; ne jamais mesurer la qualité
  par les scores que le modèle s'attribue.
- **Changer la structure du dossier vault** → `app/services/obsidian_writer.py`.
- **Ne pas toucher sans raison** :
  - `app/utils/paths.py` (`ensure_within`) — garde-fou path traversal.
  - `content_fetcher._validate_url` / `_guard_route` — garde-fou SSRF (voir la
    décision « revalidation par saut » et la limite DNS rebinding documentée).
  - `middleware/auth.py` — comparaison de token timing-safe.
- **Coûts tokens** : jamais hardcodés — résolus dynamiquement via `pricing.json`
  (partagé avec llm-sparring). Voir `app/utils/pricing.py`.
- **Distribuer le plugin durablement** → `plugin/sign.sh` (signature unlisted AMO,
  identifiants via `WEB_EXT_API_KEY`/`WEB_EXT_API_SECRET`). Choix « voie A » :
  garder le plugin custom (privilèges minimaux) plutôt qu'Automa. Voir README §Plugin.
  Chaque signature exige une nouvelle `version` dans `manifest.json`.
- **Faire évoluer la structure** → `docs/proposition-structure.md` : direction
  arbitrée le 2026-11-23 (dossier de candidature, génération à la demande,
  suivi dans Obsidian Bases), avec l'ordre des lots. Le lot 1 touche
  `pipeline.py`, `obsidian_writer.py`, les deux générateurs, `main.py` et le
  popup.
- **Setup / Playwright** → `install.sh` (idempotent) : si le build Chromium de
  Playwright manque (OS récent), bascule sur un Chromium système et écrit
  `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` dans `.env` (lu par `content_fetcher`).

## Ce que le système n'est pas

Deux non-choix assumés, utiles pour ne pas les re-débattre :

- **Pas de sourcing d'offres.** L'entrée est une offre que l'humain a déjà
  choisie et ouverte dans son navigateur. Pas de scraping de job boards, pas de
  recherche multi-sources. Le signal d'entrée est meilleur et les conditions
  d'utilisation des sites ne sont pas en jeu.
- **Pas de graphe d'agent.** Le pipeline est un DAG linéaire : deux `gather`, une
  porte sur un booléen. Aucun edge dont le modèle décide la destination. La seule
  brique agentique — la boucle tool-use de `CompanyAnalyzer` — est bornée à 5
  itérations. Cf. décision « LangGraph écarté ».

## Type de projet

**Service / API** local mono-utilisateur, avec un **second point d'entrée CLI**
(`python -m app.main`). L'emphase porte donc sur le cycle de vie de la requête et
les couches (auth → orchestration → services → vault), pas sur une surface
publique de librairie.
