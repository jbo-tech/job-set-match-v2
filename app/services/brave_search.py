"""Helper Brave Search — appel REST direct à l'API.

Utilisé comme implémentation du tool `brave_search` exposé à Claude par
CompanyAnalyzer (boucle tool_use).
"""

import asyncio
import logging
import time

import httpx

logger = logging.getLogger(__name__)

BRAVE_ENDPOINT = "https://api.search.brave.com/res/v1/web/search"

# Le plan gratuit Brave Search accepte ~1 requête/seconde ; marge de 10 %
# pour absorber la gigue d'ordonnancement asyncio.
MIN_INTERVAL_S = 1.1

_rate_limit_lock = asyncio.Lock()
_last_call_monotonic: float | None = None


class BraveSearchError(RuntimeError):
    """Erreur d'appel à l'API Brave Search."""


async def _wait_for_rate_limit() -> None:
    """Espace les émissions d'appels d'au moins MIN_INTERVAL_S.

    Sérialise le départ des requêtes (pas leur durée) : on prend le verrou,
    on attend si besoin, on marque l'horodatage, on relâche le verrou, puis
    l'appelant effectue l'appel HTTP hors du verrou.
    """
    global _last_call_monotonic
    async with _rate_limit_lock:
        now = time.monotonic()
        if _last_call_monotonic is not None:
            elapsed = now - _last_call_monotonic
            remaining = MIN_INTERVAL_S - elapsed
            if remaining > 0:
                await asyncio.sleep(remaining)
                now = time.monotonic()
        _last_call_monotonic = now


async def brave_web_search(
    query: str,
    api_key: str,
    *,
    count: int = 5,
    timeout: float = 10.0,
) -> str:
    """Effectue une recherche web Brave et retourne les résultats formatés.

    Format de retour : texte plain avec une entrée par ligne :
        - Titre — Description (URL)
    Conçu pour être directement passé à Claude comme `tool_result`.
    """
    if not api_key:
        raise BraveSearchError("BRAVE_API_KEY non configurée")

    await _wait_for_rate_limit()

    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(
                BRAVE_ENDPOINT,
                headers={
                    "Accept": "application/json",
                    "X-Subscription-Token": api_key,
                },
                params={"q": query, "count": count, "safesearch": "off"},
            )
            response.raise_for_status()
            data = response.json()
    except (httpx.HTTPError, httpx.TimeoutException) as e:
        logger.warning("Brave Search échec sur '%s' : %s", query, e)
        raise BraveSearchError(f"Brave Search HTTP error : {e}") from e

    results = data.get("web", {}).get("results", [])
    if not results:
        return "(aucun résultat)"

    lines = []
    for r in results[:count]:
        title = r.get("title", "").strip()
        desc = r.get("description", "").strip()
        url = r.get("url", "").strip()
        lines.append(f"- {title} — {desc} ({url})")
    return "\n".join(lines)
