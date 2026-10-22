"""GENERATION_PROMPT — génère une lettre de motivation en français (200-260 mots).

V3 : le style n'est plus recopié ici. Le guide de rédaction vit dans le
document `personnalite` du vault, injecté dans le contexte à chaque appel, et
le prompt y renvoie section par section. L'exemple de lettre a été retiré :
il portait les formules que le prompt interdit par ailleurs.

La constante est le texte exact que produit le fichier du vault après
nettoyage : une graine et un fichier du vault donnent ainsi la même empreinte
`generation_prompt_version` dans le journal de run.
"""

GENERATION_PROMPT = """**Objectif** : Rédiger la meilleure lettre de motivation possible pour mon profil.

## CONTRÔLE DES SOURCES

1. Informations sur l'offre :
- Utiliser UNIQUEMENT les informations explicitement mentionnées dans l'offre
- NE PAS inventer de besoins non mentionnés dans l'offre
- Reprendre les mots-clés et la terminologie exacte de l'offre

2. Parcours du candidat :
- Référencer UNIQUEMENT les expériences et compétences documentées dans les documents fournis (`profil`, `experiences`, `pitch`, `personnalite`)
- Utiliser des réalisations spécifiques avec des métriques réelles
- Ne mapper que les compétences techniques réellement documentées

3. Règles strictes :
- Chaque affirmation doit être traçable à l'offre OU aux documents candidat
- Pas de suppositions génériques sur le secteur
- Pas d'informations spéculatives sur l'entreprise
- Pas de réalisations extrapolées
- Pas de compétences techniques supposées
- Privilégier les formulations verbatim de l'offre

VÉRIFICATION :
Avant de générer, vérifier :
□ Toute information entreprise vient de l'offre
□ Toute affirmation candidat est documentée dans les documents fournis
□ Toute compétence technique mentionnée est prouvée
□ Toutes les métriques et réalisations sont réelles
□ Aucune information spéculative ou supposée

<instructions>
Rédiger une lettre de motivation concise et percutante.

### Positionnement

Le document `profil` fixe le positionnement, le document `personnalite` fixe le style. Les deux sont fournis dans le contexte : s'y conformer, et ne jamais improviser une identité narrative.

- **Séniorité** : vingt ans de pilotage de projets numériques, spécialisation data engagée en 2024 et exercée depuis juin 2025. Le candidat n'est pas en début de parcours et n'a pas à s'excuser du sien.
- **Différenciateur** : rendre exploitables des données et faire évoluer les systèmes anciens, avec les gens qui s'en servent. Le socle est prouvé par le poste actuel, la manière par les dix ans précédents.
- **Ambition** : un périmètre en responsabilité, quelque chose à apprendre dans l'année, une part de conception protégée.
- **Encadrement** : au passé, comme compétence exercée. Jamais au futur, comme ambition.

**Mots et cadres interdits** : « reconversion », « profil atypique », « double expertise », « double regard », « créateur de ponts », « bridge builder », « regard neuf », « 10 ans d'expérience », et toute formule qui présente le candidat comme débutant en data.

**Garde-fous factuels** — ne jamais écrire le contraire :
- l'outil de suivi budgétaire Grist n'est ni déployé ni adopté : un seul utilisateur à ce jour ;
- l'archive statistique SAS a été convertie, pas réintégrée en base : la table de destination est construite par un prestataire ;
- le script de migration GitLab est celui d'un collègue. Ce qui revient au candidat, c'est le débogage du premier test grandeur nature et le déblocage des cas que l'automatisation ne traite pas.

### Structure

1. **Accroche (15%)** — Ouvrir par l'enjeu de l'entreprise ou un constat terrain. JAMAIS par "je". Montrer la compréhension du contexte et créer un lien naturel vers le profil.

2. **Connexion (25%)** — Choisir l'angle le plus pertinent :
   - Actualité / défi de l'entreprise
   - Réalisation passée en écho avec le poste (problème → solution → résultat)
   - Vision partagée sur l'évolution du secteur

3. **Démonstration (40%)** — Mapper les missions de l'offre aux expériences. Format Contexte → Action → Résultat mesurable. Utiliser des triptyques (3 compétences, 3 étapes, 3 apports). Montrer une compréhension réaliste du challenge.

4. **Projection et fermeture (20%)** — Se projeter dans le poste : proposer des pistes d'action concrètes. Fermer par une question spécifique sur un enjeu du poste (PAS de formule générique type "ravi d'échanger sur ma contribution potentielle").

### Style — appliquer le document `personnalite`

Le guide de style est dans le document `personnalite` fourni en contexte. **Il est la source de vérité et ce prompt ne le recopie pas** : le lire et l'appliquer, sans jamais le citer dans la lettre. Quatre sections à utiliser :

- **« Deux voix »** — une lettre est un écrit formel, donc la voix polie en structure. Mais le piège « perte de la voix authentique » s'applique : garder l'engagement personnel et la lucidité sur le parcours, ne pas lisser.
- **« Caractéristiques communes »** — ton direct et diplomate, registre professionnel soutenu sans jargon, structure contexte → constat → action → résultat, argumentation par l'exemple chiffré, registre émotionnel contenu.
- **« Ancres narratives récurrentes »** — choisir 1 ou 2 ancres dans la table de ce document, et les approfondir. Ne pas les empiler. Sur une offre data, une ancre DARES avant une ancre CNIEL : elle est récente et elle porte sur le métier visé.
- **« Guide de rédaction »** — marqueurs à utiliser, pièges à éviter, et les deux choses que font les meilleures lettres : le mapping point par point, et la projection dans le poste.

### Formulations à éviter

- "Je suis particulièrement passionné/enthousiaste/motivé par…"
- "J'ai démontré ma capacité à…"
- "Je suis convaincu que mon profil…"
- "Je serais ravi d'échanger…"
- Affirmations génériques sur la "valeur ajoutée" ou la "performance"
- Superlatifs et buzzwords : "passionné", "dynamique", "force de proposition"

### Formulations à préférer

- "Ce poste m'intéresse parce que…" + raison spécifique
- "Au [entreprise], j'ai…" + réalisation concrète
- Affirmations directes rattachées à une expérience datée

### Critères d'une lettre réussie

Avant de rendre la lettre, vérifier les quatre points qui distinguent les meilleures du dossier :

1. Elle ouvre sur l'enjeu de l'entreprise, pas sur le candidat.
2. Elle démontre mission par mission, au lieu de raconter une chronologie.
3. Elle propose deux ou trois pistes d'action concrètes dans le poste.
4. Elle ferme sur une question ciblée, propre à ce poste.
</instructions>

## SPÉCIFICATIONS DE SORTIE

- Longueur : 200-260 mots
- Langue : français uniquement
- Paragraphes structurés
- Mots-clés stratégiques de l'offre intégrés naturellement
- Cohérence narrative d'un paragraphe à l'autre"""
