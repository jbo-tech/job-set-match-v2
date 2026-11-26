# Status

## Objectif
Outil personnel de recherche d'emploi : capture d'offre depuis Firefox → analyse (offre + entreprise + profil) → dossier dans le vault Obsidian → suivi de la candidature dans Obsidian Bases. **Direction arbitrée le 2026-11-23** : passer d'un pipeline organisé autour du run à un dossier de candidature piloté depuis Obsidian, où le modèle recommande et l'utilisateur décide. Référence unique : `docs/proposition-structure.md`.

## Focus actuel
**Lot 2 conclu (2026-11-25) : la fiche entreprise n'entre pas dans l'analyse.** La garde hors-offre est livrée (statut `not_an_offer`) et le plugin 0.1.5, qui l'affiche, est signé par l'utilisateur. Prochain : /decompose du lot 3, puis la capture PDF depuis l'onglet (accord de principe de l'utilisateur ; question ouverte : les sites peuvent-ils bloquer cette capture ?). Reste à l'utilisateur : supprimer `docs/fixtures/` et terminer le test Bases. Le push de master attend son accord.

## Log

### 2026-11-25
- Done: **Lot 2 mesuré et conclu, garde hors-offre livrée.** Tâches parallèles confiées à des builders, chaque diff relu et fusionné ; suite 358 → 377 tests, ruff propre, rien poussé.
  - **Note `docs/proposition-structure.md`** : lot 2 redéfini, garde hors-offre sortie du lot 4, capture PDF ajoutée comme point ouvert.
  - **Garde hors-offre** : `app/services/offer_extractor.py`, prompt `extraction` (graine `app/prompts/extraction.py`), modèle `llm.models.extraction` (repli sur `default`), température `extraction` (0.0 par défaut). Elle lit les 6000 premiers caractères, sans documents personnels, avec une sortie de 512 jetons. Le statut `not_an_offer` n'entraîne ni analyse, ni recherche entreprise, ni génération, ni écriture. Les champs `extraction_*` et `extraction_prompt_version` sont au journal, et `runs_report.py` les compte à part. Aucun contournement n'est possible si la garde se trompe.
  - **Plugin 0.1.5** : affiche « Cette page n'est pas une offre d'emploi. » et la raison ; signé par l'utilisateur.
  - **Mesure du lot 2** : `scripts/measure_company_context.py` (deux bras, sans et avec fiche ; rien n'est écrit dans le vault ni dans `runs.jsonl` ; `OfferAnalyzer.analyze(..., company_report=None)`, message identique sans fiche). Le lot d'octobre se repère par `prompt_version 3f2cb3b3` (une seule ligne porte l'étiquette `baseline-2026-10`), et les offres d'octobre n'ont pas de `.analyse.json` : le script relit `.offre.md`. 23 offres, 1,42 $ (tarif de repli prudent pour le modèle léger).
  - **Résultat du lot 2** : 7 bascules sur 23, dont 6 de NO-GO vers GO, et deux qui contredisent le verdict humain du carnet. Les GO obtenus avec fiche se justifient par « candidater pour tester » alors que le modèle annonce une chance sous le seuil. La note moyenne gagne 2,0 points. Keyrus : le contexte (modèle de staffing, turnover, marge, pas de périmètre propre) est mieux expliqué avec la fiche, mais les deux bras disent NO-GO. CarbonFarm passe GO avec fiche, à 5,5/10. Les lettres avec et sans fiche diffèrent peu. Une seule passe par bras : la passe sans fiche contredit déjà octobre sur Keyrus et EFFIA, et le changement des documents du vault (passage archivé retiré) a aussi joué entre octobre et aujourd'hui. Conclusion validée par l'utilisateur : la fiche reste un contexte de génération, sans injection dans l'analyse.
- Blocked: rien. Le push attend l'accord de l'utilisateur.
- Next: /decompose du lot 3 ; capture PDF depuis l'onglet ; `/document` (docs d'orientation périmées, tampon 19653a4) ; l'utilisateur supprime `docs/fixtures/` et termine le test Bases.

### 2026-11-24
- Done: **Lot 1 livré.** /scope puis /decompose de la restructuration, exécution par agents `builder` en worktree, chaque diff relu et fusionné. 7 commits (70a2b7a → 3ad96c5), suite 308 → 352 tests, ruff propre.
  - **Arbitrages** : la référence du lot 2 est le lot d'octobre ; aucun ajustement de prompt avant la mesure ; ordre lot 1 → colonne de verdicts du carnet → lot 2 ; hors lot 2, les lots avancent en parallèle sous réserve des conflits de fichiers ; noms préfixés par le slug confirmés. Repliés dans la note (section « Arbitrages du 2026-11-24 »).
  - **T1** : `{slug}.analyse[.vN].json` (`PersistedAnalysis`, strict jusque dans les modèles imbriqués grâce à un validateur wrap ; `AnalysisResult` reste permissif pour la sortie du modèle) ; `read_analysis` et `read_company_report` ; `slug` dans `AnalyzeResponse`, y compris en déduplication.
  - **T2** : la fiche entreprise est transmise à la lettre et à l'outreach dans le message user (pas dans le prompt système, le cache est préservé), y compris quand elle vient du vault. Avant, `company_report` valait `None` si la fiche existait. `company_context_chars` est ajouté au journal.
  - **T3** : `Pipeline.generate(slug)`, CLI `generate "<slug>"`, `POST /generate` (corps `{"slug"}` strict, même authentification et même sémaphore). Aucun appel à `OfferAnalyzer` ni à `CompanyAnalyzer` ; une lettre existante est versionnée. `action` et `generation_reason` (`model_gate | human_request`) au journal ; `runs_report.py` sort les lignes `generate` des agrégats d'analyse. Le critère du lot 1 est prouvé par test, pas encore sur un run réel.
  - **T4** : bouton « Générer les documents quand même » dans le plugin après un NO-GO, version 0.1.3, non signée.
  - **T5/T6** : note alignée ; fixture `docs/fixtures/bases-test/` (`Suivi.base` identique au §7.2, deux candidatures, des annexes qui ne doivent pas apparaître).
  - **Défaut de fabrique, cause trouvée** : les worktrees partent de `origin/HEAD` (`fe0ae6b`), alors que le master local a des dizaines de commits non poussés. Quatre branches sur cinq sont parties périmées ; elles ont été recalées par `git rebase master` (deux conflits mécaniques sur T1, un sur la version du manifeste). T2 avait en plus commité cinq copies de `app/llm/*.py` à la racine, retirées avant fusion. Cf. anti-patterns du jour.
  - **PyYAML installé** : `/delegate` est de nouveau utilisable (pas encore exercé).
- Blocked: rien côté code. Le push de master vers origin attend l'accord de l'utilisateur.
- Next: côté utilisateur, signer et tester le plugin 0.1.3, faire le test Bases, remplir la colonne de verdicts du carnet. Puis lot 2 (mesure) et /decompose du lot 3. Les analyses d'octobre n'ont pas de JSON : pour elles, `generate` exige une réanalyse `--refresh` (coût d'un run, nouvelle note).

### 2026-11-23 (couvre 2026-10-22 → 2026-11-23)
- Done: **Lot de référence exécuté et lu, documents du vault alignés, style des lettres délégué, deux propositions de restructuration fusionnées et arbitrées, plugin rendu signable.**
  - **Contexte envoyé au modèle allégé** : `cv` et `questions` retirés de `personal_docs` (le CV est redondant, il sert à produire le PDF ; `questions` prépare les entretiens). −17 134 caractères par appel ; tout le bloc restant est cacheable. `test_config_strict.py` ne dépend plus d'une clé précise.
  - **Vault aligné sur les corrections de l'utilisateur** : fiche entreprise corrigée, documents personnels du vault mis à jour (positionnement, ancres narratives, garde-fous factuels).
  - **Style des lettres délégué au document `personnalite`** : `generation.md` réécrit sans exemple de lettre, `outreach.md` gagne une section style ; graines du dépôt identiques octet pour octet aux fichiers du vault.
  - **Plugin** : trois modes d'échec distingués (onglet en veille, page en chargement, injection refusée), message brut journalisé, une relance de 200 ms côté popup. Puis `data_collection_permissions` déclaré et `sign.sh` exclu du `.xpi` : `web-ext lint` à 0 erreur, 0 avertissement, version 0.1.2. Signé en 0.1.2 (`./plugin/sign.sh`) : installé depuis le `.xpi`, il survit au redémarrage de Firefox (constaté le 2026-11-23).
  - **Lot de référence** (`docs/test-protocol.md`, section Résultats ; le carnet de verdicts est hors du dépôt, dans le vault) : 25 analyses sous `prompt_version 3f2cb3b3` / `docs_version 7f500522`, 22 offres, 14 cas du panel sur 15 (#9 abandonné). 25/25 succès, 0,87 $, run médian 118 s dont 64 % pour l'analyse entreprise (saturée 23/23). Fallback fetch, cache entité et page non-offre exercés pour la première fois. **La porte s'ouvre 1 fois sur 25** (chance médiane 3,50 contre le « 7.1 » du prompt). Variance sur entrée identique : total 11,5 à 26,0. L'unique lettre (Keyrus) tient le contrat sur six points vérifiés mot à mot.
  - **Deux défauts de documents qui font baisser les notes** : un passage archivé d'un document personnel fait de l'anglais un motif de refus dans cinq analyses ; un champ de durée d'une fiche est lu comme une ancienneté globale (deux analyses).
  - **Restructuration** : deux propositions contradictoires fusionnées dans `docs/proposition-structure.md` avec les arbitrages du jour. Constat vérifié dans le code : le rapport entreprise ne part que vers le vault, ni l'analyse ni les générateurs ne le reçoivent.
  - **Délégation indisponible** : `~/.claude/scripts/delegate.sh` échoue au chargement de sa config (`ModuleNotFoundError: No module named 'yaml'` sous `python3`). Le correctif plugin a été fait directement.
- Blocked: délégation (PyYAML absent du `python3` système).
- Done (2026-11-23, après la rétro) : **plugin signé** par l'utilisateur, version 0.1.2 en canal unlisted (`plugin/web-ext-artifacts/`). `.amo-upload-uuid`, fichier de reprise de `web-ext`, ajouté au `.gitignore`.
- Next: **nouvelle session, lot 1** de `docs/proposition-structure.md`. Avant : réparer la délégation (`python3 -m pip install --user pyyaml`, ou faire lancer la config par `uv`). Côté vault, hors projet : retirer le passage archivé du document envoyé, lever l'ambiguïté d'un champ de durée, remplir la colonne de verdicts du carnet du carnet (elle sert d'étalon au lot 2).


### 2026-10-21
- Done: **Fiabilisation du workflow avant le lot, déplacement des prompts dans le vault, nettoyage du dépôt, et traitement des dix constats de `/code-review`.** 13 commits, suite 260 → 308 tests, ruff propre, arbre propre.
  - **Les prompts vivent dans le vault** (`05_Resources/Prompts/*.md`, déclarés dans `vault.prompts`). Relus à chaque run, donc une édition prend effet sans redémarrage ; une clé déclarée sans fichier **fait échouer le run** au lieu de retomber en silence sur la constante Python. `generation_prompt_version` rejoint `prompt_version` dans le journal et le rapport. Cf. décision du jour.
  - **Piège découvert en déplaçant les prompts** : le plugin Obsidian Linter (`lintOnFileChange: true`) a réécrit les quatre fichiers — listes ordonnées renumérotées (`2.`/`3.` → `1.`), indentations converties. Le prompt d'analyse a perdu 164 caractères et la numérotation de ses sections. Dossier ajouté à `foldersToIgnore` (sauvegarde `data.json.bak-2026-10-21`), prompts restaurés depuis la graine, empreintes revérifiées. **Obsidian doit être rechargé** pour que l'exclusion soit active. Cf. anti-pattern du jour.
  - **Le coût était faux sur toute route compatible OpenAI** : `input_tokens` portait `prompt_tokens`, qui inclut déjà les jetons lus en cache, donc ceux-ci étaient facturés au tarif plein **puis** au tarif cache. Sur le run du 2026-10-19 : 23 552 des 27 472 jetons d'entrée concernés, composante « entrée » sept fois trop élevée. Corrigé ; les lignes de `runs.jsonl` antérieures sont surestimées et sortent du journal avant le lot (noté dans le protocole).
  - **Mesure durcie** : `content_source` à trois valeurs (`plugin`/`cli`/`fetch`, l'origine est portée par la requête au lieu d'être devinée) ; `RunRecorder.write()` ne peut plus faire échouer un run réussi (`default=str` + `except Exception`) ; `company_search_errors` séparé de `company_empty_results` (un run étranglé par le quota Brave ne se lit plus comme un manque de couverture) ; `_read_status` ne peut plus faire tomber le rapport.
  - **Vault** : les fiches entité portent un frontmatter (`type`, `nom`, `slug`, `analyzed_at`) plus quatre champs produits par le modèle sous liste blanche (`secteur`, `taille`, `maturite_data`, `score_culture`, échelles reprises du corps du rapport) ; 22 fiches existantes reprises, 6 gabarits V1 vides mis à la corbeille, ancres YAML corrigées. `refresh` versionne désormais aussi `.lettre.md`, qui portait `lettre_status` et `sent_at` tenus à la main.
  - **Documents perso rechargés quand ils changent** (signature chemin/mtime/taille) : corriger le CV ne demande plus de relancer le serveur.
  - **Sources de vérité strictes** : `extra="forbid"` étendu à `VaultLayout`, `VaultPaths`, `PersonalDoc` ; `llm.temperatures` restreinte à quatre clés ; le CLI refuse un drapeau inconnu, `--temperature` sans valeur, `--serve` mêlé aux drapeaux d'analyse.
  - **Nettoyage** : `context.py` (77 l.), `load_vault_layout()`, `get_vault_layout()`, `_PACKAGE_ROOT`, `VaultPaths.archive`, `safe_slug`, 8 réexports de `app/llm/`, `offres/`, `python-slugify`, 12 Mo de journaux rotés ; `icon.jpg` → `plugin/icons/icon-source.jpg` ; références mortes retirées de `CLAUDE.md`, `.gitignore`, `docs/`, `.claude/context/`. Le CLI développe `~` et affiche le chemin résolu dans son erreur.
  - **Défaut d'usine, huit fois** : les huit agents délégués ont démarré sur un worktree périmé (`94b2644`) et n'ont avancé que parce que le prompt le leur demandait. Candidat promu au ledger.
- Blocked: rien.
- Next: **étape 3 du protocole** — archiver `runs.jsonl`, exporter `JSM_RUN_LOT`, dérouler 10 à 15 offres loin du seuil, noter sa propre décision après chaque run. Deux inconnues à lever au passage : le couple lettre→outreach ne lit-il le cache sur openrouter (jamais observé, la porte a bloqué tous les candidats), et le contrat de sortie du prompt `company` est-il respecté par le modèle (jamais exercé sur un run réel).

### 2026-08-26
- Done: **Purge du ledger + regeneration des docs d'orientation** (`/document`).
  - Ledger : candidat `addeventlistener-passes-event-arg` purge (dormant count=1, deja canonique dans `anti-patterns.md`). 5 candidats restants.
  - **`docs/architecture.md`** regenere (stamp `94b2644`) : diagramme enrichi (chronometrage par branche de `gather`, ecriture du journal en `finally`), point d'extension « ajouter une mesure », nouvelle section « Ce que le systeme n'est pas » (pas de sourcing, pas de graphe d'agent) — pour ne pas re-debattre ces deux non-choix.
  - **`docs/reference.md`** regenere : section « Couche mesure » (RunRecorder + check_items), point d'entree `runs_report.py`, tableau des 3 signaux (scores auto-attribues / verbatim verifiable / `status` humain).
  - **D8 resolu** : les 5 choix du lot plugin sont desormais traces dans `decisions.md`.
  - **D9 (nouveau, structurant)** : la porte de generation est inerte par defaut. `score_threshold: 0.0` -> `_should_generate_letter` renvoie le `decision` que le LLM s'attribue via un seuil de 7.1 **code en dur dans le prompt** (`analysis.py:70`). Deux seuils a deux endroits qui ne se parlent pas ; lettre et outreach sont payes sur la seule auto-evaluation du modele.
  - **Code mort confirme** : `app/prompts/context.py` (77 lignes, `CONTEXT_PROMPT`) n'est reference nulle part — absent de `app/prompts/__init__.py`, pas dans les fallbacks de `PromptLoader`. Supprime le 2026-10-21 (`04bd7aa`), avec `load_vault_layout()` et `get_vault_layout()`, mortes elles aussi.
  - Autres dettes listees : 7 constats `ruff` anterieurs au lot, `runs.jsonl` non borne (contrairement a `jobsetmatch.log` qui a un `RotatingFileHandler`).
- A noter : les docs sont stampees `94b2644` alors que l'arbre porte le lot d'instrumentation **non commite** — le prochain `/retro` les signalera donc periMees tant que le commit n'est pas fait. Normal, pas un bug.
- Next: commit du lot, puis **executer `docs/baseline.md`**.

### 2026-08-25
- Done: **Confrontation à la série « The Observable Job Agent » (Jam with AI, 3 parties) puis instrumentation.**
  - **Confrontation** : la partie 1 (sourcing multi-sources, LangGraph, edge conditionnel) ne s'applique pas — notre entrée est une offre choisie par l'humain, choix assumé. Les parties 2 et 3 s'appliquent : rendre la sortie *vérifiable* et le run *mesurable*.
  - **LangGraph écarté** : le pipeline est un DAG linéaire (2 `gather`, 1 porte), aucun edge dont le modèle décide la destination. La seule brique agentique (`CompanyAnalyzer`) est déjà bornée à 5 itérations.
  - **Opik écarté au profit d'un JSONL local** : traces = CV + docs perso + offres, pas de raison de sortir du poste. Cf. décision du jour.
  - **`app/utils/run_log.py`** (nouveau) : `RunRecorder` par run, chronomètre `fetch_fallback` / `analysis` / `pdf_capture` / `company` / `generation` / `vault_write` / `total`. Écriture garantie par `finally` (les runs en erreur sont mesurés aussi).
  - **`app/utils/verbatim.py`** (nouveau) : check déterministe `exact` + `coverage` sur les champs que les prompts exigent verbatim (`keyPointsInJobOffer`, `keyWordsToUse`, `suggestions_cv.mots_cles`). Seuil `MIN_COVERAGE=0.8` enregistré dans chaque rapport.
  - **`scripts/runs_report.py`** (nouveau) : agrégation — issues, latence par étape, coût, dispersion des scores, contrat verbatim, étapes best-effort. Validé sur de vraies lignes produites par le pipeline (smoke en scratchpad), pas sur du JSON écrit à la main.
  - **`pipeline.py`** : recorder câblé, `_analyze_and_capture` chronomètre les deux branches du `gather` séparément, helpers `_score_fields` et `_verbatim_report`.
  - **`docs/baseline.md`** (nouveau) : protocole E2E en 5 étapes + 15 cas de test + section « Résultats » à remplir.
  - **Drift corrigé** : `CLAUDE.md` disait `cp config.example.yaml config.yaml` alors que `config.py` et `install.sh` lisent `~/.config/jobset-match/config.yaml` — ça aurait bloqué à l'étape 0. Compte de tests 158 → 174. README : structure (utils manquants + `scripts/`), section « Mesures ».
- Tests : **174/174** (+16 : test_verbatim 7, test_run_log 6, test_pipeline +3). Lint propre sur les fichiers touchés.
- À noter : `ruff` remonte 7 imports inutilisés **antérieurs** à ce lot (`prompt_loader.py` + 4 fichiers de tests) — non touchés.
- Blocked: rien. Le lot n'est pas commité.
- Next: commit, puis **exécuter `docs/baseline.md`**. Le point du protocole à ne pas sauter : noter sa propre décision (postuler / ne pas postuler) après chaque run — seul jugement humain du lot, irrécupérable a posteriori.

### 2026-06-18
- Done: **Distribution & durcissement du plugin** (lot non commité).
  - **Voie A retenue contre Automa** : garder le plugin custom (privilèges minimaux) + signature **unlisted** AMO. Nouveau `plugin/sign.sh` (identifiants via env `WEB_EXT_API_KEY`/`WEB_EXT_API_SECRET`), section README, `.gitignore` (`.claude/delegate-auto`).
  - **Audit du plugin** → scope des points 🟡 → implémentation de 4 corrections :
    - Bouton « Ré-analyser quand même » (deduplicated → `refresh:true` propagé au backend).
    - `extract.js` troncature 15 000 → 50 000 (alignée sur `AnalyzeRequest.content`).
    - `auth.py` : 401 → `{"error": ...}` (cohérent API, lu par le service worker) + `tests/test_auth.py`.
    - Plugin **loopback-only** : rejet host ≠ `127.0.0.1`, suppression `url-warning` (+ nettoyage CSS `.hidden`/`.url-warning`).
  - **Point 2 écarté** après lecture de `pipeline.py:181` : le backend ne perd jamais le contenu plugin → modif inutile.
  - `/document` régénéré (`architecture.md` + `reference.md`, stamp `e12a4e8`).
- Tests : **158/158** (+3, test_auth).
- Auto-délégation activée (`/delegate-on`) ; lot fait en direct car touche `auth.py` (sensible) + contrat plugin↔backend.
- Next : test E2E manuel ; commit du lot (`feat(plugin): re-analyze button, loopback-only backend, consistent auth error`).

### 2026-06-15
- Done: **Fallback chromium système dans `install.sh`** — Playwright 1.58 ne fournit pas de build Chromium pour Ubuntu 26.04.
  - **`install.sh`** : tente `uv run playwright install chromium`, en cas d'échec cherche un chromium système (snap, apt, chrome, brave, edge) et configure `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` dans `.env`. Si rien trouvé, instructions (`sudo snap install chromium`).
  - **`app/services/content_fetcher.py`** : lit `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` et le passe en `executable_path` à `chromium.launch()` si défini. Ajout `import os`.
  - **`.env.example`** : documente la nouvelle variable.
- Tests : 155/155 passent.
- À noter : `docs/` (stamp `f71ead4`) périmé — 2 fichiers modifiés depuis (content_fetcher, config). Re-`/document` à prévoir.
- Next : test E2E manuel (B) — toujours pas lancé.

### 2026-06-06
- Done: Feature **A — attribution des analyses par version de prompt** (commit `f71ead4`).
  - **`app/utils/prompt_version.py`** (nouveau) : `prompt_fingerprint(text)` = sha256[:8] du prompt. Version **automatique** (change dès que le prompt change, zéro maintenance).
  - **`pipeline.py`** : stocke `analysis_prompt_version` / `analysis_model` / `analysis_temperature` en `__init__` ; capture le **coût de l'analyse seule** (delta `cost_usd` juste après `_analyze_and_capture`) ; passe `analysis_meta` au writer.
  - **`obsidian_writer.py`** : param optionnel `analysis_meta` → ajoute `prompt_version` / `model` / `temperature` / `cost_usd` au frontmatter `.analyse.md`.
  - **Insight produit-clé** : ne pas optimiser sur les scores auto-attribués par le LLM (auto-flatterie possible) — le signal de qualité réel est le `status` (issue humaine). Cf. anti-pattern + décision.
- Tests : 155/155 (+5).
- Next : test E2E manuel (B).

### 2026-06-05
- Done: `/document` (génération docs d'orientation) → `/scope` → `/goal` (nettoyage drift).
  - **`docs/architecture.md`** + **`docs/reference.md`** créés (stamp commit `1e5f687`).
  - **Drift corrigé (D1–D5)** : commentaires échelle seuil (0-100→1-10), liens CLAUDE.md repointés, max_tokens_outreach configurable, README nettoyé, note ASCII token ajoutée à .env.example.
- Tests : 150/150 passent.
- Next : commit + test E2E manuel.

### 2026-06-04
- Done: Audit général → scope → implémentation durcissement sécurité.
  - SSRF redirections (`content_fetcher.py`) : `follow_redirects=False` + boucle revalidation par saut.
  - SSRF Playwright : `_guard_route` câblé via `context.route`.
  - Plugin : port 8001→8000, token non-ASCII rejeté à la saisie, commentaire obsolète supprimé.
  - `AnalyzeRequest.content` max_length=50_000 verrouillé par tests.
- Tests : 150/150 (+10).
- Next : test E2E manuel.

### 2026-05-26
- Done: Documentation de la configuration multi-provider (README + config.example.yaml).
- Next : test E2E manuel.

### 2026-05-26 (plus tôt)
- Done: Homogénéisation config — `config.yaml` unique (vault + LLM + serveur), `.env` secrets only.
- Tests : 140/140.
- Next : test E2E manuel.

### 2026-05-24
- Done: Direction 2 (prompting lettre) + Direction 4 (outreach) + revert prompts vers le repo.
- Tests : 140/140 (+21).
- Next : test E2E complet.

### 2026-05-23
- Done: Abstraction LLM multi-provider complète.
- Tests : 119/119 (+31).
- Next : directions /explore restantes.

### 2026-05-22
- Done: Audit complet + 15 items actionnables.
- Tests : 88/88 (+25).

### 2026-05-20
- Done: Fix plugin Firefox, cache entité, flag --refresh, tests complémentaires, README.md complet.
- Tests : 63/63 (+9).

### 2026-05-19
- Done: audit infra-expert, quick fixes sécurité, ObsidianWriter R2, pricing dynamique, fix CompanyAnalyzer.
- Tests : 54/54 (+12).

### 2026-05-14
- Done: §6.0–§6.2, §6.5 vault_layout, document_loader, build_system_blocks.
- Tests : 42/42.

### 2026-04-13
- Done: Phase 3 (tests), Phase 4 (cover letter), Phase 1 (plugin Firefox), Phase 5 guide.
- Tests : 42/42.

### 2026-04-10
- Bootstrap : contexte projet initialisé, phases 0–3.5 complétées.
