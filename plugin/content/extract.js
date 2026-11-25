/**
 * extract.js — injecté via scripting.executeScript dans l'onglet actif.
 *
 * Extrait un contenu "propre" depuis la page courante pour envoi au backend.
 * Stratégie : retirer les balises bruyantes (script, style, nav, header,
 * footer, aside, form), puis prendre body.innerText. Si le résultat est
 * trop court (< 200 chars) on lève un flag needsFetch pour que le backend
 * tente un fetch HTTP direct.
 */

(function extractPageContent() {
  // Aligné sur AnalyzeRequest.content (max_length=50_000) côté backend : on
  // n'écarte pas du contenu que le serveur accepterait.
  const MAX_CHARS = 50000;
  const MIN_CHARS = 200;
  const NOISE_SELECTORS = [
    "script",
    "style",
    "noscript",
    "nav",
    "header",
    "footer",
    "aside",
    "form",
  ];

  // HTML de l'onglet pour rendre le PDF côté serveur depuis la page de
  // l'utilisateur (session ouverte, bandeaux cookies déjà fermés). On retire
  // script, noscript et iframe, et on ajoute <base href> pour que le CSS et
  // les images relatifs se résolvent. Au-delà de la limite backend (3_000_000),
  // on n'envoie rien : le backend retombe sur la capture par URL.
  const MAX_HTML_CHARS = 3000000;
  function buildPageHtml() {
    const clone = document.documentElement.cloneNode(true);
    for (const el of clone.querySelectorAll("script, noscript, iframe")) {
      el.remove();
    }
    const head = clone.querySelector("head");
    if (head) {
      const base = document.createElement("base");
      base.setAttribute("href", window.location.href);
      head.insertBefore(base, head.firstChild);
    }
    const html = clone.outerHTML;
    return html.length > MAX_HTML_CHARS ? null : html;
  }

  // On clone le body pour ne pas muter la page (autrement l'utilisateur verrait
  // les éléments supprimés).
  const bodyClone = document.body ? document.body.cloneNode(true) : null;
  if (!bodyClone) {
    return {
      title: document.title || "",
      url: window.location.href,
      content: "",
      needsFetch: true,
    };
  }

  for (const selector of NOISE_SELECTORS) {
    for (const el of bodyClone.querySelectorAll(selector)) {
      el.remove();
    }
  }

  // innerText préserve les retours à la ligne visuels, contrairement à
  // textContent qui écrase tout.
  let text = (bodyClone.innerText || "").trim();

  // Compression des blancs/lignes vides
  text = text
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0)
    .join("\n");

  // Troncature douce
  if (text.length > MAX_CHARS) {
    text = text.slice(0, MAX_CHARS);
  }

  return {
    title: document.title || "",
    url: window.location.href,
    content: text,
    needsFetch: text.length < MIN_CHARS,
    pageHtml: buildPageHtml(),
  };
})();
