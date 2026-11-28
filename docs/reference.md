# Référentiel — Job Set & Match V2

> Ce que le code fait réellement (surface publique), et les **écarts** avec
> l'intention enregistrée (`.claude/context/decisions.md`). Carte pédagogique :
> [architecture.md](./architecture.md). Install/usage : [README](../README.md).
> Protocole de vérification manuelle et baseline : [test-protocol.md](./test-protocol.md).
> Généré depuis le commit `3ef14ab` (2026-11-25).

## Drift — à arbitrer

Écarts entre intention enregistrée (`decisions.md`, [proposition-structure.md](./proposition-structure.md))
et code/docs, + dette portée par le code aujourd'hui. Liste = ta to-do d'arbitrage.
Chaque ligne renvoie à l'endroit annoté plus bas (`⚠ drift` / `⚠ debt`) quand il existe.

**Décisions non appliquées (planifiées, pas oubliées)**

| # | Quoi | Où regarder | Question |
|---|---|---|---|
| D12 | La fiche entreprise n'a pas la forme arbitrée (§5.3 : `02_Companies/{slug}/Entreprise.md` + `revisions/`). Le code écrit `02_Companies/{Entreprise}.md` à plat ; `company_revision_id` n'est qu'une empreinte du texte, aucune révision n'est stockée. La fiche réutilisée garde aussi le titre du poste de la première offre qui l'a produite. | [`obsidian_writer._write_company_md`](#dossier-de-candidature-et-écriture-vault), `app/utils/ids.py` | Lot 4 de [proposition-structure.md](./proposition-structure.md) : à faire avant qu'une fiche mise à jour ne fasse dériver des analyses déjà écrites ? |
| D13 | Les endpoints par candidature (§10 : `/applications/{id}/documents`, `reanalysis`, `company-analysis`, `normalize`) n'existent pas. `POST /generate` (par slug) est un provisoire déclaré, et il n'y a ni `reanalyze`, ni `normalize`, ni actualisation entreprise en CLI. | [`app/main.py`](#points-dentrée-http-appmainpy), decisions.md « `POST /generate` reçoit le slug » | Lot 5. Rien à arbitrer avant, sauf si `/generate` doit rester plus longtemps que prévu. |

**Code divergent (du code vers l'intention, ou l'inverse)**

| # | Quoi | Où regarder | Question |
|---|---|---|---|
| D14 | `context_outdated` n'est jamais remis à `false`. `generate` le passe à `true` quand la fiche a changé depuis l'analyse ; une réanalyse met à jour `company_revision_id` mais pas ce drapeau (§5.3 : « la réanalyse utilise la nouvelle fiche »). Lu dans le code, jamais constaté sur un run. | [`obsidian_writer.write_application`](#dossier-de-candidature-et-écriture-vault) (`projections`), `write_generated_documents` | Remettre à `false` à la réanalyse, ou le laisser à l'utilisateur ? |
| D15 | `vault.prompts` est un `dict[str, str]` libre : une coquille (`analyse` pour `analysis`) est acceptée en silence et la clé n'est jamais lue, donc la graine du dépôt tourne à la place du fichier que l'on croit actif. Contredit la décision « La configuration et le CLI refusent ce qu'ils ne comprennent pas ». | [`app/vault_layout.py:48`](../app/vault_layout.py) | Valider les clés contre les cinq prompts connus ? |
| D16 | Le défaut de `vault.paths.applications` dans le code est `04_Applications` ; `config.example.yaml`, CLAUDE.md, la proposition et le filtre de `Suivi.base` disent `03_Applications`. Une config sans `paths` écrit donc ailleurs que ce que la Base lit. | [`app/vault_layout.py:36`](../app/vault_layout.py), `config.example.yaml:9` | Aligner le défaut sur `03_Applications` ? (`tests/conftest.py` fixe `04_Applications`.) |
| D17 | Deux décisions de `decisions.md` décrivent un état dépassé sans être annotées comme telles : « Prompts dans le repo, vault comme override optionnel » (2026-05-24, remplacée par « Les prompts vivent dans le vault », 2026-10-21) et « Outreach en parallèle avec la lettre » (`asyncio.gather` ; le code est séquentiel, pour le cache de prompt). | `.claude/context/decisions.md` (lignes 143 et 155) | Les marquer « remplacée par … » ? |
| D18 | `proposition-structure.md` §12 « Point ouvert : capture PDF » dit « Aucune décision prise » et l'arbitrage du 2026-11-25 « reste à vérifier si des sites peuvent la bloquer ». Le code la livre (voir [Capture PDF depuis l'onglet](#capture-pdf-depuis-longlet--surface-de-sécurité)) mais rien ne la prouve sur un run réel. | `docs/proposition-structure.md` §12, [`content_fetcher.py`](../app/services/content_fetcher.py) | Fermer le point ouvert une fois le test manuel passé ([test-protocol.md](./test-protocol.md), chemin « PDF capturé depuis l'onglet »). |
| D19 | Un `refresh` sur une offre indexée à plat (ancien format) crée un **second** dossier à côté des fichiers à plat, sans avertissement : l'index d'URL pointe ensuite sur le dossier, les anciens fichiers restent. Constaté en rejouant la séquence sur un vault temporaire. | [`write_application`](#dossier-de-candidature-et-écriture-vault) (`known_slug`) | Refuser le `refresh` d'une offre à plat tant qu'elle n'est pas normalisée (lot 6), ou l'assumer ? |

**Choix non tracés**

| # | Quoi | Où regarder | Question |
|---|---|---|---|
| D6 | `CompanyAnalyzer` utilise `temperatures.get("analysis", 0.2)`. La clé `company` est **admise** par le validateur de config, mais aucun code ne la lit : la déclarer serait sans effet, en silence. | [`app/pipeline.py:103`](../app/pipeline.py), `app/config.py` (`_TEMPERATURE_KEYS`) | Lire la clé `company`, ou la retirer des clés admises ? |
| D20 | La capture PDF depuis l'onglet n'a aucune entrée dans `decisions.md`, alors qu'elle ajoute une surface d'attaque (du HTML tiers rendu par un navigateur côté serveur) et une règle (jamais de repli sur l'URL quand `page_html` est fourni). | [`_make_html_guard`](../app/services/content_fetcher.py), `_render_pdf_from_html` | Consigner la décision et ses limites (voir plus bas). |
| D21 | Le lot 3 n'a aucune entrée dans `decisions.md` : structure du dossier, marqueurs de section `jsm:section`, règle d'archivage (section éditée ou dossier envoyé), `ApplicationNote` strict. Seule la proposition les porte, et elle doit se replier. | `.claude/context/decisions.md`, `docs/proposition-structure.md` §5, §6, §9 | Replier le lot 3 dans `decisions.md`. |
| D22 | La garde hors-offre n'a **aucun contournement** : `refresh` ne la saute pas, une erreur de la garde fait échouer le run. C'est dit dans `status.md`, pas dans `decisions.md`. Un faux négatif de la garde (une vraie offre jugée « pas une offre ») bloque l'utilisateur. | [`app/pipeline.py`](../app/pipeline.py) (`OfferExtractionError`) | Garder le blocage, ou prévoir une case « c'est bien une offre » ? |
| D23 | `Analyse.md` garde dans son frontmatter `status: pending` et les notes (`score_*`), alors que le suivi vit dans `Candidature.md` (`status`, `decision_humaine`). Deux `status` de sens différents dans le même dossier. | `obsidian_writer._analyse_frontmatter` | Retirer `status` d'`Analyse.md` (ce que `runs_report.py` ne lit plus pour un dossier) ? |
| D24 | `scripts/measure_company_context.py` a rempli son office (lot 2, résultat négatif). Il importe `_FRONTMATTER_RE` depuis `obsidian_writer` (un nom privé) et fixe `prompt_version 3f2cb3b3` en défaut. | `scripts/measure_company_context.py` | Le garder comme outil de rejeu, ou le supprimer ? |

**Docs qui ne gagnent pas (ou plus) leur place**

| # | Doc | Verdict | Question |
|---|---|---|---|
| D25 | `docs/proposition-structure.md` | **Complémentaire, partiellement de l'histoire.** Son cycle de vie est distinct (plan arbitré, pas description du code) et les lots 4 à 7, §5.3, §7, §8, §10, §11 sont encore à faire. Mais les lots 0 à 3, la garde hors-offre et la mesure du lot 2 sont livrés : leurs sections (§12, arbitrages du 2026-11-23/24/25, §15) sont de l'historique. Elle le dit elle-même : « à replier dans `decisions.md` ». | Replier le lot 3 (D21) et la capture PDF dans `decisions.md`, puis élaguer §12 et les tables d'arbitrage. |
| D26 | `docs/test-protocol.md` | **À faire disparaître à terme** (volonté du propriétaire). Il portait, dans un dépôt public, des noms d'employeurs avec les opinions du propriétaire sur ses candidatures, des extraits de ses documents personnels et un chemin local de vault. **Le carnet de verdicts est désormais hors du dépôt** (dans le vault, rapproché du protocole par numéro de cas) ; le protocole ne garde que les colonnes à remplir et la méthode. | Il reste à purger l'historique git, où l'ancienne version du fichier reste lisible : option B décidée, exécutée à part par l'orchestrateur. Le protocole lui-même (commandes, état des chemins) est ce qui survivra. |

**Dette portée par le code**

| # | Quoi | Où regarder | Question |
|---|---|---|---|
| Dette | **Les générateurs ne reçoivent pas le même texte de fiche selon le chemin.** Dans `run()`, `company_context = company_report or read_company_report(...)` : une fiche **fraîche** part brute (bloc YAML d'ouverture compris), une fiche **du vault** part sans frontmatter. `generate` relit toujours le corps stocké. `company_revision_id`, lui, est calculé sur le corps stocké (correctif `967a467`). Deux lettres de la même offre peuvent donc différer par ce bloc seul. | [`app/pipeline.py:235`](../app/pipeline.py), `obsidian_writer.read_company_report` | Passer toujours par le corps stocké (écrire la fiche avant de générer) ? |
| Dette | **Les anciens dossiers à plat ne sont pas normalisés** (§11 de la proposition, lot 6). Ils restent hors de la Base Obsidian (`Suivi.base` filtre sur `type == "candidature"`) mais la dédup les voit encore (`_build_url_index` lit `*.offre.md`), et le chemin d'écriture à plat est conservé : `write()`, `write_documents()`, `read_analysis()`. `write()` n'a plus d'appelant en production (uniquement les tests). Les offres d'octobre n'ont ni dossier ni JSON. | `app/services/obsidian_writer.py` (`write`, `_write_lettre_md`), [D19](#drift--à-arbitrer) | Normaliser (lot 6), ou supprimer `write()` dès que `generate` n'en a plus besoin ? |
| Dette | **DNS rebinding non couvert** (limite assumée, décision « revalidation par saut » + docstring de `_validate_url`). Vaut aussi pour le chemin HTML de l'onglet, où le verdict est en plus **mémorisé par hôte** pour toute la capture. Le chemin « URL » (`_guard_route`) ne revalide que les **navigations**, pas les sous-ressources. | [`content_fetcher._validate_url`](../app/services/content_fetcher.py), `_guard_route`, `_make_html_guard` | Assumé : à revoir seulement si le backend sort de `127.0.0.1`. |
| Dette | Les chemins qui ne se vérifient qu'à la main : voir la liste en bas de ce fichier, [« Ce qui ne se vérifie qu'à la main »](#ce-qui-ne-se-vérifie-quà-la-main). | [test-protocol.md](./test-protocol.md) | Les passer un à un. |
| D7 | Import mal rangé : `from app.models import OutreachResult` (ligne 25) isolé au milieu des imports `services`, au lieu du groupe `app.models` ligne 20. `ruff` ne le signale pas (pas de règle isort activée). | `app/pipeline.py:20,25` | Regrouper, ou activer la règle isort qui l'aurait vu ? |
| Dette | **Rien ne vérifie que le style est appliqué.** Depuis le 2026-10-22 le prompt de lettre renvoie au document `personnalite` et interdit une liste de mots (« reconversion », « double expertise », « créateur de ponts »…). Aucun code ne le contrôle : le check verbatim ne regarde que la couverture de mots-clés de l'offre. Une liste d'interdits est pourtant mécaniquement vérifiable. | `app/utils/verbatim.py`, `05_Resources/Prompts/generation.md` | Ajouter un check « mots interdits » sur la lettre, ou assumer la relecture à la main ? |
| Dette | **Les prompts du vault sont à la merci du formateur.** Le plugin Obsidian Linter (`lintOnFileChange: true`) a réécrit les quatre prompts quelques minutes après leur export : listes ordonnées renumérotées (`2.`/`3.` → `1.`), indentations converties. Mitigé par `foldersToIgnore` + les empreintes du journal, **pas supprimé** : toute autre réécriture du vault reste possible. Le test Bases du 2026-11-25, Linter actif compris, a été confirmé par le propriétaire **sur une fixture** (voir test-protocol), pas sur un dossier écrit par le code. | `.obsidian/plugins/obsidian-linter/data.json`, `prompt_version` dans `runs.jsonl` | Vérifier l'empreinte après chaque déplacement de fichier dans le vault. |
| Dette | 16 fiches entité sans les champs du modèle. La reprise du 2026-10-21 a donné un frontmatter aux fiches existantes, mais `secteur`, `taille`, `maturite_data` et `score_culture` ne viennent que d'une analyse. Les colonnes du tableau de bord restent vides pour les entreprises déjà analysées. | `02_Companies/*.md` | Les laisser, ou payer un `--refresh` par entreprise ? |
| Dette | Les versions `.vN.md` de la **fiche entité** s'accumulent. `read_company_report` lit désormais la plus récente, mais `company_exists` et le lien Obsidian de l'offre pointent sur le fichier de base. Pour les analyses, le dossier archive sous `annexes/analyses/{analysis_id}.md` ; seules les offres à plat ont encore des `.analyse.vN.md`. | `app/services/obsidian_writer.py` (`read_company_report`, `_latest_version`) | Convention de lecture des versions de fiche, ou purge ? |
| Dette | Le PDF n'est jamais remplacé sur `refresh` : `if pdf_bytes and not paths.pdf.exists()`. Une capture ratée reste dans `annexes/Offre.pdf` tant qu'on ne la supprime pas à la main. | [`write_application`](#dossier-de-candidature-et-écriture-vault) | Remplacer si la nouvelle capture est plus grande, ou assumer ? |
| Dette | Boucle entreprise saturée à chaque run. Mesuré sur le lot d'octobre : cinq itérations et synthèse forcée **23/23**, 280 recherches Brave, 64 % du temps médian d'un run (75,5 s sur 118,0 s). Le cache entité ramène un run à 38,8 s. | `app/services/company_analyzer.py` (`MAX_TOOL_ITERATIONS`), `app/services/obsidian_writer.py` (`_write_company_md`) | Lot 4 de [proposition-structure.md](./proposition-structure.md) : fiche factuelle et réutilisable. |
| Dette | La porte ne s'ouvre presque jamais. Le prompt d'analyse écrit « under 7.1, it is no realistic » ; sur le lot, chance médiane 3,50, maximum 5,80 : **1 lettre pour 25 analyses**. Le bouton « Générer quand même » est le contournement humain ; le prompt reste à ajuster. | `05_Resources/Prompts/analysis.md`, `app/prompts/analysis.py:70` | Ajustement des prompts (lot 0), hors période de mesure. |
| Dette | Les champs `extraction_*` du journal ne sont pas agrégés : `runs_report.py` compte les `not_an_offer` mais n'affiche ni coût ni raison de la garde (la durée apparaît via `durations_s.extraction`). `status.md` dit que le rapport les compte à part, ce n'est vrai que du statut. | `scripts/runs_report.py` | Ajouter un bloc « garde » (taux hors-offre, coût), ou corriger `status.md` ? |
| Dette | `ruff format` jamais passé. Le dépôt n'est pas formaté : `ruff format --check` réécrirait 31 fichiers (23 à la passe précédente). `ruff check` est propre, c'est le formatage qui n'a jamais été appliqué. | tout `app/`, `scripts/` et `tests/` | Passer le formateur en un commit dédié, **hors** période de mesure (le diff noierait tout le reste). |
| Dette | Journal non borné. `runs.jsonl` grossit indéfiniment (une ligne par analyse ou génération). `jobsetmatch.log` a un `RotatingFileHandler` (5 Mo × 3), pas le journal de run. | `app/utils/run_log.py` | Sans objet à court terme ; à revoir si le volume monte. |
| Dette | Le `.xpi` embarque l'image source de l'icône. `icons/icon-source.jpg` (267 Ko) fait 84 % du paquet signé ; le manifeste ne l'utilise pas. | `plugin/sign.sh` (`--ignore-files`) | L'exclure à la prochaine signature (`0.1.6`, qui porte la capture depuis l'onglet, a été signée par le propriétaire le 2026-11-25 ; l'installation depuis le `.xpi` signé n'est pas encore exercée sur une offre réelle). |

**D9 est tranché — ce n'est plus un drift.** La porte de génération ne
discrimine pas : la même offre a donné `decision: true` (`chance` 6,5) puis
`decision: false` (`chance` 5,8) à 32 minutes d'écart, même modèle, même
`prompt_version`, contenu à 0,5 % près. Elle échantillonne du bruit autour d'un
seuil, ce qui n'est pas une raison de la supprimer — elle écarte le hors-sujet
franc — mais interdit de lui faire arbitrer la zone limite. Conséquence tenue
dans le protocole : **choisir les offres du lot loin du seuil**. Détail et
chiffres : [test-protocol.md](./test-protocol.md).

**Corrigé ou livré depuis la passe précédente** (stamp `19653a4`) :
- **D10 et D11 sont résolus** (lot 1) : la fiche entreprise nourrit la lettre et
  l'outreach (message user, cache préservé), et `POST /generate` / `generate "<slug>"`
  produisent les documents contre l'avis du modèle depuis le JSON d'analyse
  persisté. Prouvé par test ; aucun run réel encore pour les dossiers (voir la liste
  « à la main »).
- **La page qui n'est pas une offre** (ancienne dette, article Tekkit) est arrêtée
  par la garde `OfferExtractor` (`not_an_offer`) avant toute étape coûteuse.
- **Lot 2 conclu, résultat négatif** (2026-11-25) : injecter la fiche dans
  l'analyse fait basculer 7 décisions sur 23, dont deux contre l'utilisateur. La
  fiche reste un contexte de génération (decisions.md « Lot 2 »).
- **Lot 3 livré** : dossier de candidature à identifiants stables (`Candidature.md`
  strict, JSON d'analyse et de génération, archives), génération section par section.
- **Capture PDF depuis l'onglet** : câblée de bout en bout (D18, D20), pas encore
  exercée sur une vraie offre.

**Docs en place** — les quatre fichiers de `docs/` gagnent leur place, avec les
réserves de D25 et D26 :
- `architecture.md` (carte) et ce référentiel : **possédés** par `/document`,
  régénérés en place, stamp `3ef14ab`.
- `proposition-structure.md` : **complémentaire**, cycle de vie distinct. C'est
  un plan arbitré, pas une description du code ; il doit se replier dans
  `.claude/context/decisions.md` lot par lot, puis disparaître. Seule référence
  sur la restructuration : ne pas en recopier le contenu ici.
- `test-protocol.md` : **adopté comme protocole de vérification manuelle**.
  Régénéré par `/document`, qui y **reporte les verdicts écrits à la main** et relit
  `runs.jsonl`. Seul fichier dont l'état change sans que le code change. Destiné à
  disparaître (D26).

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
| `POST /analyze` | oui | `AnalyzeRequest` → `AnalyzeResponse` | Sérialisé par un `Semaphore(1)` : **une action à la fois**. Dédup URL en mémoire (fenêtre 30 s) avant le pipeline. |
| `POST /generate` | oui | `GenerateRequest` → `GenerateResponse` | Même auth, **même sémaphore** que `/analyze`. Aucun appel à `OfferAnalyzer` ni `CompanyAnalyzer`. Provisoire : remplacé au lot 5 (D13). |

`AnalyzeRequest` : `url: HttpUrl`, `title: str`, `content: str` (**max 50 000**,
verrouillé par test), `page_html: str | None` (**max 3 000 000**, HTML de l'onglet
pour rendre le PDF), `needs_fetch: bool`, `refresh: bool`, `force_generation: bool`
(produire lettre et outreach même si la porte du modèle est fermée),
`origin: "plugin"|"cli"` (défaut `plugin` — l'origine du contenu est **déclarée**,
plus devinée de l'absence de fetch ; c'est elle qui donne `content_source`).
`AnalyzeResponse` : `status` ∈ `success|deduplicated|not_an_offer|error`, + champs
synthèse (`company`, `position`, `decision`, `score_total`, `chance_rating`,
`cost_usd`, `vault_path`, `slug`, `application_id`, `letter_generated`,
`outreach_generated`, `error`). `vault_path` est désormais le fichier
**`Candidature.md`** du dossier ; `slug` et `application_id` sont renvoyés y compris
en `deduplicated` (vault), mais pas par la dédup en mémoire de `main.py`. Sur
`not_an_offer`, `error` porte la raison de la garde.

`GenerateRequest` (`extra="forbid"`) : `slug: str` (non vide), `documents`
(sous-ensemble de `letter`, `outreach` ; défaut les deux), `regenerate: bool`.
`GenerateResponse` : `status` ∈ `success|error`, `letter_generated`,
`outreach_generated`, `vault_path`, `cost_usd`, `error`, `application_id`, `kept`
(documents déjà présents, non régénérés), `warnings` (fiche entreprise changée,
échec d'un des deux documents).

**Gotcha** : `/stats` agrège la consommation depuis le démarrage du process ; le
coût d'une analyse isolée est calculé par diff dans `Pipeline.run` (`cost_before`).
`/stats` n'expose **aucune durée** — les latences vivent uniquement dans
`runs.jsonl` (voir « Journal de run »).

**Gotcha** : le plugin n'envoie que `{"slug"}` à `/generate` (`extra="forbid"` côté serveur). Il ne peut donc ni cibler
un document ni régénérer ; `documents` et `regenerate` ne servent qu'au CLI et aux
appels directs.

**Erreurs** : auth échouée → `401 {"error": "Unauthorized"}` (clé `error`, pas
`detail` — cohérent avec `AnalyzeResponse.error`, lu par le service worker du
plugin ; testé dans `tests/test_auth.py`). Les `OPTIONS` (préflight CORS) et les
`PUBLIC_PATHS` (`/health`, `/docs`, `/redoc`, `/openapi.json`) échappent à l'auth.
Un corps invalide sur `/generate` (clé inconnue) rend `422` sans clé `error` : le
service worker le traduit en `HTTP 422`.

### Point d'entrée CLI (`python -m app.main`)

```
python -m app.main --serve [--reload]
python -m app.main <URL> [chemin/offre.txt] [--refresh] [--generate] [--temperature 0.5]
python -m app.main generate "<slug>" [--regenerate] [--only letter|outreach]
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
  `--serve` mêlé aux drapeaux du mode analyse (`--refresh`, `--generate`,
  `--temperature`) sortent en erreur avec l'usage.
- `--generate` correspond à `force_generation` : lettre et outreach même si le
  modèle dit NO-GO.
- `generate "<slug>"` rejoue seulement la génération depuis l'analyse persistée. Un
  document déjà présent dans `Candidature.md` est **conservé** sauf `--regenerate` ;
  `--only` restreint à un document. Sortie : `GenerateResponse` en JSON ; code 1 si
  `status != success`. Un slug inconnu ou une analyse sans JSON (offres d'octobre)
  donne `status: error` avec la marche à suivre (`--refresh`).
- Le mode CLI ferme Playwright dans un `finally` : sans cela, le navigateur était
  détruit après la fermeture de la boucle (`RuntimeError: Event loop is closed`).
- Les runs CLI portent `origin="cli"`, donc `content_source: cli` dans le journal.
  Le CLI n'envoie pas de `page_html` : le PDF est capturé en rouvrant l'URL.
- `--temperature` n'affecte que la **génération** (lettre) : il copie l'`AppConfig`
  en profondeur pour ne pas polluer le cache `lru_cache` (décision « Pipeline
  accepte `app_config` optionnel »).
- Sortie : `AnalyzeResponse` en JSON indenté sur stdout.

### Points d'entrée mesure (`scripts/`)

```
uv run python scripts/runs_report.py [chemin/runs.jsonl]
uv run python scripts/measure_company_context.py --out DIR [--limit N] [--concurrency N] [--letters slug1,slug2] [--runs runs.jsonl] [--prompt-version 3f2cb3b3]
```
`runs_report.py` agrège le journal de run (défaut : `runs.jsonl` à la racine) et
imprime, dans l'ordre : répartition des `status` (avec une ligne dédiée aux
`not_an_offer`, distincts des erreurs) ; les **générations à la demande**
(lignes `action: generate`), comptées à part et exclues de tous les agrégats ;
**latence par étape**, triée par médiane décroissante (l'étape la plus lourde en
tête — celle à instrumenter plus finement) ; coût analyse seule vs run complet ;
dispersion des scores + écart-type ; contrat verbatim par champ avec les 10
premiers `misses` lisibles ; **issue humaine** (lit le frontmatter du fichier pointé
par `vault_path` et le croise avec la `decision` du modèle : pour un dossier
(`type: candidature`) c'est `decision_humaine`, pour un fichier à plat le `status`
de l'analyse ; fichier absent → « introuvable », sans faire échouer le rapport) ;
taux de réussite des étapes best-effort ; **boucle entreprise** (itérations,
synthèse forcée, recherches sans résultat) ; répartition `content_source`. La
boucle entreprise distingue **recherches sans résultat** et **recherches en
erreur** (un quota Brave épuisé ne se lit plus comme un manque de couverture).
Chaque bloc de version affiche aussi les `generation_prompt_version` et les
`docs_version` distinctes : sans elles, deux lettres produites par deux prompts
différents — ou deux analyses nourries par deux versions des documents personnels
— seraient indiscernables. **Un bloc qui montre deux `docs_version` est un lot
dont les lignes ne sont pas comparables.** Les cas de couverture (`case`) sont listés
séparément, hors agrégats. Dès que le lot porte plus d'une `prompt_version`, coût,
scores et verbatim sont affichés **par version** au lieu d'être fondus dans une
médiane commune. Aucun appel réseau, aucun coût.

`measure_company_context.py` (lot 2, payant) : rejoue l'analyse des offres du lot
désigné par `--prompt-version` deux fois, sans puis avec la fiche entreprise, et
écrit `report.md`, les JSON des deux bras et, avec `--letters`, les lettres. Il
**n'écrit ni dans le vault ni dans `runs.jsonl`** ; il relit `.analyse.json` ou, à
défaut, `.offre.md` (les offres d'octobre n'ont pas de JSON). Voir D24.

### Orchestrateur (`app/pipeline.py`)

`Pipeline.run(request) -> AnalyzeResponse`. Enchaînement : fallback contenu →
dédup vault → **garde hors-offre** → (`gather` analyse offre ‖ capture PDF) →
analyse entreprise (sauf fiche existante) → `company_context` → score gate →
(lettre puis outreach, séquentiel, si gate **ou** `force_generation`) → check
verbatim → écriture du dossier (`write_application`).

`Pipeline.generate(slug, documents, regenerate) -> GenerateResponse` : relit
l'analyse persistée et génère sans rappeler l'analyse. **Dossier** (`{apps}/{slug}/Candidature.md`
existe) : `_generate_application`, section par section ; **sinon** ancien format à
plat : `_generate_flat` (la lettre y est toujours versionnée, `regenerate` sans
effet). Écrit une ligne de journal `action: generate`, `generation_reason: human_request`.

- **Best-effort** : PDF, entreprise, lettre, outreach échouent silencieusement
  (loggés, `None`). Une `AnalysisError` (analyse offre) renvoie `status="error"` ;
  une `OfferExtractionError` (garde) aussi.
- **Garde hors-offre** : `OfferExtractor.extract(content, url)` avant l'analyse.
  `est_une_offre: false` → `status="not_an_offer"`, `error` = la raison, journal
  `extraction_*`, coût de la garde dans `run_cost_usd`. Rien n'est écrit au vault.
- **Génération séquentielle** : `_generate_all` attend la lettre puis lance
  l'outreach — pas de `gather`. Les deux partagent le même préfixe de prompt
  (bloc document), mis en cache côté LLM ; lancés en parallèle, chacun écrit
  sa propre entrée de cache (`cache_create`) au lieu que le second lise celle
  du premier (`cache_read`, 0,1× le tarif contre 1,25× pour une écriture) —
  mesuré à 0,265 $ de surcoût sur un run de 0,346 $ (30/09/2026). Le gain de
  parallélisme était marginal (lettre 16 s, outreach 1,3 s, étape mesurée à
  17,63 s malgré le `gather`). `_generate_all(..., letter=, outreach=)` peut ne
  produire qu'un des deux documents.
- **Dédup** : `_maybe_fetch_fallback` ne fetch que si `needs_fetch` ou contenu
  `< MIN_CONTENT_LENGTH` (200), et ne retient le résultat que s'il est **plus long**
  que le contenu plugin — le contenu du plugin n'est donc jamais perdu.
  `url_already_analyzed` / `company_exists` court-circuitent si `refresh` est faux.
  Le fetch de repli a lieu **avant** la dédup vault (un coup réseau même pour une
  offre déjà connue).
- **Réanalyse sur dossier avec documents** : si `Candidature.md` porte déjà des
  sections de documents, `refresh` ne les régénère pas, même avec
  `force_generation` (journal `generation_skipped: documents_exist`). Les régénérer
  est un autre geste : `generate --regenerate`.
- **Mesure** : un `RunRecorder` est ouvert en tête de `run()` et écrit en `finally`.
  `_analyze_and_capture(content, url, recorder, page_html)` chronomètre **chaque
  branche du `gather` séparément**.
- Helpers privés : `_score_fields` (les 4 notes + `decision`, pour lire leur
  *dispersion*), `_verbatim_report` (confronte `keyPointsInJobOffer`,
  `keyWordsToUse` et `suggestions_cv.mots_cles` au texte de l'offre).
- ⚠ drift D6 : `CompanyAnalyzer` est instancié avec la température `analysis`
  (pas de clé `company`), ligne 103.
- ⚠ debt (ex-D9, tranché) : `_should_generate_letter(result, threshold)` renvoie
  `sa.decision` tel quel quand `threshold <= 0` — le cas par défaut. Mesuré : ce
  booléen bascule d'un run à l'autre sur une entrée identique, donc la porte
  échantillonne du bruit autour d'un seuil au lieu de séparer des offres. Elle
  écarte le hors-sujet franc, rien de plus ; `force_generation` est la sortie
  humaine.
- ⚠ debt (fiche brute vs stockée) : ligne 235, `company_context = company_report or
  read_company_report(...)`. Une fiche fraîche part brute aux générateurs
  (frontmatter YAML compris), une fiche du vault sans frontmatter ; `generate`
  relit toujours le corps stocké. Voir le tableau de drift.
- ⚠ debt D7 : `OutreachResult` importé à part (ligne 25), hors du groupe `app.models` (ligne 20).
- ⚠ drift D22 : la garde n'a pas de contournement.

### Services (`app/services/`)

| Service | Méthode publique | Comportement / gotcha |
|---|---|---|
| `OfferExtractor` | `extract(content, url) -> OfferMetadata` | Garde « est-ce une offre ? ». Un appel LLM court : **6 000 premiers caractères** (`MAX_CONTENT_CHARS`), sortie **512 jetons** (`MAX_OUTPUT_TOKENS`), **sans documents personnels** (instruction système seule), température `llm.temperatures.extraction` (défaut 0,0), modèle `llm.models.extraction` (vide → `default`). `OfferMetadata` (`extra="forbid"`) : `est_une_offre`, `raison`, `entreprise`, `poste`, `localisation`. Lève `OfferExtractionError` si la réponse est coupée (`max_tokens`), vide, non parsable ou hors contrat : le run échoue, il ne passe pas la garde par défaut. |
| `OfferAnalyzer` | `analyze(content, url, company_report=None) -> AnalysisResult` | Un appel LLM → JSON structuré. Lève `AnalysisError` si parsing/échec → **fait échouer le pipeline**. Contrôle `stop_reason == "max_tokens"` **avant** tout le reste : une réponse tronquée est nommée comme telle (jetons produits + réglage à relever) au lieu de se présenter en erreur de syntaxe JSON à une position arbitraire. `company_report` ajoute une section « Fiche entreprise » au message user ; **le pipeline ne l'utilise pas** (lot 2 négatif), seul le script de mesure le passe. Sans fiche, le message est identique à l'octet près à celui d'avant le paramètre. |
| `CompanyAnalyzer` | `analyze(company_name, *, job_title="", job_location="", offer_url="") -> tuple[str \| None, dict]` | Boucle tool-use (`MAX_TOOL_ITERATIONS=5`) + Brave Search. Si la limite est atteinte, **appel final sans tools** pour forcer une synthèse (décision dédiée). Candidat n°1 au temps de run : jusqu'à 5 × (1 appel Brave + 1 appel LLM). Les trois paramètres nommés portent le contexte du poste visé dans la requête utilisateur (chacun optionnel, absent du message si vide) : sans eux, les requêtes Brave remplissaient le gabarit du prompt (effectifs, levées, SWOT) sans rapport avec le poste. Retourne **aussi** les stats de la boucle (itérations, requêtes, forçage, résultats vides), y compris en échec — un échec ayant consommé 5 itérations est précisément ce qu'on veut voir. |
| `CoverLetterGenerator` | `generate(analysis, offer_content, company_report=None) -> str` | Best-effort dans le pipeline. `max_tokens=llm.max_tokens` (16384). La fiche entreprise est ajoutée sous `## Fiche entreprise` du **message user**, jamais du prompt système (le préfixe système est partagé et mis en cache) ; sans fiche, message inchangé. |
| `OutreachGenerator` | `generate(analysis, offer_content, company_report=None) -> OutreachResult` | Accroche LinkedIn + email + suggestions CV. `max_tokens=llm.max_tokens_outreach` (4096, clé config dédiée). Même règle que la lettre pour la fiche. **Limite assumée** : le CV n'est plus injecté depuis le 2026-10-22, donc `suggestions_cv` raisonne sur `profil` et `experiences` — le prompt le dit et demande du contenu à mettre en avant, pas la retouche d'un document que le modèle ne voit pas. |
| `ContentFetcher` | `fetch_clean_text(url) -> str \| None` ; `capture_pdf(url, html=None) -> bytes \| None` | Anti-SSRF : `_validate_url` par **saut** (httpx `follow_redirects=False`, `MAX_REDIRECTS=5`) ; Playwright filtré par `_guard_route` (chemin URL) ou `_make_html_guard` (chemin HTML). Limite DNS rebinding assumée. Browser Playwright lazy + persistant ; honore `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` (Chromium système) si défini. Chemin URL : `capture_pdf` attend `load` (pas `networkidle`, jamais atteint sur une page à chargement continu) puis un court délai de stabilisation (`PDF_STABILIZATION_DELAY_MS`) ; si la navigation expire quand même, le PDF est tenté malgré tout plutôt que de renvoyer `None`. **Chemin HTML** (`html` fourni) : voir la section dédiée plus bas. |
| `DocumentLoader` | `load() -> dict[str,str]` ; `build_system_blocks(instruction)` ; `build_system_text(instruction)` ; `fingerprint() -> str` | Charge les docs perso du vault (glob) ; honore le flag `cache` par doc. **Le cache est validé à chaque appel** par signature (chemin, mtime, taille), globs réévalués : éditer le document de personnalité prend effet au run suivant, sans redémarrage. `fingerprint()` hache les couples (clé, contenu) non vides dans l'ordre de `personal_docs` : c'est l'empreinte du texte envoyé, pas celle des fichiers, donc un `touch` ne la change pas et un fichier vide pèse comme un fichier absent. Coût : un `stat()` par fichier déclaré et par appel. **Ordre des blocs : docs cacheables (breakpoint), docs non cacheables, puis l'instruction du service — en dernier.** L'instruction diffère par service ; devant les documents, elle rompait le préfixe commun et chaque service payait sa propre écriture de cache (0,30 $ sur un run de 0,39 $, mesuré). Limite : le préfixe couvre outils + système, donc l'étape entreprise (qui a des outils) ne partage pas avec lettre/outreach. |
| `ObsidianWriter` | voir « Dossier de candidature et écriture vault » ci-dessous | |
| `BraveSearch` | (outil du CompanyAnalyzer) | Client REST httpx ; `BraveSearchError`. Désactivé si `BRAVE_API_KEY` vide. Émissions espacées d'au moins `MIN_INTERVAL_S` (**1,5 s**) : le seuil réel mesuré est juste au-dessus de 1,16 s (1,159 s a pris un 429, 1,185 s et 1,23 s sont passés). **Une seule reprise, sur 429 uniquement**, au créneau suivant du limiteur. Le verrou est créé à la première utilisation et recréé si la boucle change — un `asyncio.Lock` de module se lie au premier event loop. Prouvé : 20 recherches, zéro 429. |
| `PromptLoader` | `load(key) -> str` | **Source de vérité : le fichier du vault** déclaré dans `vault.prompts`. Le fichier est relu dès que sa signature (chemin, mtime, taille) change, donc une édition prend effet sans redémarrage. Une clé **déclarée** dont le fichier est absent, illisible ou vide après nettoyage lève `PromptError` — jamais de repli silencieux, qui ferait tourner le run avec un prompt que l'utilisateur croit avoir remplacé. Une clé **non déclarée** prend la constante de `app/prompts/` (la graine), avec un log qui le dit. Cinq clés connues : `analysis`, `company`, `extraction`, `generation`, `outreach` ; `load` d'une clé inconnue et non déclarée lève `KeyError`, mais une clé inconnue **déclarée** dans `vault.prompts` n'est jamais lue ni refusée (D15). Nettoyage appliqué au fichier : frontmatter, premier titre, clôture de code englobante. Les graines de `generation` et `outreach` sont maintenues **au caractère près** sur le texte nettoyé du vault : un run sur la graine et un run sur le vault portent alors la même empreinte, donc restent comparables dans le journal. |

### Dossier de candidature et écriture vault

`ObsidianWriter` (`app/services/obsidian_writer.py`), `ApplicationPaths` et
`read_application_note` / `render_application_note` (`app/application_layout.py`),
`new_application_id` / `new_revision_id` / `company_revision_id` (`app/utils/ids.py`).
Structure cible et schémas : [proposition-structure.md](./proposition-structure.md) §5, §6, §9.

```text
{vault_root}/{vault.paths.applications}/{slug}/
  {slug} - Offre.md          # texte archivé + application_id (alimente l'index d'URL)
  {slug} - Analyse.md        # analyse courante, lisible
  {slug} - Candidature.md    # suivi (frontmatter) + sections lettre/outreach + Journal
  annexes/
    Offre.pdf
    analyses/{analysis_id}.json  # PersistedAnalysisV2 ; .md = anciennes Analyse.md
    documents/{generation_id}.json  # PersistedGeneration ; .md = archives de sections
{vault_root}/{vault.paths.companies}/{Entreprise}.md      # fiche entité (+ .vN.md au refresh)
```

- **Slug** : `{Entreprise} - {Poste} - {YYYY-MM-DD}` (`_make_slug`, espaces et accents
  préservés, suffixe d'URL si un segment est `unknown`). Deux URL distinctes qui donnent le
  même slug le même jour reçoivent un suffixe de quatre caractères (hash de l'URL).
- **`ApplicationPaths(apps_dir, slug)`** : chaque propriété (`folder`, `offre_md`,
  `analyse_md`, `candidature_md`, `annexes`, `pdf`, `analyses_dir`, `documents_dir`,
  `analysis_json/md(id)`, `generation_json/md(id)`) passe par `ensure_within`. Un slug
  ou un identifiant vide, `.`, `..` ou contenant un séparateur lève `ValueError`.
- **Identifiants** : `application_id` = UUID v4, stable pour la vie du dossier ;
  `analysis_id` / `generation_id` = `YYYYMMDD-HHMMSS-xxxx` triable ;
  `company_revision_id` = 12 premiers hex du sha256 du **corps stocké** de la fiche.
- **`Candidature.md`** = `ApplicationNote` (`extra="forbid"`, sauf `tags`, `aliases`,
  `cssclasses` préservés). Champs **gérés par le code** : `application_id`, `entreprise`,
  `poste`, `source_url`, `decision_modele`, `score_chance`, `current_analysis_id`,
  `current_generation_id`, `company_revision_id`, `context_outdated`,
  `analysis_completeness` (`complete|partial`, `partial` si l'étape entreprise a échoué).
  Champs **humains**, jamais réécrits par une analyse : `decision_humaine`
  (`undecided|apply|skip`), `status` (`to_review|to_prepare|ready|sent|interview|closed`),
  `next_action_at`, `sent_at`, `closed_reason`. Un frontmatter avec une clé inconnue est
  **refusé à la relecture** (une faute de frappe dans Obsidian échoue bruyamment).
- **Documents** : les sections `letter`, `linkedin`, `email`, `cv` sont écrites entre
  `<!-- jsm:section NOM -->` et `<!-- jsm:end NOM -->`. Le document `letter` = la section
  `letter` ; `outreach` = `linkedin` + `email` + `cv` (`DOCUMENT_SECTIONS`). Marqueurs
  incohérents (fin manquante, doublon, nom inconnu) → `MalformedSectionsError`, **rien
  n'est écrit**.
- **`write_application(...) -> ApplicationWrite`** : nouvelle offre → les trois notes, le
  JSON d'analyse, le PDF, les sections si fournies, la fiche entité si fraîche. **`refresh`
  sur un dossier retrouvé par URL** → nouveau `analysis_id`, l'ancienne `Analyse.md` est
  **archivée** dans `annexes/analyses/{ancien_id}.md` (jamais écrasée : `FileExistsError`),
  seules les projections de `Candidature.md` sont mises à jour, une ligne est ajoutée au
  Journal ; `Offre.md`, le PDF existant, les champs humains et le corps sont conservés.
  `Offre.md` est écrit **en dernier** : c'est lui qui alimente l'index d'URL.
- **`write_generated_documents(...) -> GeneratedDocumentsWrite | None`** : remplace les
  sections des seuls documents générés, le reste du corps est conservé octet pour octet.
  **Archivage avant remplacement** dans `annexes/documents/{current_generation_id}.md`
  (suffixe `-2`, `-3`… si l'archive existe) quand une section a été **éditée à la main**
  (comparée au rendu de la génération précédente) **ou** que le dossier est **envoyé**
  (`sent_at` renseigné ou `status` dans `sent|interview|closed`). Un document sans contenu
  n'est pas remplacé. Écrit un nouveau JSON de génération (le document non régénéré reprend
  le contenu de la génération précédente) et une ligne de Journal. Retourne `None` si rien à
  écrire.
- **Index d'URL** (`_build_url_index`, au démarrage) : scanne `*.offre.md` (à plat) **et**
  `*/{slug} - Offre.md` (dossiers). Il n'est reconstruit qu'au démarrage du serveur, puis
  tenu à jour par les écritures du process : une offre ajoutée à la main dans le vault
  n'est vue qu'au redémarrage. `indexed_slug`, `indexed_application_id`, `has_documents`.
- **Lecture** : `application_paths(slug)` (`None` si pas de dossier), `read_application_for_generation(slug)`
  (note + `PersistedAnalysisV2` courant + sections présentes, **avant** tout appel LLM ;
  `MissingAnalysisError` si le JSON manque), `read_analysis(slug)` (JSON à plat, v1),
  `read_company_report(nom)` (corps sans frontmatter de la dernière fiche, `.vN.md` compris).
- **Fiche entité** (`_write_company_md`) : frontmatter `type`/`nom`/`slug`/`analyzed_at`
  écrit par le code, plus quatre champs lus dans le bloc d'ouverture du rapport du modèle
  sous **liste blanche** (`secteur`, `taille`, `maturite_data`, `score_culture`) — toute
  autre clé est ignorée avec un avertissement, les clés du code ne sont jamais écrasées, une
  valeur hors domaine devient `null`, et un rapport sans bloc s'écrit quand même (l'étape est
  best-effort : la perdre sur un problème de forme serait pire que perdre quatre colonnes).
  Sur `refresh`, une fiche existante n'est pas écrasée : nouvelle version `.vN.md`.
- **Format à plat** (ancien, encore lu) : `write`, `_write_offre_md`, `_write_analyse_md`,
  `_write_lettre_md`, `write_documents`. Seuls `write_documents` et `read_analysis` servent
  encore en production (`generate` sur une offre d'avant le dossier) ; `write` n'a plus
  d'appelant hors tests.
- ⚠ drift D14 : `context_outdated` n'est jamais remis à `false`.
- ⚠ drift D19 : `refresh` d'une offre à plat crée un second dossier.
- ⚠ drift D23 : `Analyse.md` garde `status: pending` à côté du `status` de suivi.
- ⚠ debt : `if pdf_bytes and not paths.pdf.exists()` — un PDF n'est pas remplacé au refresh.
- ⚠ debt (D12) : la fiche entité reste à plat, sans révisions stockées.
- ⚠ debt : `write()` (format à plat) sans appelant en production, conservé avec ses tests.

### Capture PDF depuis l'onglet — surface de sécurité

Pourquoi : rouvrir l'URL côté serveur (Playwright sans session) donnait des PDF vides, sans
l'offre ou masqués par un bandeau de cookies (cas 3, 4, 6, 7 du lot d'octobre). Le plugin
envoie donc le HTML de la page affichée et le serveur l'imprime.

Chaîne : `plugin/content/extract.js` `buildPageHtml()` → `page_html` dans le POST
(`service_worker.js`) → `AnalyzeRequest.page_html` → `Pipeline._analyze_and_capture` →
`ContentFetcher.capture_pdf(url, html)` → `_render_pdf_from_html(url, html)`.

- **Côté plugin** : clone de `document.documentElement`, retrait de `script`, `noscript` et
  `iframe`, ajout d'un `<base href>` (CSS et images relatifs). Au-delà de **3 000 000**
  caractères, `buildPageHtml()` renvoie `null` et **rien n'est envoyé** : le serveur retombe
  alors sur la capture par URL, c'est-à-dire sur le défaut visé.
- **Côté serveur, le HTML est un contenu tiers.** Les garde-fous de `_render_pdf_from_html` :
  - le HTML est injecté avec `page.set_content(...)`, **jamais** de `goto(url)` : l'URL de la
    page n'est pas rouverte ;
  - le contexte est créé avec `java_script_enabled=False` (le HTML est déjà le DOM rendu) ;
  - `_make_html_guard()` intercepte **toutes** les requêtes (`context.route("**/*")`), pas
    seulement les navigations : chaque requête est validée par `_validate_url` (scheme
    http/https, résolution DNS, refus des adresses privées, loopback, réservées, link-local)
    et avortée si elle échoue ;
  - les types `media`, `websocket` et `eventsource` sont avortés sans validation
    (`_PDF_BLOCKED_RESOURCE_TYPES`) ;
  - le verdict est **mémorisé par hôte** pour la durée d'une capture (une instance de garde
    par capture, un dictionnaire local) pour limiter les résolutions DNS ;
  - **pas de repli sur l'URL** : si le rendu échoue (timeout, erreur Playwright), la fonction
    renvoie `None` (le pipeline écrit sans PDF) plutôt que de rouvrir la page ;
  - les mêmes options d'impression que la capture par URL (A4, fond imprimé, marges 1 cm).
- **Limites connues** : DNS rebinding (le verdict est calculé une fois par hôte) ; le HTML
  est écrit par la page de l'utilisateur, donc une page hostile peut embarquer des requêtes
  vers des hôtes publics (elles partent, avec JavaScript désactivé) ; `<meta http-equiv="refresh">`
  n'a pas été exercé. Un HTML vide (`""`) est rendu tel quel (`html is not None`), pas
  considéré absent.
- ⚠ drift D18 / D20 : non exercée sur une offre réelle, aucune décision consignée.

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

Champs de la ligne d'**analyse** : `ts`, `url`, `action` (`analyze`), `status`
(`success|deduplicated|not_an_offer|error`), `error`, `refresh`, `force_generation`,
`prompt_version`, `generation_prompt_version`, `extraction_prompt_version`,
`docs_version` (empreinte du **contenu** des documents personnels réellement envoyés —
un `touch` ou une réécriture sans changement de caractère ne la bouge pas, une édition
oui, dès le run suivant), `model`, `temperature`, `content_chars_in`,
`content_chars_used`, `content_source` (`plugin|cli|fetch`), `extraction_is_offer`,
`extraction_reason`, `extraction_company`, `extraction_title`, `extraction_location`,
`analysis_cost_usd`, `run_cost_usd`, `company_name`, `position`, `vault_path` (le fichier
**`Candidature.md`** du dossier, plus `.analyse.md`), `application_id`, `analysis_id`,
`company_revision_id`, `generation_id` (si des documents ont été écrits), `company_step`
(`cached|ok|failed`), `company_iterations`, `company_searches` (les requêtes Brave en
clair), `company_forced_final`, `company_empty_results`, `company_search_errors`,
`company_context_chars` (taille de la fiche transmise aux générateurs), `pdf_captured`,
`pdf_source` (`tab` si `page_html` fourni, sinon `url`), `letter_generated`,
`outreach_generated`, `letter_error` / `outreach_error` (la cause, tronquée à 300
caractères, présentes seulement en échec), `gate_passed`, `generation_reason`
(`model_gate|human_request`, seulement si une génération a eu lieu),
`generation_skipped` (`documents_exist`), `scores`, `verbatim`, `durations_s`
(étapes : `fetch_fallback`, `extraction`, `analysis`, `pdf_capture`, `company`,
`generation`, `vault_write`, `total`).

Champs de la ligne de **génération** (`action: generate`, hors agrégats d'analyse) :
`slug`, `url`, `generation_reason: human_request`, `prompt_version`,
`generation_prompt_version`, `docs_version`, `company_name`, `position`, `application_id`,
`analysis_id`, `company_context_chars`, `documents_kept`, `documents_regenerated`,
`letter_generated`, `outreach_generated`, `generation_id`, `letter_error` /
`outreach_error`, `vault_path`, `run_cost_usd`, `status`, `error`, `durations_s`.

Les empreintes de prompt sont recalculées **à chaque run** à partir du texte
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
| `vault` | `vault_root`, `paths`, `personal_docs`, `prompts` | Racine vault, dossiers (`applications`, `companies`), docs perso (cacheables — **tout ce qui est déclaré ici part à chaque appel** : le CV et les questions d'entretien ont été retirés le 2026-10-22, soit 17 134 caractères et ~4 300 jetons de moins par appel), et **fichiers de prompts** : une clé par prompt (`analysis`, `company`, `extraction`, `generation`, `outreach`), chemin relatif au vault (`05_Resources/Prompts/analysis.md`…). Clé déclarée sans fichier → le run échoue ; clé absente → constante Python. `extra="forbid"` sur les trois modèles de cette section : une coquille comme `companie` est refusée au démarrage au lieu d'être ignorée. ⚠ D15 : les **clés** de `prompts` ne sont pas validées. ⚠ D16 : `paths.applications` vaut `04_Applications` par défaut dans le code, `03_Applications` dans `config.example.yaml`. |
| `llm` | `models.{default,analysis,company,extraction,generation,outreach}` | Modèle par service ; vide → `default`. Préfixe → provider. `extraction` : un petit modèle suffit (garde « est-ce une offre ? »). |
| `llm` | `providers.<nom>.{base_url,api_key_env}` | Provider compatible OpenAI déclaré (passerelle, serveur local) ; un modèle s'y rattache par le préfixe `<nom>/`. Déclaré > registre intégré. `api_key_env` nomme la variable, ne porte pas la clé. |
| `llm` | `temperatures.{analysis,company,extraction,generation,outreach}` | Température par tâche ; toute autre clé est **refusée** au chargement (le message nomme la clé fautive et liste les admises). `extraction` : 0,0 si absente. ⚠ D6 : `company` est admise mais n'est lue par aucun code — l'étape entreprise réutilise `analysis`. |
| `llm` | `max_tokens` | **16384** par défaut (offre/entreprise/lettre). Relevé depuis 8192 : une analyse d'offre verbeuse rendait un JSON coupé en plein milieu, et la synthèse entreprise pressait contre le plafond (7695, 8075, puis exactement 8192). Le plafond était le nôtre, pas celui du modèle. |
| `llm` | `max_tokens_outreach` | 4096 par défaut (sorties courtes : accroche + email). |
| `server` | `score_threshold` | Seuil sur `chanceRating` (**échelle 1-10**, cf. `prompts/analysis.py`). `0.0` = toujours générer. ⚠ D9. |
| `server` | `host`, `port` | Bind serveur (défaut `127.0.0.1:8000`), lus par `python -m app.main --serve`. Le client `uvicorn` ne les lit pas. |

**Résolution** : `LLMModelsConfig.resolve(service)` → override ou `default`.
`get_app_config()` est en `lru_cache` ; le mode CLI le copie pour l'override de
température.

### Attribution & comparaison de prompts (`Analyse.md`)

Pour optimiser les prompts depuis le vault, chaque `Analyse.md` (ou `.analyse.md` à
plat) porte en frontmatter, en plus des scores : `prompt_version` (sha256[:8]
**automatique** du prompt `analysis`, via `app/utils/prompt_version.py`), `model`,
`temperature`, `cost_usd` (coût de l'analyse **seule**, capturé avant
entreprise/lettre/outreach). Le JSON d'analyse porte aussi `prompt_version` et
`docs_version`, le JSON de génération `prompt_versions` (analysis, generation,
outreach) et `docs_version`.

- **A/B** : ré-analyser une offre après avoir édité le prompt **dans le vault**
  (`--refresh`) archive l'ancienne analyse dans `annexes/analyses/{id}.md` et écrit
  la nouvelle avec un nouveau `prompt_version` → comparaison dans le dossier
  (Obsidian Bases : grouper par `prompt_version` / `model`). Le même
  `prompt_version` segmente aussi les lignes de `runs.jsonl`.
- **⚠ Piège** : ne pas optimiser sur les scores (`chanceRating`…) — ils sont
  **auto-attribués par le LLM**. Trois signaux, à ne pas confondre :

  | Signal | Nature | Où |
  |---|---|---|
  | Scores du modèle | Auto-évaluation — **pas** un signal de qualité | `Analyse.md`, `runs.jsonl:scores` |
  | Contrat verbatim | **Vérifiable** — mécanique, même réponse à chaque run | `runs.jsonl:verbatim` |
  | Décision humaine | **Vérité terrain** — rare et différée | `decision_humaine` du frontmatter de `Candidature.md` (à plat : `status` de `.analyse.md`) |

  Cf. `anti-patterns.md` « métrique auto-attribuée » et « demander l'honnêteté
  dans le prompt ». Corollaire : avant d'optimiser un de ces nombres, en nommer
  un second à surveiller.

### Plugin Firefox (`plugin/`)

Permissions minimales : `activeTab` (agit au clic, sur l'onglet courant uniquement),
`scripting`, `storage`, et `host_permissions` = `http://127.0.0.1/*` seul. Version du
manifeste : `0.1.6`, signée par le propriétaire le 2026-11-25 (la `0.1.5` était la précédente version signée).

- `extract.js` : nettoie la page (retire nav/footer/scripts), `body.innerText`,
  tronque à **50 000** (= `AnalyzeRequest.content`), `needsFetch` si `< 200` chars.
  `buildPageHtml()` produit en plus le HTML de l'onglet (voir « Capture PDF depuis
  l'onglet ») ; `null` au-delà de 3 000 000 caractères.
- `service_worker.js` : injecte `extract.js` dans l'onglet actif, puis
  `POST {backendUrl}/analyze` avec `X-Auth-Token` (corps : `url`, `title`, `content`,
  `page_html`, `needs_fetch`, `refresh`, `force_generation`). Message `generate` →
  `POST {backendUrl}/generate` avec `{slug}` seul. Default `http://127.0.0.1:8000`,
  timeout 120 s. Token relu **sans mutation**. Avant l'injection, il refuse un
  onglet mis en veille par Firefox (`tab.discarded`) ou encore en chargement,
  avec un message qui dit quoi faire ; un échec d'injection est journalisé avec
  la cause brute du navigateur (`console.warn`).
- `popup.js` : config `backendUrl` + `authToken` dans `storage.local`. Token
  **non-ASCII rejeté** à la saisie. Backend **loopback-only** : `isLoopbackUrl`
  rejette à l'enregistrement tout host ≠ `127.0.0.1` (le port reste libre).
  Deux cases : **« Forcer la ré-analyse »** (`refresh`) et **« Produire les
  documents même si NO-GO »** (`force_generation`), lues à chaque envoi. Sur statut
  `deduplicated`, bouton **« Ré-analyser quand même »** → renvoie `refresh:true`.
  Sur `success` avec `decision === false`, sans document produit et avec un `slug`,
  bouton **« Générer les documents quand même »** → `/generate` avec le slug. Sur
  `not_an_offer`, affiche « Cette page n'est pas une offre d'emploi. » suivi de la
  raison de la garde. Si le service de fond ne répond pas (« Receiving end does not
  exist »), une seule relance à 200 ms avant tout POST, puis un message qui renvoie
  à `about:debugging`.
- `sign.sh` : signe l'extension en **unlisted** via `web-ext` (identifiants AMO
  dans `WEB_EXT_API_KEY`/`WEB_EXT_API_SECRET`, lus depuis l'env, jamais en argv).
  Exclut `sign.sh` du paquet (`--ignore-files`). Le manifeste déclare
  `data_collection_permissions: {required: ["none"]}` : le contenu de page ne
  part que vers le backend local. `web-ext lint` en 0.1.6 (2026-11-25) : 0 erreur, 0 notice, 3
  avertissements (`strict_min_version` ignoré pour `data_collection_permissions` sur
  Firefox et Firefox Android, et `sign.sh` signalé comme fichier superflu, exclu du
  paquet par `--ignore-files`) ; versions signées le 2026-11-23 (0.1.2) puis le 2026-11-25 (0.1.6).
  ⚠ Chaque signature exige une `version` unique dans `manifest.json`.
  ⚠ debt : `icons/icon-source.jpg` part encore dans le paquet.

**Gotcha** : la validation loopback est côté UI ; la vraie barrière technique
reste `host_permissions` du manifeste. Modifier l'un sans l'autre crée une config
qui échoue silencieusement.

---

## Ce qui ne se vérifie qu'à la main

Chemins câblés, couverts par des mocks, jamais exercés sur une vraie offre. Chacun a sa
procédure et son observation attendue dans [test-protocol.md](./test-protocol.md) (section
« État des chemins de vérification » et « Étape 5 »).

- Une vraie offre passée par le plugin crée un dossier complet (trois notes + `annexes/Offre.pdf`).
- La ligne du dossier dans `Suivi.base` (filtre `file.inFolder("03_Applications")`) sur un dossier écrit par le code.
- Le PDF capturé depuis l'onglet est lisible et contient l'offre (défaut d'octobre : vide ou bandeau cookies).
- Le message de la garde dans le popup sur une page qui n'est pas une offre.
- « Générer les documents quand même » sur un NO-GO, depuis le popup.
- `generate --regenerate` archive une section éditée à la main dans `annexes/documents/`.
- Un `refresh` préserve les champs humains de `Candidature.md` (décision, statut, dates, notes).
- Le plugin `0.1.6` (capture depuis l'onglet) signée le 2026-11-25 par le propriétaire ; reste à l'installer depuis le `.xpi` signé et à passer une offre réelle.
