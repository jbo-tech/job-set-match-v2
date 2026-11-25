"""ContentFetcher — fallback contenu (httpx + bs4) et capture PDF (Playwright).

Deux services indépendants regroupés dans une même classe car ils partagent
le même besoin (récupérer une URL) avec des sorties différentes :
- `fetch_clean_text()` : texte propre, fallback si le contenu du plugin est
  trop court (< 200 chars). HTTP simple, n'a pas accès aux pages authentifiées.
- `capture_pdf()` : PDF de la page complète via Playwright (Chromium headless).
  Pas d'accès aux sessions Firefox → pages authentifiées rendront la version
  publique ou la page de login.

Note : on appelle directement les libs Python plutôt que des serveurs MCP
externes — équivalent fonctionnel, complexité opérationnelle moindre.
"""

import asyncio
import ipaddress
import logging
import os
import socket
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

# User-Agent neutre — certains sites bloquent l'UA Python par défaut
DEFAULT_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

# Nombre maximum de redirections suivies avant abandon (chaque saut est revalidé).
MAX_REDIRECTS = 5

# Délai de stabilisation (ms) après l'événement "load" pour capture_pdf : laisse
# le contenu paresseux (lazy-loading, apparitions animées) s'afficher avant la
# capture. "load" est atteint bien avant "networkidle", qu'une page à
# chargement continu (sondages, télémétrie) n'atteint jamais.
PDF_STABILIZATION_DELAY_MS = 1500


# --- Validation SSRF -----------------------------------------------------------


async def _validate_url(url: str) -> None:
    """Vérifie qu'une URL cible un hôte public (anti-SSRF).

    Lève ValueError si le scheme n'est pas http/https ou si l'hôte
    résout vers une adresse privée/réservée.

    Limite connue (DNS rebinding) : la validation porte sur la résolution DNS
    au moment de l'appel ; httpx/Playwright re-résolvent l'hôte au moment de la
    connexion. Un domaine qui répond une IP publique ici puis une IP privée à
    la connexion n'est donc pas couvert. Accepté pour cet outil personnel
    (backend localhost, surface d'attaque limitée). Fermer ce trou imposerait
    de forcer la connexion sur l'IP validée (transport httpx custom).
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Scheme interdit : {parsed.scheme}")

    hostname = parsed.hostname
    if not hostname:
        raise ValueError("URL sans hostname")

    loop = asyncio.get_running_loop()
    try:
        infos = await loop.run_in_executor(
            None, lambda: socket.getaddrinfo(hostname, parsed.port or 80)
        )
    except socket.gaierror as e:
        raise ValueError(f"Résolution DNS impossible : {hostname}") from e

    for family, _type, _proto, _canonname, sockaddr in infos:
        addr = ipaddress.ip_address(sockaddr[0])
        if addr.is_private or addr.is_loopback or addr.is_reserved or addr.is_link_local:
            raise ValueError(
                f"Adresse interdite : {hostname} résout vers {addr}"
            )


async def _guard_route(route) -> None:
    """Intercepteur Playwright : revalide chaque navigation (anti-SSRF).

    Playwright suit les redirections HTTP et les navigations JS en interne,
    après l'unique validation amont du `goto`. On rejoue donc la validation sur
    chaque requête de navigation et on avorte celles qui ciblent un hôte
    interne, avant que la connexion ne parte. Les sous-ressources (images, CSS)
    ne sont pas revalidées pour ne pas multiplier les résolutions DNS.
    """
    request = route.request
    if request.is_navigation_request():
        try:
            await _validate_url(request.url)
        except ValueError as e:
            logger.warning(
                "capture_pdf navigation bloquée (SSRF) : %s — %s", request.url, e
            )
            await route.abort()
            return
    await route.continue_()


# Types de ressources inutiles pour un PDF (flux, médias) : avortés sans validation.
_PDF_BLOCKED_RESOURCE_TYPES = frozenset({"media", "websocket", "eventsource"})

# Options d'impression du chemin HTML (mêmes réglages que la capture par URL).
_PDF_OPTIONS = {
    "format": "A4",
    "print_background": True,
    "margin": {"top": "1cm", "bottom": "1cm", "left": "1cm", "right": "1cm"},
}


def _make_html_guard():
    """Crée l'intercepteur du chemin HTML (une instance par capture).

    Le HTML vient d'une page tierce : chaque requête qu'il déclenche (CSS,
    images, polices, pas seulement les navigations) est contrôlable par un
    attaquant. On valide donc TOUTES les requêtes avec `_validate_url` et on
    avorte celles qui visent un hôte interne ou un scheme non http(s). Le
    verdict est mémorisé par hôte pour la durée de la capture, afin de limiter
    les résolutions DNS.
    """
    verdicts: dict[str, str | None] = {}  # hôte -> motif de blocage (None = autorisé)

    async def guard(route) -> None:
        request = route.request
        if request.resource_type in _PDF_BLOCKED_RESOURCE_TYPES:
            await route.abort()
            return
        host = urlparse(request.url).hostname or request.url
        if host not in verdicts:
            try:
                await _validate_url(request.url)
                verdicts[host] = None
            except ValueError as e:
                verdicts[host] = str(e)
        if verdicts[host] is not None:
            logger.warning(
                "capture_pdf (HTML) requête bloquée (SSRF) : %s — %s",
                request.url,
                verdicts[host],
            )
            await route.abort()
            return
        await route.continue_()

    return guard


class ContentFetcher:
    """Fallback de récupération de contenu (texte + PDF)."""

    def __init__(
        self,
        fetch_timeout: float = 15.0,
        pdf_timeout: float = 30.0,
    ) -> None:
        self.fetch_timeout = fetch_timeout
        self.pdf_timeout = pdf_timeout
        self._playwright = None
        self._browser = None

    # ----------------------------------------------------------- browser lazy

    async def _get_browser(self):
        """Retourne une instance Chromium persistante (lazy-init + crash recovery)."""
        from playwright.async_api import async_playwright

        if self._browser is not None and self._browser.is_connected():
            return self._browser

        if self._playwright is None:
            self._playwright = await async_playwright().start()

        executable_path = os.getenv("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH")
        launch_kwargs: dict = {"headless": True}
        if executable_path:
            launch_kwargs["executable_path"] = executable_path
        self._browser = await self._playwright.chromium.launch(**launch_kwargs)
        return self._browser

    async def close(self) -> None:
        """Libère les ressources Playwright (appelé au shutdown)."""
        if self._browser is not None:
            try:
                await self._browser.close()
            except Exception:
                pass
            self._browser = None
        if self._playwright is not None:
            try:
                await self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

    # ------------------------------------------------------------------ texte

    async def fetch_clean_text(self, url: str) -> str | None:
        """Récupère le texte propre d'une URL publique.

        Retourne None en cas d'échec (timeout, HTTP error, parsing, SSRF).
        Le pipeline doit alors continuer avec le contenu original du plugin.

        Les redirections sont suivies manuellement (follow_redirects=False) afin
        de revalider chaque saut : une URL publique qui redirige vers une IP
        interne (vecteur SSRF classique) est ainsi bloquée avant la connexion.
        """
        try:
            async with httpx.AsyncClient(
                timeout=self.fetch_timeout,
                follow_redirects=False,
                headers={"User-Agent": DEFAULT_UA},
            ) as client:
                current_url = url
                # +1 : la requête initiale plus MAX_REDIRECTS sauts.
                for _ in range(MAX_REDIRECTS + 1):
                    try:
                        await _validate_url(current_url)
                    except ValueError as e:
                        logger.warning(
                            "fetch_clean_text bloquée (SSRF) : %s — %s", current_url, e
                        )
                        return None

                    response = await client.get(current_url)
                    if response.is_redirect:
                        location = response.headers.get("location")
                        if not location:
                            logger.warning(
                                "fetch_clean_text : redirection sans Location sur %s",
                                current_url,
                            )
                            return None
                        # Résolution des Location relatives en URL absolue.
                        current_url = str(httpx.URL(current_url).join(location))
                        continue

                    response.raise_for_status()
                    return _extract_main_text(response.text)

                logger.warning(
                    "fetch_clean_text : trop de redirections (>%d) sur %s",
                    MAX_REDIRECTS,
                    url,
                )
                return None
        except (httpx.HTTPError, httpx.TimeoutException) as e:
            logger.warning("fetch_clean_text échec sur %s : %s", url, e)
            return None

    # -------------------------------------------------------------------- pdf

    async def _render_pdf_from_html(self, url: str, html: str) -> bytes | None:
        """Rend le HTML de l'onglet de l'utilisateur en PDF, sans jamais ouvrir `url`.

        JavaScript est désactivé (le HTML est déjà celui du DOM rendu) et toute
        requête est validée par `_make_html_guard`. En cas d'échec, retourne
        None : retomber sur la capture par URL reproduirait le défaut visé
        (page vide, mur de connexion, bandeaux cookies).
        """
        try:
            from playwright.async_api import (
                Error as PlaywrightError,
                TimeoutError as PlaywrightTimeoutError,
            )
        except ImportError:
            logger.warning("Playwright non installé — capture PDF désactivée")
            return None

        try:
            browser = await self._get_browser()
            context = await browser.new_context(
                user_agent=DEFAULT_UA, java_script_enabled=False
            )
            await context.route("**/*", _make_html_guard())
            try:
                page = await context.new_page()
                await page.set_content(
                    html, wait_until="load", timeout=self.pdf_timeout * 1000
                )
                await page.wait_for_timeout(PDF_STABILIZATION_DELAY_MS)
                return await page.pdf(**_PDF_OPTIONS)
            finally:
                await context.close()
        except (PlaywrightTimeoutError, PlaywrightError) as e:
            logger.warning("capture_pdf (HTML) échec pour %s : %s", url, e)
            return None
        except Exception as e:  # pragma: no cover - filet de sécurité
            logger.warning("capture_pdf (HTML) erreur inattendue pour %s : %s", url, e)
            return None

    async def capture_pdf(self, url: str, html: str | None = None) -> bytes | None:
        """Capture la page complète en PDF via Playwright (Chromium headless).

        Avec `html` (DOM de l'onglet, envoyé par le plugin), le PDF est rendu
        depuis ce HTML sans requête sur `url`. Sans `html` (CLI, ancien
        plugin), la page est rouverte côté serveur.

        Retourne None si Playwright n'est pas installé, en cas de timeout,
        SSRF ou d'échec navigation. Le pipeline continue sans capture.

        Prérequis : `uv run playwright install chromium`
        """
        if html is not None:
            return await self._render_pdf_from_html(url, html)

        try:
            await _validate_url(url)
        except ValueError as e:
            logger.warning("capture_pdf bloquée (SSRF) : %s — %s", url, e)
            return None

        try:
            from playwright.async_api import (
                Error as PlaywrightError,
                TimeoutError as PlaywrightTimeoutError,
            )
        except ImportError:
            logger.warning("Playwright non installé — capture PDF désactivée")
            return None

        try:
            browser = await self._get_browser()
            context = await browser.new_context(user_agent=DEFAULT_UA)
            # Revalide chaque navigation (redirections HTTP/JS) — cf. _guard_route.
            await context.route("**/*", _guard_route)
            try:
                page = await context.new_page()
                try:
                    await page.goto(
                        url,
                        wait_until="load",
                        timeout=self.pdf_timeout * 1000,
                    )
                except PlaywrightTimeoutError as e:
                    # Page à chargement continu (sondages, télémétrie) :
                    # "load" met normalement moins de temps que le délai imparti,
                    # mais si même "load" expire, la page est probablement assez
                    # rendue pour produire un PDF utile — on capture quand même.
                    logger.warning(
                        "capture_pdf : navigation expirée sur %s, capture tentée "
                        "malgré tout : %s",
                        url,
                        e,
                    )
                else:
                    # Laisse le temps au contenu paresseux de s'afficher.
                    await page.wait_for_timeout(PDF_STABILIZATION_DELAY_MS)
                return await page.pdf(
                    format="A4",
                    print_background=True,
                    margin={
                        "top": "1cm",
                        "bottom": "1cm",
                        "left": "1cm",
                        "right": "1cm",
                    },
                )
            finally:
                await context.close()
        except (PlaywrightTimeoutError, PlaywrightError) as e:
            logger.warning("capture_pdf échec sur %s : %s", url, e)
            return None
        except Exception as e:  # pragma: no cover - filet de sécurité
            logger.warning("capture_pdf erreur inattendue sur %s : %s", url, e)
            return None


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------


_NOISE_TAGS = (
    "script", "style", "noscript", "nav", "header", "footer",
    "aside", "form", "dialog", "template",
)


def _extract_main_text(html: str) -> str | None:
    """Extrait le texte significatif d'une page HTML.

    Stratégie simple : retire les balises bruyantes (nav, footer, scripts...)
    puis prend `body.get_text()` avec séparateurs lisibles.
    """
    try:
        soup = BeautifulSoup(html, "html.parser")
    except Exception as e:  # pragma: no cover
        logger.warning("Parsing HTML échec : %s", e)
        return None

    for tag in soup(_NOISE_TAGS):
        tag.decompose()

    target = soup.body or soup
    text = target.get_text(separator="\n", strip=True)

    lines = [line for line in text.splitlines() if line.strip()]
    cleaned = "\n".join(lines)

    if len(cleaned) < 100:
        logger.warning("fetch_clean_text : texte extrait trop court (%d chars)", len(cleaned))
        return None

    return cleaned
