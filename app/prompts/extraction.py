"""EXTRACTION_PROMPT — garde « est-ce une offre d'emploi ? » avant l'analyse.

Appel court, sans documents personnels : il décide si le run continue.
"""

EXTRACTION_PROMPT = """
Tu reçois le début du contenu d'une page web et son URL. Détermine si cette page est une offre d'emploi (un poste précis proposé par une organisation). Un article de blog, une page d'accueil, une liste d'offres, une page entreprise ou un article de presse ne sont PAS une offre.

Réponds uniquement par un objet JSON, sans texte autour, avec exactement ces clés :

{
  "est_une_offre": true ou false,
  "raison": "une phrase en français qui justifie la réponse",
  "entreprise": "nom de l'entreprise qui recrute, ou null",
  "poste": "intitulé du poste, ou null",
  "localisation": "lieu du poste, ou null"
}

Si la page n'est pas une offre, mets null aux trois derniers champs. N'invente jamais une valeur absente de la page.
""".strip()
