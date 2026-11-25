---
generated_from_commit: 961f127
generated_on: 2026-11-25
---

# Architecture — Job Set & Match V2

> Documentation d'orientation (carte du système). Pour l'installation et l'usage,
> voir le [README](../README.md). Pour le référentiel détaillé + les écarts à
> arbitrer, voir [reference.md](./reference.md). Pour le protocole de vérification
> manuelle (E2E réel) et la baseline mesurée, voir [test-protocol.md](./test-protocol.md).

## Quoi & pourquoi

Outil **personnel** de veille emploi. Une offre ouverte dans Firefox est capturée
par un plugin, envoyée à un backend FastAPI local, triée (est-ce bien une offre ?),
analysée par un (ou plusieurs) LLM — scoring de l'offre, recherche sur l'entreprise,
lettre de motivation, artefacts d'approche — puis écrite sous forme de **dossier de
candidature** dans un vault Obsidian. Obsidian sert à la fois de **stockage** et d'**UI**
(le suivi se lit dans une Base, `Suivi.base`, côté vault).

Idée centrale : *capture → garde hors-offre → analyse LLM multi-étapes → dossier
vault*, le tout en local, un seul utilisateur, une analyse à la fois. Le modèle
**recommande**, l'utilisateur **décide** : la lettre et l'outreach peuvent être
produits contre l'avis du modèle (`POST /generate`, case à cocher, bouton du popup).

Un second fil traverse tout le système : **chaque run se mesure lui-même**. Durée
par étape, coût, version de prompt et respect des contrats de prompt sont écrits
dans un journal local. Sans ces mesures, aucune optimisation ne serait prouvable
— seulement affirmée.

Le système est **en cours de restructuration** (dossier de candidature, génération
à la demande, suivi dans Bases) : la direction et l'ordre des lots sont dans
[proposition-structure.md](./proposition-structure.md). Les lots 0 à 3 sont
livrés dans le code ; les lots 4 à 7 ne le sont pas.

## Ordre de lecture

Pour comprendre le système, lire dans cet ordre :

1. **[README](../README.md)** — ce que fait l'outil, comment l'installer/lancer.
2. **`app/models.py`** — les contrats. Tout transite par `AnalyzeRequest` /
   `AnalyzeResponse` (et `GenerateRequest` / `GenerateResponse`) ; le résultat LLM
   est `AnalysisResult` (+ `OutreachResult`, + `OfferMetadata` pour la garde).
   La seconde moitié du fichier décrit ce qui est persisté : `PersistedAnalysisV2`,
   `PersistedGeneration`, `ApplicationNote` (frontmatter de `Candidature.md`).
   Lire les schémas avant le reste rend la suite évidente.
3. **`app/main.py`** — les points d'entrée (HTTP `POST /analyze` et `POST /generate`,
   mode CLI avec la sous-commande `generate`), le middleware d'auth, le sémaphore
   « une action à la fois », la déduplication d'URL.
4. **`app/pipeline.py`** — la colonne vertébrale. `Pipeline.run()` enchaîne toutes
   les étapes d'une analyse ; `Pipeline.generate()` produit lettre et outreach depuis
   une analyse déjà persistée. Tout le reste est appelé d'ici. **C'est le fichier à
   maîtriser.**
5. **`app/services/*`** — une étape par service (voir tableau). Le plus gros est
   `obsidian_writer.py` : c'est lui qui connaît la structure du dossier.
6. **`app/application_layout.py` + `app/utils/ids.py`** — le dossier de candidature :
   chemins (`ApplicationPaths`), lecture/écriture de `Candidature.md`, identifiants.
   Petit, et indispensable pour lire `obsidian_writer.py`.
7. **`app/llm/*`** — l'abstraction multi-provider (Protocol + factory). À lire
   quand on veut comprendre comment un `model_id` devient un appel API.
8. **`config.yaml` + `app/config.py`** — la config métier (vault, modèles,
   températures, serveur) vs les secrets (`.env`). Tous les modèles de la config métier sont
   en `extra="forbid"` : une clé inconnue fait échouer le démarrage au lieu d'être
   ignorée (la seule exception connue, `vault.prompts`, est notée dans
   [reference.md](./reference.md)).
9. **`app/services/prompt_loader.py`** — où vivent les prompts. Depuis le
   2026-10-21, la source de vérité est le fichier du vault déclaré dans
   `vault.prompts` ; les constantes de `app/prompts/` ne sont qu'une graine.
10. **`app/utils/run_log.py` + `app/utils/verbatim.py`** — la couche de mesure.
    À lire en dernier : elle ne change rien au comportement, elle l'observe.

## Composants

| Module | Responsabilité (une ligne) |
|---|---|
| `app/main.py` | App FastAPI : endpoints `/health` `/stats` `/analyze` `/generate`, mode CLI (analyse + `generate`), logging rotatif, lifespan, sémaphore, dédup URL en mémoire. |
| `app/pipeline.py` | Orchestrateur central : `run()` enchaîne fetch → garde hors-offre → analyse ‖ PDF → entreprise → score gate → lettre/outreach → écriture du dossier ; `generate()` rejoue seulement la génération. Mesure chaque étape. |
| `app/config.py` | `Settings` (secrets `.env`) + `AppConfig` (métier `config.yaml`) ; `LLMModelsConfig.resolve()` mappe service→modèle (cinq services dont `extraction`). |
| `app/models.py` | Schémas Pydantic : requête/réponse plugin (`/analyze`, `/generate`), `AnalysisResult` (scoring), `OutreachResult`, `OfferMetadata` (garde) et les schémas persistés du dossier (`PersistedAnalysisV2`, `PersistedGeneration`, `ApplicationNote`). Les schémas persistés refusent toute clé inconnue, y compris dans les modèles imbriqués. |
| `app/application_layout.py` | `ApplicationPaths` (tous les chemins d'un dossier `{apps}/{slug}/`, chacun contenu par `ensure_within`) et lecture/écriture de `Candidature.md` (`read_application_note`, `render_application_note`). |
| `app/vault_layout.py` | Parse la section `vault` de `config.yaml` (chemins, docs perso cacheables, fichiers de prompts). `extra="forbid"` : une clé inconnue est refusée. |
| `app/llm/` | Abstraction provider-agnostique : `protocol.py` (interface), `factory.py` (prefix→provider), clients Anthropic & OpenAI-compat. Les adaptateurs **normalisent la sémantique** de `Usage` : `input_tokens` ne porte que l'entrée non mise en cache, quelle que soit la convention du fournisseur. |
| `app/middleware/auth.py` | Vérifie `X-Auth-Token` (hmac.compare_digest) sauf chemins publics. |
| `app/prompts/` | **Graine** des prompts LLM (analysis, company, extraction, generation, outreach). La source de vérité au runtime est le fichier du vault déclaré dans `vault.prompts` ; les constantes ne servent que pour une clé non déclarée. |
| `app/services/offer_extractor.py` | **Garde hors-offre** : un appel court (6 000 premiers caractères, sans documents personnels) qui répond « est-ce une offre ? » → `OfferMetadata`. Une page qui n'en est pas une arrête le run (`not_an_offer`). |
| `app/services/offer_analyzer.py` | Scoring de l'offre via LLM → `AnalysisResult` (JSON structuré). Accepte une fiche entreprise optionnelle, que le pipeline ne lui passe pas (mesure du lot 2, négative). |
| `app/services/company_analyzer.py` | Recherche entreprise via boucle tool-use + Brave Search → rapport Markdown. |
| `app/services/cover_letter.py` | Génère la lettre de motivation (best-effort). Reçoit la fiche entreprise dans le message user. |
| `app/services/outreach_generator.py` | Génère accroche LinkedIn + email + suggestions CV → `OutreachResult` (best-effort). Reçoit la fiche entreprise comme la lettre. |
| `app/services/content_fetcher.py` | Fallback contenu (httpx+bs4) et capture PDF (Playwright), soit depuis le **HTML de l'onglet** envoyé par le plugin, soit en rouvrant l'URL. Validation anti-SSRF dans les deux chemins. |
| `app/services/document_loader.py` | Charge les docs perso déclarés dans `vault.personal_docs` (expériences, pitch, profil, personnalité) en blocs système cacheables. Recharge ce qui a changé sur disque (signature chemin/mtime/taille) : éditer un document ne demande pas de redémarrage. `fingerprint()` donne l'empreinte du contenu réellement envoyé — indifférente à un `touch` — enregistrée comme `docs_version` dans le journal. |
| `app/services/obsidian_writer.py` | Écrit le **dossier de candidature** (`write_application` : Offre.md, Analyse.md, Candidature.md, `annexes/`) et remplace section par section les documents générés (`write_generated_documents`). Indexe les URL déjà vues (dossiers **et** anciens fichiers à plat). Écrit la fiche entité. Sur `refresh`, archive l'ancienne analyse au lieu de l'écraser et préserve les champs humains de `Candidature.md`. Garde l'ancien chemin à plat (`write`, `write_documents`), encore utilisé par `generate` pour les offres d'avant le dossier. |
| `app/services/brave_search.py` | Client REST Brave Search (outil du CompanyAnalyzer). |
| `app/services/prompt_loader.py` | Charge un prompt depuis le fichier du vault déclaré (**source de vérité**), relu quand il change ; `PromptError` si une clé déclarée est absente ou vide ; constante Python pour une clé non déclarée. |
| `app/utils/` | `dedup` (fenêtre anti-doublon), `paths` (`vault_slug` + `ensure_within`), `ids` (identifiants de candidature, de révision, empreinte de fiche), `token_logger` (coût par opération), `pricing` (coûts dynamiques), `prompt_version` (empreinte auto d'un prompt), **`run_log`** (durée par étape → `runs.jsonl`), **`verbatim`** (check déterministe des contrats de prompt). |
| `scripts/runs_report.py` | Agrège `runs.jsonl` : issues (dont `not_an_offer`), latence par étape, coût, dispersion des scores, contrat verbatim, étapes best-effort, générations à la demande à part. |
| `scripts/measure_company_context.py` | Mesure ponctuelle du lot 2 (analyse sans / avec fiche entreprise, appels LLM payants). N'écrit ni dans le vault ni dans `runs.jsonl`. Résultat négatif, conservé comme outil de rejeu. |
| `plugin/` | Extension Firefox MV3 : `extract.js` (texte de la page + HTML de l'onglet), `service_worker.js` (injection dans l'onglet, POST `/analyze` et `/generate`), `popup` (UI, cases « forcer la ré-analyse » / « produire les documents même si NO-GO », boutons de ré-analyse et de génération, config token, backend **loopback-only**). `sign.sh` signe l'extension (canal unlisted AMO) ; installée depuis le `.xpi` signé, elle survit au redémarrage de Firefox, ce que ne fait pas un module temporaire. |

## Comment ça s'imbrique

Flux de contrôle d'une analyse (`POST /analyze`) :

```mermaid
flowchart TD
    P[Plugin Firefox<br/>extract.js : texte + HTML de l'onglet] -->|POST /analyze + X-Auth-Token| A[AuthMiddleware]
    A -->|401 si token KO| P
    A --> D0[Dédup URL en mémoire<br/>fenêtre 30 s]
    D0 --> S{Sémaphore<br/>1 à la fois}
    S --> R[Pipeline.run<br/>ouvre un RunRecorder]

    R --> RP[_refresh_prompts<br/>relit les 5 prompts du vault<br/>PromptError si cassé]
    RP --> F[_maybe_fetch_fallback<br/>contenu trop court ?]
    F -->|oui| CF[ContentFetcher.fetch_clean_text<br/>httpx + bs4, anti-SSRF]
    F --> DV{Dédup vault<br/>url_already_analyzed}
    CF --> DV
    DV -->|déjà vue, sans refresh| DUP[status deduplicated<br/>slug + application_id]

    DV --> X[OfferExtractor.extract<br/>garde hors-offre, 6000 car.]
    X -->|pas une offre| NO[status not_an_offer<br/>rien n'est écrit]

    X -->|offre| PAR1[asyncio.gather<br/>chaque branche chronométrée]
    PAR1 --> OA[OfferAnalyzer.analyze<br/>LLM → AnalysisResult]
    PAR1 --> PDF[ContentFetcher.capture_pdf<br/>HTML de l'onglet, best-effort]

    OA --> CE{Fiche entité<br/>existe ?}
    CE -->|non, ou refresh| CA[CompanyAnalyzer.analyze<br/>boucle tool-use + Brave]
    CE -->|oui| RC[read_company_report<br/>fiche du vault]

    CA --> CTX[company_context<br/>fiche fraîche ou du vault]
    RC --> CTX
    CTX --> GATE{score gate<br/>decision du modèle<br/>OU force_generation}
    GATE -->|oui| CL[CoverLetterGenerator<br/>+ fiche dans le message user]
    CL --> OG[OutreachGenerator<br/>séquentiel, lit le cache écrit par CL]

    GATE --> VB[_verbatim_report<br/>check déterministe, sans LLM]
    OG --> VB
    VB --> W[ObsidianWriter.write_application]
    PDF --> W
    CA -.->|fiche fraîche<br/>écrite dans 02_Companies| W
    W --> V[(Dossier vault<br/>Offre / Analyse / Candidature<br/>annexes : PDF + JSON)]
    W -->|AnalyzeResponse| P

    R -.->|finally, quelle que soit l'issue| RL[(runs.jsonl<br/>durées + coûts + scores + verbatim)]
    RL --> RR[scripts/runs_report.py]
```

Flux d'une génération à la demande (`POST /generate`, CLI `generate "<slug>"`) :

```mermaid
flowchart TD
    G[Popup : Générer quand même<br/>ou CLI generate slug] -->|POST /generate slug| A2[AuthMiddleware]
    A2 --> S2{Sémaphore<br/>le même que /analyze}
    S2 --> GN[Pipeline.generate<br/>recorder action=generate]
    GN --> RP2[_refresh_prompts]
    RP2 --> Q{dossier<br/>slug/ avec Candidature.md ?}

    Q -->|oui| RD[read_application_for_generation<br/>note + JSON d'analyse courante<br/>+ sections présentes]
    RD --> K{section déjà présente<br/>et pas regenerate ?}
    K -->|oui| KEEP[conservée, listée dans kept<br/>aucun coût]
    K -->|non| CR[read_company_report<br/>corps stocké, sans frontmatter]
    CR --> GA[_generate_all<br/>lettre puis outreach]
    GA --> WG[write_generated_documents<br/>remplace les sections ciblées]
    WG --> AR[archive annexes/documents<br/>si section éditée ou dossier envoyé]
    WG --> OUT[(Candidature.md<br/>+ JSON de génération)]

    Q -->|non : offre d'avant le dossier| FL[read_analysis<br/>JSON à plat]
    FL --> GA2[_generate_all] --> WD[write_documents<br/>.lettre.vN.md à plat]
```

Points clés du flux :
- **La garde passe avant tout appel coûteux.** Après le fallback de contenu et la
  dédup vault, `OfferExtractor` lit le début de la page ; si ce n'est pas une offre,
  le run s'arrête au statut `not_an_offer` (ni analyse, ni recherche entreprise,
  ni génération, ni écriture dans le vault). **Aucun contournement** : `refresh`
  ne la saute pas, et une erreur de la garde fait échouer le run
  (`OfferExtractionError` → `status: error`) au lieu de le laisser passer.
- **Parallélisme** : l'analyse d'offre et la capture PDF tournent ensemble
  (`gather`). Lettre et outreach, elles, sont générées l'une après l'autre —
  elles partagent le même préfixe de prompt (cache LLM), que le second appel
  ne peut lire que si le premier l'a déjà écrit. Les erreurs PDF/lettre/outreach
  sont *best-effort* (loggées, n'avortent pas l'analyse) ; seule l'erreur
  d'analyse d'offre fait échouer le pipeline.
- **Le PDF vient de l'onglet de l'utilisateur.** Le plugin envoie le HTML du DOM
  rendu (`page_html`, sans script ni iframe) et le serveur l'imprime sans jamais
  rouvrir l'URL : session ouverte et bandeau cookies déjà fermé sont donc ceux de
  l'utilisateur. Le HTML est un contenu tiers : le rendu se fait sans JavaScript
  et chaque requête qu'il déclenche est validée anti-SSRF. Sans `page_html`
  (CLI, ancien plugin), l'ancienne capture par URL sert de repli.
- **Deux niveaux de dédup** : en mémoire (`UrlDeduplicator`, fenêtre 30 s, dans
  `main.py`) puis sur le vault (`url_already_analyzed`, qui voit les dossiers
  **et** les anciens fichiers à plat ; `company_exists` pour la fiche).
  `--refresh` / `refresh=true` bypasse les deux.
- **Score gate, et la main de l'utilisateur** : la lettre et l'outreach sont
  générés si `decision == true` (et `chanceRating >= score_threshold` si seuil > 0),
  **ou** si la requête porte `force_generation`. Après coup, `generate` produit les
  documents depuis le JSON d'analyse persisté, sans rappeler l'analyse d'offre ni
  l'analyse entreprise. Le journal distingue les deux origines
  (`generation_reason` : `model_gate` ou `human_request`).
- **Le rapport entreprise nourrit la génération, pas l'analyse.** Fiche fraîche ou
  déjà au vault, elle est transmise à la lettre et à l'outreach (dans le message
  user, pour ne pas casser le cache du préfixe système). L'analyse d'offre ne la
  reçoit pas : la mesure du lot 2 a montré qu'elle fait basculer des décisions à
  contre-courant de l'utilisateur (voir `decisions.md`). L'étape entreprise reste
  la plus longue du run (64 % du temps médian sur le lot d'octobre).
- **Le dossier est écrit section par section.** `Candidature.md` contient le suivi
  (frontmatter `ApplicationNote`) et les documents générés entre des marqueurs
  `<!-- jsm:section … -->`. Régénérer remplace ces sections et laisse le reste du
  corps intact octet pour octet ; une section éditée à la main, ou un dossier
  déjà envoyé, est archivé dans `annexes/documents/` avant remplacement. Une
  réanalyse (`refresh`) archive l'ancienne `Analyse.md` dans `annexes/analyses/`,
  met à jour les seules projections du suivi et préserve les champs humains
  (`decision_humaine`, `status`, dates, notes).
- **Provider résolu par modèle** : chaque service reçoit un client LLM créé
  d'après le préfixe du `model_id` (voir `factory.py`). Un même provider peut
  servir plusieurs services ; un champ modèle vide retombe sur `default`.
- **Prompts relus à chaque run** : `_refresh_prompts()` recharge les cinq
  prompts et recalcule `prompt_version` / `generation_prompt_version` /
  `extraction_prompt_version`. Une édition dans le vault prend donc effet sans
  redémarrage, et l'empreinte enregistrée est celle du texte réellement envoyé —
  pas celle lue au démarrage.
- **Mesure hors-bande** : le `RunRecorder` est ouvert en début de `run()` (et de
  `generate()`) et écrit en `finally`. Un run dédupliqué, hors-offre ou en erreur
  produit donc une ligne lui aussi — le taux d'échec et la durée de l'étape qui a
  échoué sont des mesures. Dans un `gather`, **chaque branche est chronométrée
  séparément** : lancées ensemble, seule la plus lente compte, encore faut-il
  savoir laquelle.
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
  d'une installation neuve, pas le texte exécuté. Cinq clés : `analysis`,
  `company`, `extraction`, `generation`, `outreach`.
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
- **Changer la structure du dossier de candidature** → `app/application_layout.py`
  (chemins, frontmatter de `Candidature.md`) puis `app/services/obsidian_writer.py`
  (écriture) et `app/models.py` (schémas persistés, `schema_version`). Le
  frontmatter de `Candidature.md` est strict : une propriété inconnue est
  refusée à la relecture, sauf `tags`, `aliases` et `cssclasses`, que le
  programme préserve.
- **Ajouter un type de document généré** → un nom de section dans
  `DOCUMENT_SECTIONS` (`obsidian_writer.py`), son rendu dans
  `_render_document_sections`, et le champ correspondant dans
  `PersistedGeneration`. Les marqueurs de section sont un contrat avec
  l'utilisateur qui édite dans Obsidian : des marqueurs incohérents font refuser
  l'écriture (`MalformedSectionsError`) plutôt que de la tenter.
- **Ne pas toucher sans raison** :
  - `app/utils/paths.py` (`ensure_within`) — garde-fou path traversal, appliqué
    à chaque chemin de `ApplicationPaths`.
  - `content_fetcher._validate_url` / `_guard_route` / `_make_html_guard` —
    garde-fous SSRF (voir la décision « revalidation par saut » et la limite DNS
    rebinding documentée). Le chemin « HTML de l'onglet » valide **toutes** les
    requêtes, pas seulement les navigations : ne pas l'alléger.
  - `middleware/auth.py` — comparaison de token timing-safe.
- **Coûts tokens** : jamais hardcodés — résolus dynamiquement via `pricing.json`
  (partagé avec llm-sparring). Voir `app/utils/pricing.py`.
- **Distribuer le plugin durablement** → `plugin/sign.sh` (signature unlisted AMO,
  identifiants via `WEB_EXT_API_KEY`/`WEB_EXT_API_SECRET`). Choix « voie A » :
  garder le plugin custom (privilèges minimaux) plutôt qu'Automa. Voir README §Plugin.
  Chaque signature exige une nouvelle `version` dans `manifest.json`.
- **Faire évoluer la structure** → `docs/proposition-structure.md` : direction
  arbitrée le 2026-11-23, avec l'ordre des lots. Livrés : lots 0 à 3 (angle mort,
  garde hors-offre, mesure du lot 2, schémas et dossier). Restent : extraction et
  fiche entreprise factuelle (lot 4), endpoints `/applications/{id}/…` qui
  remplaceront `/generate` (lot 5), QuickAdd, `Suivi.base` livré et normalisation
  des anciens dossiers (lot 6), automatisation (lot 7).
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
  porte sur un booléen, une garde sur un booléen. Aucun edge dont le modèle décide
  la destination (la garde hors-offre arrête le run, elle n'oriente pas). La seule
  brique agentique — la boucle tool-use de `CompanyAnalyzer` — est bornée à 5
  itérations. Cf. décision « LangGraph écarté ».

Un troisième est **provisoire** : le suivi (statut, décision humaine, prochaine
action) n'est pas piloté par le backend. Les propriétés sont écrites dans
`Candidature.md`, et c'est l'utilisateur qui les édite dans Obsidian ; aucune
modification de propriété ne déclenche d'appel (aucun observateur de fichiers).

## Type de projet

**Service / API** local mono-utilisateur, avec un **second point d'entrée CLI**
(`python -m app.main`). L'emphase porte donc sur le cycle de vie de la requête et
les couches (auth → orchestration → services → vault), pas sur une surface
publique de librairie.
