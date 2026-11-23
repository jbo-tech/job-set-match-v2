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
| D6 | Choix non tracé (mineur) | `CompanyAnalyzer` utilise `temperatures.get("analysis", 0.2)`. La clé `company` est désormais **admise** par le validateur de config, mais aucun code ne la lit : la déclarer serait sans effet, en silence. | [`app/pipeline.py:85`](../app/pipeline.py), `app/config.py` (`_TEMPERATURE_KEYS`) | Lire la clé `company`, ou la retirer des clés admises ? |
| D7 | Dette cosmétique | Import mal rangé : `from app.models import OutreachResult` (ligne 24) isolé au milieu des imports `services`, au lieu du groupe `app.models` ligne 19. `ruff` ne le signale pas (pas de règle isort activée). | `app/pipeline.py:19,24` | Regrouper, ou activer la règle isort qui l'aurait vu ? |
| Dette | **Rien ne vérifie que le style est appliqué** | Depuis le 2026-10-22 le prompt de lettre renvoie au document `personnalite` et interdit une liste de mots (« reconversion », « double expertise », « créateur de ponts »…). Aucun code ne le contrôle : le check verbatim ne regarde que la couverture de mots-clés de l'offre. Une liste d'interdits est pourtant mécaniquement vérifiable. | `app/utils/verbatim.py`, `05_Resources/Prompts/generation.md` | Ajouter un check « mots interdits » sur la lettre, ou assumer la relecture à la main ? |
| Dette | **Les prompts du vault sont à la merci du formateur** | Le plugin Obsidian Linter (`lintOnFileChange: true`) a réécrit les quatre prompts quelques minutes après leur export : listes ordonnées renumérotées (`2.`/`3.` → `1.`), indentations converties. Mitigé par `foldersToIgnore` + les empreintes du journal, **pas supprimé** : toute autre réécriture du vault reste possible. | `.obsidian/plugins/obsidian-linter/data.json`, `prompt_version` dans `runs.jsonl` | Vérifier l'empreinte après chaque déplacement de fichier dans le vault. |
| D10 | Décision non appliquée | **Le rapport entreprise ne sert aucun appel.** Décision du 2026-11-23 : il doit nourrir la lettre et l'outreach. Aujourd'hui il ne part que vers `ObsidianWriter.write()` ; `CoverLetterGenerator` et `OutreachGenerator` ne reçoivent que `(analysis, offer_content)`. | [`app/pipeline.py`](../app/pipeline.py) (`_generate_all`), `app/services/cover_letter.py`, `app/services/outreach_generator.py` | Lot 1 de [proposition-structure.md](./proposition-structure.md). |
| D11 | Décision non appliquée | **Aucun chemin pour générer contre l'avis du modèle.** La direction du 2026-11-23 veut une génération à la demande depuis le JSON d'analyse ; le code ne génère que si la porte passe, et `AnalysisResult` n'est persisté qu'en Markdown, donc une génération après coup impose de rappeler `OfferAnalyzer`. | `app/pipeline.py` (`_should_generate_letter`), `app/services/obsidian_writer.py` | Lot 1 de [proposition-structure.md](./proposition-structure.md). |
| Dette | 16 fiches entité sans les champs du modèle | La reprise du 2026-10-21 a donné un frontmatter aux fiches existantes, mais `secteur`, `taille`, `maturite_data` et `score_culture` ne viennent que d'une analyse. Les colonnes du tableau de bord restent vides pour les entreprises déjà analysées. | `02_Companies/*.md` | Les laisser, ou payer un `--refresh` par entreprise ? |
| Dette | Les versions `.vN.md` ne sont jamais relues | `refresh` écrit `.analyse.vN.md`, `.lettre.vN.md` et `{Entreprise}.vN.md`, mais le pipeline ne lit que le fichier de base, et le lien Obsidian de `.offre.md` pointe sur la fiche entité d'origine. L'historique s'accumule sans être exploité. | `app/services/obsidian_writer.py` | Convention de lecture des versions, ou purge ? |
| Dette | La lettre est écrasée hors `refresh` | `_write_lettre_md` ne versionne que sur `refresh`. Deux URL distinctes qui produisent le même slug (même entreprise, même intitulé, même jour) écraseraient la lettre. En pratique la dédup par URL l'intercepte avant. | `app/services/obsidian_writer.py` | Versionner inconditionnellement si le fichier existe ? |
| Dette | Boucle entreprise saturée à chaque run | Mesuré sur le lot d'octobre : cinq itérations et synthèse forcée **23/23**, 280 recherches Brave, 64 % du temps médian d'un run (75,5 s sur 118,0 s). Le cache entité ramène un run à 38,8 s. La fiche réutilisée garde aussi le titre du poste de la première offre qui l'a produite. | `app/services/company_analyzer.py` (`MAX_TOOL_ITERATIONS`), `app/services/obsidian_writer.py` (`_write_company_md`) | Lot 4 de [proposition-structure.md](./proposition-structure.md) : fiche factuelle et réutilisable. |
| Dette | **Une page qui n'est pas une offre suit toute la chaîne** | Le modèle la reconnaît (note 1/10) mais rien n'arrête la suite : PDF, recherche entreprise, fiche créée, fichier dans `03_Applications` (94 s, 0,018 $ sur l'article Tekkit). | `app/pipeline.py` | Lot 4 : champ `est_une_offre` ou extraction légère. |
| Dette | La porte ne s'ouvre presque jamais | Le prompt d'analyse écrit « under 7.1, it is no realistic » ; sur le lot, chance médiane 3,50, maximum 5,80 : **1 lettre pour 25 analyses**. | `05_Resources/Prompts/analysis.md` | Ajustement des prompts en cours (lot 0). |
| Dette | `ruff format` jamais passé | Le dépôt n'est pas formaté : `ruff format` réécrirait 23 fichiers. `ruff check` est propre, c'est le formatage qui n'a jamais été appliqué. | tout `app/` et `tests/` | Passer le formateur en un commit dédié, **hors** période de mesure (le diff noierait tout le reste). |
| Dette | Journal non borné | `runs.jsonl` grossit indéfiniment (une ligne par analyse). `jobsetmatch.log` a un `RotatingFileHandler` (5 Mo × 3), pas le journal de run. | `app/utils/run_log.py` | Sans objet à court terme ; à revoir si le volume monte. |
| Dette | Chemins réels encore peu exercés | Le style délégué au document `personnalite` n'est exercé que sur **une** lettre (contrat tenu). La lecture de cache lettre→outreach sur une route openrouter n'a pas été vérifiée. La survie du plugin signé au redémarrage de Firefox reste à constater. L'offre de plus de 50 000 caractères (cas #9) n'est pas couverte. Étapes : [test-protocol.md](./test-protocol.md). | [`docs/test-protocol.md`](./test-protocol.md) | Au prochain lot. |
| Dette | Le `.xpi` embarque l'image source de l'icône | `icons/icon-source.jpg` (267 Ko) fait 84 % du paquet signé ; le manifeste ne l'utilise pas. | `plugin/sign.sh` (`--ignore-files`) | L'exclure à la prochaine signature. |

**D9 est tranché — ce n'est plus un drift.** La porte de génération ne
discrimine pas : la même offre a donné `decision: true` (`chance` 6,5) puis
`decision: false` (`chance` 5,8) à 32 minutes d'écart, même modèle, même
`prompt_version`, contenu à 0,5 % près. Elle échantillonne du bruit autour d'un
seuil, ce qui n'est pas une raison de la supprimer — elle écarte le hors-sujet
franc — mais interdit de lui faire arbitrer la zone limite. Conséquence tenue
dans le protocole : **choisir les offres du lot loin du seuil**. Détail et
chiffres : [test-protocol.md](./test-protocol.md).

**Corrigé ou prouvé depuis la passe précédente** (stamp `34cab2f`) : le lot de
référence a exercé pour la première fois le fallback fetch serveur, le cache
entité et une page qui n'est pas une offre ; le contrat de sortie du prompt
`company` est tenu (les 23 fiches du lot portent les quatre champs du modèle) ;
le coût n'est plus double-facturé (run médian 0,028 $ contre 0,085 $). Le plugin
distingue trois échecs d'injection (onglet en veille, page en chargement, page
protégée) et relance une fois avant de déclarer le service de fond injoignable ;
il déclare `data_collection_permissions` et a été **signé** en 0.1.2. D1–D5, D8
et D9 restent résolus ; D10 et D11 sont nouveaux, et ce sont les deux premières
tâches de la restructuration.

**Docs en place** — les quatre fichiers de `docs/` gagnent leur place :
- `architecture.md` (carte) et ce référentiel : **possédés** par `/document`,
  régénérés en place, stamp `19653a4`.
- `proposition-structure.md` : **complémentaire**, cycle de vie distinct. C'est
  un plan arbitré, pas une description du code ; il doit se replier dans
  `.claude/context/decisions.md` lot par lot, puis disparaître. Seule référence
  sur la restructuration : ne pas en recopier le contenu ici.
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
verrouillé par test), `needs_fetch: bool`, `refresh: bool`,
`origin: "plugin"|"cli"` (défaut `plugin` — l'origine du contenu est **déclarée**,
plus devinée de l'absence de fetch ; c'est elle qui donne `content_source`).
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
- Le chemin du fichier est développé (`~` compris) puis résolu ; « fichier
  introuvable » affiche le chemin **saisi et résolu**. Répertoire ou fichier
  illisible → une ligne sur stderr et code 1 (pas de trace d'exception).
- **Les arguments inconnus sont refusés** : tout argument commençant par `-` qui
  n'est pas un drapeau connu, `--temperature` sans valeur ou non numérique, et
  `--serve` mêlé aux drapeaux du mode analyse sortent en erreur avec l'usage.
- Le mode CLI ferme Playwright dans un `finally` : sans cela, le navigateur était
  détruit après la fermeture de la boucle (`RuntimeError: Event loop is closed`).
- Les runs CLI portent `origin="cli"`, donc `content_source: cli` dans le journal.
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
`content_source`. La boucle entreprise distingue **recherches sans résultat** et
**recherches en erreur** (un quota Brave épuisé ne se lit plus comme un manque de
couverture). Chaque bloc de version affiche aussi les `generation_prompt_version` et les
`docs_version` distinctes : sans elles, deux lettres produites par deux prompts
différents — ou deux analyses nourries par deux versions des documents personnels
— seraient indiscernables. **Un bloc qui montre deux `docs_version` est un lot
dont les lignes ne sont pas comparables.** Les cas de couverture (`case`) sont listés séparément,
hors agrégats. Dès que le lot porte plus d'une `prompt_version`, coût, scores et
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
- ⚠ debt (ex-D9, tranché) : `_should_generate_letter(result, threshold)` renvoie
  `sa.decision` tel quel quand `threshold <= 0` — le cas par défaut. Mesuré : ce
  booléen bascule d'un run à l'autre sur une entrée identique, donc la porte
  échantillonne du bruit autour d'un seuil au lieu de séparer des offres. Elle
  écarte le hors-sujet franc, rien de plus.
- ⚠ debt D7 : `OutreachResult` importé à part (ligne 24), hors du groupe `app.models` (ligne 19).
- ⚠ drift D10 : `company_report` n'est passé qu'à `obsidian_writer.write()` ;
  `_generate_all(analysis, content)` ne le reçoit pas.
- ⚠ drift D11 : `run()` est le seul chemin vers les générateurs, et seulement
  derrière la porte ; aucune analyse n'est persistée sous forme relisible par
  la machine.

### Services (`app/services/`)

| Service | Méthode publique | Comportement / gotcha |
|---|---|---|
| `OfferAnalyzer` | `analyze(content, url) -> AnalysisResult` | Un appel LLM → JSON structuré. Lève `AnalysisError` si parsing/échec → **fait échouer le pipeline**. Contrôle `stop_reason == "max_tokens"` **avant** tout le reste : une réponse tronquée est nommée comme telle (jetons produits + réglage à relever) au lieu de se présenter en erreur de syntaxe JSON à une position arbitraire. |
| `CompanyAnalyzer` | `analyze(company_name, *, job_title="", job_location="", offer_url="") -> tuple[str \| None, dict]` | Boucle tool-use (`MAX_TOOL_ITERATIONS=5`) + Brave Search. Si la limite est atteinte, **appel final sans tools** pour forcer une synthèse (décision dédiée). Candidat n°1 au temps de run : jusqu'à 5 × (1 appel Brave + 1 appel LLM). Les trois paramètres nommés portent le contexte du poste visé dans la requête utilisateur (chacun optionnel, absent du message si vide) : sans eux, les requêtes Brave remplissaient le gabarit du prompt (effectifs, levées, SWOT) sans rapport avec le poste. Retourne **aussi** les stats de la boucle (itérations, requêtes, forçage, résultats vides), y compris en échec — un échec ayant consommé 5 itérations est précisément ce qu'on veut voir. |
| `CoverLetterGenerator` | `generate(analysis, offer_content) -> str` | Best-effort dans le pipeline. `max_tokens=llm.max_tokens` (16384). |
| `OutreachGenerator` | `generate(analysis, offer_content) -> OutreachResult` | Accroche LinkedIn + email + suggestions CV. `max_tokens=llm.max_tokens_outreach` (4096, clé config dédiée). **Limite assumée** : le CV n'est plus injecté depuis le 2026-10-22, donc `suggestions_cv` raisonne sur `profil` et `experiences` — le prompt le dit et demande du contenu à mettre en avant, pas la retouche d'un document que le modèle ne voit pas. |
| `ContentFetcher` | `fetch_clean_text(url) -> str \| None` ; `capture_pdf(url) -> bytes \| None` | Anti-SSRF : `_validate_url` par **saut** (httpx `follow_redirects=False`, `MAX_REDIRECTS=5`) ; Playwright filtré par `_guard_route`. Limite DNS rebinding assumée. Browser Playwright lazy + persistant ; honore `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` (Chromium système) si défini. `capture_pdf` attend `load` (pas `networkidle`, jamais atteint sur une page à chargement continu) puis un court délai de stabilisation (`PDF_STABILIZATION_DELAY_MS`) ; si la navigation expire quand même, le PDF est tenté malgré tout plutôt que de renvoyer `None`. |
| `DocumentLoader` | `load() -> dict[str,str]` ; `build_system_blocks(instruction)` ; `build_system_text(instruction)` ; `fingerprint() -> str` | Charge les docs perso du vault (glob) ; honore le flag `cache` par doc. **Le cache est validé à chaque appel** par signature (chemin, mtime, taille), globs réévalués : éditer le document de personnalité prend effet au run suivant, sans redémarrage. `fingerprint()` hache les couples (clé, contenu) non vides dans l'ordre de `personal_docs` : c'est l'empreinte du texte envoyé, pas celle des fichiers, donc un `touch` ne la change pas et un fichier vide pèse comme un fichier absent. Coût : un `stat()` par fichier déclaré et par appel. **Ordre des blocs : docs cacheables (breakpoint), docs non cacheables, puis l'instruction du service — en dernier.** L'instruction diffère par service ; devant les documents, elle rompait le préfixe commun et chaque service payait sa propre écriture de cache (0,30 $ sur un run de 0,39 $, mesuré). Limite : le préfixe couvre outils + système, donc l'étape entreprise (qui a des outils) ne partage pas avec lettre/outreach. |
| `ObsidianWriter` | `write(..., analysis_meta=None, refresh=False) -> Path` (le **fichier `.analyse.md`** écrit, pas le dossier — c'est lui qui porte le `status` humain, donc la jointure run ↔ vérité terrain) ; `company_exists` ; `url_already_analyzed` | Slug `Entreprise - Poste - Date` ; suffixe hash si `unknown`. `ensure_within` garde-fou path traversal. `analysis_meta` (optionnel) → écrit `prompt_version`/`model`/`temperature`/`cost_usd` au frontmatter `.analyse.md` (attribution, cf. ci-dessous). **Fiche entité** : frontmatter `type`/`nom`/`slug`/`analyzed_at` écrit par le code, plus quatre champs lus dans le bloc d'ouverture du rapport du modèle sous **liste blanche** (`secteur`, `taille`, `maturite_data`, `score_culture`) — toute autre clé est ignorée avec un avertissement, les clés du code ne sont jamais écrasées, une valeur hors domaine devient `null`, et un rapport sans bloc s'écrit quand même (l'étape est best-effort : la perdre sur un problème de forme serait pire que perdre quatre colonnes). **`refresh`** : analyse, lettre et fiche entité sont écrites en `.vN.md`, les originaux gardant leurs annotations (`status`, `lettre_status`, `sent_at`, notes libres). |
| `BraveSearch` | (outil du CompanyAnalyzer) | Client REST httpx ; `BraveSearchError`. Désactivé si `BRAVE_API_KEY` vide. Émissions espacées d'au moins `MIN_INTERVAL_S` (**1,5 s**) : le seuil réel mesuré est juste au-dessus de 1,16 s (1,159 s a pris un 429, 1,185 s et 1,23 s sont passés). **Une seule reprise, sur 429 uniquement**, au créneau suivant du limiteur. Le verrou est créé à la première utilisation et recréé si la boucle change — un `asyncio.Lock` de module se lie au premier event loop. Prouvé : 20 recherches, zéro 429. |
| `PromptLoader` | `load(key) -> str` | **Source de vérité : le fichier du vault** déclaré dans `vault.prompts`. Le fichier est relu dès que sa signature (chemin, mtime, taille) change, donc une édition prend effet sans redémarrage. Une clé **déclarée** dont le fichier est absent, illisible ou vide après nettoyage lève `PromptError` — jamais de repli silencieux, qui ferait tourner le run avec un prompt que l'utilisateur croit avoir remplacé. Une clé **non déclarée** prend la constante de `app/prompts/` (la graine), avec un log qui le dit. Nettoyage appliqué au fichier : frontmatter, premier titre, clôture de code englobante. Les graines de `generation` et `outreach` sont maintenues **au caractère près** sur le texte nettoyé du vault : un run sur la graine et un run sur le vault portent alors la même empreinte, donc restent comparables dans le journal. |

### Couche mesure (`app/utils/run_log.py`, `app/utils/verbatim.py`)

**`RunRecorder(url, *, path=None)`** — une instance **par run** (l'objet `Pipeline`
est partagé entre requêtes, les mesures non).

| Méthode | Effet |
|---|---|
| `set(**fields)` | Ajoute des champs à la ligne du run. |
| `stage(name)` | Context manager synchrone ; enregistre la durée **même si le bloc lève** (l'étape qui a échoué est justement celle dont on veut la durée). |
| `timed(name, coro)` | Variante pour une coroutine passée à `asyncio.gather`. |
| `write()` | Écrit la ligne JSONL, ajoute `durations_s.total`. **Ne lève jamais** : sérialisation défensive (`default=str`) et `except Exception` loggé en warning. Elle est appelée dans le `finally` de `Pipeline.run` : une exception y transformerait une analyse réussie, vault écrit, en erreur 500. |

Destination : `DEFAULT_RUN_LOG` = `runs.jsonl` à la racine du repo (git-ignoré).
Surchargeable par le paramètre `path` — les tests s'appuient sur un fixture
`autouse` dans `tests/conftest.py` qui repointe `DEFAULT_RUN_LOG` vers `tmp_path`.

Champs de la ligne : `ts`, `url`, `status`, `error`, `refresh`, `prompt_version`,
`generation_prompt_version`, `docs_version` (empreinte du **contenu** des documents
personnels réellement envoyés — un `touch` ou une réécriture sans changement de
caractère ne la bouge pas, une édition oui, dès le run suivant), `model`,
`temperature`, `content_chars_in`,
`content_chars_used`, `content_source` (`plugin|cli|fetch`), `analysis_cost_usd`,
`run_cost_usd`, `company_name`, `position`, `vault_path` (le fichier
`.analyse.md`, pas le dossier), `company_step` (`cached|ok|failed`),
`company_iterations`, `company_searches` (les requêtes Brave en clair),
`company_forced_final`, `company_empty_results`, `company_search_errors`,
`pdf_captured`, `letter_generated`, `outreach_generated`, `letter_error` /
`outreach_error` (la cause, tronquée à 300 caractères, présentes seulement en
échec), `gate_passed`, `scores`, `verbatim`, `durations_s`.

Les deux empreintes de prompt sont recalculées **à chaque run** à partir du texte
réellement envoyé (`_refresh_prompts`), pas lues au démarrage : une édition de
prompt dans le vault est donc attribuable, et une réécriture par un formateur
est détectable.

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

- `create_llm_client(model_id, api_keys, providers=None) -> LLMClient` : route par **préfixe**
  (`_PROVIDER_REGISTRY`). `claude-*` → `AnthropicLLMClient` ; `gpt-/o1-/o3-/o4-/chatgpt-`,
  `mistral`, `deepseek`, `groq/`, `gemini` → `OpenAILLMClient` (base_url adaptée ;
  `groq/` strippé). Clé API manquante → `ValueError` au démarrage.
- `LLMClient` (Protocol) : `complete(...)`, `complete_with_tools(...)`,
  `format_assistant_message`, `format_tool_results`. Les deux derniers encapsulent
  les formats tool-use divergents Anthropic (content blocks) vs OpenAI
  (function calling) — décision « format_* sur le Protocol, pas dans les services ».
- `system_blocks` (cache_control Anthropic) : utilisés par le client Anthropic,
  aplatis en texte système par les autres.
- `stop_reason` est à trois valeurs, provider-agnostiques : `tool_use`,
  `max_tokens` (sortie coupée par la limite) et `end_turn`. Côté OpenAI il vient
  de `finish_reason == "length"`.
- **`Usage` normalise la sémantique, pas seulement les noms.** `input_tokens` ne
  porte que l'entrée **non** mise en cache. Chez Anthropic c'est déjà le cas ;
  chez OpenAI `prompt_tokens` inclut le cache, donc l'adaptateur soustrait
  `prompt_tokens_details.cached_tokens`. Sans cette soustraction, le calcul de
  coût facturait les jetons en cache une fois au tarif plein **puis** une fois au
  tarif cache — sur un run réel, 23 552 des 27 472 jetons d'entrée étaient
  concernés. Cf. anti-pattern « deux fournisseurs, une seule forme ».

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
| `vault` | `vault_root`, `paths`, `personal_docs`, `prompts` | Racine vault, dossiers (`applications`, `companies`), docs perso (cacheables — **tout ce qui est déclaré ici part à chaque appel** : le CV et les questions d'entretien ont été retirés le 2026-10-22, soit 17 134 caractères et ~4 300 jetons de moins par appel, quatre appels par run), et **fichiers de prompts** : une clé par prompt, chemin relatif au vault (`05_Resources/Prompts/analysis.md`…). Clé déclarée sans fichier → le run échoue ; clé absente → constante Python. `extra="forbid"` sur les trois modèles de cette section : une coquille comme `companie` est refusée au démarrage au lieu d'être ignorée. |
| `llm` | `models.{default,analysis,company,generation,outreach}` | Modèle par service ; vide → `default`. Préfixe → provider. |
| `llm` | `providers.<nom>.{base_url,api_key_env}` | Provider compatible OpenAI déclaré (passerelle, serveur local) ; un modèle s'y rattache par le préfixe `<nom>/`. Déclaré > registre intégré. `api_key_env` nomme la variable, ne porte pas la clé. |
| `llm` | `temperatures.{analysis,company,generation,outreach}` | Température par tâche ; toute autre clé est **refusée** au chargement (le message nomme la clé fautive et liste les admises). ⚠ D6 : `company` est admise mais n'est lue par aucun code — l'étape entreprise réutilise `analysis`. |
| `llm` | `max_tokens` | **16384** par défaut (offre/entreprise/lettre). Relevé depuis 8192 : une analyse d'offre verbeuse rendait un JSON coupé en plein milieu, et la synthèse entreprise pressait contre le plafond (7695, 8075, puis exactement 8192). Le plafond était le nôtre, pas celui du modèle. |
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

- **A/B** : ré-analyser une offre après avoir édité le prompt **dans le vault**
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
- `service_worker.js` : injecte `extract.js` dans l'onglet actif, puis
  `POST {backendUrl}/analyze` avec `X-Auth-Token`. Default
  `http://127.0.0.1:8000`, timeout 120 s. Token relu **sans mutation**. Propage
  `refresh` reçu du popup dans le payload. Avant l'injection, il refuse un
  onglet mis en veille par Firefox (`tab.discarded`) ou encore en chargement,
  avec un message qui dit quoi faire ; un échec d'injection est journalisé avec
  la cause brute du navigateur (`console.warn`).
- `popup.js` : config `backendUrl` + `authToken` dans `storage.local`. Token
  **non-ASCII rejeté** à la saisie. Backend **loopback-only** : `isLoopbackUrl`
  rejette à l'enregistrement tout host ≠ `127.0.0.1` (le port reste libre).
  Sur statut `deduplicated`, bouton **« Ré-analyser quand même »** → renvoie
  `refresh:true` (force le bypass anti-doublon backend). Si le service de fond
  ne répond pas (« Receiving end does not exist »), une seule relance à 200 ms
  avant tout POST, puis un message qui renvoie à `about:debugging`.
- `sign.sh` : signe l'extension en **unlisted** via `web-ext` (identifiants AMO
  dans `WEB_EXT_API_KEY`/`WEB_EXT_API_SECRET`, lus depuis l'env, jamais en argv).
  Exclut `sign.sh` du paquet (`--ignore-files`). Le manifeste déclare
  `data_collection_permissions: {required: ["none"]}` : le contenu de page ne
  part que vers le backend local. `web-ext lint` : 0 erreur, 0 avertissement en
  0.1.2, version signée le 2026-11-23.
  ⚠ Chaque signature exige une `version` unique dans `manifest.json`.
  ⚠ debt : `icons/icon-source.jpg` part encore dans le paquet.

**Gotcha** : la validation loopback est côté UI ; la vraie barrière technique
reste `host_permissions` du manifeste. Modifier l'un sans l'autre crée une config
qui échoue silencieusement.
