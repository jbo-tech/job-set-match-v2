---
created: 2026-09-24
modified: 2026-11-28
---

# Baseline — protocole de vérification manuelle

> Ce que la suite de tests ne peut pas prouver : la chaîne réelle
> plugin → backend → LLM → Brave → Playwright → vault. Tout ce qui sert
> pendant le run est dans ce fichier. On mesure, on documente, **on ne corrige
> rien** pendant le lot ; les corrections viendront après et pourront alors être
> prouvées.

Deux règles tenues de bout en bout :

1. **Mesurer avant de demander.** Chaque run écrit une ligne dans `runs.jsonl` ;
	une étape sans chronomètre ne se diagnostique pas.
2. **Choisir la deuxième métrique avant d'optimiser la première.** Si on touche
	au prompt d'analyse, on surveille *à la fois* le contrat verbatim, le coût et
	la dispersion des scores.

**Traces déclarées** (relues à chaque régénération de ce fichier) :

| Trace | Chemin | Écrite par |
|---|---|---|
| Journal de run | `runs.jsonl` (racine du repo, git-ignoré) | chaque `Pipeline.run`, CLI comme HTTP, succès comme erreur |
| Étiquette du lot | champs `lot` / `case` de chaque ligne | les variables `JSM_RUN_LOT` / `JSM_RUN_CASE` de l'environnement du serveur |
| Prompts exécutés | `05_Resources/Prompts/*.md`, empreintes dans les champs `prompt_version` et `generation_prompt_version` | relus par `Pipeline.run` à **chaque** run : l'empreinte est celle du texte envoyé, pas celle lue au démarrage |
| Verdicts humains | carnet personnel hors du dépôt, `$VAULT/05_Resources/Jobset/Carnet de test.md` (section " Carnet " ci-dessous), et les lignes `Verdict : ____` de l'étape 5, à y recopier | vous, à la main, après chaque run |
| Chiffres du lot | section " Résultats " ci-dessous | vous, à la fin de l'étape 4 |

---

## Prérequis (une fois, ~15 min)

```bash
cd ~/Wip/coding/jobset\&match-v2

# 1. Config métier — elle vit dans ~/.config/jobset-match/, PAS à la racine du repo
ls ~/.config/jobset-match/config.yaml
grep -E "vault_root|default:|score_threshold" ~/.config/jobset-match/config.yaml

# 2. Secrets présents (compte les lignes non vides, n'affiche rien)
grep -cE '^(ANTHROPIC_API_KEY|AUTH_TOKEN|BRAVE_API_KEY)=.+' .env   # attendu : 3

# 3. Suite de tests verte AVANT de mesurer quoi que ce soit
uv run pytest -q

# 4. Journal vide pour que le lot soit un lot — on déplace, on ne supprime pas
[ -f runs.jsonl ] && mv runs.jsonl ~/runs-avant-baseline-$(date +%F).jsonl

# 5. Backup du vault — le pipeline écrit dedans
#    VAULT = la racine de votre vault (la valeur de vault_root du point 1) ;
#    cette variable sert aussi à l'étape 5
VAULT=<chemin de votre vault>
cp -r "$VAULT" "$VAULT.bak-$(date +%F)"

# 6. Les prompts exécutés sont ceux du vault, et les documents personnels sont
#    ceux que vous croyez : comparer les empreintes au tableau ci-dessous
uv run python -c "
from app.config import load_app_config
from app.services.prompt_loader import PromptLoader
from app.services.document_loader import DocumentLoader
from app.utils.prompt_version import prompt_fingerprint
cfg = load_app_config()
l = PromptLoader(cfg.vault)
for k in ('analysis', 'company', 'generation', 'outreach', 'extraction'):
    print(f'{k:12s} {prompt_fingerprint(l.load(k))}')
d = DocumentLoader(cfg.vault)
print(f'{\"docs_version\":12s} {d.fingerprint()}  ({sum(len(v) for v in d.load().values())} caracteres)')
"
# 7. Serveur joignable sur le port de la config, et le popup pointe dessus
#    (voir " Piège du port " plus bas). Serveur lancé : voir l'étape 1.
grep -n "port:" ~/.config/jobset-match/config.yaml       # server.port, 8010 ici
curl -s http://127.0.0.1:8010/health                     # attendu : {"status":"ok"}
#    Popup du plugin → URL du backend = http://127.0.0.1:8010
```

**Prérequis propres à l'étape 5** (dossier de candidature, garde, PDF depuis
l'onglet) :

- Serveur lancé : `uv run python -m app.main --serve` (port lu dans
  `server.port` de `~/.config/jobset-match/config.yaml`, 8010 ici). Le contrôle
  n°7 ci-dessus doit répondre `{"status":"ok"}` **avant** d'ouvrir le popup.
- `vault.paths.applications` vaut `03_Applications` dans cette config
  (vérifié le 2026-11-25) : le défaut du code est `04_Applications`, une config
  sans `paths` écrirait ailleurs que ce que la Base lit.
  `grep -n "applications:" ~/.config/jobset-match/config.yaml` → `03_Applications`.
- Plugin **0.1.6** installé depuis le `.xpi` signé (`about:addons`), et non
  plus en module temporaire : le popup affiche la version du manifeste
  (`grep '"version"' plugin/manifest.json` → `0.1.6`). La signature a été faite
  par le propriétaire le 2026-11-25 ; l'installation n'a pas encore été exercée
  sur une offre réelle.
- `runs.jsonl` : ne **pas** le déplacer pour cette étape, ses lignes
  d'octobre servent de point de comparaison ; repérer le numéro de la dernière
  ligne (`wc -l runs.jsonl`, 36 au 2026-11-25) pour ne lire que les nouvelles.
  Le journal est celui du dépôt où tourne le serveur : lancer le serveur et
  `trace` depuis le même dépôt.
- Les offres d'octobre (fichiers à plat `*.analyse.md`) ne servent **pas** à
  l'étape 5 : elles n'ont ni dossier, ni JSON d'analyse, ni note
  `type: candidature`. Choisir des offres analysées depuis le lot 3 (voir 5.4).

**Empreintes de référence** (relevées le 2026-11-28 : les quatre prompts du vault sont inchangés depuis le 2026-10-22) — une valeur qui diffère n'est pas une
erreur en soi : c'est une édition, volontaire ou non. Si vous n'avez rien édité,
c'est un formateur qui a frappé, et le lot porterait un prompt que vous n'avez
pas écrit.

| Clé | Empreinte | Dernière édition |
|---|---|---|
| `analysis` | `3f2cb3b3` | export du 2026-10-21 |
| `company` | `4176486e` | contrat de sortie, 2026-10-21 |
| `generation` | `fbfed233` | style délégué au document `personnalite`, 2026-10-22 |
| `outreach` | `6bfe57bd` | style délégué, mention " le CV n'est pas fourni ", 2026-10-22 |
| `extraction` | `acb3e221` | **Pas dans le vault** : la clé n'est pas déclarée dans `vault.prompts`, la garde " pas une offre " tourne sur la graine du code (`app/prompts/extraction.py`). Cette empreinte change avec le code, pas avec une édition du vault |
| `docs_version` | `611a7721` | 77 009 caractères au 2026-11-28 (le lot d'octobre : `7f500522`, 76 143 caractères). Les documents évoluent : **relever l'empreinte au début de chaque lot** plutôt que de se fier à celle-ci |

Le contrôle n°6 ne doit afficher que des empreintes. Pour `extraction`, le
journal du serveur dit la source (`jobsetmatch.log`, à chaque chargement) :
`Prompt 'extraction' non déclaré dans vault.prompts : source = code
(app/prompts/), pas le vault`. C'est la ligne **attendue** ; son absence, avec
une clé `extraction` déclarée, voudrait dire que la garde lit un fichier du
vault, donc qu'il faut aussi le protéger du Linter.

Noter l'empreinte `docs_version` du jour dans votre carnet personnel : elle dit
sur quelle version de votre profil le lot a été mesuré, et le rapport refuse de
fondre deux versions dans la même médiane.

**Pièges connus** :
- `config.yaml` à la racine du repo est **ignoré** ; seul
  `~/.config/jobset-match/config.yaml` compte (`./install.sh` fait la copie).
- `AUTH_TOKEN` doit être **ASCII** : un caractère accentué casse l'en-tête HTTP,
  et le popup du plugin le refuse à la saisie.
- Capture PDF : sur un OS récent, Playwright n'a pas de Chromium. `./install.sh`
  bascule alors sur un Chromium système et écrit
  `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` dans `.env`. Rien trouvé →
  `sudo snap install chromium`, puis relancer `./install.sh`.
- Sans `BRAVE_API_KEY`, l'analyse entreprise tourne sans recherche web : le run
  réussit, mais `company` ne mesure plus la même chose.
- **Piège du port : `NetworkError when attempting to fetch resource` dans le
  popup.** Observé le 2026-11-27 : aucune requête `/analyze` dans le journal du
  serveur, et rien n'écoutait sur le port 8010 (celui de `server.port`). Le plugin
  vise par défaut `http://127.0.0.1:8000` (`DEFAULT_BACKEND_URL` dans
  `plugin/background/service_worker.js`) ; sur ce poste, le port 8000 est pris
  par un autre service. Deux causes possibles, qui se distinguent par
  `ss -ltn | grep 8010` : vide = serveur non lancé (ou arrêté), à relancer ;
  une ligne `LISTEN` = serveur up, donc l'URL saisie dans le popup est fausse
  (voir la ligne `NetworkError` de " Diagnostiquer un échec "). Rien n'est écrit
  ni payé dans les deux cas.
- **Un onglet mis en veille par Firefox fait échouer le plugin avant le POST.**
  Observé le 2026-10-23 sur un jobboard, après onze analyses réussies : le
  popup affichait la chaîne brute " Could not establish connection. Receiving
  end does not exist. ". Quinze onglets d'offres ouverts et Firefox libère les
  processus de contenu des onglets inactifs ; l'injection du script
  d'extraction n'a alors plus de destinataire. Aucune ligne n'arrive dans le
  journal, rien n'est écrit ni payé : recharger l'onglet (F5) et relancer. Les
  messages du plugin distinguent ce cas, la page en chargement et un service de
  fond injoignable depuis le 2026-10-24.
- **Le formateur d'Obsidian réécrit les prompts.** Le plugin Linter est en
  `lintOnFileChange: true` : il renumérote les listes ordonnées (`2.` et `3.`
  deviennent `1.`) et convertit les indentations, donc il change le prompt sans
  le dire. `05_Resources/Prompts` est dans `foldersToIgnore` depuis le
  2026-10-21 — **l'exclusion n'est active qu'après un rechargement d'Obsidian**
  (Ctrl+R). Le contrôle n°6 ci-dessus est là pour ça : quatre " intact " avant
  de mesurer (`extraction` est hors sujet : il vient du code), sinon le lot porte
  un prompt que vous n'avez pas écrit.
- Une clé de `config.yaml` inconnue, ou une clé de `llm.temperatures` hors
  (`analysis`, `company`, `generation`, `outreach`), **fait échouer le
  démarrage** depuis le 2026-10-21. C'est voulu : avant, la valeur était ignorée
  en silence. Lire le message, il nomme la clé.

**Étiqueter le lot** — à faire **avant** de lancer le serveur, dans le terminal
qui le lancera :

```bash
export JSM_RUN_LOT=baseline-$(date +%Y-%m)
```

Pour les cas volontairement aberrants du tableau de l'étape 3 (#8, #9, #14, #15),
relancer le serveur avec `export JSM_RUN_CASE=14`, et **retirer la variable**
(`unset JSM_RUN_CASE`) pour les offres normales. Sans cette séparation, une page
qui n'est pas une offre tire les médianes de coût, de latence et la dispersion
des scores du lot entier.

**Point de contrôle** : tests verts, `vault_root` = le vault attendu (`$VAULT`),
sauvegarde faite, pas de `runs.jsonl` à la racine, `JSM_RUN_LOT` exporté, six
empreintes conformes au tableau ci-dessus (ou un écart que vous savez expliquer),
`/health` répond sur le port de la config, et le popup pointe sur ce port.

**Les coûts du lot ne sont pas comparables aux lignes d'octobre.** Deux
changements du 2026-10-21 et du 2026-10-22 les déplacent tous les deux vers le
bas : la double facturation des jetons lus en cache est corrigée, et le CV et les
questions d'entretien ne sont plus envoyés (~4 300 jetons de moins par appel,
quatre appels par run). Le lot est une nouvelle base, pas la suite de l'ancienne.

---

## Vérifiable seul (repo uniquement, aucun coût)

```bash
uv run python -m pytest -q                         # attendu : 467 passed
uv run ruff check app tests scripts                # attendu : All checks passed
npx --yes web-ext lint --source-dir plugin         # attendu : 0 erreur, 0 notice, 3 avertissements (voir ci-dessous)
uv run python scripts/runs_report.py               # lit runs.jsonl ; sans journal : « Aucun run enregistré : …/runs.jsonl »
```

Quoi regarder dans chaque sortie :

- **pytest** : la dernière ligne, `467 passed`. Un nombre différent n'est pas une
  panne en soi (des tests ont été ajoutés ou retirés) : lire l'écart avant de
  continuer. Toute ligne `failed` ou `error` arrête le protocole.
- **ruff** : `All checks passed`. `ruff format` n'a jamais été passé (dette
  documentée dans `reference.md`) : ne pas lancer `ruff format --check` ici.
- **web-ext lint** (mesuré le 2026-11-25 sur la 0.1.6) : `errors 0`, `notices 0`,
  `warnings 3`. Les trois avertissements connus : `strict_min_version` ignoré
  pour `data_collection_permissions` sur Firefox, idem sur Firefox Android, et
  `sign.sh` signalé comme fichier superflu (il est exclu du paquet signé par
  `--ignore-files`). Une erreur, ou un quatrième avertissement, est nouveau.
- **runs_report.py** : lire d'abord l'en-tête (nombre de lignes, étiquette de
  lot), puis la section des statuts : `not_an_offer` y est compté à part. Le
  rapport n'agrège pas encore `pdf_source`, `extraction_*` ni `generation_reason`
  (dette notée dans `reference.md`) : ces champs se lisent dans la ligne brute
  (voir " Lire les traces ").

Ce que ça prouve : la logique du pipeline, les garde-fous (SSRF, path
traversal, auth), le format des lignes du journal et l'agrégation — le tout
contre des mocks. Ce que ça ne prouve **pas** : qu'un vrai LLM renvoie un JSON
parsable, qu'une vraie page s'extrait, que Playwright démarre, que le vault
reçoit un dossier lisible dans Obsidian. C'est l'objet de la suite.

---

## Nécessite l'intervention

**Ordre imposé** : du moins de pièces mobiles au plus. Le CLI (étape 1) exclut
le navigateur et le plugin ; si ça casse là, c'est le backend. Le plugin
(étape 2) n'ajoute que l'extraction et le transport. Le lot (étape 3) n'a de
sens qu'une fois les deux chemins d'entrée validés — sinon on mesure une panne.
L'étape 5 (lot 3, garde, PDF depuis l'onglet) vient après le lot : elle
vérifie ce qui a été livré depuis octobre, sur le même vault.

### Étape 1 — La chaîne à vide, en CLI (~10 min)

Terminal 1 :

```bash
uv run python -m app.main --serve --reload
```

Le port vient de `server.port` dans `config.yaml`. **Sur ce poste, le port 8000
est déjà pris** par le conteneur Docker `audiomuse-flask` (publié sur
`0.0.0.0:8000`, donc il occupe aussi `127.0.0.1`) : mettre par exemple
`port: 8010` dans `config.yaml`, ou forcer ponctuellement avec
`uv run uvicorn app.main:app --reload --port 8010`. Si le port est occupé, le
serveur le dit (`address already in use`) au lieu de démarrer ailleurs.

Terminal 2 :

```bash
curl -s localhost:8010/health                      # attendu : {"status":"ok"}
TOKEN=$(grep '^AUTH_TOKEN=' .env | cut -d= -f2- | tr -d '"'"'")
curl -s -H "X-Auth-Token: $TOKEN" localhost:8010/stats    # attendu : compteurs JSON
curl -s localhost:8010/stats                       # attendu : {"error":"Unauthorized"}
```

Puis un run CLI sur une offre réelle, texte collé dans un fichier :

```bash
uv run python -m app.main "<URL de l'offre>" ~/offre.txt
uv run python scripts/runs_report.py
```

**À observer** : `"status": "success"` sur stdout ; **une** ligne dans
`runs.jsonl` avec `durations_s` rempli ; un dossier `Entreprise - Poste - Date`
dans le vault (`03_Applications/{slug}/`, dossier de candidature), lisible dans
Obsidian. PDF absent (`pdf_captured: false`) →
Playwright/Chromium : noter, ne pas corriger.

### Étape 2 — Le plugin (~10 min)

1. Firefox → `about:debugging#/runtime/this-firefox` → " Charger un module
	complémentaire temporaire " → `plugin/manifest.json`.
	⚠ Un module temporaire **disparaît au redémarrage de Firefox**. Pour une
	installation durable : `./plugin/sign.sh` (identifiants AMO requis).
2. Popup → backend `http://127.0.0.1:8010` (le port du serveur ; **pas**
	`localhost` : refusé, seul `127.0.0.1` est autorisé), coller le token.
	⚠ Champ laissé vide = repli sur le port 8000 du plugin
	(`DEFAULT_BACKEND_URL`, `service_worker.js:12`), occupé ici par un autre
	service (un conteneur Docker) : le popup affiche alors `HTTP 404`. Saisir
	l'URL explicitement. Si le popup affiche `NetworkError when attempting to
	fetch resource`, rien n'écoute à l'URL saisie : voir le piège du port dans
	les prérequis.
3. Ouvrir une offre, cliquer Analyser (jusqu'à ~2 min ; timeout plugin 120 s).
4. Recliquer sur la même offre → attendu : " déjà analysée " + bouton
	**" Ré-analyser quand même "**.

**À observer** : réponse dans le popup ; nouvelle ligne dans `runs.jsonl` ;
`content_source` (`plugin`, `cli` ou `fetch`) et `content_chars_used` — c'est là qu'on
voit si l'extraction du plugin suffit ou si le fallback serveur prend le relais.

### Étape 3 — Le lot de référence (~2 h, étalé)

10 à 15 offres **réelles**, choisies pour couvrir les cas, pas pour représenter
une semaine de veille.

> **Historique pour la colonne " À lire ".** Le lot d'octobre a été mesuré sur
> l'ancien format à plat (`*.analyse.md`, `*.analyse.v2.md`, `*.offre.md` dans
> `03_Applications/`). Depuis le lot 3, une analyse écrit un dossier
> `03_Applications/{slug}/` : l'analyse est `{slug} - Analyse.md`, les versions
> antérieures sont archivées dans `annexes/analyses/`. Les mentions
> `.analyse.md` / `.analyse.v2.md` du tableau valent pour octobre ; pour un
> nouveau lot, lire le dossier et le champ `analysis_id` du journal.

| #   | Cas                                   | Ce qu'il teste                        | À lire dans la ligne du run           |
| --- | ------------------------------------- | ------------------------------------- | ------------------------------------- |
| 1   | Offre idéale, cœur de cible           | Le haut de l'échelle                  | `scores`                              |
| 2   | Offre clairement hors sujet           | Le bas — la porte filtre-t-elle ?     | `gate_passed: false`                  |
| 3   | Offre limite                          | La zone où `decision` se joue         | `scores.decision`                     |
| 4   | LinkedIn (derrière login)             | Extraction plugin sur DOM authentifié | `content_chars_in`                    |
| 5   | Welcome to the Jungle                 | Un second format de page              | `content_source`                      |
| 6   | France Travail / APEC                 | Format administratif, verbeux         | `verbatim`                            |
| 7   | Offre en anglais                      | Le prompt impose une sortie française | (lecture du `.analyse.md`)            |
| 8   | Offre très courte (< 200 car.)        | Déclenche `needs_fetch` → fallback    | `content_source: fetch`               |
| 9   | Offre très longue (> 50 000 car.)     | Troncature plugin et modèle           | `content_chars_in` ≤ 50 000           |
| 10  | Entreprise inconnue / très petite     | `CompanyAnalyzer` sans matière        | `durations_s.company`, `company_step` |
| 11  | Entreprise déjà analysée              | Cache entité                          | `company_step: cached`                |
| 12  | Ré-soumission de la #1                | Dédup vault                           | `status: deduplicated`                |
| 13  | La #1 avec `--refresh` (ou le bouton) | Bypass des caches                     | `.analyse.v2.md` dans le vault        |
| 14  | Page qui n'est pas une offre          | Entrée aberrante                      | `status`, `error`                     |
| 15  | ATS (Workday, Greenhouse…)            | Rendu JS — le contenu arrive-t-il ?   | `content_chars_in`                    |

**Après chaque run**, une ligne dans votre carnet personnel
(`$VAULT/05_Resources/Jobset/Carnet de test.md`) : ce que **vous**
auriez décidé. C'est le seul jugement humain du lot — gratuit sur le moment,
irrécupérable trois semaines plus tard. Aucune trace machine ne le remplace.

#### Carnet — hors du dépôt

Les verdicts humains vivent dans un carnet personnel, tenu hors du dépôt, dans
le vault : `$VAULT/05_Resources/Jobset/Carnet de test.md`. Il est rapproché du tableau ci-dessus par le **numéro de cas** (#1 à
#15, puis une ligne par offre hors panel). Le dépôt est public : ni noms de
décisions ni avis sur des employeurs n'y sont écrits. Une ligne par offre
analysée, avec ces colonnes :

| Colonne | Contenu | À quoi elle sert |
|---|---|---|
| `decision` du modèle | `GO` / `NO-GO` et total, lus dans le journal et le `.analyse.md` | Rien à saisir : recopié de la trace |
| Votre décision | Ce que **vous** auriez fait (postuler ou non), écrit avant de relire l'avis | Étalon de qualité du lot : la question 3 de « Lire les traces » compte l'accord avec elle |
| Avis | Une ligne : pourquoi votre décision et celle du modèle divergent, ou concordent | Repérer où les deux divergent : c'est là que se trouve le défaut du prompt, pas dans les cas d'accord |

Noter aussi dans le carnet, en tête : `docs_version`, `prompt_version`, nombre
d'offres distinctes, d'analyses et de dédups, dates du lot. Lot d'octobre :
`docs_version` `7f500522`, `prompt_version` `3f2cb3b3`, 22 offres distinctes,
25 analyses, 3 dédups, du 2026-10-23 au 2026-10-24 ; les quinze cas du panel
sont couverts sauf #9.

### Étape 4 — Lire le lot (~30 min)

```bash
uv run python scripts/runs_report.py
```

Le rapport se recalcule à volonté depuis `runs.jsonl` ; inutile de l'archiver
dans `docs/`. Recopier les chiffres dans " Résultats ", puis **s'arrêter** : les
corrections se décident après, sur des chiffres, pas pendant, sur des
impressions.

### Étape 5 — Dossier de candidature, garde et PDF depuis l'onglet (~45 min)

Ces six contrôles portent sur le lot 3 (dossier de candidature), la garde
" cette page n'est pas une offre " et la capture PDF depuis l'onglet (plugin
0.1.6). **Aucun n'a été exercé sur une offre réelle** à la date de ce fichier.
Même règle que le reste du protocole : on observe, on note, on ne corrige pas.
Chaque ligne `Verdict : ____` se recopie dans le carnet
(`$VAULT/05_Resources/Jobset/Carnet de test.md`), avec le numéro de sous-étape.

Une fois, dans le terminal de travail (le serveur tourne dans un autre) :

```bash
cd ~/Wip/coding/jobset\&match-v2
# VAULT : défini dans les prérequis (même terminal, sinon le redéfinir)
N=$(wc -l < runs.jsonl)                              # 36 au 2026-11-25
# Affiche les lignes ajoutées au journal depuis N, champs utiles seulement
trace() { tail -n +$((N+1)) runs.jsonl | uv run python -c "
import sys, json
keys = ('ts','status','action','pdf_source','extraction_is_offer','extraction_reason',
        'gate_passed','generation_reason','generation_skipped','application_id',
        'analysis_id','generation_id','refresh','error')
for l in sys.stdin:
    d = json.loads(l)
    print({k: d[k] for k in keys if k in d})
"; }
```

Après chaque sous-étape, `trace` dit ce que le run a laissé. Un champ absent de
la sortie n'a pas été écrit par ce run.

**5.1 — La Base dans le dossier réel.** `Suivi.base` liste les notes
`type: candidature` (une par dossier : `{slug} - Candidature.md`). **Elle est
vide tant qu'aucun dossier n'existe : c'est attendu**, pas une panne. Les offres
d'octobre (fichiers à plat) n'y apparaissent pas avant la normalisation (lot 6) ;
elles restent visibles dans `Dashboard.base`, qui filtre `type == "analyse"` sur
`03_Applications` et `02_Companies`. **Ne pas supprimer `Dashboard.base` avant la
normalisation** : les offres d'octobre disparaîtraient de toute vue.

Le filtre `file.inFolder("03_Applications")` est un chemin depuis la racine du
vault : le fichier peut vivre n'importe où (`03_Applications/`, ou la racine du
vault à côté de `Dashboard.base`). Vérifier d'abord s'il existe déjà :

```bash
ls "$VAULT/03_Applications/Suivi.base" "$VAULT/Suivi.base"   # l'un des deux, ou aucun
grep -n "inFolder" "$VAULT/03_Applications/Suivi.base"       # attendu : file.inFolder("03_Applications")
```

Absent : créer `Suivi.base` avec le contenu ci-dessous (la fixture
`03_Applications_test` qui servait de modèle n'existe plus ; elle n'était pas
versionnée).

```yaml
filters:
  and:
    - file.inFolder("03_Applications")
    - file.ext == "md"
    - type == "candidature"
properties:
  note.entreprise:
    displayName: Entreprise
  note.poste:
    displayName: Poste
  note.decision_humaine:
    displayName: Décision
  note.status:
    displayName: Statut
  note.score_chance:
    displayName: Score
  note.next_action_at:
    displayName: Prochaine action
  note.context_outdated:
    displayName: Contexte à actualiser
views:
  - type: table
    name: Toutes
    order:
      - entreprise
      - poste
      - decision_humaine
      - status
      - score_chance
      - next_action_at
      - file.folder
  - type: table
    name: À examiner
    filters:
      and:
        - status == "to_review"
    order:
      - entreprise
      - poste
      - decision_modele
      - score_chance
      - decision_humaine
  - type: table
    name: À préparer
    filters:
      and:
        - decision_humaine == "apply"
        - status == "to_prepare"
    order:
      - entreprise
      - poste
      - current_generation_id
      - next_action_at
  - type: table
    name: Relances
    filters:
      and:
        - next_action_at && next_action_at <= today()
        - status != "closed"
    order:
      - next_action_at
      - entreprise
      - poste
      - status
  - type: table
    name: Divergences
    filters:
      and:
        - (decision_modele == false && decision_humaine == "apply") || (decision_modele == true && decision_humaine == "skip")
    order:
      - entreprise
      - poste
      - decision_modele
      - decision_humaine
      - score_chance
```

**À observer** : dans Obsidian, ouvrir `Suivi.base` ; la vue " Toutes " est vide
avant 5.2, puis montre une ligne par dossier de candidature créé (contrôle
repris en 5.2). Le filtre sur la fixture, lui, est prouvé : voir le tableau
d'état. Aucune trace machine. Verdict : ____

**5.2 — Une offre réelle depuis le plugin, PDF depuis l'onglet.** Choisir de
préférence une offre dont le PDF d'octobre était vide ou masqué par une bannière
cookies (Effia #3, Act Digital #6, Modjo #4, Pfizer #7 du panel). Cliquer
Analyser dans le popup (jusqu'à ~2 min). Ces offres existent en fichiers à
plat : le popup répond " déjà analysée ", il faut alors cliquer " Ré-analyser
quand même ". Cela crée un **nouveau dossier** à côté des fichiers à plat, sans
toucher à ceux-ci (reference.md, D19) ; la décision du modèle peut changer, les
prompts et les documents personnels ayant évolué depuis octobre. Une offre jamais
analysée évite ce détour.

```bash
trace
SLUG="<Entreprise - Poste - Date>"                   # le nom du dossier créé
ls -R "$VAULT/03_Applications/$SLUG"
```

**À observer** :

- le dossier `03_Applications/{slug}/` contient `{slug} - Offre.md`,
  `{slug} - Analyse.md`, `{slug} - Candidature.md` et `annexes/Offre.pdf`
  (noms définis par `offre_md`, `analyse_md`, `candidature_md` dans
  `app/application_layout.py`) ;
- `trace` : `status: success`, **`pdf_source: "tab"`** (la capture est faite
  depuis la page déjà rendue ; `"url"` signifierait que le plugin n'a pas envoyé
  le HTML : version du plugin ou installation à vérifier), un
  `application_id` et un `analysis_id` ;
- ouvrir `annexes/Offre.pdf` : il est lisible **et contient l'offre**, sans
  bannière cookies en surimpression. Verdict PDF : ____
- dans Obsidian, `Suivi.base` montre une ligne pour ce dossier. Verdict
  Base : ____

**5.3 — Une page qui n'est pas une offre.** Ouvrir un article (par exemple une
page de veille, comme le cas #14 d'octobre), cliquer Analyser.

```bash
ls $VAULT/03_Applications | wc -l                    # à noter AVANT le clic
trace
ls $VAULT/03_Applications | wc -l                    # à comparer APRÈS : identique
```

**À observer** : le popup affiche " Cette page n'est pas une offre d'emploi. "
suivi de la raison donnée par le modèle ; aucun dossier créé (les deux
comptages sont égaux) ; `trace` : `status: not_an_offer`,
`extraction_is_offer: false`, `extraction_reason` non vide, et ni
`pdf_source` ni `application_id` de dossier créé (la chaîne s'arrête avant).
Verdict message : ____

**5.4 — " Générer quand même " sur un NO-GO.** Reprendre le dossier de 5.2 si
la décision du modèle est NO-GO (sinon, une autre offre analysée **après le
lot 3**, donc en dossier, en NO-GO). Dans le popup, cliquer " Générer les
documents quand même ".

**Une offre d'octobre ne convient pas ici ni en 5.5.** Elle n'a pas de JSON
d'analyse : `generate` s'arrête avec " Aucun JSON d'analyse … l'analyse est
antérieure à la persistance JSON, relancer une analyse avec --refresh "
(`status: error` dans `runs.jsonl`). C'est la limite voulue jusqu'à la
normalisation (lot 6). Pour en utiliser une quand même : `--refresh` d'abord
(5.6 donne la commande), en sachant que cela crée un dossier à côté des fichiers
à plat (D19) et que la décision du modèle peut avoir changé.

```bash
trace
grep -n "^## " "$VAULT/03_Applications/$SLUG/$SLUG - Candidature.md"
```

**À observer** : `Candidature.md` contient les sections lettre et outreach
remplies ; `trace` : `generation_reason: human_request`, un `generation_id`.
Un `generation_skipped: documents_exist` signifie que les documents existaient
déjà : ce n'est pas un échec, mais le test n'a pas eu lieu (prendre une offre
sans documents). Verdict : ____

**5.5 — Régénération d'une section éditée à la main.** Modifier à la main le
texte de la section lettre dans `Candidature.md`, puis :

```bash
uv run python -m app.main generate "$SLUG" --regenerate --only letter
ls "$VAULT/03_Applications/$SLUG/annexes/documents/"
trace
```

**À observer** : la section lettre est réécrite, la section outreach est
intacte ; la version précédente (avec votre édition) est archivée dans
`annexes/documents/{generation_id}.md` (l'identifiant est celui de la
génération **précédente**) ; `trace` : `action: generate`,
`generation_reason: human_request`, un nouveau `generation_id`. Verdict
archive : ____

**5.6 — `--refresh` sur la même offre.** Avant : noter à la main dans
`Candidature.md` les champs `decision_humaine`, `status`, les dates et les notes
(les modifier à une valeur reconnaissable si ce sont encore les valeurs par
défaut). Relancer l'analyse avec le bouton " Ré-analyser quand même ", ou :

```bash
uv run python -m app.main "<URL de l'offre>" ~/offre.txt --refresh
ls "$VAULT/03_Applications/$SLUG/annexes/analyses/"
trace
```

**À observer** : l'ancienne analyse est archivée dans
`annexes/analyses/{analysis_id}.md` (et `.json`), `{slug} - Analyse.md` porte la
nouvelle ; les champs propriétaire de `Candidature.md` (`decision_humaine`,
`status`, dates, notes) sont **identiques** à ceux notés avant ; `trace` :
`refresh: true`, un nouvel `analysis_id`, le même `application_id` qu'en 5.2.
Verdict champs préservés : ____

**5.7 — Nettoyage.** Si la fixture `03_Applications_test` existe encore dans le
vault (`ls "$VAULT"`), la supprimer une fois 5.1 à 5.6 passés :

```bash
rm -r "$VAULT/03_Applications_test"
```

Elle a déjà disparu au 2026-11-28 : rien à faire dans ce cas. La sauvegarde de
l'étape " Prérequis " couvre le vault ; ne supprimer ni `03_Applications/`,
ni `Dashboard.base`, ni `runs.jsonl`.

---

## État des chemins de vérification

**Étape 1 franchie le 2026-10-01**, après trois runs CLI sur la même offre
LinkedIn (Sandro — Responsable Projets Digitaux). Ces runs ont servi à vérifier
la chaîne, **pas** à mesurer : leurs lignes sont sorties de `runs.jsonl` et ne
font pas partie du lot.

**Étape 2 franchie le 2026-10-19**, sur une offre LinkedIn
(Unibail-Rodamco-Westfield — IT Project Manager, Data Applications). Deux
lignes : un `success` avec `content_source: plugin` et `content_chars_in:
15 142`, puis un `deduplicated` au second clic. Le bouton " Ré-analyser quand
même " a été exercé ensuite : `refresh: true`, `.analyse.v2.md` écrit,
`offre.md` sauté. L'étape 2 est donc complète, et le cas #13 du lot est couvert.
Ces lignes sortent du journal avant le lot.

Ce run de rafraîchissement a aussi produit le constat le plus important du
protocole à ce jour : **la porte de génération a basculé sur la même offre**.
Voir " Ce que la variance implique pour le lot " ci-dessous.

| Chemin | Étape | État | Preuve |
|---|---|---|---|
| Serveur + `/health` + auth (`/stats` 200 / 401) | 1 | **prouvé** (2026-09-24) | `{"status":"ok"}` et `{"error":"Unauthorized"}` |
| CLI → pipeline → vault | 1 | **prouvé** (2026-10-01) | `status: success`, dossier écrit dans le vault |
| Analyse LLM réelle (JSON parsable) | 1 | **prouvé** (2026-10-01) | `scores` rempli, aucune `AnalysisError` sur 3 runs |
| Capture PDF (Playwright) | 1 | **prouvé** (2026-10-01, reconfirmé 2026-10-19) | `pdf_captured: true` en 7,3 s ; PDF de 8 pages relu à la main, corps de l'offre présent, bannière cookies LinkedIn en surimpression. Le 2026-10-19 sur LinkedIn via le plugin : 11,0 s, sous la borne de 15 s du scope |
| Analyse entreprise (Brave + tool-use) | 1, 3 | **prouvé** (2026-10-01) | `company_step: ok`, 14 recherches, 0 sans résultat |
| Porte de génération + lettre | 1, 3 | **prouvé** (2026-10-01) | `gate_passed` et `letter_generated` vrais |
| Outreach | 1, 3 | **prouvé** (2026-10-23) | L'unique passage de la porte du lot a produit accroche LinkedIn et e-mail : `outreach_generated: true`, `outreach_keywords` exact 88 %, couverture 100 %. Le parsing tolérant tient — mais sur un seul run, après l'échec du 2026-10-19 (virgule traînante) |
| Partage du cache de prompt | 1 | **prouvé** (2026-10-01, reconfirmé 2026-10-19) | `outreach` : `cache_create=0`, `cache_read=34899`. Le 2026-10-19 : `cover_letter` écrit 32 441 jetons, `outreach` en lit 32 441 et n'en écrit aucun |
| Dédup vault (sans `refresh`) | 2, 3 (#12) | **prouvé** (2026-09-25, reconfirmé 2026-10-19 depuis le plugin) | `status: deduplicated` sans aucun appel LLM |
| `refresh` / bouton ré-analyse | 2, 3 (#13) | **prouvé** (2026-10-19) | `refresh: true` depuis le popup, `.analyse.v2.md` écrit, `offre.md` et fiche entité non réécrits |
| Plugin : extraction + POST + popup | 2 | **prouvé** (2026-10-19, 11 runs le 2026-10-23) | `content_source: plugin` sur les onze lignes du lot. Un échec sur un onglet mis en veille par Firefox, avant le POST : voir les pièges des prérequis |
| Prompts chargés depuis le vault | 3 | **prouvé** (2026-10-21) | Pipeline construit sur la config réelle : quatre prompts chargés depuis `05_Resources/Prompts/`, texte identique à la graine du dépôt. Édition à chaud vérifiée : `generation_prompt_version` est passé de `c0a68dd8` à `1a54052d` et le nouveau texte est arrivé au générateur de lettre **sans redémarrage** |
| Échec bruyant d'un prompt déclaré mais cassé | 3 | **prouvé par les tests** (2026-10-21) | `PromptError` sur fichier absent, illisible ou vide après nettoyage. Jamais déclenché sur un run réel — et c'est tant mieux |
| Frontmatter de la fiche entité | 3 | **prouvé sur run réel** (2026-10-24) | Le modèle produit bien le bloc : les 23 fiches du lot portent `secteur`, `taille`, `maturite_data` et `score_culture` à côté des quatre clés du code |
| Comptabilité du coût (cache non double-facturé) | 3, 4 | **prouvé sur le lot** (2026-10-24) | `run_cost_usd` médian à 0,028 $ sur 25 runs, contre 0,085 $ le 19 octobre à périmètre comparable. La baisse combine la correction de facturation et le retrait de deux documents du contexte, elle ne les sépare pas |
| Reprise Brave sur 429 | 3 | **prouvé** (2026-10-19) | 20 recherches dans un run, zéro 429, espacement à 1,5 s |
| Style de la lettre délégué au document `personnalite` | 3, 4 | **exercé une fois, contrat tenu** (2026-10-23) | Unique lettre du lot (Keyrus), vérifiée mot à mot : six points du contrat tenus (mots interdits, formulations proscrites, ouverture, fermeture, ancres, garde-fous factuels), 1 487 caractères en 6 paragraphes. **n = 1** : le seuil de 7,1 empêche d'en avoir plus (faiblesse 1). Citations dans le carnet personnel |
| Empreinte des documents (`docs_version`) | 3 | **prouvé par les tests** (2026-10-22) | Stable sur deux appels, insensible à un `touch`, change sur une édition de contenu et sur un déplacement de texte d'un document à l'autre. Mesurée sur la config réelle : `7f500522` au lancement du lot d'octobre, 76 143 caractères |
| Fallback fetch serveur (`needs_fetch`) | 3 (#8) | **prouvé** (2026-10-24) | Craft AI, 10 caractères extraits par le plugin : `content_source: fetch`, analyse complète en 96 s pour 0,033 $. Déclenché par `len(content) < 200`, pas par un drapeau du plugin |
| Cache entité (`company_step: cached`) | 3 (#11) | **prouvé** (2026-10-24) | Deux offres Scaleway après la fiche du 10-23 : boucle entreprise sautée, 199,7 s → 38,8 s et 0,028 $ → 0,007 $ sur la même offre. À noter : la fiche réutilisée garde le titre de la **première** offre qui l'a produite (« Scaleway — Product Manager, AI Inference »), la seconde offre lit donc un cadrage écrit pour une autre |
| Entrée qui n'est pas une offre | 3 (#14) | **exercé, aucune garde** (2026-10-24) | Article Tekkit.io : le modèle refuse correctement (1/10, « postuler serait incohérent ») mais la chaîne va au bout — PDF, 20 recherches Brave, fiche entreprise, fichier dans `03_Applications`, 94 s, 0,018 $ |
| Signature plugin (`sign.sh`) | — | **prouvé** (2026-11-23) | Version 0.1.2 signée en canal unlisted : `.xpi` de 305 Ko dans `plugin/web-ext-artifacts/`, `sign.sh` absent du paquet. `icons/icon-source.jpg` y est encore (267 Ko, 84 % du paquet) : à exclure à la prochaine signature. Installé depuis `about:addons`, le module survit au redémarrage de Firefox (constaté à la main le 2026-11-23) |
| La porte discrimine-t-elle ? (D9) | 4 | **tranché le 2026-10-19 : non** | La même offre a donné `decision: true` (`chance` 6,5) puis `decision: false` (`chance` 5,8) à 32 minutes d'écart, même modèle, même `prompt_version`, entrée à 0,5 % près. La porte échantillonne du bruit autour d'un seuil |
| Variance du modèle sur entrée identique | 4 | **mesurée, à retenir** | 3 runs, même offre, même prompt : `chance` 6,4 / 6,8 / 7,5 ; `analysis` 58 s / 75 s / 121 s ; `keywords` exact 100 % / 100 % / 50 % |
| Filtre de `Suivi.base` sur la fixture `03_Applications_test/` | 5.1 | **prouvé** (2026-11-25, constaté par le propriétaire) | La Base liste les dossiers de la fixture, Linter actif inclus. La fixture n'existe plus. `Suivi.base` est maintenant dans le dossier réel `03_Applications` avec le filtre `file.inFolder("03_Applications")` ; elle est **vide, ce qui est attendu** (aucune note `type: candidature` n'existe encore). Reste à voir une ligne apparaître après 5.2 |
| Signature plugin 0.1.6 (capture PDF depuis l'onglet) | — | **prouvé** (2026-11-25) | `.xpi` signé par le propriétaire ; `web-ext lint` sur la 0.1.6 : 0 erreur, 0 notice, 3 avertissements connus |
| Installation de la 0.1.6 depuis le `.xpi` signé sur une offre réelle | 5.2 | **câblé, jamais exercé** | Aucune ligne de `runs.jsonl` postérieure au 2026-10-24 : aucune trace |
| Dossier de candidature complet + ligne dans la Base (offre réelle, plugin) | 5.2 | **câblé, jamais exercé** | Trois notes + `annexes/Offre.pdf` ; vérifié par les tests, pas sur une offre réelle |
| PDF capturé depuis l'onglet, lisible et contenant l'offre | 5.2 | **câblé, jamais exercé** | `pdf_source: "tab"` attendu ; défaut d'octobre : PDF vide (#3, #6) ou bandeau cookies (#4, #7) |
| Garde " pas une offre " (popup, rien d'écrit) | 5.3 | **câblé, jamais exercé** | `status: not_an_offer`, `extraction_is_offer: false` ; la ligne " Entrée qui n'est pas une offre " plus haut reste vraie pour octobre |
| " Générer quand même " sur un NO-GO | 5.4 | **câblé, jamais exercé** | `generation_reason: human_request`, sections lettre et outreach remplies |
| `generate --regenerate --only letter` après édition manuelle | 5.5 | **câblé, jamais exercé** | Ancienne version dans `annexes/documents/{generation_id}.md` |
| `--refresh` préserve les champs propriétaire de `Candidature.md` | 5.6 | **câblé, jamais exercé** | Ancienne analyse dans `annexes/analyses/` ; `decision_humaine`, `status`, dates, notes inchangés |
| `NetworkError when attempting to fetch resource` dans le popup | 2 | **diagnostiqué** (2026-11-27), cause d'environnement | Aucune requête `/analyze` au journal du serveur, rien sur le port 8010 ; le plugin vise 8000 par défaut, port pris par un autre service. Serveur non lancé ou URL du popup fausse, pas un défaut de code. Contrôle : prérequis n°7 |
| `generate` sur une offre d'octobre (format à plat) | 5.4, 5.5 | **limite constatée, voulue jusqu'au lot 6** (2026-11-27) | `status: error` : " Aucun JSON d'analyse … relancer une analyse avec --refresh ". Les offres d'octobre n'ont pas de JSON. Contournement : `--refresh`, qui crée un dossier à côté des fichiers à plat (reference.md D19) |
| Troncature d'une offre de plus de 50 000 caractères (#9) | 3 | **question ouverte** | Aucun spécimen trouvé ; ni plugin ni modèle exercés |

### Ce que la variance implique pour le lot

Trois runs de la même offre avec le même prompt ont donné trois notes
différentes (6,4 puis 6,8 puis 7,5) et trois latences d'analyse très
différentes (58 s, 75 s, 121 s). La température d'analyse est à 0,2, pas 0.

Deux conséquences pour la lecture du lot :

1. **Un écart de moins d'un point sur `chance` ne veut rien dire.** D9 ne peut
	donc pas se trancher sur une valeur, seulement sur un **ordre** : l'offre
	idéale doit noter au-dessus de l'offre limite, elle-même au-dessus de l'offre
	hors sujet.
2. **Le contrat verbatim bouge aussi** : `keywords` est passé de 100 % à 50 %
	d'exactitude entre deux runs **à code identique**. Un seul run ne peut donc
	pas valider ni invalider une modification de prompt ; il faut le lot entier,
	ou plusieurs répétitions de la même offre.
3. **La porte franchit la frontière avec le bruit.** Le 2026-10-19, la même
	offre LinkedIn a donné `decision: true` (`chance` 6,5) à 22 h 36, puis
	`decision: false` (`chance` 5,8) à 23 h 08. Même modèle d'analyse, même
	`prompt_version` `a707e22f`, contenu à 0,5 % près (15 142 puis 15 067
	caractères, l'extraction DOM varie). Le premier run a produit une lettre, le
	second non.

### Ce que D9 devient

La question " la porte discrimine-t-elle ? " est tranchée, et la réponse est
non : elle ne sépare pas des offres, elle échantillonne du bruit autour d'un
seuil. Ce n'est pas une raison de la supprimer — elle écarte bien le hors sujet
franc — mais elle ne peut pas arbitrer la zone limite.

Trois conséquences pour le lot :

- **Choisir les quinze offres loin du seuil.** Deux offres qui l'encadrent
	donneront un verdict de tirage au sort, pas une mesure.
- **Le cas 3 (offre limite) ne teste plus la porte, il mesure sa dispersion.**
	Le passer plusieurs fois sur la même offre vaut mieux qu'une fois sur une
	offre bien choisie.
- **Un run qui ne franchit pas la porte ne mesure ni la lettre, ni l'outreach,
	ni le cache de génération.** C'est arrivé le 2026-10-19 : trois chemins
	non exercés par un seul tirage défavorable.

---

## Lire les traces

Une ligne JSON par run dans `runs.jsonl` :

| Champ | Ce qu'il répond |
|---|---|
| `status`, `error` | Issue du run, y compris en échec — le taux d'échec est une mesure |
| `durations_s` | Où part le temps : `fetch_fallback`, `analysis`, `pdf_capture`, `company`, `generation`, `vault_write`, `total`. Une étape qui a levé a quand même sa durée |
| `analysis_cost_usd` / `run_cost_usd` | Coût de l'analyse seule vs du run complet. **Les coûts enregistrés avant le 2026-10-21 sont surestimés sur toute route compatible OpenAI (openrouter, deepseek)** : `input_tokens` portait `prompt_tokens`, qui inclut déjà les jetons lus en cache, donc ceux-ci étaient facturés au tarif plein puis au tarif cache. Ne pas mélanger ces lignes avec celles du lot |
| `prompt_version`, `generation_prompt_version`, `model`, `temperature` | À quelle configuration rattacher la ligne. Depuis le 2026-10-21 les prompts viennent du vault (`vault.prompts`) et sont relus à chaque run : l'empreinte enregistrée est celle du texte réellement utilisé. Le passage au vault a déplacé `prompt_version` de `a707e22f` à `3f2cb3b3` (mêmes mots, blancs de bord en moins) — les lignes antérieures au lot portent donc l'ancienne valeur |
| `scores` | Les 4 notes + `decision` — lire leur **dispersion**, pas leur valeur |
| `verbatim` | Par champ : `exact`, `coverage`, `misses` (seuil `min_coverage` 0.8) |
| `content_source`, `content_chars_in/used` | D'où vient le contenu (`plugin`, `cli`, `fetch`) et pour quel gain. Trois valeurs depuis le 2026-10-21 : avant, un run CLI était étiqueté `plugin` |
| `company_step`, `pdf_captured`, `letter_generated`, `outreach_generated`, `gate_passed` | Réussite réelle des étapes best-effort |
| `company_iterations`, `company_forced_final`, `company_searches`, `company_empty_results`, `company_search_errors` | La boucle entreprise **converge** (2-3 tours) ou **sature** (5 tours + synthèse forcée) — deux diagnostics opposés. `company_empty_results` ne compte que les recherches sans résultat ; une panne Brave (quota) tombe dans `company_search_errors`. Avant le 2026-10-21 les deux étaient confondues, et un run étranglé par le quota se lisait comme un manque de couverture |
| `letter_error`, `outreach_error` | Présents **seulement en échec** : la cause, tronquée à 300 caractères. Un `letter_generated: false` sans cause serait une panne sans trace |
| `lot`, `case` | À quel lot appartient la ligne ; un `case` marque un cas de couverture, exclu des agrégats |
| `pdf_source` | D'où vient le PDF : `tab` (capture du HTML rendu envoyé par le plugin 0.1.6) ou `url` (Playwright recharge l'adresse : CLI, ou plugin sans HTML). Absent sur un run qui s'arrête avant la capture |
| `extraction_is_offer`, `extraction_reason` | Verdict de la garde d'entrée : la page est-elle une offre, et pourquoi. `status: not_an_offer` quand elle ne l'est pas, avec la raison dans `error` |
| `generation_reason` | Pourquoi des documents ont été produits : `model_gate` (la porte du modèle s'est ouverte) ou `human_request` (" Générer quand même ", `generate`) |
| `generation_skipped` | Pourquoi la génération n'a pas eu lieu : `documents_exist` (les sections sont déjà remplies, sans `--regenerate`) |
| `application_id`, `analysis_id`, `generation_id` | Identifiants du dossier, de l'analyse et de la génération ; les deux derniers nomment les archives de `annexes/analyses/` et `annexes/documents/` |

Voir une ligne lisiblement : `tail -1 runs.jsonl | python -m json.tool`.

Le fichier est `runs.jsonl` à la racine du dépôt (constante `DEFAULT_RUN_LOG` de
`app/utils/run_log.py`), git-ignoré ; `runs_report.py` lit le même chemin par
défaut, ou celui passé en argument. Pour lire seulement les lignes de l'étape 5,
utiliser la fonction `trace` définie en tête de cette étape.

**L'issue humaine.** Le rapport lit le frontmatter du fichier pointé par
`vault_path` et le croise avec la `decision` du modèle. Deux formats : pour un
fichier à plat (octobre), le champ `status` de l'`.analyse.md`, qui naît à
`pending` et que **vous** passez à `applied`, `interview`, `rejected` ou `ghosted`
dans Obsidian ; pour un dossier de candidature (`type: candidature`), le champ
`decision_humaine` de `{slug} - Candidature.md`. Pendant le lot, cette section
affichera `pending` (ou `sans decision_humaine`) partout : c'est normal. Elle
devient le seul juge de qualité du projet plus tard, quand les issues réelles
sont connues. Un fichier déplacé ou absent s'affiche `introuvable`.

**Plusieurs versions de prompt dans un même lot.** Dès que `runs.jsonl` contient
plus d'une `prompt_version`, le rapport sépare coût, scores et verbatim par
version au lieu de les fondre dans une médiane commune.

**Diagnostiquer un échec** :
- Aucune ligne après un run → le pipeline n'a pas été atteint : auth (401),
  dédup en mémoire (même URL en moins de 30 s) ou serveur arrêté. Voir
  `jobsetmatch.log`.
- `status: error` + `AnalysisError` → le LLM n'a pas rendu un JSON valide, ou la
  clé API / le modèle est faux. Seule erreur qui fait échouer le run.
- `pdf_captured: false` → Chromium introuvable ou page bloquante (voir Prérequis).
- `company_step: failed` → Brave (clé, quota) ou boucle tool-use en échec ;
  `durations_s.company` long = les 5 itérations consommées.
- Popup : `NetworkError when attempting to fetch resource`, et aucune ligne dans
  `runs.jsonl` → la requête n'a pas atteint le serveur : serveur non lancé, ou
  mauvais port dans le popup (le plugin vise `http://127.0.0.1:8000` quand le
  champ est vide, et la config écoute sur 8010). Pour trancher :
  `ss -ltn | grep 8010` vide → serveur arrêté, le relancer ; une ligne `LISTEN`
  → serveur up, corriger l'URL du popup (`http://127.0.0.1:8010`, pas
  `localhost`) ; en cas de doute, `tail -n 20 jobsetmatch.log` (dernier
  démarrage, présence ou non d'une requête `/analyze`). Un `HTTP 404` est un
  autre cas : un service étranger répond sur le port saisi.
- `generate` : `status: error` avec " Aucun JSON d'analyse … relancer une
  analyse avec --refresh " → offre d'octobre (format à plat, sans JSON), voir
  l'étape 5.4.
- Après un clic dans le popup, aucune ligne **et** aucun message : voir les pièges
  des prérequis (onglet en veille). Une ligne `not_an_offer` n'est pas un échec :
  c'est la garde, `extraction_reason` dit pourquoi le modèle a refusé la page.
  Si c'était pourtant une offre, noter l'URL et la raison, ne rien corriger.
- `pdf_source: "url"` alors que le clic venait du plugin 0.1.6 → le plugin n'a
  pas envoyé le HTML : vérifier la version installée (`about:addons`) avant de
  conclure à un défaut de code. Un PDF vide avec `pdf_source: "tab"` est un vrai
  défaut de capture : noter le site.
- Un `generation_skipped: documents_exist` explique l'absence de nouvelle lettre
  sans erreur : ajouter `--regenerate`.
- `gate_passed: true` mais `letter_generated: false` → la génération a échoué
  silencieusement (best-effort) ; chercher l'exception dans `jobsetmatch.log`.

**Les questions à poser au lot, dans cet ordre** :

1. **Où part le temps ?** `company` en tête → lire la section " Boucle
	entreprise " du rapport : `synthèse forcée n/n` dit si la boucle sature (la
	borne n'est alors pas la contrainte, la pauvreté des extraits l'est) ou si
	elle converge (la borne à 5 est alors généreuse). `pdf_capture` en tête → le
	démarrage de Chromium.
2. **Les scores discriminent-ils ?** Écart-type de `chance` faible et tout entre
	7 et 8 → la porte ne filtre rien : le prompt code en dur " under 7.1 "
	(`app/prompts/analysis.py:70`) et `score_threshold` vaut `0.0`, donc le
	go/no-go repose entièrement sur le `decision` que le modèle s'attribue.
3. **La décision du modèle rejoint-elle la vôtre ?** `decision` contre votre carnet personnel.
	Seul chiffre de qualité du lot.
4. **Le contrat verbatim tient-il ?** Lire les `misses` : le modèle invente, ou
	le seuil est trop strict — les deux se distinguent à la lecture.
5. **Quelles étapes best-effort échouent silencieusement ?**
6. **Combien coûte un run ?** `run_cost_usd` médian × volume hebdomadaire.

**Ce qui n'est pas mesuré, sciemment** : la qualité. Les notes du modèle sont
auto-attribuées ; le seul signal de qualité reste le `status` humain du
frontmatter, différé. Le contrat verbatim est un *substitut vérifiable* : il dit
si l'analyse respecte la consigne, pas si elle est bonne. Et il ne voit pas la
recomposition (une phrase assemblée de trois passages réels passe le seuil).

---

## Résultats

**Date du lot** : 2026-10-23 et 2026-10-24
**Runs** : 36 lignes au journal — **25 analyses sous le prompt courant**, 3 dédups,
1 cas de couverture (#8, hors agrégats). Les 7 autres lignes sont antérieures au
lot : 3 erreurs et 1 dédup du 19 octobre, 3 runs sous `prompt_version a707e22f`.
**Modèles** : `~deepseek/deepseek-pro-latest` (analyse), `deepseek-flash` (entreprise), `~deepseek/deepseek-flash-latest` (défaut)
**prompt_version** `3f2cb3b3` · **generation_prompt_version** `fbfed233` · **docs_version** `7f500522`

Une seule valeur de chaque empreinte sur tout le lot : les lignes sont
comparables entre elles. Elles ne le sont **pas** avec les lignes d'octobre
antérieures (facturation du cache corrigée, deux documents retirés du contexte).

### Latence

| Étape | Médiane (s) | Min (s) | Max (s) | n |
|---|--:|--:|--:|--:|
| **total** | 118,0 | 38,8 | 247,4 | 25 |
| company | 75,5 | 59,0 | 103,4 | 23 |
| analysis | 45,0 | 17,2 | 168,1 | 25 |
| generation | 20,3 | 20,3 | 20,3 | 1 |
| pdf_capture | 4,9 | 2,0 | 32,2 | 25 |
| vault_write | 0,01 | 0,00 | 0,01 | 25 |

L'analyse d'entreprise prend **64 % du temps médian** d'un run et sature ses
cinq itérations sur 23/23. Le cas #11 chiffre le seul levier qui la supprime
entièrement : sur la **même offre** Scaleway, 199,7 s avec la boucle, 38,8 s avec
la fiche en cache.

L'étape d'analyse, elle, varie de 17 à 168 s — et sur cette même offre Scaleway,
101,6 s le 10-23 puis 38,8 s le 10-24, pour un texte de longueur équivalente. La
latence du modèle ne se déduit pas de l'entrée.

### Coût

| | Médiane | Min | Max | Total du lot |
|---|--:|--:|--:|--:|
| Analyse seule | 0,015 $ | 0,005 $ | 0,028 $ | 0,346 $ |
| Run complet | 0,028 $ | 0,007 $ | 0,209 $ | 0,869 $ |

Vingt-cinq analyses complètes pour **0,87 $**. La médiane était de 0,085 $ le
19 octobre. Keyrus reste hors norme à 0,209 $, sept fois la médiane, pour une
latence normale (116 s) — ce sont des jetons, pas du temps. Le run le moins cher
du lot est celui qui a relu une fiche entreprise déjà écrite : 0,007 $.

### Scores

| Note | Médiane | Min | Max | Écart-type |
|---|--:|--:|--:|--:|
| career (intérêt) | 4,50 | 1,00 | 8,50 | 2,04 |
| match (adéquation) | 4,00 | 1,00 | 6,80 | 1,57 |
| success (succès) | 3,50 | 1,00 | 5,80 | 1,33 |
| **chance** | 3,50 | 1,00 | 5,80 | 1,26 |
| total /40 | 15,50 | 4,00 | 26,00 | 5,96 |

**`decision = true` : 1 sur 25.** Toujours Keyrus, sur un lot élargi de sept
offres. La porte ne s'est pas déplacée.

Accord avec le jugement humain : _n_/_n_ (à remplir depuis votre carnet personnel)

### Variance sur entrée identique

**Quatre runs, la même offre.** CarbonFarm, même texte, même prompt, mêmes
documents, trois `--refresh` après le run initial :

| Run | total /40 | chance | decision |
|---|--:|--:|:--:|
| v1 | 21,0 | 4,5 | false |
| v2 | 11,5 | 2,5 | false |
| v3 | 21,0 | 3,5 | false |
| v4 | 26,0 | 5,5 | false |

Le total va de 11,5 à 26,0, la chance de 2,5 à 5,5. Le constat du 19 octobre
est confirmé sur quatre runs au lieu de deux : **ces notes classent
grossièrement, elles ne discriminent pas deux offres à moins de trois ou
quatre points d'écart.** Une seule chose est restée stable sur les quatre
runs : la décision.

**Un second point de mesure, à 23 h d'écart.** Scaleway — Product Manager AI
Inference, soumise le 10-23 puis le 10-24 (21 914 puis 21 623 caractères
extraits, donc deux extractions quasi identiques) :

| Run | total /40 | chance | decision | company |
|---|--:|--:|:--:|---|
| 10-23 | 12,5 | 2,5 | false | `ok` |
| 10-24 | 11,5 | 2,0 | false | `cached` |

L'écart est plus faible que sur CarbonFarm et va dans le même sens : la
décision est reproductible, la note ne l'est pas. Le dédup n'a pas bloqué la
seconde soumission, et c'est le comportement voulu — `UrlDeduplicator` est une
fenêtre de 30 secondes contre le double-clic, pas une mémoire de ce qui a déjà
été analysé. La mémoire, c'est le dédup vault (cas #12), qui travaille sur le
nom de fichier.

### Contrat verbatim

| Champ | Exact | Couverture | n |
|---|--:|--:|--:|
| key_points | 81 % | 98 % | 25 |
| keywords | 61 % | 89 % | 25 |
| outreach_keywords | 88 % | 100 % | 1 |

Trente-deux extraits sous le seuil, presque tous de la même nature : le modèle
annote la citation (" … " — commentaire) au lieu de la citer seule, ou propose
un mot-clé de son cru plutôt qu'un mot de l'offre. La couverture reste haute :
il ne fabrique pas de contenu, il déborde du format demandé. Aucun code ne
refuse encore un extrait hors contrat — `app/utils/verbatim.py` mesure, il
n'arbitre pas.

### La seule lettre du lot

Une lettre pour vingt-cinq analyses : le retour est mince, mais il est
vérifiable. Keyrus, 1 487 caractères, six paragraphes, relue mot à mot contre
le contrat de `generation.md` et le guide de `personnalite` : les six points
du contrat sont tenus (mots interdits, formulations proscrites, ouverture sur
l'enjeu, fermeture sur une question propre au poste, deux ancres approfondies,
garde-fous factuels). Les citations de la lettre sont dans le carnet personnel.

Ce que ce résultat ne dit pas : **n = 1**. Une lettre ne distingue pas un prompt
qui tient d'un tirage favorable, surtout avec la variance mesurée plus haut. Le
réglage utile n'est donc pas le style, c'est le seuil qui empêche d'écrire des
lettres (faiblesse 1).

### Faiblesses constatées — documentées, non corrigées

1. **Le seuil de 7,1 vit dans le prompt et ferme la porte.** `analysis.md`
	écrit " under 7.1, it is no realistic ". Avec une chance médiane à 3,50 et
	un maximum de 5,80 sur vingt-deux offres, la porte ne peut pratiquement pas
	s'ouvrir : **une lettre pour vingt-cinq analyses**. Soit la barre est trop
	haute, soit le modèle note trop bas — dans les deux cas le lot ne mesure pas
	la génération, et le style délégué au document `personnalite` reste jugé sur
	une seule lettre. C'est la décision à prendre avant tout autre réglage.
2. **Une phrase d'archive d'un document personnel est lue comme un fait du
	jour, et elle coûte cher.** Cinq analyses sur vingt-trois font d'un même
	sujet un motif de refus en citant une variante archivée d'un document
	personnel, alors qu'un autre document déclare l'inverse. Une d'elles nomme
	même sa source comme archivée et la retient quand même comme blocage :
	**marquer une variante comme archivée dans le texte ne suffit pas**, elle
	doit sortir du document envoyé. Détail dans le carnet personnel.
3. **Un champ de frontmatter d'un document personnel (`duree`) est lu comme
	l'ancienneté du candidat.** Deux analyses disqualifient sur cette lecture,
	à l'inverse du positionnement arrêté. Détail dans le carnet personnel.
4. **La boucle entreprise sature systématiquement** : cinq itérations et
	synthèse forcée 23/23, 280 recherches Brave dont 11 sans résultat. 64 % du
	temps d'un run. Le cache entité ne l'a évitée que 2 fois sur 25.
5. **Le rapport affiche une étiquette de lot qui ne couvre qu'une ligne.**
	`JSM_RUN_LOT` n'a été exporté que pour un run, et l'en-tête annonce
	" Lot : baseline-2026-10 " pour les 36 lignes.
6. **Une page qui n'est pas une offre produit quand même une candidature.**
	Cas #14 : l'article Tekkit.io est correctement identifié par le modèle, qui
	note 1/1/1/1 et écrit que postuler serait incohérent. Mais le run va au
	bout — PDF capturé, 20 recherches Brave, fiche entreprise créée pour
	Tekkit.io, fichier déposé dans `03_Applications` comme une candidature — pour
	94 s et 0,018 $. Rien n'arrête la chaîne entre l'analyse et le reste.
	État au 2026-11-25 : une garde d'entrée est câblée depuis (étape 5.3),
	mais jamais exercée sur une page réelle.
7. **Un seul cas du panel reste non couvert** : #9, l'offre de plus de 50 000
	caractères. Recherche abandonnée faute de spécimen ; la troncature côté
	plugin et côté modèle n'est donc pas exercée.

### Ce qui a bien tenu

- **25 analyses, 25 succès** (26 avec le cas de couverture). Aucune
  `AnalysisError`, aucun JSON non parsable, là où trois runs sur sept avaient
  échoué le 19 octobre.
- **Capture PDF : 25/25**, médiane 4,9 s.
- **Analyse entreprise : 23/23 `ok`**, zéro erreur de recherche et zéro 429 sur
  280 requêtes Brave.
- **Le fallback de récupération serveur est prouvé** (cas #8, Craft AI) :
  `content_source: fetch`, 96 s, 0,033 $, analyse complète à partir d'une URL
  seule et de dix caractères. Câblé et jamais exercé depuis l'origine du projet.
- **Le cache entité est prouvé** (cas #11, Scaleway) : la boucle entreprise
  disparaît, le run tombe à 38,8 s et 0,007 $, et la fiche `02_Companies` est
  relue au lieu d'être réécrite.
- **Le modèle ne fabrique pas un poste quand il n'y en a pas** (cas #14) : il
  nomme l'article, dit qu'aucune mission n'est décrite et note 1/10.
- **Dédup et ré-analyse** : trois dédups sans aucun appel LLM, trois
  `--refresh` qui écrivent `.analyse.v2/v3/v4.md` sans toucher aux originaux.
- **ATS à rendu JavaScript** : 7 466 caractères extraits d'une page Workday.
- **Les documents du vault arbitrent réellement.** Leurs critères sont cités
  nommément dans les décisions du modèle, y compris pour refuser : le profil
  n'est pas décoratif. Le détail, offre par offre, est dans le carnet personnel.
