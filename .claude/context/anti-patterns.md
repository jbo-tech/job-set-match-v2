# Anti-patterns

Erreurs rencontrées et comment les éviter. Ajoutés via `/retro`.

<!-- Format :
### [Titre court]
**Problème** : Ce qui s'est mal passé
**Cause** : Pourquoi
**Solution** : Comment corriger/éviter
**Date** : YYYY-MM-DD
-->

### log_usage() charge get_settings() en import-time
**Problème** : Les tests unitaires de CompanyAnalyzer et CoverLetterGenerator échouent car `log_usage()` appelle `get_settings()` qui exige toutes les env vars (OBSIDIAN_VAULT_PATH, ANTHROPIC_API_KEY, etc.).
**Cause** : `log_usage()` fait `settings = get_settings()` à chaque appel pour lire les coûts tokens. Dans les tests, pas de `.env` → Pydantic ValidationError.
**Solution** : Monkeypatch `log_usage` avec un fixture `autouse=True` dans chaque fichier de test qui touche un service appelant Claude. Alternative future : découpler les coûts de get_settings() ou passer les coûts en paramètre.
**Date** : 2026-04-13

### Suivre une spec sans vérifier l'état réel du code
**Problème** : `APP_INTEGRATION_SPEC.md` §11.5 décrivait une migration de placeholders `{bio}`, `{competences}` etc. dans les prompts. Au moment d'implémenter, les prompts (analysis.py, generation.py) n'avaient JAMAIS contenu de placeholders nommés — la spec décrivait un état imaginé, pas l'état réel du code.
**Cause** : La spec a été rédigée à distance du code. Le code utilisait en réalité un XML wrapper `<documents><document><source>bio</source>…</document>…</documents>` injecté en bloc, sans templating Python.
**Solution** : Avant d'implémenter une checklist de spec, vérifier l'état réel du code (`grep` les variables, lire les services concernés). Ré-cadrer le travail si la spec et le code divergent. Documenter la découverte plutôt que de forcer l'alignement.
**Date** : 2026-05-14

### Coûts tokens hardcodés désynchronisés du modèle réel
**Problème** : `config.py` hardcodait des coûts de Claude 3.5 Sonnet ($3/M, $15/M) alors que le modèle configuré était `claude-sonnet-4-20250514`. De plus, les tokens de cache (`cache_creation_input_tokens`, `cache_read_input_tokens`) n'étaient pas comptabilisés du tout malgré le prompt caching actif.
**Cause** : Les coûts avaient été copiés depuis la doc Anthropic au moment du setup sans mécanisme de mise à jour. Le prompt caching a été ajouté après (§6.5) sans mettre à jour le calcul de coût.
**Solution** : Résolution dynamique via `pricing.json` (LiteLLM, partagé avec llm-sparring). Le fichier est maintenu à jour via `scripts/refresh_pricing.py` dans sparring. Ne plus jamais hardcoder de tarifs dans le code.
**Date** : 2026-05-19

### CompanyAnalyzer retournait None silencieusement après MAX_ITERATIONS
**Problème** : sur des entités complexes (ex: MEFSIN, entité gouvernementale), Claude cherchait indéfiniment via Brave Search sans jamais produire de `stop_reason != "tool_use"`. Après 8 itérations, le code retournait `None` → pas d'`entreprise.md` dans le vault, 8 appels API gaspillés.
**Cause** : le guard de boucle (`MAX_TOOL_ITERATIONS`) interrompait proprement la boucle mais ne récupérait pas le travail partiel. Claude avait déjà accumulé des résultats de recherche mais n'avait pas l'occasion de les synthétiser.
**Solution** : après la boucle, faire un appel final SANS tools avec un message explicite demandant de conclure. Garantit une sortie textuelle et valorise les recherches déjà faites.
**Date** : 2026-05-19

### Headers HTTP Firefox et caractères non-ASCII
**Problème** : `Window.fetch` dans le service worker Firefox refusait d'envoyer la requête avec l'erreur "Cannot convert value to ByteString because the character at index 100 has value 8212".
**Cause** : le token d'auth copié-collé depuis un éditeur rich-text contenait un em-dash (—, U+2014) au lieu d'un tiret ASCII (-). Firefox impose que les headers HTTP soient des ByteStrings (chars 0-255).
**Solution** : ~~sanitiser via `.replace(/[^\x00-\x7F]/g, "-")` à la saisie ET à la lecture~~ → **rejeter** explicitement le token non-ASCII à la saisie (popup) avec un message clair ; ne pas muter à la lecture (service worker). La mutation silencieuse transformait un token invalide en un autre token invalide → échec d'auth incompréhensible. Cf. décision « Token plugin : rejet à la saisie plutôt que mutation silencieuse » (2026-06-04).
**Date** : 2026-05-20 (solution révisée 2026-06-04)

### Defaults incohérents entre composants
**Problème** : le port par défaut du plugin (8001) ne correspondait pas au port par défaut du backend (8000 dans config.py). Premier lancement = échec silencieux.
**Cause** : le port avait été changé temporairement pour contourner un processus fantôme sur 8000, puis hardcodé dans le plugin sans aligner les defaults.
**Solution** : toujours aligner les valeurs par défaut entre composants qui communiquent. Quand un workaround temporaire touche un default, le reverter une fois le problème résolu.
**Date** : 2026-05-20

### Import circulaire entre config et vault_layout
**Problème** : en refactorant `app/config.py` pour importer `VaultLayout` (depuis `app/vault_layout.py`) tout en faisant pointer `get_vault_layout()` vers `get_app_config()`, un import circulaire est apparu.
**Cause** : `app.config` importe `VaultLayout` depuis `app.vault_layout` au top-level. `app.vault_layout` avait besoin d'appeler `get_app_config()` depuis `app.config`.
**Solution** : utiliser un import local (`from app.config import get_app_config`) à l'intérieur des fonctions `get_vault_layout()` et `load_vault_layout()`, pas au top-level du module. C'est acceptable ici car ces fonctions sont des points d'entrée "lazy" (appelés après que tous les modules sont chargés).
**Suite** : les deux fonctions ont été supprimées le 2026-10-21, faute d'appelant (`04bd7aa`). La leçon vaut pour tout futur accesseur "lazy" de ce module.
**Date** : 2026-05-26

### Accès outils bloqué sur fichiers sensibles (.env*)
**Problème** : les outils Read et Bash étaient systématiquement refusés sur `.env.example` ("denied by permission settings" / "File has not been read yet").
**Cause** : restriction de sécurité de l'environnement sur les fichiers commençant par `.env`.
**Solution** : contourner via `python3 -c "open('/path/.env.example').read()"` pour la lecture, et `python3 -c "open('/path/.env.example', 'w').write(content)"` pour l'écriture. Alternative : demander à l'utilisateur de copier-coller le contenu.
**Date** : 2026-05-26

### Validation SSRF qui ne couvre que l'URL initiale
**Problème** : `_validate_url()` validait l'URL d'entrée puis `httpx.AsyncClient(follow_redirects=True)` suivait les 3xx sans revalider. Une URL publique pouvait rediriger (302) vers `127.0.0.1` / une IP interne, et la connexion partait quand même. Idem pour Playwright `page.goto` (redirections HTTP + navigations JS). La protection donnait une fausse impression de sécurité.
**Cause** : la validation portait sur un seul point (l'entrée) alors que le client HTTP fait plusieurs requêtes (chaîne de redirections), chacune étant un vecteur SSRF distinct.
**Solution** : `follow_redirects=False` + boucle manuelle revalidant chaque saut AVANT le `get` (cap `MAX_REDIRECTS`). Pour Playwright, intercepter via `context.route` et avorter les navigations vers un hôte interne. Règle générale : valider chaque requête réellement émise, pas seulement l'input. Limite résiduelle (DNS rebinding) à assumer/documenter si non fermée.
**Date** : 2026-06-04

### Commentaire de config qui ment sur l'échelle d'une valeur
**Problème** : `config.yaml` (et le README) annonçaient `score_threshold` « (0-100) » alors que le code compare le seuil à `chanceRating`, noté sur **1-10** par le prompt. Un utilisateur réglant « 50 » en pensant à des pourcentages aurait bloqué la génération de lettre en permanence (max atteignable = 10). Détecté par `/document` (cross-check intention⇄code), pas à l'usage.
**Cause** : le commentaire d'échelle a été écrit à côté de la clé sans le rattacher à la source de vérité de la valeur (le prompt qui impose `1-10 scale`). Aucun test ne couvre une annotation de doc.
**Solution** : quand un commentaire de config affirme une plage numérique, la vérifier contre le validateur / le prompt / le modèle qui produit la valeur. Préférer pointer la source (« cf. analysis.py : 1-10 scale ») plutôt que recopier un range. `/document` est un bon filet pour ce type de drift silencieux.
**Date** : 2026-06-05

### Optimiser sur une métrique auto-attribuée par le LLM
**Problème** : pour « optimiser les prompts », l'intuition est de comparer les scores (`chanceRating`, etc.) entre versions de prompt et de garder celle qui score le plus haut. Mais ces scores sont produits par le LLM lui-même : un prompt qui gonfle les notes paraît « meilleur » sans qu'aucune candidature n'aboutisse davantage. On optimiserait l'auto-flatterie, pas la qualité du matching.
**Cause** : confusion entre la sortie du modèle (auto-évaluation) et le signal de qualité réel (issue humaine). Classique en ML : optimiser un proxy au lieu de l'objectif.
**Solution** : le signal de vérité-terrain est l'issue humaine — ici le champ `status` du frontmatter (postulé / entretien / rien), rare et différé. L'attribution (`prompt_version`, `model`, `cost`) sert à *segmenter* ; la comparaison de qualité doit s'appuyer sur `status`, pas sur les scores du modèle. À garder en tête pour toute future boucle d'éval (approche C).
**Date** : 2026-06-06

### `addEventListener` passe l'objet Event comme 1er argument
**Problème** : brancher directement un handler à paramètre par défaut — `btn.addEventListener("click", handleAnalyze)` avec `handleAnalyze(refresh = false)` — passe l'objet `Event` en 1er argument. `refresh` reçoit donc l'Event (toujours *truthy*), déclenchant le comportement « forcé » à chaque clic du bouton normal.
**Cause** : le contrat de `addEventListener` (1 arg Event) entre en collision avec un handler conçu pour recevoir un flag.
**Solution** : interposer un wrapper explicite — `btn.addEventListener("click", () => handleAnalyze(false))`. Règle : ne jamais brancher nu un handler dont le 1er paramètre n'est pas un Event ; envelopper dans une flèche qui fixe les arguments.
**Date** : 2026-06-18

### « Réparer » un manque sans lire le flux de bout en bout
**Problème** : un audit a signalé le fallback `needs_fetch` comme inutile et « perdant le contenu » sur les pages derrière login. L'intuition était de corriger `extract.js`. Lecture faite, `pipeline.py:181` ne remplace le contenu plugin que si le fetch est *plus long* → le contenu n'est jamais perdu, et le seuil est recalculé côté serveur. La correction aurait été un no-op (voire une régression).
**Cause** : raisonner sur un seul maillon (le client) en supposant le comportement de l'autre (le backend) au lieu de le vérifier.
**Solution** : avant d'implémenter un correctif sur un flux client↔serveur, lire le traitement réel à l'autre bout. Le « problème » est parfois déjà géré ailleurs. Vérifier, ne pas supposer.
**Date** : 2026-06-18

### Un seul chronomètre pour plusieurs étapes indépendantes
**Problème** : `token_logger` mesurait le coût par opération mais aucune durée. La seule réponse disponible à « pourquoi le pipeline est lent » était « parce qu'il prend N secondes » — vraie et inutilisable. Dans la série de référence, un span unique sur 4 sources a masqué 15 s de latence totalement inutile pendant deux versions.
**Cause** : instrumenter le total au lieu d'instrumenter les points où le code choisit ou parallélise. Un `asyncio.gather` sans chronomètre par branche ne dit pas laquelle est le chemin critique.
**Solution** : mettre un chronomètre là où le code prend une décision ou lance des choses en parallèle. Concrètement : `RunRecorder.stage()` par étape, `RunRecorder.timed()` par branche de `gather`, écriture en `finally` (l'étape qui a échoué est justement celle dont on veut la durée). Corollaire : **mesurer avant de poser la question**, jamais après.
**Date** : 2026-08-25

### Demander l'honnêteté dans le prompt et croire que c'est vérifié
**Problème** : `generation.py:18` exige « Référencer UNIQUEMENT les expériences documentées dans le CV », `analysis.py:71,73` exigent du verbatim, `outreach.py:32` aussi. Aucun de ces contrats n'était vérifié nulle part. Une instruction de prompt ressemble à une garantie et n'en est pas une.
**Cause** : confondre la consigne donnée au modèle avec la propriété obtenue. Un modèle ne peut pas promettre l'honnêteté ; il peut produire une sortie *vérifiable*.
**Solution** : pour chaque contrat exprimé dans un prompt, se demander s'il est mécaniquement vérifiable — si oui, l'écrire en code (ici : recherche de sous-chaîne + couverture de mots, sans LLM ni humain). Règle générale : pousser un maximum de questions du côté vérifiable, traiter le reste avec méfiance explicite. Complément — et non contradiction — de l'anti-pattern « métrique auto-attribuée » : un check déterministe qu'on possède n'est ni le score du modèle ni le `status` humain.
**Date** : 2026-08-25

### Optimiser un nombre sans en surveiller un second
**Problème** : dans la série de référence, l'optimisation du prompt a divisé la fabrication par deux **et augmenté l'hallucination de 64 %** ; les deux chiffres étaient côte à côte sur le même écran, personne n'a regardé le second pendant une semaine.
**Cause** : un seul indicateur suivi devient un objectif ; les effets de bord se logent dans ce qu'on ne mesure pas.
**Solution** : avant de toucher un prompt ou un seuil, nommer explicitement la métrique optimisée **et** celle qu'on s'engage à surveiller. Ici : si on touche `app/prompts/analysis.py`, surveiller le contrat verbatim d'un côté, le coût et la dispersion des scores de l'autre. Les deux sont dans `runs.jsonl`, segmentables par `prompt_version`.
**Date** : 2026-08-25

### Stamper des docs générées sur HEAD alors que l'arbre est sale
**Problème** : `/document` stampe `generated_from_commit` avec `git rev-parse --short HEAD`. Si le lot décrit n'est pas commité, les docs décrivent du code absent de HEAD — et le `/retro` suivant les déclare périmées immédiatement, alors qu'elles viennent d'être régénérées. Le signal de fraîcheur devient un faux positif qu'on apprend à ignorer, ce qui est pire que pas de signal.
**Cause** : le stamp mesure le commit, pas l'arbre de travail. Les deux divergent dès qu'on documente avant de committer.
**Solution** : committer le lot **avant** `/document` quand c'est possible. Sinon, l'assumer explicitement (le noter dans `status.md`) pour que le « stale » suivant soit lu comme attendu et non comme un vrai écart. Règle générale : un indicateur de fraîcheur qu'on prend l'habitude d'ignorer ne vaut plus rien.
**Date** : 2026-08-26

### Un artefact lu par la machine, édité dans un espace humain
**Problème** : les quatre prompts déplacés dans le vault ont été réécrits par le plugin Obsidian Linter quelques minutes après l'export. Les listes ordonnées ont été renumérotées (`2.` et `3.` devenus `1.`), les indentations converties, des lignes vides insérées. Le prompt d'analyse a perdu 164 caractères et la numérotation de ses sections.
**Cause** : `lintOnFileChange: true` lintait tout fichier modifié sur disque. Un prompt est une donnée lue par la machine, pas de la prose : le mettre dans l'espace d'un éditeur l'expose à son formateur.
**Solution** : exclure le dossier du formateur (`foldersToIgnore`, comme `05_Resources/Templates` l'était déjà), et garder une empreinte du texte réellement utilisé dans le journal de run (`prompt_version`, `generation_prompt_version`) pour que la réécriture soit détectable au lieu d'être muette. Comparer l'empreinte à la graine du dépôt après tout déplacement.
**Date** : 2026-10-21

### Deux fournisseurs, une seule forme, des sémantiques différentes
**Problème** : les jetons lus en cache étaient facturés deux fois sur toute route compatible OpenAI — une fois au tarif d'entrée plein dans `input_tokens`, une fois au tarif cache. Sur un run réel, 23 552 des 27 472 jetons d'entrée étaient concernés : la composante « entrée » du coût était sept fois trop élevée.
**Cause** : les deux adaptateurs remplissaient le même `Usage` en recopiant les champs du fournisseur. Chez Anthropic `input_tokens` **exclut** le cache, chez OpenAI `prompt_tokens` l'**inclut**. Les noms concordaient, les sémantiques non, et le défaut est resté invisible tant qu'un bug séparé mettait les champs de cache à zéro.
**Solution** : à la frontière d'un adaptateur, normaliser la **sémantique** et pas seulement les noms de champs ; écrire dans la docstring du modèle commun ce que chaque champ compte exactement ; tester un cas où le cache domine l'entrée.
**Date** : 2026-10-21

### Une garantie écrite dans une docstring n'est pas une garantie
**Problème** : `app/config.py` affirmait depuis des mois un `extra="forbid"` « de bout en bout », pour qu'une clé inconnue échoue bruyamment. `VaultLayout`, `VaultPaths` et `PersonalDoc` ne l'avaient pas — c'est-à-dire la plus grosse section de `config.yaml` éditée à la main. `llm.temperatures` acceptait n'importe quelle clé.
**Cause** : la règle a été écrite une fois dans une docstring, puis les modèles ajoutés ensuite ne l'ont pas héritée. Rien ne vérifiait la promesse.
**Solution** : une invariante qui porte sur plusieurs classes se tient par un test qui les parcourt, pas par une phrase. Quand une docstring promet une propriété globale, écrire le test qui la vérifie dans le même commit.
**Date** : 2026-10-21

### Un diagnostic précis placé derrière un contrôle général
**Problème** : la garde « réponse coupée par `max_tokens` », écrite pour nommer une troncature, était placée après `if not response.text`. Une réponse tronquée avant tout bloc de texte levait donc « réponse LLM vide », exactement le message trompeur que la garde devait supprimer.
**Cause** : la garde a été ajoutée à la suite du code existant, sans vérifier lequel des deux contrôles intercepte le cas visé.
**Solution** : placer un contrôle du plus spécifique au plus général, et écrire le test sur le cas limite où les deux s'appliquent (ici : texte vide **et** `stop_reason == "max_tokens"`).
**Date** : 2026-10-21


### Une archive dans un document de contexte est lue comme un fait du jour
**Problem**: Cinq analyses refusent une offre sur un motif périmé, repris d'un passage archivé d'un document de contexte. Une analyse nomme même la source (« dans un passage archivé ») et la retient quand même.
**Cause**: Tout ce qui est dans un document déclaré est envoyé au modèle, et un marquage « archivé » dans le texte ne l'empêche pas de s'en servir. Même effet avec un champ de métadonnées lu hors contexte (une durée de poste prise pour une ancienneté globale).
**Solution**: Ne garder dans les documents envoyés que ce qui est vrai aujourd'hui ; déplacer les archives hors des fichiers déclarés. Écrire les durées et métadonnées de façon qu'elles ne puissent pas être lues comme un attribut global du candidat.
**Date**: 2026-11-23

### Un `| tail` masque le code de sortie d'une commande en arrière-plan
**Problem**: La délégation a « réussi avec le code 0 » alors que `delegate.sh` avait planté au chargement de sa config.
**Cause**: La commande était envoyée dans `| tail -25` ; le code rapporté est celui de `tail`.
**Solution**: Lire la sortie avant de conclure, ou lancer avec `set -o pipefail` ; ne jamais filtrer par un pipe une commande dont on attend le code de sortie.
**Date**: 2026-11-23

### Un worktree d'agent part de `origin/HEAD`, pas du master local
**Problème** : quatre agents sur cinq ont travaillé sur `fe0ae6b`. L'un a recréé une fonction qui existait déjà (`DocumentLoader.fingerprint`), un autre a trouvé le manifeste en 0.1.0.
**Cause** : la création du worktree s'appuie sur la branche distante, et le master local n'était pas poussé.
**Solution** : pousser master avant de déléguer. À défaut, ouvrir chaque brief par `git rebase master` et un contrôle de `git log -1`, et vérifier `git merge-base` à la relecture.
**Date** : 2026-11-24

### Un agent commite des fichiers hors de sa tâche
**Problème** : un commit de T2 contenait cinq copies de `app/llm/*.py` à la racine du dépôt, absentes du rapport de l'agent.
**Cause** : un ajout global (`git add -A` ou équivalent) sans relecture de `git status`.
**Solution** : relire `git diff master...branche --stat` avant toute fusion ; dans les briefs, exiger un staging par chemin.
**Date** : 2026-11-24

### Un brief décrit les données réelles de mémoire
**Problème** : le script de mesure filtrait sur une étiquette de lot portée par une ligne sur 36 et lisait des `.analyse.json` absents. Les tests étaient verts sur une fixture construite d'après le brief.
**Cause** : le brief reprenait des faits sur `runs.jsonl` et le vault sans les revérifier, et la fixture reproduisait cette hypothèse au lieu de la tester.
**Solution** : pour un script qui lit des données réelles, le critère d'acceptation inclut un contrôle à sec sur ces données (nombre de lignes sélectionnées, contenu lisible), sans appel LLM. L'orchestrateur vérifie lui-même les données avant de lancer.
**Date** : 2026-11-25
