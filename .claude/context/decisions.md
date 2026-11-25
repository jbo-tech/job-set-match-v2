# Decisions

Décisions techniques et leur contexte. Ajoutés via `/retro`.

### FastAPI comme backend
**Decision** : FastAPI plutôt qu'un script CLI
**Context** : nécessaire pour recevoir les POST du plugin Firefox, async natif
**Alternatives** : CLI + bookmarklet, Flask
**Date** : inférée du plan V2

### Obsidian comme storage et UI
**Decision** : écriture directe dans le vault Obsidian (pathlib), dashboard via Obsidian Bases
**Context** : supprime le besoin d'une UI custom (Streamlit V1 était du surpoids), le vault est un dossier sur disque
**Alternatives** : Streamlit, base de données + UI web
**Date** : inférée du plan V2

### Claude API avec tool_use pour les MCPs
**Decision** : Anthropic SDK avec tool_use (Fetch MCP, Screenshot MCP, Brave Search MCP)
**Context** : MCPs fournissent fetch propre, capture archival, recherche entreprise sans dev custom
**Alternatives** : appels API directs, scraping maison
**Date** : inférée du plan V2

### Plugin Firefox Manifest V3
**Decision** : plugin Firefox natif pour capturer les offres (y compris pages authentifiées)
**Context** : accès au DOM de la page → extraction même derrière un login (LinkedIn, WTTJ)
**Alternatives** : Automa (MVP rapide), bookmarklet (pas d'accès auth)
**Date** : inférée du plan V2

### Appels Python directs vs MCP servers
**Decision** : remplacer les MCP servers (Fetch, Screenshot, Brave Search) par des appels Python directs (httpx + bs4, Playwright, httpx REST)
**Context** : MCP ajoute 3 processus externes à gérer, un bus JSON-RPC, et de la latence. Les libs Python font la même chose en 50 lignes chacune. Claude tool_use est conservé uniquement pour CompanyAnalyzer (Brave Search en boucle pilotée par Claude).
**Alternatives** : MCP servers npm (plan initial)
**Date** : 2026-04-13

### PDF via Playwright vs PNG screenshot
**Decision** : capture archivale en PDF (Playwright `page.pdf()`) plutôt que PNG
**Context** : les offres sont souvent multi-pages → PNG nécessiterait du scrolling + stitching complexe. PDF natif Chromium gère le multi-page nativement, format A4 + marges 1cm. Limitation : Playwright n'accède pas aux sessions Firefox → la capture est la version publique de la page (best-effort).
**Alternatives** : PNG (capture viewport unique ou scrolling), imprimé HTML
**Date** : 2026-04-13

### CoverLetter best-effort dans le pipeline
**Decision** : la génération de lettre est best-effort (try/except → None, pipeline continue sans lettre)
**Context** : cohérent avec CompanyAnalyzer et capture PDF. L'analyse (analyse.md) est le livrable critique, les artefacts secondaires ne doivent pas bloquer.
**Alternatives** : fail fast si la lettre échoue
**Date** : 2026-04-13

### vault_layout.yaml — config externalisée avec path unique acceptant wildcards
**Decision** : `vault_layout.yaml` à la racine du repo déclare `vault_root`, `paths` (applications/companies/archive) et `personal_docs`. Chaque `personal_docs.{key}` a un champ `path` unique qui accepte les motifs glob (`*`, `?`, `[!_]`). Le loader détecte les wildcards en runtime et lance la résolution glob, sinon traite comme fichier unique.
**Context** : Le vault a évolué — `experiences` n'est plus un fichier monolithique mais un dossier de 5 fichiers (split par poste). Forcer 2 champs distincts (`path` vs `glob`) serait verbeux ; obliger une liste pour 1 fichier (`paths: [...]`) serait du sur-typage. Le caractère wildcard suffit comme signal de mode.
**Alternatives** : champ `glob` dédié (plus explicite mais double l'API), `paths` toujours liste (verbeux).
**Date** : 2026-05-14

### score_chance vs score_succes — sémantique actée
**Decision** : `score_chance` = probabilité que la candidature soit retenue (vue externe : concurrence, fit profil/poste). `score_succes` = probabilité de réussir au poste après embauche (vue interne : capacité d'apprentissage, fit culture). Score total `/40` conservé (4 axes), aligne avec la grille V1.
**Context** : La spec APP_INTEGRATION_SPEC.md §7 listait les deux champs avec descriptions qui se chevauchaient (lignes 306-309). Risque de confusion à l'implémentation.
**Alternatives** : fusionner en un seul score (passer à `/30`, casse l'historique V1), inverser la sémantique.
**Date** : 2026-05-14

### DocumentLoader.build_system_blocks() — honore cache flag per-doc
**Decision** : `DocumentLoader.build_system_blocks(system_instruction)` construit la liste system Anthropic complète et split les docs en 2 blocs selon le flag `cache: true/false` du vault_layout : 1 bloc XML cacheable avec `cache_control: ephemeral` (cv/experiences/pitch/profil), 1 bloc XML non-cacheable (questions clés). Le breakpoint cache Claude est placé après le bloc cacheable, garantissant la mise en cache du contenu fixe.
**Context** : `questions` (Questions clés) varie peu mais ne vaut pas un cache breakpoint dédié (l'API Claude a un max de 4 breakpoints). Le flag `cache: false` permet de l'injecter sans le mettre en cache. Le code V1 plaçait tous les docs dans un seul bloc cacheable, ce qui contredisait l'intention du flag.
**Alternatives** : Garder tout dans un seul bloc (ignorer le flag), faire 5 blocs individuels (consomme tous les breakpoints), template Python avec placeholders `{cv}`, `{experiences}` (refonte plus invasive des prompts).
**Date** : 2026-05-14

### Helper transitoire pour refactor avec callers
**Decision** : Lors d'un refactor d'API publique consommée par des callers (ex: `DocumentLoader.load() -> str` → `dict[str, str]`), introduire un helper de compat temporaire (`load_xml()`) qui préserve l'ancien comportement le temps de migrer les callers. Marquer le code transitoire avec `TODO §6.X` pour piloter le retrait.
**Context** : Permet un refactor en 2 sessions sans laisser le code dans un état cassé entre deux. Évite le "big bang" refactor où on doit tout faire d'un coup.
**Alternatives** : Big bang refactor (risqué sur du code prod), garder l'ancienne API (dette qui s'accumule).
**Date** : 2026-05-14

### Pricing dynamique via pricing.json (LiteLLM)
**Decision** : résolution des coûts par token via `pricing.json` (vendored LiteLLM, partagé avec llm-sparring) au lieu de coûts hardcodés dans `config.py`. Module `app/utils/pricing.py` avec cascade : lookup exact model_id → substring match → fallback conservateur.
**Context** : les coûts hardcodés ($3/M input, $15/M output) ne tenaient pas compte du cache (cache_read à $0.30/M, cache_write à $3.75/M). Le fichier `pricing.json` du projet llm-sparring contient déjà tous les modèles avec cache pricing. Mutualiser évite de maintenir les prix manuellement.
**Alternatives** : hardcoder les 4 tarifs dans config.py (fragile si changement de modèle), appeler l'API Anthropic pour les prix (n'existe pas).
**Date** : 2026-05-19

### CompanyAnalyzer — appel final sans tools quand limite atteinte
**Decision** : quand la boucle tool_use atteint MAX_TOOL_ITERATIONS (8), au lieu de retourner `None`, faire un appel final sans tools avec un message demandant à Claude de produire le rapport avec les informations collectées.
**Context** : le premier test E2E sur une entité gouvernementale (MEFSIN) a montré que Claude cherchait indéfiniment sans conclure. Le `None` silencieux privait le vault d'un rapport entreprise pourtant partiellement collecté.
**Alternatives** : augmenter MAX_TOOL_ITERATIONS (coûteux, ne résout pas le fond), extraire le texte de la dernière réponse (incomplet, mélangé avec des tool_use blocks).
**Date** : 2026-05-19

### vault_slug — préserver espaces et accents pour Obsidian
**Decision** : la fonction `vault_slug()` (dans `app/utils/paths.py`) préserve espaces, accents et parenthèses dans les noms de fichiers. Seuls les caractères FS interdits sont remplacés (`/` → `_`, `:` → `-`, `\` → `_`, `|` → `-`, `*` → `_`, `?<>`" retirés). L'ancienne `safe_slug()` (python-slugify, ASCII, tirets) est conservée pour d'éventuels besoins hors vault.
**Context** : Obsidian gère bien les noms de fichiers avec espaces et accents. Le slug `Société Générale - Data Engineer - 2026-04-22` est plus lisible que `Societe-Generale-Data-Engineer-2026-04-22` dans le vault. Aligné avec la convention définie dans APP_INTEGRATION_SPEC.md §3.
**Alternatives** : ASCII-only (safe_slug existant — moins lisible dans le vault), URL-encoding (inutilement complexe).
**Date** : 2026-05-19

### Cache entité — skip CompanyAnalyzer si fiche existe
**Decision** : vérifier `02_Companies/{vault_slug(company)}.md` avant d'appeler CompanyAnalyzer. Si le fichier existe, skip l'analyse Brave+Claude. Bypass via `--refresh`.
**Context** : chaque appel CompanyAnalyzer coûte 3-9 appels API (Brave+Claude en boucle). Pour une même entreprise vue dans plusieurs offres, c'est du gaspillage. Le check fichier est instantané.
**Alternatives** : cache mémoire (perdu au redémarrage), toujours ré-analyser (coûteux).
**Date** : 2026-05-20

### Cache URL vérifié avant l'analyse offre
**Decision** : remonter le check `url_already_analyzed()` (étape 1.5) avant l'appel `OfferAnalyzer` (étape 2), au lieu de le faire après (ancien étape 3.5).
**Context** : si l'URL est déjà dans le vault, aucune raison de consommer un appel Claude pour l'analyse offre. Le scan des frontmatter coûte quelques ms vs 10-30s + tokens pour l'analyse.
**Alternatives** : garder le check après l'analyse (gaspillage API sur les doublons).
**Date** : 2026-05-20

### Port backend configurable dans le plugin
**Decision** : URL du backend stockée en `browser.storage.local` avec un champ dans le popup settings. Default `http://127.0.0.1:8000`. `host_permissions` élargi à `http://127.0.0.1/*`.
**Context** : le port 8000 peut être occupé par un autre processus. Hardcoder un port crée un couplage fragile entre le plugin et la config du serveur.
**Alternatives** : hardcoder le port (fragile), auto-découverte (over-engineering pour un outil local).
**Date** : 2026-05-20

### SSRF protection via DNS resolution + IP validation
**Decision** : `_validate_url()` dans content_fetcher vérifie le scheme (http/https uniquement) puis résout le DNS via `socket.getaddrinfo` (wrappé dans `run_in_executor`) et rejette les IPs privées/loopback/réservées/link-local via `ipaddress`. Appliqué avant `fetch_clean_text()` et `capture_pdf()`.
**Context** : l'URL vient du plugin Firefox (contrôlée par l'utilisateur). Un attaquant avec le token auth pourrait faire fetcher des URLs internes (169.254.x, 10.x, etc.). La résolution DNS empêche aussi le DNS rebinding.
**Alternatives** : simple regex sur l'URL (contournable par DNS rebinding), ne rien faire (acceptable pour un outil 100% local mais mauvaise hygiène).
**Date** : 2026-05-22

### Playwright browser persistant avec lazy-init
**Decision** : le browser Chromium est lancé une seule fois (lazy-init au premier `capture_pdf()`) et réutilisé. Chaque appel crée un nouveau context (léger). Crash recovery via `is_connected()`. Cleanup dans le lifespan FastAPI.
**Context** : `chromium.launch()` prend 2-5s et consomme ~200MB RAM. Relancer à chaque capture est du gaspillage. Les contexts sont jetables (isolés et peu coûteux).
**Alternatives** : lancer à chaque appel (ancien comportement, lent), pool de browsers (over-engineering pour semaphore=1).
**Date** : 2026-05-22

### CompanyAnalyzer — injection des docs perso via DocumentLoader
**Decision** : CompanyAnalyzer reçoit `DocumentLoader` en dépendance et injecte les docs perso via `build_system_blocks()` dans tous les appels Claude. Le prompt cache est activé (mêmes breakpoints que OfferAnalyzer et CoverLetterGenerator).
**Context** : sans docs perso, Claude analysait les entreprises sans connaître le profil du candidat. Les rapports n'étaient pas personnalisés (même rapport pour n'importe quel candidat). Le coût marginal est quasi-nul grâce au prompt cache.
**Alternatives** : ne pas injecter les docs (rapports génériques), résumer le profil en quelques lignes dans le prompt (perte de détail).
**Date** : 2026-05-22

### Pricing prefix match — longest key wins
**Decision** : remplacer le fuzzy match (`model_id in key or key in model_id`) par un prefix match bidirectionnel + sélection du match le plus long. Évite les faux positifs cross-modèle (ex: "opus" matchant "sonnet-4" par sous-chaîne).
**Context** : les model IDs Anthropic ont le format `claude-{family}-{version}-{date}`. Le config peut contenir une version sans date (`claude-sonnet-4`) ou avec (`claude-sonnet-4-20250514`). Le prefix match gère les deux cas sans ambiguïté.
**Alternatives** : regex avec extraction de famille/version (fragile), dict de mappings manuels (maintenabilité).
**Date** : 2026-05-22

### Abstraction LLM multi-provider — Protocol + 2 implémentations
**Decision** : `LLMClient` Protocol Python avec `AnthropicLLMClient` (SDK natif, prompt cache préservé) et `OpenAILLMClient` (SDK openai avec `base_url` configurable pour Mistral, Groq, DeepSeek, Gemini). Factory par préfixe model_id. Pas de LiteLLM.
**Context** : besoin de router différentes étapes du pipeline vers différents modèles/providers pour optimiser les coûts. LiteLLM est une dépendance lourde (~50 transitives) qui masque les spécificités providers. Le SDK openai suffit car la plupart des providers exposent un endpoint compatible. Anthropic gardé en natif pour le prompt cache (`cache_control: ephemeral`).
**Alternatives** : LiteLLM (lourd, magie), OpenRouter (intermédiaire, perd le cache), un seul SDK pour tout (impossible sans perte de features).
**Date** : 2026-05-23

### Tool use multi-provider — format_assistant_message + format_tool_results
**Decision** : les méthodes `format_assistant_message()` et `format_tool_results()` sont sur le `LLMClient` Protocol, pas dans les services. Chaque implémentation produit le format de messages correct pour sa conversation multi-turn.
**Context** : Anthropic et OpenAI ont des formats de messages tool_use incompatibles (content blocks vs function calling). Mettre la traduction dans les services (instanceof checks) est une abstraction qui fuit. La placer sur le client garde les services provider-agnostic.
**Alternatives** : isinstance checks dans CompanyAnalyzer (fait puis retiré — trop fragile), format de messages normalisé interne (over-engineering pour un seul consommateur).
**Date** : 2026-05-23

### Prompts dans le repo, vault comme override optionnel
**Decision** : les prompts vivent dans `app/prompts/*.py` (source de vérité). `PromptLoader` tente d'abord le vault (si `prompts` configuré dans vault_layout.yaml), sinon utilise les constantes Python. En pratique, la section `prompts` est commentée dans vault_layout.yaml → les constantes Python sont toujours utilisées.
**Context** : les prompts sont couplés au code (schémas JSON, format attendu, system instructions). Avoir la source de vérité dans le vault créait un risque de drift (deux repos à synchroniser). Le vault reste disponible pour expérimenter sans toucher au code.
**Alternatives** : vault-first (implémenté puis revert — risque de drift), tout dans le vault sans fallback (fragile), pas de PromptLoader du tout (perd l'injection par constructeur utile pour les tests).
**Date** : 2026-05-24

### Prompts injectés par constructeur, pas importés
**Decision** : les services (OfferAnalyzer, CompanyAnalyzer, CoverLetterGenerator, OutreachGenerator) reçoivent leur prompt en paramètre `prompt: str` via le constructeur. Le pipeline charge les prompts via `PromptLoader` et les passe.
**Context** : l'import direct (`from app.prompts import X`) couplait les services à un module spécifique. L'injection permet de tester avec des prompts arbitraires et d'activer l'override vault sans modifier les services.
**Alternatives** : import direct (ancien comportement — couplage fort), prompt sur le Protocol LLMClient (surcharge le client avec du contenu métier).
**Date** : 2026-05-24

### Outreach en parallèle avec la lettre, pas dans le même appel LLM
**Decision** : `OutreachGenerator` est un service séparé de `CoverLetterGenerator`. Les deux sont lancés en `asyncio.gather` dans le pipeline. Ils produisent des artefacts distincts mais sont combinés dans le même fichier `.lettre.md`.
**Context** : un seul appel produisant lettre + outreach serait plus efficient mais rendrait le prompt trop complexe et empêcherait d'utiliser des températures différentes (0.7 pour la lettre, 0.5 pour l'outreach). La parallélisation compense le surcoût de deux appels.
**Alternatives** : un seul appel LLM (prompt trop gros, une seule température), outreach dans un fichier séparé (l'utilisateur préfère tout dans le même document).
**Date** : 2026-05-24

### Abandon du few-shot dynamique
**Decision** : la direction "few-shot depuis les candidatures validées (status: applied)" est abandonnée.
**Context** : le prompt rewritten avec directives de ton issues de Personnalite.md + 1 exemple de lettre couvre le besoin d'alignement stylistique. Le few-shot dynamique ajoutait de la complexité (scan du vault, sélection des meilleurs exemples, injection conditionnelle) pour un gain incertain. Les ancres narratives dans le prompt servent de substitut.
**Alternatives** : implémenter le few-shot (complexité non justifiée à ce stade).
**Date** : 2026-05-24

### Config unique `config.yaml` — vault + LLM + serveur
**Decision** : toute la config métier (vault, modèles LLM, températures, seuils, serveur) vit dans un seul `config.yaml` à la racine. `.env` ne contient que les secrets (API keys, AUTH_TOKEN).
**Context** : la config était split entre `vault_layout.yaml` (vault) et `.env` (modèles, températures, seuils). C'était incohérent — un fichier YAML structuré et un fichier KEY=VALUE mélangés. L'homogénéisation simplifie la mental model : un fichier pour la config métier versionnable, un fichier pour les secrets sensibles.
**Alternatives** : garder le split (status quo — fragmentation), tout mettre dans `.env` (pas structuré pour du nesting), YAML par domaine (`vault_layout.yaml` + `llm_config.yaml` — plus de fichiers).
**Date** : 2026-05-26

### Pipeline accepte `app_config` optionnel
**Decision** : `Pipeline.__init__` reçoit `settings: Settings` (secrets) et `app_config: AppConfig | None = None`. Si `app_config` est absent, il appelle `get_app_config()`.
**Context** : le mode CLI permet d'override la température via `--temperature`. Avec `get_app_config()` en `lru_cache`, modifier la config globale polluerait tous les appels futurs. Passer une copie locale (`model_copy(deep=True)`) au `Pipeline` isole l'override.
**Alternatives** : monkeypatch `get_app_config()` en CLI (fragile, affecte le cache), ne pas supporter `--temperature` en CLI (régression UX).
**Date** : 2026-05-26

### Anti-SSRF : revalidation par saut, pas IP-pinning
**Decision** : `fetch_clean_text` suit les redirections manuellement (`follow_redirects=False`) et revalide chaque saut ; `capture_pdf` filtre les navigations via `context.route` + `_guard_route`. Le DNS rebinding (#2) reste documenté comme limite assumée, non fermé.
**Context** : outil personnel, backend localhost → surface d'attaque limitée. Le trou réellement exploitable était la redirection vers une IP interne (la post-validation ne suffit pas : la connexion serait déjà partie). L'IP-pinning (forcer la connexion sur l'IP validée) fermerait aussi le rebinding mais impose un transport httpx custom — effort disproportionné ici.
**Alternatives** : `follow_redirects=True` + validation post-hoc (laisse fuir la requête), IP-pinning complet (transport custom, sur-ingénierie), ne rien faire (le code prétendait protéger sans le faire).
**Date** : 2026-06-04

### Token plugin : rejet à la saisie plutôt que mutation silencieuse
**Decision** : un token contenant des caractères non-ASCII est **refusé** au save (popup) avec un message explicite ; `getAuthToken` (service_worker) ne mute plus le token relu. Remplace l'ancienne stratégie « sanitiser via `.replace(/[^\x00-\x7F]/g, "-")` à la saisie ET à la lecture ».
**Context** : les en-têtes HTTP doivent être ASCII (ByteString Firefox). Muter silencieusement transformait un token invalide en un autre token invalide → échec d'auth incompréhensible. Rejeter à la source donne un feedback clair et supprime la duplication de la sanitization (popup + service_worker).
**Alternatives** : garder la double mutation (échec silencieux, code dupliqué), helper de sanitization partagé (résout la duplication mais garde la mutation silencieuse).
**Date** : 2026-06-04

### max_tokens_outreach — clé config dédiée
**Decision** : le budget tokens de l'outreach est exposé via `LLMConfig.max_tokens_outreach` (défaut 4096), au lieu d'un `4096` codé en dur dans le pipeline. Les autres services gardent `llm.max_tokens` (8192).
**Context** : l'outreach produit des sorties courtes (accroche LinkedIn + email), un budget réduit est justifié — mais un magic number non tracé invitait au doute (oubli ou intention ?). L'exposer en config rend l'intention explicite et le réglage modifiable sans toucher au code.
**Alternatives** : garder 4096 codé en dur + commentaire (intention explicite mais non réglable), réutiliser `llm.max_tokens` (uniforme mais sur-alloue pour rien).
**Date** : 2026-06-05

### Docs d'orientation via /document (architecture.md + reference.md)
**Decision** : la doc d'orientation vit dans `docs/architecture.md` (carte pédagogique) et `docs/reference.md` (référentiel + table de drift), générées depuis le code par `/document`. `CLAUDE.md` y renvoie (remplace les specs mortes `V2_PLAN.md` / `APP_INTEGRATION_SPEC.md`). Le README garde install/usage ; `.claude/context/*` reste la source de vérité des décisions/anti-patterns.
**Context** : besoin de reprendre le contrôle détaillé d'un code qui bouge vite et de pouvoir l'enseigner. `/document` lit le code comme vérité-terrain et liste les écarts avec l'intention enregistrée — c'est ce cross-check qui a révélé D1 (échelle seuil).
**Alternatives** : tout dans le README (mélange usage/architecture), garder les specs `*_SPEC.md` à la main (driftent, ici déjà disparues), pas de doc d'orientation (perte de contrôle au fil du temps).
**Date** : 2026-06-05

### Attribution des analyses par version de prompt (hash auto + coût isolé)
**Decision** : chaque `.analyse.md` porte `prompt_version` (sha256[:8] **automatique** du prompt analysis), `model`, `temperature` et `cost_usd` (coût de l'analyse **seule**) dans son frontmatter. Sert de socle à l'optimisation des prompts depuis le vault (Obsidian Bases), via ré-run `--refresh` → `.analyse.vN.md`.
**Context** : besoin de comparer des versions de prompt. La version automatique (hash) évite la maintenance d'un `VERSION=` manuel et change dès que le texte change. Le coût isolé est capturé par delta `cost_usd` juste après l'analyse d'offre (avant entreprise/lettre/outreach) — sinon le coût du run complet brouillerait l'attribution. **Important** : l'attribution segmente ; le signal de qualité reste le `status` humain, pas les scores (cf. anti-pattern « métrique auto-attribuée »).
**Alternatives** : `VERSION=` manuel par prompt (lisible mais à incrémenter, oubli probable), coût du run complet (confondu avec entreprise/génération), pas d'attribution (impossible d'attribuer une issue à une version).
**Date** : 2026-06-06

### PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH — fallback chromium système
**Decision** : quand le bundle Playwright Chromium n'est pas disponible (OS trop récent, architecture non supportée), utiliser un chromium système via la variable d'env `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH`. Le script `install.sh` détecte automatiquement le chromium système et configure la variable dans `.env`. `content_fetcher.py` lit la variable et la passe en `executable_path` à `chromium.launch()`.
**Context** : Ubuntu 26.04 n'est pas encore supporté par le bundle Chromium de Playwright 1.58. Sans fallback, impossible de générer des PDF. La variable d'env est le mécanisme standard Playwright pour pointer un binaire custom — pas de fork ni de config custom.
**Alternatives** : downgrade Playwright (pas de version supportant 26.04), passer par un autre outil PDF (changement lourd pour un cas rare), forcer un binaire via symlink (fragile, non documenté).
**Date** : 2026-06-15

### Plugin custom signé unlisted plutôt qu'Automa (voie A)
**Decision** : garder l'extension Firefox custom et la distribuer via signature **unlisted** AMO (`plugin/sign.sh`, identifiants `WEB_EXT_API_KEY`/`WEB_EXT_API_SECRET` lus depuis l'env). On ne migre pas vers Automa.
**Context** : la friction ressentie n'était pas les permissions (le manifeste est déjà à privilèges minimaux : `activeTab` + `host_permissions` `127.0.0.1` seul, pas de `<all_urls>`) mais la signature. Automa demanderait des permissions **plus larges** (accès à tous les onglets), ajouterait une dépendance tierce et dégraderait l'UX. La seule capacité unique du plugin — extraire le DOM d'une page derrière login — est précisément ce qu'aucune alternative ne fait gratuitement.
**Alternatives considered** : Automa (no-code, mais omniscient et tiers), bookmarklet / mini page web (zéro permission mais perd les pages authentifiées), CLI seul, signature *listed* AMO (revue éditoriale + maj auto, inutile pour un outil perso).
**Date** : 2026-06-18

### Plugin backend loopback-only + ré-analyse explicite
**Decision** : le popup rejette à l'enregistrement tout host ≠ `127.0.0.1` (`isLoopbackUrl`), remplaçant l'ancien avertissement `url-warning`. Sur statut `deduplicated`, un bouton « Ré-analyser quand même » renvoie `refresh:true` (propagé jusqu'au backend par le service worker). `extract.js` tronque désormais à 50 000 (aligné sur `AnalyzeRequest.content`).
**Context** : la config URL configurable laissait saisir des backends non couverts par `host_permissions` (échec silencieux) ; et une URL dédupliquée était un cul-de-sac sans moyen de forcer la ré-analyse depuis le plugin alors que le backend supportait déjà `refresh`.
**Alternatives considered** : garder backend distant possible (rejeté : pas d'usage réel, complexifie host_permissions/CORS) ; champ URL totalement désactivé (rejeté : le port doit rester libre).
**Date** : 2026-06-18

### Forme d'erreur API uniforme : clé `error`
**Decision** : le middleware d'auth renvoie `401 {"error": "Unauthorized"}` (et non `{"detail": ...}`), cohérent avec `AnalyzeResponse.error` que le service worker du plugin lit déjà. Couvert par `tests/test_auth.py`.
**Context** : le service worker ne lisait que `data.error` → un token invalide (cas le plus fréquent à la première install) s'affichait « HTTP 401 » au lieu d'un message clair. Les erreurs FastAPI natives (`/docs`…) gardent `detail`.
**Alternatives considered** : faire lire `detail` côté service worker (rejeté : aligne le client sur une exception au lieu d'uniformiser l'API).
**Date** : 2026-06-18

### Point 2 du scope écarté après vérification du flux (needs_fetch)
**Decision** : ne **pas** modifier la logique `needsFetch` côté `extract.js`. Le backend (`pipeline.py:181`) ne remplace le contenu plugin par le fetch que s'il est *plus long*, donc le contenu client n'est jamais perdu ; et le seuil 200 est recalculé côté serveur. Toute modif aurait été un no-op ou une régression (perte du forçage de fetch).
**Context** : l'audit suspectait un fallback « inutile » qui perdrait le contenu sur les pages derrière login. La lecture du pipeline a infirmé la conséquence.
**Alternatives considered** : ne flagger `needsFetch` que sur contenu vide (rejeté : sans effet, le backend fetche déjà sous 200 chars).
**Date** : 2026-06-18

### Journal de run JSONL local plutôt qu'Opik
**Decision** : les mesures par run (durées par étape, coûts, scores, contrat verbatim) sont écrites dans `runs.jsonl` à la racine du repo (git-ignoré) par `app/utils/run_log.py`, et agrégées par `scripts/runs_report.py`. Pas de plateforme LLMOps externe.
**Context** : la série « The Observable Job Agent » démontre la valeur des spans par étape (un span unique sur 4 sources leur a masqué 15 s de latence inutile pendant deux mois). Le besoin est réel — `token_logger` mesurait le coût par opération, aucune durée nulle part, donc « le pipeline est lent » ne se diagnostiquait pas. Mais les traces contiendraient le CV, les docs perso et les offres : aucune raison de les envoyer chez un tiers pour un outil local mono-utilisateur. Le JSONL couvre ~80 % de la valeur (quelle étape domine, quel run a coûté quoi) en ~90 lignes, sans service à maintenir.
**Alternatives** : Opik cloud (le plus rapide, mais données personnelles sorties du poste), Opik self-hosted (garde les données, ajoute un service Docker à maintenir pour un seul utilisateur), rien (statu quo — aucune mesure).
**Date** : 2026-08-25

### LangGraph écarté — le pipeline n'a pas d'edge décidé par le modèle
**Decision** : ne pas migrer `pipeline.py` vers LangGraph malgré l'architecture de référence des articles.
**Context** : un agent LangGraph se justifie par l'edge conditionnel dont le modèle décide la destination. Notre pipeline est un DAG linéaire : deux `asyncio.gather`, une porte `_should_generate_letter` sur un booléen. Aucune boucle pilotée par le modèle. La seule brique agentique (`CompanyAnalyzer`, boucle tool-use) est déjà bornée à 5 itérations et fonctionne. Adopter un framework de graphe ajouterait une dépendance et un vocabulaire pour zéro capacité nouvelle.
**Alternatives** : migrer tout le pipeline (cérémonie pure), migrer seulement `CompanyAnalyzer` (le gain d'un graphe sur une boucle `for` bornée est nul).
**Date** : 2026-08-25

### Check verbatim par couverture de mots plutôt que SequenceMatcher
**Decision** : `app/utils/verbatim.py` mesure deux choses — `exact` (sous-chaîne normalisée présente) et `coverage` (part des mots de l'extrait présents dans la source). Pas d'alignement de séquences.
**Context** : plusieurs prompts exigent du verbatim (`analysis.py:71,73`, `outreach.py:32`) sans que rien ne le vérifie. `exact` seul est trop binaire (une troncature honnête tombe à zéro) ; `coverage` seul est trop laxiste. Les deux ensemble distinguent « tronqué » de « inventé ». `SequenceMatcher` (leur choix) est quadratique sur une offre de 50 000 caractères pour un gain marginal. Le seuil `MIN_COVERAGE` est enregistré dans chaque rapport : deux rapports qui ne portent pas leur seuil ne sont pas comparables.
**Alternatives** : `difflib.SequenceMatcher` avec ratio (coût), match exact seul (trop de faux positifs), juge LLM (retombe dans l'auto-évaluation qu'on cherche justement à éviter).
**Limite assumée** : la couverture par mots ne voit pas la recomposition — une phrase assemblée à partir de trois passages réels passe, un détail faux dans une phrase recopiée passe aussi. Documenté dans la docstring et dans `docs/test-protocol.md`.
**Date** : 2026-08-25

### Les prompts vivent dans le vault, le dépôt n'en garde qu'une graine
**Décision** : la source de vérité des prompts au runtime est le fichier du vault déclaré dans `vault.prompts` (`05_Resources/Prompts/*.md`). Les constantes de `app/prompts/` ne servent plus que de graine pour une clé non déclarée. Une clé déclarée dont le fichier est absent ou vide **fait échouer le run** au lieu de retomber en silence sur le code. Les quatre prompts sont relus à chaque run, et `prompt_version` / `generation_prompt_version` enregistrent l'empreinte du texte réellement utilisé.
**Contexte** : « conserver dans Obsidian l'intelligence et dans le dépôt la partie exécution ». Le mécanisme existait mais `prompts: {}` : tout venait du code, et une édition n'aurait de toute façon pas eu d'effet avant un redémarrage, puisque `Pipeline.__init__` lisait les prompts une seule fois.
**Alternatives considérées** : garder le repli silencieux sur le code (écarté : un run mesuré avec un prompt que l'utilisateur croit avoir remplacé est une mesure fausse) ; garder les prompts dans le dépôt (écarté : l'itération sur le prompt est un travail de contenu, pas de code).
**Date** : 2026-10-21

### La fiche entité porte un frontmatter, dont quatre champs viennent du modèle
**Décision** : le rapport d'entreprise commence par un bloc YAML à quatre clés — `secteur`, `taille` (`TPE`/`PME`/`ETI`/`grand groupe`), `maturite_data` et `score_culture`. L'écriture applique une liste blanche : ces quatre clés et rien d'autre, les clés du code (`type`, `nom`, `slug`, `analyzed_at`) ne sont jamais écrasées, une valeur hors domaine devient `null` avec un avertissement, et un rapport sans bloc s'écrit quand même. `maturite_data` et `score_culture` **reprennent** les notes « Tech Maturity Score » et « Culture score » du corps du rapport, sur la même échelle 1-5.
**Contexte** : les colonnes du tableau de bord Obsidian restaient vides parce que la fiche était écrite en Markdown brut ; Bases n'interroge que le frontmatter.
**Alternatives considérées** : demander du JSON enveloppant le rapport (écarté : un long markdown dans une chaîne JSON, on a déjà perdu une réponse sur une virgule traînante) ; une note de culture sur 0-10 (écartée : le corps du rapport note déjà la culture sur 1-5, deux échelles pour une même grandeur rendent la note du frontmatter non rattachable à sa justification).
**Date** : 2026-10-21

### `refresh` versionne au lieu d'écraser, pour les trois artefacts annotés à la main
**Décision** : un run `--refresh` écrit `.analyse.vN.md`, `.lettre.vN.md` et `{Entreprise}.vN.md` plutôt que d'écraser. Les originaux gardent leurs annotations : `status`, `lettre_status`, `sent_at`, et les notes libres des fiches entité.
**Contexte** : `refresh` contournait le cache de lecture mais pas la garde d'écriture, donc le rapport d'entreprise fraîchement payé était jeté ; et `.lettre.md` était écrasée, y compris une lettre déjà marquée envoyée.
**Alternatives considérées** : fusionner les frontmatters (écarté : illisible et irréversible) ; ne rien écrire sur refresh (écarté : le run a été payé).
**Date** : 2026-10-21

### La configuration et le CLI refusent ce qu'ils ne comprennent pas
**Décision** : `extra="forbid"` étendu à `VaultLayout`, `VaultPaths` et `PersonalDoc` ; `llm.temperatures` restreinte à `analysis`, `company`, `generation`, `outreach` ; le CLI rejette un drapeau inconnu, `--temperature` sans valeur ou non numérique, et `--serve` combiné aux drapeaux du mode analyse.
**Contexte** : une coquille comme `vault.paths.companie` démarrait sans broncher et la valeur était ignorée ; `--temperature` en dernier argument échouait sur « fichier introuvable : --temperature ».
**Alternatives considérées** : avertir sans échouer (écarté : un avertissement dans un log de 57 Ko n'est pas lu).
**Date** : 2026-10-21


### Le CV et les questions d'entretien sortent du contexte envoyé au modèle
**Décision** : `cv` et `questions` ne sont plus déclarés dans `vault.personal_docs`. Les quatre documents restants (`profil`, `experiences`, `pitch`, `personnalite`) forment un seul bloc cacheable.
**Contexte** : le CV répète les fiches d'expérience, il n'existe que pour produire le PDF ; `questions` est un carnet de préparation enrichi après chaque entretien, sans rôle dans l'analyse. Ensemble : 17 134 caractères payés à chaque appel, quatre appels par run.
**Alternatives considérées** : les garder avec `cache: false` (écarté : le cache réduit le prix, pas le bruit dans le contexte).
**Date** : 2026-10-22

### Le style des lettres vit dans le document `personnalite`, pas dans le prompt
**Décision** : `generation.md` garde le positionnement, les mots interdits, les garde-fous factuels, la structure et la grille de contrôle ; le style renvoie au document `personnalite`, déclaré source de vérité, et n'est plus recopié. L'exemple de lettre est supprimé.
**Contexte** : l'exemple enseignait quatre formulations que le prompt interdisait. Deux copies du style divergent ; le document vivant est celui que l'utilisateur corrige.
**Alternatives considérées** : garder un exemple corrigé (écarté : un exemple est imité plus fidèlement qu'une règle, y compris dans ses tics).
**Date** : 2026-10-22

### Du pipeline au dossier de candidature : direction arbitrée
**Décision** : le projet évolue vers un dossier de candidature à identifiant stable, piloté depuis Obsidian (Bases pour le suivi, QuickAdd pour les actions), où le modèle recommande et l'utilisateur décide. La fiche entreprise sert la lettre et l'outreach ; son injection dans l'analyse de l'offre sera décidée par une mesure sur les 22 fiches existantes. Le premier lot traite l'angle mort (générer contre l'avis du modèle) sur le format actuel. Détail, ordre des lots et invariants : `docs/proposition-structure.md`.
**Contexte** : le lot d'octobre montre une porte ouverte 1 fois sur 25, six divergences entre le modèle et l'utilisateur, et une analyse entreprise qui prend 64 % du run sans être lue par aucun appel.
**Alternatives considérées** : reporter l'analyse entreprise à la génération (écarté : prive la lettre du contexte) ; séparer lettre et suivi dans deux notes (écarté par l'utilisateur : la vue d'ensemble et la cohérence entre documents priment) ; seuil élevé calibré pour la génération automatique (écarté : variance mesurée trop forte, enjeu faible).
**Date** : 2026-11-23

### Le plugin persiste par signature AMO unlisted
**Décision** : l'extension est signée en canal `unlisted` via `plugin/sign.sh` et installée depuis le `.xpi`. Le manifeste déclare `data_collection_permissions: {required: ["none"]}` : le contenu de page ne part que vers le backend local de l'utilisateur.
**Contexte** : un module chargé depuis `about:debugging` disparaît à chaque redémarrage, et Firefox stable refuse un `.xpi` non signé.
**Alternatives considérées** : Firefox Developer Edition avec `xpinstall.signatures.required=false` (écarté : changer de navigateur pour un outil).
**Date** : 2026-11-23

### Lot 1 : le JSON d'analyse embarque le texte de l'offre
**Décision** : `PersistedAnalysis` contient `offer_content`.
**Contexte** : `.offre.md` est éditable dans Obsidian et peut être reformaté par le Linter, ce n'est donc pas une source fiable pour la machine.
**Alternatives considérées** : relire le corps de `.offre.md` (écarté pour la raison ci-dessus).
**Coût** : jusqu'à 50 ko dupliqués par analyse.
**Date** : 2026-11-24

### Lot 1 : la fiche entreprise va dans le message user des générateurs
**Décision** : la fiche est ajoutée sous une section `## Fiche entreprise` du message user, jamais dans le prompt système. Sans fiche, le message reste identique à l'octet près.
**Contexte** : le préfixe système est partagé et mis en cache entre la lettre et l'outreach ; y placer la fiche casserait ce cache.
**Date** : 2026-11-24

### Lot 1 : `POST /generate` reçoit le slug dans le corps
**Décision** : corps strict `{"slug": ...}` ; le confinement au vault est assuré par `ensure_within` dans `read_analysis`.
**Contexte** : le slug contient des espaces et des accents, ce qui se prête mal à un segment d'URL. L'endpoint est provisoire : il sera remplacé par `/applications/{application_id}/documents` au lot 5.
**Date** : 2026-11-24

### Les générations à la demande sortent des agrégats d'analyse
**Décision** : le journal porte `action`, et `runs_report.py` compte à part les lignes `generate`. Une ligne sans `action` est une analyse.
**Contexte** : ces lignes n'ont ni scores ni étapes d'analyse ; les mêler aux analyses fausserait la mesure de la porte.
**Date** : 2026-11-24

### Lot 2 : la fiche entreprise n'entre pas dans l'analyse
**Décision** : la fiche reste un contexte de génération (lettre, outreach) et de préparation d'entretien. L'analyse de l'offre ne la reçoit pas, et l'extraction légère garde son seul rôle de garde hors-offre.
**Contexte** : sur 23 offres, la fiche fait basculer 7 décisions, dont 6 de NO-GO vers GO, deux qui contredisent le verdict humain du carnet. Les GO se justifient par « candidater pour tester » malgré une chance sous le seuil, et la note moyenne monte de 2,0. Le gain d'explication (Keyrus) ne change pas la décision. Le critère 1 n'est pas tenu.
**Alternatives considérées** : adopter l'injection (écartée : elle dégrade la porte) ; ajouter une passe pour séparer le bruit de la fiche du signal (écartée : coût et complexité sans gain démontré).
**Date** : 2026-11-25

### Garde hors-offre : appel court avant l'analyse
**Décision** : un appel LLM court lit les 6000 premiers caractères de la page, sans documents personnels, avec le modèle `default` par défaut (clé `llm.models.extraction`), et renvoie si la page est une offre. Sinon le run s'arrête au statut `not_an_offer`.
**Contexte** : le cas Tekkit (un article de veille analysé comme une offre, avec recherche entreprise et génération) coûtait un run complet pour rien.
**Alternatives considérées** : réutiliser le modèle d'analyse (écarté : plus cher pour une tâche de tri) ; laisser le modèle d'analyse noter 1/1/1/1 comme en octobre (écarté : l'analyse, la recherche entreprise et la génération se déclenchent quand même).
**Date** : 2026-11-25
