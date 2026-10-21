"""Journal de run — une ligne JSONL par analyse.

Pourquoi : `token_logger` mesure déjà le **coût** par opération, mais aucune
**durée** n'est mesurée nulle part. « Le pipeline est lent » ne se diagnostique
donc pas : on ignore si le temps part dans l'analyse LLM, la boucle tool-use de
CompanyAnalyzer (jusqu'à 5 itérations + appels Brave), ou le lancement de
Playwright. Un chronomètre par étape est la condition pour poser la question.

Le fichier reste local (à côté de `jobsetmatch.log`) : les runs contiennent des
URLs d'offres et des scores, aucune raison de les envoyer ailleurs. Une ligne
JSON par run s'agrège ensuite avec `scripts/runs_report.py`.
"""

import json
import logging
import os
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_RUN_LOG = Path(__file__).resolve().parent.parent.parent / "runs.jsonl"

# Étiquetage optionnel d'un lot de mesure (baseline.md) : le seul mécanisme
# est l'environnement du serveur déjà lancé, pas de flag CLI ni de champ API
# — le plugin comme le CLI passent tous deux par ce même serveur.
ENV_LOT = "JSM_RUN_LOT"
ENV_CASE = "JSM_RUN_CASE"


class RunRecorder:
    """Collecte les mesures d'un run et écrit une ligne JSONL à la fin.

    Instancié une fois par `Pipeline.run()` : l'instance de Pipeline est
    partagée entre les requêtes, les mesures ne le sont pas.
    """

    def __init__(self, url: str, *, path: Path | None = None) -> None:
        self.path = path or DEFAULT_RUN_LOG
        self._started = time.perf_counter()
        self._fields: dict[str, Any] = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "url": url,
        }
        self._durations: dict[str, float] = {}

    def set(self, **fields: Any) -> None:
        """Ajoute des champs au run courant."""
        self._fields.update(fields)

    @contextmanager
    def stage(self, name: str):
        """Chronomètre une étape. La durée est enregistrée même en cas d'erreur."""
        start = time.perf_counter()
        try:
            yield
        finally:
            self._durations[name] = round(time.perf_counter() - start, 3)

    async def timed(self, name: str, coro):
        """Variante pour une coroutine lancée dans un `asyncio.gather`."""
        with self.stage(name):
            return await coro

    def write(self) -> None:
        """Écrit la ligne JSONL. Ne doit jamais faire échouer un run."""
        self._durations["total"] = round(time.perf_counter() - self._started, 3)
        record = {**self._fields, "durations_s": self._durations}
        # Étiquetage lot/case lu au moment d'écrire la ligne (pas à la
        # construction du recorder) : c'est l'environnement du serveur au
        # moment du run qui fait foi. Absent → champ absent (pas de `null`).
        lot = os.environ.get(ENV_LOT)
        if lot:
            record["lot"] = lot
        case = os.environ.get(ENV_CASE)
        if case:
            record["case"] = case
        try:
            with self.path.open("a", encoding="utf-8") as f:
                # `default=str` : un champ non sérialisable (Path, date, modèle
                # pydantic) dégrade la valeur en texte au lieu de lever.
                f.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        except Exception as e:
            # Le journal est une mesure, pas une étape du pipeline : quoi qu'il
            # arrive ici, le run (déjà écrit dans le vault) ne doit pas échouer.
            logger.warning("Écriture runs.jsonl impossible : %s", e)
