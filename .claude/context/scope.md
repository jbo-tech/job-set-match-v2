# Scope — Trois corrections avant le lot de référence

> Ouvert le 2026-09-25, après validation de l'étape 1 du protocole
> (`docs/test-protocol.md`) sur un run réel. Les trois constats viennent de ce
> run, pas d'une revue de code.

## Vision

Le premier run réel de bout en bout a réussi, et il a exposé trois défauts que
seules des conditions réelles pouvaient révéler : la recherche d'entreprise
cherche à côté, la capture PDF échoue sur les pages à chargement continu, et le
cache de prompt n'est jamais relu. Les corriger avant les étapes 2 et 3 du
protocole, c'est mesurer le pipeline qu'on veut garder plutôt qu'un pipeline
qu'on sait défaillant.

## Problème

Trois constats, tous mesurés sur le run du 2026-09-25 (`runs.jsonl`) :

1. **La recherche d'entreprise cherche à côté du poste.** Le modèle a émis 20
   requêtes du type « SMCP Isabelle Guichot plan stratégique 2025 » ou
   « Shandong Ruyi restructuration créanciers » pour une candidature de
   responsable projets digitaux. Cause : `CompanyAnalyzer` ne reçoit **que le
   nom de l'entreprise** (`company_analyzer.py:83`). Les requêtes remplissent le
   gabarit du prompt (effectifs, levées, SWOT, plan à 12 mois), pas le besoin.
   Conséquence : 5 itérations consommées, synthèse forcée, 75 s sur un run de
   175 s.
2. **La capture PDF échoue sur LinkedIn.** `content_fetcher.py:235` attend
   `wait_until="networkidle"`, état qu'une page à chargement continu n'atteint
   jamais : 30 s de délai, puis abandon. 36 s de run pour rien, `pdf_captured:
   false` alors que Chromium est installé.
3. **Le cache Anthropic ne se relit jamais.** `outreach` et `cover_letter` ont
   chacun **écrit** ~35 000 jetons de cache et **lu zéro**. Cause :
   `document_loader.py:111` place en tête des blocs système une instruction
   propre à chaque service, **avant** le point de césure du cache — le préfixe
   commun est donc rompu et chaque service paie sa propre écriture (1,25× le
   tarif d'entrée) au lieu d'une lecture (0,1×). Ces deux étapes pèsent 0,30 $
   sur les 0,39 $ du run.

## Utilisateur

Le propriétaire du projet, seul utilisateur, qui va dérouler un lot de 10 à 15
offres réelles et en tirer des décisions d'optimisation. Un lot mesuré sur un
pipeline défaillant produit des décisions fausses.

## Critères de succès

- [ ] Sur un run réel, les requêtes Brave mentionnent l'intitulé du poste ou son
      domaine — vérifiable dans `company_searches` de la ligne de run.
- [ ] `pdf_captured: true` sur une offre LinkedIn, avec `durations_s.pdf_capture`
      sous 15 s.
- [ ] Sur un run où la lettre **et** l'outreach sont générés, la seconde des deux
      étapes affiche `cache_read` ≈ 35 000 et `cache_create` 0 dans les lignes de
      `token_logger`.
- [ ] `run_cost_usd` en baisse d'au moins 15 % sur une offre comparable (0,39 $
      aujourd'hui), à configuration de modèles identique.
- [ ] Le contrat verbatim ne régresse pas : `key_points` et `keywords` restent au
      niveau du run du 2026-09-25 (100 % / 92 % d'exactitude). **C'est la seconde
      métrique** : la correction 3 déplace des blocs de prompt, donc elle peut
      changer la sortie du modèle, pas seulement son coût.
- [ ] `uv run pytest -q` vert et `ruff check` propre.

## Périmètre

**Dans le périmètre**

- Passer le contexte du poste (intitulé, lieu, URL de l'offre) à
  `CompanyAnalyzer.analyze()`, et le rendre visible dans la requête utilisateur.
- Remplacer la condition d'attente de la capture PDF, et produire le PDF même
  quand la navigation a expiré.
- Déplacer le point de césure du cache pour que le bloc de documents soit le
  préfixe commun des quatre services.

**Hors périmètre**

- **Alléger `COMPANY_PROMPT`.** Le gabarit réclame un rapport que 20 extraits de
  cinq lignes ne peuvent pas nourrir ; l'écart est comblé par le modèle. Vrai
  sujet, mais c'est un travail de prompt à décider sur les données du lot.
- **La borne `MAX_TOOL_ITERATIONS`.** Tant qu'on ne sait pas si la boucle sature
  encore *avec* le contexte du poste, y toucher serait régler un cadran à
  l'aveugle.
- **D9** (la porte de génération inerte) — le lot doit trancher.
- **Renommer `content_source`** (`plugin` est trompeur en mode CLI : il signifie
  « fourni en entrée »). Cosmétique, à faire quand on y retouchera.
- **Le bruit `RuntimeError: Event loop is closed`** en fin de run CLI : nettoyage
  de sous-processus Playwright, sans effet sur le résultat.

## Contraintes

- **Temps** : à faire avant les étapes 2 et 3 du protocole.
- **Technique** : la correction 3 touche l'assemblage des prompts, donc elle est
  la seule à pouvoir changer la qualité des sorties. Elle se vérifie sur le
  contrat verbatim, pas seulement sur le coût.
- **Mesure** : après ces corrections, les latences et coûts du run du 2026-09-25
  ne sont plus comparables. La ligne de ce run doit sortir du journal avant le
  lot.

## Risques

| Risque | Impact | Mitigation |
|---|---|---|
| La césure de cache change la sortie du modèle (instruction après les documents au lieu d'avant) | Qualité d'analyse dégradée sans qu'on le voie | Contrat verbatim et scores relevés avant/après sur la même offre ; c'est un critère de succès, pas un espoir |
| Le contexte du poste enrichit la requête mais n'améliore pas les requêtes | 5 itérations toujours saturées, travail pour rien | `company_searches` et `company_iterations` sont déjà dans la ligne de run : constat immédiat, décision ensuite sur le prompt |
| L'attente PDF plus permissive capture une page incomplète | PDF inutile, faux sentiment de succès | Ouvrir le PDF produit et le regarder — vérification humaine, une fois |
| La césure ne profite qu'à une partie des appels | Gain inférieur à l'attendu | Assumé et documenté : le cache Anthropic indexe le préfixe **outils puis système**, donc l'étape entreprise (qui a des outils) ne partagera jamais avec lettre et outreach (qui n'en ont pas) |

## Architecture

### Vue d'ensemble

Trois corrections indépendantes, dans trois fichiers différents, sans dépendance
entre elles. Aucune nouvelle brique, aucun nouveau réglage de configuration.

### Décisions

| Décision | Choix | Raison |
|---|---|---|
| Forme du contexte passé à `CompanyAnalyzer` | Paramètres nommés explicites (`job_title`, `job_location`, `offer_url`), pas de nouveau type | Trois champs, un seul appelant. Une dataclasse serait une abstraction pour usage unique |
| Attente de la capture PDF | `wait_until="load"` + court délai de stabilisation, **et** capture tentée même si la navigation expire | Une page à chargement continu n'atteint jamais `networkidle`. Le PDF d'une page rendue vaut mieux que pas de PDF |
| Position du point de césure du cache | Bloc documents **en premier** avec `cache_control`, instruction de service **après** | Le préfixe commun devient identique pour les quatre services. L'instruction reste lue par le modèle, seulement plus loin |
| Ordre dans `build_system_text` (providers non-Anthropic) | Même ordre que les blocs | Deux ordres différents selon le provider rendraient les comparaisons de prompt ininterprétables |

### Composants touchés

- **`app/services/company_analyzer.py`** — signature `analyze()` et construction du message utilisateur.
- **`app/pipeline.py`** — `_analyze_company()` transmet `analysis.jobSummary` et l'URL.
- **`app/services/content_fetcher.py`** — `capture_pdf()` : condition d'attente et tolérance au dépassement de délai.
- **`app/services/document_loader.py`** — `build_system_blocks()` et `build_system_text()` : ordre des blocs.
- **`tests/`** — `test_company_analyzer.py`, `test_pipeline.py`, `test_content_fetcher.py`, `test_document_loader.py`.
- **`docs/reference.md`** — surface de `CompanyAnalyzer`, note sur la césure du cache.

## Questions ouvertes

Aucune qui bloque. Une à trancher **après** le lot : si la boucle entreprise
sature encore avec le contexte du poste, faut-il alléger le gabarit du prompt ou
abaisser la borne d'itérations ? Les champs `company_iterations` et
`company_searches` du journal donneront la réponse.
