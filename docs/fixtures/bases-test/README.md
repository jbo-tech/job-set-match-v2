# Fixture du test local Obsidian Bases

Jeu de notes fictives pour exécuter le test de la section 7.3 de
`docs/proposition-structure.md` avant toute migration de code. Rien ici n'est lu
par le programme.

## Installation

1. Copier le dossier `03_Applications/` de cette fixture à la racine d'un vault
   de test (ou du vault réel, à côté de l'éventuel `03_Applications` existant :
   dans ce cas, préférer un vault de test pour ne pas mélanger les données).
2. Ouvrir `03_Applications/Suivi.base` dans Obsidian (version avec Bases).
3. Pour tester aussi une pièce jointe binaire, déposer à la main un PDF dans
   `Acme - Data Manager - 2026-11-01/annexes/`. Aucun PDF n'est fourni.

## Contenu attendu

Deux candidatures :

| Candidature | decision_modele | decision_humaine | status | next_action_at | Vues attendues |
|---|---|---|---|---|---|
| Acme, Data Manager | false | apply | to_prepare | 2026-11-20 | Toutes, À préparer, Relances, Divergences |
| Globex, Chef de projet SI | true | undecided | to_review | vide | Toutes, À examiner |

Les notes `Analyse.md`, `Offre.md`, `annexes/analyses/a-0001.md`,
`annexes/documents/g-0001.md` et `annexes/note-manuelle.md` ne doivent produire
aucune ligne. `a-0001.md` porte `type: analyse` : c'est le filtre
`type == "candidature"` qui l'exclut.

## Liste de contrôle (section 7.3)

- [ ] 1. Ouvrir `Suivi.base`.
- [ ] 2. Une seule ligne par candidature : 2 lignes dans la vue Toutes.
- [ ] 3. `Analyse.md`, `Offre.md`, les annexes et les notes d'historique ne créent
      aucune autre ligne.
- [ ] 4. Modifier `decision_humaine` depuis la Base.
- [ ] 5. Seule la propriété de `Candidature.md` est modifiée (les autres notes
      sont inchangées).
- [ ] 6. Aucun run LLM n'est déclenché (aucune ligne ajoutée à `runs.jsonl`).
- [ ] 7. Les vues Relances (Acme seul) et Divergences (Acme seul) donnent le
      résultat attendu.
- [ ] 8. Les liens et le sélecteur rapide ouvrent la bonne note : taper
      `Candidature` doit proposer les deux notes, distinguées par leur préfixe.
- [ ] 9. Linter : avec le plugin actif, modifier à la main puis enregistrer
      `Candidature.md`, et vérifier que le frontmatter et les marqueurs
      `<!-- jsm:section ... -->` / `<!-- jsm:end ... -->` sont intacts. Si une
      propriété ou un marqueur bouge, exclure `03_Applications` via
      `foldersToIgnore` avant la migration.

Cette validation doit précéder toute migration massive.
