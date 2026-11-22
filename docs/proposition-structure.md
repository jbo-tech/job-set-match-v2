---
created: 2026-11-22
status: proposition, non arbitrée
---

# Proposition de structure — du pipeline au dossier de candidature

> Note de passation. Elle décrit comment le projet aurait dû être structuré,
> puis l'ordre dans lequel y aller depuis le code actuel. Rien ici n'est
> décidé : une fois arbitrée, la note se replie dans
> `.claude/context/decisions.md` et ce fichier disparaît.

## Le défaut de structure

Le système est construit autour d'un **run** : une URL entre, tout sort d'un
coup (analyse, fiche entreprise, lettre, outreach), et c'est la note du modèle
qui décide si la lettre existe (`app/pipeline.py:182`, seuil
`server.score_threshold`).

Une recherche d'emploi est un **processus à états, par candidature**, où la
décision appartient à la personne : capter, analyser, décider, produire,
envoyer, relancer, conclure. Trois conséquences mesurées sur le lot d'octobre
(`docs/test-protocol.md`) :

- la porte s'ouvre 1 fois sur 25, et la décision humaine diverge du modèle sur
  6 offres : postuler contre l'avis de l'analyse n'a aucun chemin simple ;
- l'analyse entreprise coûte 64 % du temps de chaque run alors que 24 offres
  sur 25 sont refusées : elle sert la lettre et l'entretien, pas le tri ;
- le suivi (envoyé, relancé, réponse) n'existe pas dans le code, seulement un
  champ `status: pending` que personne ne fait évoluer.

## La structure cible

**1. L'unité est le dossier, pas le run.** Un dossier = un slug
(`Entreprise - Poste - date`), déjà la clé des fichiers du vault. Toute
commande prend un slug ou une URL et travaille sur les fichiers du dossier.

**2. Des étapes indépendantes et rejouables**, chacune lisant le vault et
écrivant un fichier :

| Étape | Entrée | Sortie | LLM |
|---|---|---|---|
| `capture` | URL ou contenu du plugin | `.offre.md`, `.pdf` | non |
| `analyze` | `.offre.md` + documents perso | `.analyse.md` + analyse structurée | oui |
| `company` | nom d'entreprise | `02_Companies/<nom>.md` | oui + Brave |
| `letter` | analyse + fiche entreprise | `.lettre.md` | oui |
| `outreach` | analyse | sections outreach | oui |

Le pipeline actuel devient un simple enchaînement par défaut de ces étapes.
Chaque étape reste appelable seule : c'est ce qui manque aujourd'hui.

**3. La décision est humaine, la note est un avis.** L'enchaînement par
défaut s'arrête après `analyze`. `company`, `letter` et `outreach` partent
dans deux cas : le modèle dit oui, ou la personne le demande. La demande doit
exister aux trois endroits où la personne se trouve : un bouton dans le popup
du plugin, une commande CLI, un endpoint HTTP.

**4. L'entreprise est analysée à la demande.** Elle ne tourne plus à chaque
offre mais au moment où une lettre est demandée (ou explicitement). Gain
attendu d'après le lot : run médian de 118 s à environ 45 s, coût divisé par
deux, sur toutes les offres écartées.

**5. Le suivi vit dans le frontmatter, la vue dans Obsidian.** Pas d'écran
de suivi à coder. Le frontmatter de `.analyse.md` porte :
`status` (`pending`, `a_postuler`, `ecarte`, `envoye`, `relance`, `entretien`,
`refus`, `offre`), `decision_humaine`, `sent_at`, `next_action_at`. Une vue
Obsidian Bases (`.base`) filtre et trie. Le code n'écrit que les transitions
qu'il provoque (lettre générée → `a_postuler`).

**6. Chaque divergence est une mesure.** `decision` (modèle) et
`decision_humaine` côte à côte dans le frontmatter : `scripts/runs_report.py`
lit déjà `status` et peut calculer l'accord sans carnet tenu à la main. Les
issues réelles (entretien, refus) deviennent ensuite le seul étalon valable
des notes.

**7. L'analyse sépare ce qui bloque de ce qui s'apprend.** Trois refus du lot
portent sur un domaine absent (stationnement, plateforme, oncologie). La
sortie structurée devrait distinguer `bloquants` (lieu, langue, habilitation,
séniorité) et `ecarts_apprenables` (domaine, outil), et porter un champ
`est_une_offre` qui arrête la chaîne sur une page hors sujet (cas #14).
C'est du prompt et du schéma, à faire avec l'ajustement des prompts en cours.

## Ordre de marche depuis le code actuel

Chaque tâche est livrable seule. Règles du projet : déléguer
(`.claude/delegate-auto`), ouvrir chaque prompt de délégation par un contrôle
de HEAD et `git merge --ff-only master`, relire le `git diff`,
`uv run pytest` vert avant et après.

**T1 — Forcer la production des documents (l'angle mort signalé).**
- `AnalyzeRequest` (`app/models.py:15`) : champ `force_generate: bool = False`.
- `Pipeline.run` (`app/pipeline.py:182`) : la lettre part si la porte passe
  **ou** si `force_generate`. `runs.jsonl` garde `gate_passed` (avis du
  modèle) et gagne `forced: true`, pour ne pas fausser la mesure de la porte.
- CLI (`app/main.py`) : option `--force`. Plugin : bouton « Générer les
  documents quand même » sur l'écran de résultat d'un NO-GO, sur le modèle du
  bouton « Ré-analyser quand même » (`plugin/popup/popup.js`,
  `sendAnalyzeMessage`).
- **À vérifier avant de coder** : l'analyse structurée (`AnalysisResult`)
  est-elle persistée, ou seul le Markdown l'est ? Lire
  `app/services/obsidian_writer.py`. Si seul le Markdown existe, forcer après
  coup impose de relancer l'analyse (`refresh` + `force_generate`, environ
  0,03 $ et une note qui bouge). La bonne version persiste le JSON de
  l'analyse à côté du dossier et ajoute une commande `generate <slug>` qui le
  relit sans rappeler le modèle d'analyse.
- Critère : un test où la porte est fermée, `force_generate` vrai, la lettre
  est générée et la ligne de run porte `gate_passed: false, forced: true`.

**T2 — Analyse entreprise à la demande.** Sortir `_analyze_company` du
chemin par défaut ; l'appeler depuis `_generate_all` quand la fiche manque.
Vérifier d'abord que le prompt d'analyse ne lit pas la fiche entreprise
(les deux étapes tournent aujourd'hui en parallèle, donc a priori non).

**T3 — Arrêt sur page hors sujet.** Champ `est_une_offre` dans le schéma
d'analyse ; si faux, ni PDF conservé, ni fiche entreprise, ni fichier dans
`03_Applications`.

**T4 — Champs de suivi et vue Bases.** Ajouter les champs du point 5 au
frontmatter écrit par `obsidian_writer`, sans écraser une valeur posée à la
main ; livrer un fichier `.base` d'exemple. Étendre `runs_report.py` à
l'accord modèle/humain.

**T5 — Étapes appelables seules.** Sous-commandes CLI (`capture`, `analyze`,
`company`, `letter`) sur un slug. À ne faire qu'après T1–T4 : c'est la
généralisation, et elle n'a de valeur que si les cas concrets l'ont réclamée.

## Ce que je ne changerais pas

Le vault comme base de données et source de vérité des prompts, le journal
`runs.jsonl` avec ses empreintes, le plugin qui extrait le DOM authentifié,
la config stricte. Ce sont les bons choix ; le défaut est l'unité de travail,
pas les briques.

## Décisions encore ouvertes (héritées du lot)

Seuil 7,1 inscrit dans `analysis.md` ; passage archivé d'un document personnel lu comme un fait ; champ de durée lu comme une ancienneté globale ; contrôle
mécanique des mots interdits ; environ 10 commits locaux non poussés.
