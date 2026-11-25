---
created: 2026-11-22
status: proposition arbitrée le 2026-11-23, à replier dans decisions.md
modified: 2026-11-25
---

# Du pipeline d'analyse au dossier de candidature piloté depuis Obsidian

> Proposition d'évolution du projet. Elle fusionne deux propositions
> contradictoires du 2026-11-22 et porte les arbitrages du 2026-11-23 sur le
> rôle du contexte entreprise, le parcours en un clic, la structure des
> dossiers, les documents générés et le suivi dans Obsidian Bases. C'est le seul
> document de référence sur le sujet ; une fois la mise en œuvre lancée, ses
> décisions se replient dans `.claude/context/decisions.md`.
>
> Tant que la version d'Obsidian n'a pas fait l'objet du test prévu à la fin de
> cette note, la compatibilité Bases est validée par la documentation officielle,
> pas par un test local.

## 1. Objectif

Simplifier la recherche d'emploi sur tout le cycle de vie :

```text
capture Firefox → analyse contextuelle → décision humaine
→ préparation → envoi → relances → entretiens → clôture
```

Après la capture, le travail se déroule dans Obsidian. L'utilisateur doit pouvoir
y consulter immédiatement l'offre, son analyse et les documents de candidature,
puis agir sans terminal et sans retourner dans Firefox :

- décider de postuler ou d'écarter ;
- générer les documents, y compris contre l'avis du modèle ;
- réanalyser avec les prompts et documents personnels courants ;
- actualiser le contexte entreprise ;
- gérer les annexes et les pièces jointes ;
- suivre l'état et la prochaine action.

## 2. Défauts de la structure actuelle

Le système est organisé autour d'un run technique, pas d'une candidature durable.

### 2.1 Le modèle contrôle la génération

`Pipeline.run()` conditionne lettre et outreach à la recommandation du modèle.
Après un NO-GO, aucun chemin public ne permet de produire les documents depuis
une offre déjà traitée.

`refresh` ne résout pas le problème : il relance toute la chaîne et peut modifier
le score et la recommandation.

### 2.2 Les résultats ne sont pas rejouables

Le JSON complet de `AnalysisResult` n'est pas persisté. Les générateurs ont donc
besoin d'une analyse présente en mémoire ou d'un nouvel appel LLM.

Les anciennes versions sont écrites en Markdown, mais jamais relues. Elles ne
fournissent pas une source machine fiable.

### 2.3 L'identité et le suivi sont dispersés

Le slug dépend de l'entreprise, du poste et de la date. Le statut humain est
attaché à une version d'analyse. Une réanalyse peut donc disperser l'état de la
candidature entre plusieurs fichiers.

### 2.4 L'entreprise est produite au mauvais moment pour la mauvaise utilisation

La recherche entreprise intervient avant la porte de génération, y compris pour
des offres écartées, mais son rapport n'est transmis ni à l'analyse structurée
de l'offre ni aux générateurs. Vérifié dans le code : `company_report` ne part
que vers `obsidian_writer.write()` (`app/pipeline.py`), les générateurs ne
reçoivent que l'analyse et le texte de l'offre. L'étape la plus longue du run
(64 % du temps médian sur le lot d'octobre) ne sert aujourd'hui qu'à la lecture
humaine.

La proposition antérieure consistait à la reporter entièrement à la génération.
Cette option est abandonnée : elle réduirait les coûts, mais priverait la
génération, et peut-être la décision, d'un contexte jugé utile.

## 3. Principes arbitrés

### 3.1 La candidature est l'unité de travail

Chaque candidature possède un `application_id` stable. Le slug reste utilisé pour
les noms de dossiers lisibles, mais ne constitue plus l'identifiant technique.

Les exécutions techniques, les analyses, les documents et les actions Obsidian se
rattachent tous à cet identifiant.

### 3.2 Le modèle recommande, l'utilisateur décide

Les informations suivantes restent distinctes :

- `decision_modele` et les scores ;
- `decision_humaine` : `undecided | apply | skip` ;
- `status` : état courant de la candidature ;
- `generation_reason` : `model_gate | human_request | regeneration`.

Postuler contre l'avis du modèle ne modifie jamais l'analyse historique.

### 3.3 Le contexte entreprise alimente les documents, et l'analyse si la mesure le confirme

**Arbitré : la fiche entreprise sert la lettre et l'outreach.** Elle est injectée
dans les générateurs. C'est le premier changement à livrer (lot 1) : il ne
dépend ni de la structure en dossiers ni de l'extraction légère. Depuis le lot 1,
la fiche alimente déjà la génération de la lettre et de l'outreach (section
`## Fiche entreprise` du message utilisateur). Le lot 2 ne mesure donc que le
côté analyse.

**À mesurer avant de décider : l'injection dans l'analyse de l'offre.**
L'analyse du texte seul permet d'évaluer les exigences déclarées, les mots-clés et
l'adéquation apparente au profil. Elle ne permet pas d'évaluer correctement :

- la crédibilité du projet ;
- la maturité et l'organisation de l'entreprise ;
- les contradictions avec le discours de l'offre ;
- certains enjeux de trajectoire ;
- les angles personnalisés de la lettre et des prises de contact.

C'est une hypothèse, pas un constat. Elle a un coût : une extraction légère en
amont, la recherche entreprise sur toutes les offres y compris écartées, et une
variable de plus dans une note qui varie déjà de 11,5 à 26,0 sur un texte
identique. La fiche injectée est en outre une synthèse forcée dans 23 cas sur
23 du lot.

**Question du lot 2 (redéfinie le 2026-11-24).** Injecter la fiche entreprise
(`02_Companies`) dans l'analyse de l'offre améliore-t-il cette analyse ?

La prémisse antérieure (six divergences connues entre la décision du modèle et la
décision attendue) est retirée. Ces divergences venaient de l'avis de l'assistant,
pas d'un verdict humain consigné : le carnet de verdicts (hors du dépôt) sert d'étalon sur le lot d'octobre. Le lot 2 ne cherche donc pas à corriger des décisions, mais à
vérifier que la fiche n'en dégrade aucune et qu'elle éclaire mieux le contexte.

**Critère de réussite :**

1. aucune décision ne bascule contre le verdict humain consigné dans
   `docs/test-protocol.md` ;
2. une lecture ciblée vérifie que l'analyse explique mieux le contexte, notamment
   le mode de livraison au forfait sur une offre dont le contexte était peu explicité, et la sévérité d'une note ;
3. une lecture des lettres produites avec et sans fiche pour ces deux offres.

**Méthode.** Deux bras relancés maintenant, dans des conditions identiques : sans
fiche, puis avec fiche. On ne compare pas aux sorties d'octobre, parce que les
documents du vault ont changé depuis et que la note varie d'un run à l'autre sur un
même texte (de 11,5 à 26,0 sur un texte identique). Le lot d'octobre reste le lot
de référence (`prompt_version 3f2cb3b3`, `docs_version 7f500522`) et aucun prompt
n'est modifié avant la mesure. L'outil est `scripts/measure_company_context.py`
(en cours de construction) ; il n'écrit ni dans le vault ni dans `runs.jsonl`.
Coût estimé : environ 0,75 $.

Si le critère est satisfait, l'injection est adoptée avec le parcours de la
section 4. Sinon, la fiche reste un contexte de génération et de préparation
d'entretien, et l'extraction légère ne garde que son rôle de garde (voir le
chantier « Garde hors-offre » de la section 12).

**Résultat (2026-11-25).** 23 offres, 1,42 $ (tarif de repli prudent pour le
modèle léger). La fiche fait basculer 7 décisions sur 23, dont 6 de NO-GO vers
GO, et deux qui contredisent le verdict humain du carnet. Les GO
obtenus avec fiche se justifient par « candidater pour tester » alors que le
modèle annonce une chance sous le seuil. La note moyenne gagne 2,0 points.
Keyrus : le contexte (modèle de staffing, turnover, marge, pas de périmètre
propre) est mieux expliqué avec la fiche, mais les deux bras disent NO-GO.
CarbonFarm passe GO avec la fiche, à 5,5/10. Les lettres avec et sans fiche
diffèrent peu. Chaque bras n'a eu qu'une passe : la passe sans fiche contredit
déjà octobre sur Keyrus et EFFIA, et le changement des documents du vault (passage archivé retiré) a aussi joué entre octobre et
aujourd'hui.

Le critère 1 n'est pas tenu. La fiche reste un contexte de génération et de
préparation d'entretien, et l'extraction légère garde son seul rôle de garde.

### 3.4 La fiche entreprise reste réutilisable

On distingue :

- une fiche entreprise factuelle et sourcée : activité, taille, produits,
  financement, organisation, signaux techniques et culturels ;
- l'interprétation de cette fiche pour un poste et un profil particuliers, qui
  appartient à l'analyse de la candidature.

Une fiche utilisée pour une autre offre n'introduit donc pas dans la suivante des
conclusions liées à un poste antérieur.

### 3.5 Le parcours en un clic est conservé quand le modèle recommande

La génération automatique reste possible, mais uniquement si :

- la page est une offre valide ;
- la fiche entreprise est disponible ;
- aucun bloquant n'est détecté ;
- le modèle recommande la candidature (`decision_modele: true`) ;
- l'utilisateur n'a pas déjà décidé d'écarter l'offre.

**Pas de seuil élevé à calibrer.** La variance mesurée sur entrée identique
(chance de 2,5 à 5,5 sur quatre runs) fait d'un seuil sur `score_chance` un tirage
au sort à son voisinage, et l'enjeu est faible : une génération automatique ne
produit que des brouillons, pour environ 0,02 $, et n'envoie jamais la
candidature. Le seuil de 7,1 inscrit dans le prompt d'analyse reste une question
de prompt, traitée dans l'ajustement en cours.

### 3.6 Les coûts ne sont jamais déclenchés par une édition de propriété

L'édition du frontmatter dans Obsidian reste sans effet d'exécution. Les appels LLM
sont lancés uniquement par des commandes explicites.

Aucun observateur de fichiers ne surveille `decision_humaine` pour déclencher une
génération.

## 4. Parcours cible

```text
Firefox
  ↓
Archivage de l’offre
  ↓
Extraction légère : offre valide ? entreprise ? poste ?
  ↓
Chargement ou création de la fiche entreprise
  ↓
Analyse contextuelle : offre + profil + fiche entreprise
  ↓
  ├─ `decision_modele: true` et contrôles de 3.5 satisfaits
  │    → génération automatique des brouillons
  │
  └─ autres cas
       → revue dans Obsidian
            ├─ écarter
            ├─ générer quand même
            ├─ réanalyser
            ├─ actualiser l’entreprise puis réanalyser
            └─ suivre la candidature
```

### Conséquence technique : une extraction légère, si la mesure de 3.3 est positive

Ce parcours suppose l'injection de la fiche dans l'analyse. Si la mesure est
négative, la recherche entreprise garde sa place actuelle (en parallèle de
l'analyse) et sa sortie part vers les générateurs seulement.


Le nom de l'entreprise est aujourd'hui extrait par l'analyse complète. On ne peut
donc pas injecter le rapport entreprise dans le même appel sans dépendance
circulaire.

Une petite étape structurée `extract_offer_metadata` est introduite avant la
recherche :

```yaml
est_une_offre: true
entreprise: ...
poste: ...
localisation: ...
```

Elle emploie un modèle configurable et une sortie courte. Elle évite une seconde
analyse complète et permet d'arrêter les pages hors sujet avant la recherche
entreprise. Son rôle de garde est livré dès maintenant, indépendamment du lot 2
(voir « Garde hors-offre », section 12).

Ce nouvel appel a un coût ; il est préférable à deux analyses complètes et devra
être mesuré comme les autres étapes.

Si la recherche entreprise échoue, une analyse partielle peut être produite, mais
elle porte `analysis_completeness: without_company` et ne déclenche pas la
génération automatique.

## 5. Structure des dossiers

### 5.1 Candidature

Chaque dossier présente directement les trois documents consultés le plus
souvent. Leurs noms portent le slug en préfixe : trente notes nommées
`Candidature.md` rendraient ambigus le sélecteur rapide, la recherche et les liens
`[[Candidature]]`.

```text
03_Applications/
  {slug}/
    {slug} - Analyse.md
    {slug} - Candidature.md
    {slug} - Offre.md
    annexes/
      Offre.pdf
      {pièces jointes ajoutées manuellement}
      analyses/
        {analysis_id}.json
        {analysis_id}.md
      documents/
        {generation_id}.json
        {generation_id}.md
```

Rôles des fichiers de première ligne :

- `{slug} - Offre.md` : texte archivé, URL et provenance de la capture ;
- `{slug} - Analyse.md` : analyse contextuelle courante, écrite principalement
  pour la lecture ;
- `{slug} - Candidature.md` : note stable de suivi, actions QuickAdd et document
  unique combinant lettre et outreach.

Dans la suite, `Offre.md`, `Analyse.md` et `Candidature.md` désignent ces trois
fichiers préfixés.

Le PDF et tous les documents auxiliaires sont regroupés dans `annexes/`, notamment
les CV, courriers externes ou autres fichiers ajoutés manuellement.

Les annexes manuelles ne sont ni renommées, ni déplacées, ni réécrites par le
programme. Elles ne sont pas injectées dans les prompts sauf déclaration explicite.

### 5.2 Versions courantes et historique

Les trois fichiers de première ligne restent à des chemins stables. Les révisions
sont rangées dans `annexes/`.

Pour une nouvelle analyse :

1. attribuer un nouvel `analysis_id` ;
2. écrire le JSON correspondant dans `annexes/analyses/` ;
3. archiver l'ancienne `Analyse.md` sous son ancien identifiant ;
4. écrire la nouvelle analyse courante dans `Analyse.md` ;
5. mettre à jour la projection de suivi dans `Candidature.md` ;
6. préserver décision humaine, statut, documents envoyés et annotations.

Pour une nouvelle génération :

1. attribuer un `generation_id` ;
2. archiver le document courant s'il doit être remplacé ;
3. préserver les sections non régénérées et les corrections manuelles ;
4. écrire le JSON dans `annexes/documents/` ;
5. produire le document unique courant dans `Candidature.md` ;
6. conserver les propriétés de suivi déjà renseignées.

Les fichiers d'historique sont ajoutés seulement lorsqu'une nouvelle version rend
l'archivage nécessaire ; il n'y a pas de double écriture systématique dans trois
emplacements.

### 5.3 Entreprise

```text
02_Companies/
  {company_slug}/
    Entreprise.md
    revisions/
      {company_revision_id}.json
      {company_revision_id}.md
```

Chaque analyse référence le `company_revision_id` utilisé. Les documents référencent
à leur tour l'analyse et la même révision entreprise.

Actualiser l'entreprise ne réécrit pas les anciennes analyses. Elle marque le
contexte courant comme obsolète lorsque nécessaire :

```yaml
context_outdated: true
```

La réanalyse utilise par défaut la nouvelle fiche courante. La génération ne mélange
pas une analyse fondée sur une version avec une fiche plus récente : une réanalyse
est alors demandée, ou le choix de conserver l'ancien contexte est explicité.

## 6. Modèle de suivi

`Candidature.md` est la note canonique du cycle de vie. Ses propriétés sont présentes
dès l'analyse, même avant qu'une lettre existe :

```yaml
---
type: candidature
schema_version: 1
application_id: 7f2e4f3d-...
entreprise: ...
poste: ...
source_url: https://...
decision_humaine: undecided
status: to_review
decision_modele: false
score_chance: 5.8
current_analysis_id: ...
current_generation_id:
company_revision_id: ...
context_outdated: false
analysis_completeness: complete
next_action_at:
sent_at:
closed_reason:
---
```

`decision_modele`, `score_chance`, les identifiants courants et les indicateurs de
complétude sont des projections gérées par le programme. Ils permettent à Bases de
suivre l'analyse courante sans interroger plusieurs notes.

Les champs destinés à l'utilisateur sont :

- `decision_humaine` ;
- `status` ;
- `next_action_at` ;
- `sent_at` ;
- `closed_reason`.

Valeurs minimales :

```text
decision_humaine : undecided | apply | skip
status           : to_review | to_prepare | ready | sent | interview | closed
closed_reason    : rejected | offer | withdrawn | no_response
```

Les événements détaillés restent dans une section datée du corps de la note.
`runs.jsonl` reste réservé aux exécutions techniques et ne devient pas un historique
métier.

## 7. Validation d'Obsidian Bases

### 7.1 Compatibilité établie par la documentation

La fonction officielle :

```text
file.inFolder(folder)
```

renvoie vrai si le fichier se trouve dans le dossier indiqué **ou dans l'un de ses
sous-dossiers**.

Bases indexe les fichiers du vault, et non uniquement un niveau de dossier. La
structure choisie est donc compatible avec un tableau de suivi global.

Le préfixe par slug rend aussi les noms de notes uniques dans tout le vault.

### 7.2 Base proposée

Emplacement : `03_Applications/Suivi.base`.

```yaml
filters:
  and:
    - 'file.inFolder("03_Applications")'
    - 'file.ext == "md"'
    - 'type == "candidature"'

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
        - 'status == "to_review"'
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
        - 'decision_humaine == "apply"'
        - 'status == "to_prepare"'
    order:
      - entreprise
      - poste
      - current_generation_id
      - next_action_at

  - type: table
    name: Relances
    filters:
      and:
        - 'next_action_at && next_action_at <= today()'
        - 'status != "closed"'
    order:
      - next_action_at
      - entreprise
      - poste
      - status

  - type: table
    name: Divergences
    filters:
      and:
        - '(decision_modele == false && decision_humaine == "apply") || (decision_modele == true && decision_humaine == "skip")'
    order:
      - entreprise
      - poste
      - decision_modele
      - decision_humaine
      - score_chance
```

Dans une vue comme au niveau global, `filters` prend une seule clé (`and`, `or` ou `not`) ou une seule expression ; une liste nue est refusée par Obsidian.

`file.folder` est conservé dans la vue générale pour distinguer et diagnostiquer les
dossiers. Les autres vues privilégient `entreprise` et `poste`.

### 7.3 Test local obligatoire avant migration

Sur un dossier de candidature normalisé :

1. ouvrir `Suivi.base` ;
2. vérifier qu'une seule ligne apparaît par candidature ;
3. vérifier que `Analyse.md`, `Offre.md`, les annexes et les notes d'historique ne
	créent pas d'autres lignes ;
4. modifier `decision_humaine` depuis la Base ;
5. vérifier que seule la propriété de `Candidature.md` est modifiée ;
6. vérifier qu'aucun run LLM n'est déclenché ;
7. tester les vues de relance et de divergence ;
8. contrôler que les liens et le sélecteur rapide ouvrent la bonne note ;
9. enregistrer `Candidature.md` après une édition manuelle avec le plugin Linter
	actif, puis vérifier que le frontmatter écrit par le programme et les
	marqueurs de section sont intacts. Le Linter reformate à l'enregistrement et à
	la modification de fichier, et il a déjà réécrit des prompts en silence. Si un
	marqueur ou une propriété bouge, exclure `03_Applications` via
	`foldersToIgnore` avant la migration.

Cette validation doit précéder toute migration massive.

## 8. Actions depuis Obsidian

### 8.1 Modifications simples

Les opérations sans appel LLM utilisent les fonctionnalités natives :

- édition des propriétés dans Bases ;
- rédaction et annotation dans `Candidature.md` ;
- ajout de pièces jointes dans `annexes/` ;
- ouverture des liens entre offre, analyse et candidature.

### 8.2 Commandes exécutables

QuickAdd est utilisé comme adaptateur entre Obsidian et FastAPI :

- `JSM Prepare` : générer les documents manquants ;
- `JSM Regenerate` : régénérer explicitement tout ou partie des documents ;
- `JSM Reanalyze` : réanalyser depuis le texte archivé ;
- `JSM Company` : actualiser la fiche entreprise ;
- `JSM Company Reanalyze` : actualiser l'entreprise puis réanalyser ;
- `JSM Normalize` : normaliser un ancien dossier à la demande.

Un script JavaScript commun :

1. récupère la note active ;
2. lit son `application_id` ;
3. vérifie qu'elle appartient à un dossier normalisé ;
4. appelle le serveur local avec `requestUrl` et `X-Auth-Token` ;
5. affiche l'état de l'opération dans une notification ;
6. retourne les artefacts créés et les erreurs.

Les trois notes de première ligne portent `application_id`, afin que les actions
restent disponibles depuis l'offre, l'analyse ou la candidature.

Des liens `obsidian://quickadd` peuvent être intégrés aux notes sans ajouter le
plugin Buttons. Le token est stocké dans les paramètres secrets de QuickAdd, jamais
dans les notes ou le dépôt.

Depuis Obsidian, la réanalyse utilise `{slug} - Offre.md` (le texte archivé). Aucun fetch ne remplace
silencieusement le contenu archivé par une version publique. Pour analyser une
version en ligne différente, il faut repasser par Firefox.

## 9. Sources JSON et documents uniques

### 9.1 Analyse

Chaque analyse possède :

- une vue humaine `Analyse.md` pour la version courante ;
- un JSON strict et versionné dans `annexes/analyses/`.

Le JSON permet de produire les documents sans rappeler `OfferAnalyzer`.

### 9.2 Lettre et outreach

Un seul document humain est conservé dans `Candidature.md`. **Arbitré** : le
regroupement est voulu malgré le coût des marqueurs de section, car il donne la
vue d'ensemble et permet de juger la cohérence entre lettre, accroche, e-mail
et suggestions CV.

```text
Lettre de motivation
Accroche LinkedIn
Email d’introduction
Suggestions CV
```

Le JSON correspondant conserve séparément :

```yaml
schema_version: 1
generation_id: ...
application_id: ...
analysis_id: ...
company_revision_id: ...
letter: ...
outreach:
  accroche_linkedin: ...
  email_introduction:
    objet: ...
    corps: ...
  suggestions_cv: ...
prompt_versions: ...
docs_version: ...
generated_at: ...
```

Le JSON est la source des sorties générées et de leur provenance. Le Markdown reste
le document courant après correction humaine.

Une régénération partielle ne reconstruit jamais les autres sections depuis un
ancien JSON. Des marqueurs stables permettent de remplacer uniquement la section
demandée. Une version marquée `edited` ou `sent` est archivée avant remplacement.

## 10. Contrats backend et CLI

Endpoints minimaux :

```http
POST /applications/{application_id}/documents
{
  "documents": ["letter", "outreach"],
  "regenerate": false
}

POST /applications/{application_id}/reanalysis

POST /applications/{application_id}/company-analysis

POST /applications/{application_id}/company-reanalysis

POST /applications/{application_id}/normalize
```

Règles :

- validation stricte des requêtes ;
- mêmes contrôles d'authentification et de chemin que dans l'existant ;
- sérialisation des actions pour éviter les écritures concurrentes ;
- réponses listant les artefacts créés, conservés, ignorés et en échec ;
- aucune génération ne rappelle l'analyse d'offre ;
- aucune réanalyse ne réinitialise le suivi ;
- une action déjà satisfaite ne coûte rien sans `regenerate: true` ;
- `application_id`, `analysis_id`, `company_revision_id`, `action` et
  `generation_reason` figurent dans le journal.

Commandes équivalentes :

```bash
python -m app.main generate <application_id> letter outreach
python -m app.main reanalyze <application_id>
python -m app.main company <application_id>
python -m app.main company-reanalyze <application_id>
python -m app.main normalize <application_id>
```

`AnalyzeResponse` expose également `application_id`, y compris lors d'une
déduplication.

## 11. Migration homogène à la demande

Les anciens dossiers ne constituent pas un deuxième mode de fonctionnement.

`JSM Normalize` et `normalize <application_id>` :

1. attribuent les identifiants ;
2. créent le dossier et les trois notes de première ligne ;
3. déplacent le PDF dans `annexes/` ;
4. reprennent le statut, les dates et les annotations ;
5. enregistrent les anciennes versions ;
6. construisent les projections nécessaires à Bases ;
7. marquent les données manquantes ;
8. proposent une réanalyse lorsque le JSON structuré est absent.

Le JSON des anciennes analyses n'est pas reconstitué en parsant leur Markdown. Une
réanalyse depuis le texte archivé est effectuée à la demande.

La compatibilité avec l'ancien format vit uniquement dans l'outil de normalisation.
Le backend, QuickAdd, les vues Bases et les générateurs manipulent ensuite un seul
format.

## 12. Ordre de mise en œuvre

### Lot 0 — Préserver le lot de référence

Aucune modification fonctionnelle pendant l'évaluation des prompts en cours. Les
changements de contexte entreprise, de flux et de provenance seront évalués sur un
nouveau lot identifiable.

### Chantier prioritaire, fait maintenant : garde hors-offre

Cas Tekkit (test-protocol, cas 14) : un article de veille a été analysé comme une
offre, avec recherche entreprise et génération. La garde est sortie du lot 4 et
livrée sans attendre.

- un petit appel LLM renvoie `{est_une_offre, raison, entreprise, poste,
  localisation}` ;
- une page qui n'est pas une offre termine le run avec le statut `not_an_offer` :
  ni analyse, ni recherche entreprise, ni génération ;
- clé de modèle `llm.models.extraction` (repli sur `default`), clé de prompt
  `extraction`.

### Lot 1 — L'angle mort, sur le format actuel

Livrable sans attendre la refonte des dossiers :

- persister le JSON de `AnalysisResult` à côté de l'analyse Markdown actuelle ;
- injecter la fiche entreprise dans les générateurs de lettre et d'outreach
  (section 3.3) ;
- commande `generate <slug>` et endpoint équivalent : produire lettre et outreach
  depuis le JSON persisté, sans rappeler `OfferAnalyzer`, quelle que soit la
  décision du modèle ;
- `generation_reason` (`model_gate | human_request`) dans `runs.jsonl`, pour ne
  pas fausser la mesure de la porte ;
- dans le plugin, un bouton « Générer les documents quand même » sur le résultat
  d'un NO-GO.

Critère : un test où la porte est fermée, la génération demandée, la lettre
écrite, aucun appel à `OfferAnalyzer` et la ligne de run portant
`generation_reason: human_request`.

Les offres analysées avant le lot 1 n'ont pas de JSON : pour elles, `generate`
exige une réanalyse explicite.

### Lot 2 — Mesurer l'injection entreprise dans l'analyse

Question, critère et méthode de la section 3.3 : deux bras relancés dans les mêmes
conditions (sans fiche, avec fiche) avec `scripts/measure_company_context.py`.
**Fait (2026-11-25), résultat négatif** : le critère 1 n'est pas tenu (voir le
résultat en section 3.3). La fiche reste un contexte de génération et de
préparation d'entretien ; l'injection dans l'analyse, l'extraction enrichie et le
parcours de la section 4 n'entrent pas dans le lot 4.

### Lot 3 — Schémas, identifiants et structure

- définir candidature, entreprise, analyse et génération ;
- introduire `application_id`, `analysis_id`, `generation_id` et
  `company_revision_id` ;
- écrire les trois notes de première ligne et les JSON ;
- implémenter la lecture du format en dossiers.

### Lot 4 — Extraction et contexte entreprise

- étendre l'extraction légère, déjà livrée comme garde hors-offre, pour qu'elle
  alimente la recherche entreprise ;
- rendre la fiche entreprise factuelle et réutilisable : aujourd'hui son titre
  porte le poste de la première offre qui l'a produite ;
- caduc (lot 2 négatif) : injecter sa version dans l'analyse contextuelle,
  ajouter `analysis_completeness` et `context_outdated` ;
- mesurer séparément extraction, entreprise et analyse.

### Lot 5 — Actions autonomes

- génération depuis le JSON d'analyse, étendue au format en dossiers ;
- réanalyse depuis le texte archivé ;
- actualisation entreprise ;
- régénération partielle avec conservation des modifications humaines ;
- endpoints et CLI.

### Lot 6 — Obsidian et Bases

- installer QuickAdd et les macros ;
- livrer `Suivi.base` ;
- exécuter le test local Bases avant migration ;
- normaliser les anciens dossiers à la demande.

### Lot 7 — Automatisation

- calculer les divergences modèle/humain dans `runs_report.py` ;
- activer la génération automatique sur `decision_modele: true` avec les
  contrôles de la section 3.5 ;
- conserver `generation_reason` pour comparer les runs automatiques et manuels.

### Point ouvert : capture PDF (à arbitrer)

Défaut constaté sur le lot d'octobre (cas 3, 4, 6, 7) : le serveur rouvre l'URL
dans un navigateur Playwright sans session, donc le PDF est parfois vide, ne
contient pas l'offre ou la masque derrière un bandeau de cookies. L'export texte,
lui, est correct.

Piste en discussion : capturer depuis l'onglet de l'utilisateur, dans le plugin.
`tabs.saveAsPDF` de Firefox ne renvoie pas d'octets et ouvre une boîte de
dialogue d'enregistrement ; le chemin probable est donc que le plugin envoie le
HTML de la page affichée et que le backend le rende en PDF. Aucune décision prise.

## 13. Tests et invariants

1. Une Base avec dossiers imbriqués affiche une ligne par `Candidature.md` et aucune
	ligne pour les autres artefacts.
2. Une modification de propriété depuis Bases ne déclenche aucun appel HTTP ou LLM.
3. Une génération humaine après NO-GO n'appelle pas `OfferAnalyzer` et ne modifie
	aucun score.
4. Une réanalyse conserve `application_id`, la décision humaine, le statut et les
	documents envoyés.
5. Une réanalyse utilise le texte archivé par défaut et ne lance aucun fetch de
	substitution.
6. La génération automatique exige une fiche entreprise, `decision_modele: true`
	et l'absence de bloquant.
7. Un `decision_humaine: skip` empêche toute nouvelle génération automatique.
8. Une actualisation entreprise ne réécrit pas les anciennes analyses et signale le
	contexte obsolète.
9. Une régénération partielle conserve les autres sections et les modifications
	manuelles.
10. Les pièces jointes ajoutées dans `annexes/` ne sont jamais renommées ni écrasées.
11. Une seconde action identique ne produit aucun coût sans régénération explicite.
12. Un dossier normalisé exécute exactement les mêmes opérations qu'un nouveau
	 dossier.
13. Les JSON persistés sont strictement relisibles ; les clés inconnues des requêtes
	 sont refusées.
14. Le token n'apparaît ni dans les notes, ni dans les réponses, ni dans les
	 journaux.

## 14. Ce qui reste exclu

- une base de données supplémentaire ;
- une interface web de suivi ;
- LangGraph ;
- un plugin Obsidian maison avant d'avoir éprouvé QuickAdd ;
- un observateur de fichiers déclenchant des appels payants ;
- une compatibilité ancien format dispersée dans tous les modules ;
- l'injection automatique des annexes manuelles dans les prompts ;
- l'envoi automatique des candidatures.

## 15. Arbitrages restant ouverts

1. Injection de la fiche entreprise dans l'analyse : résolu le 2026-11-25. La
	mesure du lot 2 est négative, la fiche n'entre pas dans l'analyse (section 3.3).
2. Modèle utilisé pour l'extraction légère de l'identité de l'offre : clé
	`llm.models.extraction`, avec repli sur `default`.
3. Conditions exactes de fraîcheur d'une fiche entreprise.
4. Contrat détaillé des bloquants et des écarts apprenables dans le nouveau prompt
	d'analyse contextuelle.
5. Capture PDF depuis l'onglet de l'utilisateur (section 12, « Point ouvert ») :
	à arbitrer.

## Arbitrages du 2026-11-23

| Point | Décision |
|---|---|
| Rôle de l'analyse entreprise | Elle sert la lettre et l'outreach (lot 1) ; son injection dans l'analyse est mesurée d'abord (lot 2) |
| Ordre de mise en œuvre | L'angle mort (générer contre l'avis du modèle) passe en premier, sur le format actuel |
| Lettre et outreach | Restent regroupés dans `Candidature.md`, pour la vue d'ensemble et la cohérence |
| Plugin Linter | Testé avant migration (section 7.3, point 9) |
| Noms de fichiers | Préfixés par le slug |
| Génération automatique | Sur `decision_modele: true` et contrôles, sans seuil élevé à calibrer |

## Arbitrages du 2026-11-24

| Point | Décision |
|---|---|
| Référence du lot 2 | Le lot d'octobre (`prompt_version 3f2cb3b3`, `docs_version 7f500522`) |
| Prompts | Aucun ajustement avant la mesure du lot 2 ; les retouches de fond du prompt d'analyse viennent après |
| Ordre | Lot 1, puis la colonne de verdicts du carnet du carnet, puis le lot 2 |
| Parallélisme | Hors lot 2, les autres lots peuvent avancer en parallèle, sous réserve des conflits de fichiers (lots 3 et 4 après le lot 1) et sans régénérer les fiches entreprise avant le lot 2 |
| Noms de fichiers | Confirmé : préfixés par le slug |
| Lot 1, contexte entreprise | Les générateurs reçoivent aussi la fiche déjà présente dans le vault (aujourd'hui `company_report` vaut `None` quand la fiche existe, `app/pipeline.py`) |
| Lot 2, redéfinition | Question : la fiche améliore-t-elle l'analyse ? Les six divergences sont retirées (elles venaient de l'avis de l'assistant). Critère : aucune décision à contre-courant du verdict humain du carnet, lecture ciblée de deux offres, lecture des lettres avec et sans fiche. Deux bras relancés maintenant, environ 0,75 $ |
| Garde hors-offre | Sortie du lot 4, faite maintenant : statut `not_an_offer`, clé de modèle `llm.models.extraction`, clé de prompt `extraction` |
| Capture PDF | Point ouvert, à arbitrer (capture depuis l'onglet via le plugin) |

## Arbitrages du 2026-11-25

| Point | Décision |
|---|---|
| Lot 2 | Conclu : critère 1 non tenu, la fiche n'entre pas dans l'analyse ; elle reste un contexte de génération et de préparation d'entretien |
| Capture PDF | Capture depuis l'onglet acceptée sur le principe ; reste à vérifier si des sites peuvent la bloquer |

## Références techniques

- Bases, stockage dans les propriétés des notes :
  <https://obsidian.md/help/bases>
- Bases, syntaxe et propriétés `file.*` :
  <https://obsidian.md/help/bases/syntax>
- Bases, `file.inFolder()` incluant les sous-dossiers :
  <https://obsidian.md/help/bases/functions>
- QuickAdd, scripts utilisateur :
  <https://quickadd.obsidian.guide/docs/UserScripts>
- QuickAdd, paramètres secrets :
  <https://quickadd.obsidian.guide/docs/Advanced/scriptsWithSettings>
- QuickAdd, URI déclenchant une action :
  <https://quickadd.obsidian.guide/docs/Advanced/ObsidianUri>
