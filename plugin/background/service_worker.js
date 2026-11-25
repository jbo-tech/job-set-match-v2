/**
 * service_worker.js — background script du plugin.
 *
 * Rôle : recevoir une demande d'analyse depuis le popup, injecter extract.js
 * dans l'onglet actif, puis POST /analyze sur le backend local avec le token
 * d'auth stocké dans browser.storage.local.
 *
 * Pattern message-based : le popup envoie un message et attend la réponse ;
 * la logique HTTP vit ici, découplée de l'UI.
 */

const DEFAULT_BACKEND_URL = "http://127.0.0.1:8000";
const REQUEST_TIMEOUT_MS = 120_000;

// -----------------------------------------------------------------------------
// Utilitaires storage
// -----------------------------------------------------------------------------

async function getBackendUrl() {
  const { backendUrl } = await browser.storage.local.get("backendUrl");
  return (backendUrl || DEFAULT_BACKEND_URL).replace(/\/+$/, "");
}

async function getAuthToken() {
  // Le token est validé (ASCII uniquement) à la saisie dans le popup ; on le
  // relit tel quel, sans mutation silencieuse.
  const { authToken } = await browser.storage.local.get("authToken");
  return (authToken || "").trim();
}

// -----------------------------------------------------------------------------
// Extraction page active
// -----------------------------------------------------------------------------

async function extractActiveTab() {
  const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  if (!tab || !tab.id) {
    throw new Error("Onglet actif introuvable");
  }

  // Refus des pages internes / vides
  if (
    !tab.url ||
    tab.url.startsWith("about:") ||
    tab.url.startsWith("moz-extension:") ||
    tab.url.startsWith("chrome:")
  ) {
    throw new Error("URL non supportée");
  }

  // Onglet endormi : Firefox a libéré son processus de contenu, l'injection
  // échouerait avec un message illisible. Le geste qui débloque diffère selon
  // le cas, donc les deux messages diffèrent.
  if (tab.discarded === true) {
    throw new Error(
      "Onglet en veille (Firefox a libéré la page) — recharge l'onglet (F5) puis relance l'analyse"
    );
  }
  if (tab.status !== "complete") {
    throw new Error(
      "Page encore en chargement — attends la fin du chargement puis relance l'analyse"
    );
  }

  let results;
  try {
    results = await browser.scripting.executeScript({
      target: { tabId: tab.id },
      files: ["content/extract.js"],
    });
  } catch (err) {
    // La cause brute reste dans la console du background : elle est illisible
    // dans le popup, mais c'est elle qui sert au diagnostic d'un cas inconnu.
    console.warn("executeScript a échoué :", err);
    // L'URL est déjà affichée dans le popup : on ne la répète pas.
    throw new Error(
      "Injection dans l'onglet impossible (page protégée ou onglet inaccessible) — recharge l'onglet (F5) puis relance l'analyse"
    );
  }

  if (!results || !results[0] || results[0].result == null) {
    throw new Error("Extraction impossible (CSP ou page protégée)");
  }

  return results[0].result;
}

// -----------------------------------------------------------------------------
// Appel backend
// -----------------------------------------------------------------------------

async function postAnalyze(payload, token, refresh, forceGeneration) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  const baseUrl = await getBackendUrl();

  try {
    const response = await fetch(`${baseUrl}/analyze`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Auth-Token": token,
      },
      body: JSON.stringify({
        url: payload.url,
        title: payload.title,
        content: payload.content,
        page_html: payload.pageHtml,
        needs_fetch: payload.needsFetch,
        refresh,
        force_generation: forceGeneration,
      }),
      signal: controller.signal,
    });

    const data = await response.json().catch(() => ({
      status: "error",
      error: `HTTP ${response.status}`,
    }));

    if (!response.ok) {
      return {
        status: "error",
        error: data.error || `HTTP ${response.status}`,
      };
    }

    return data;
  } catch (err) {
    if (err.name === "AbortError") {
      return { status: "error", error: "Timeout (120s)" };
    }
    return { status: "error", error: String(err.message || err) };
  } finally {
    clearTimeout(timeout);
  }
}

// Génération des documents (lettre, message) pour une analyse déjà en vault.
// Même URL de base, même token et même gestion d'erreur que /analyze.
async function postGenerate(slug, token) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  const baseUrl = await getBackendUrl();

  try {
    const response = await fetch(`${baseUrl}/generate`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Auth-Token": token,
      },
      // Le serveur rejette toute autre clé que "slug".
      body: JSON.stringify({ slug }),
      signal: controller.signal,
    });

    const data = await response.json().catch(() => ({
      status: "error",
      error: `HTTP ${response.status}`,
    }));

    if (!response.ok) {
      // 401 : {"error": ...} ; 422 : corps de validation sans clé "error".
      return {
        status: "error",
        error: data.error || `HTTP ${response.status}`,
      };
    }

    return data;
  } catch (err) {
    if (err.name === "AbortError") {
      return { status: "error", error: "Timeout (120s)" };
    }
    return { status: "error", error: String(err.message || err) };
  } finally {
    clearTimeout(timeout);
  }
}

async function runGenerate(slug) {
  const token = await getAuthToken();
  if (!token) {
    return {
      status: "error",
      error: "AUTH_TOKEN manquant — ouvre le popup et configure-le",
    };
  }
  if (typeof slug !== "string" || !slug) {
    return { status: "error", error: "Slug manquant" };
  }
  return postGenerate(slug, token);
}

// -----------------------------------------------------------------------------
// Pipeline complet appelé par le popup
// -----------------------------------------------------------------------------

async function runAnalysis(refresh = false, forceGeneration = false) {
  const token = await getAuthToken();
  if (!token) {
    return {
      status: "error",
      error: "AUTH_TOKEN manquant — ouvre le popup et configure-le",
    };
  }

  try {
    const extracted = await extractActiveTab();
    return await postAnalyze(extracted, token, refresh, forceGeneration);
  } catch (err) {
    return { status: "error", error: String(err.message || err) };
  }
}

// -----------------------------------------------------------------------------
// Canal de messages popup ↔ background
// -----------------------------------------------------------------------------

browser.runtime.onMessage.addListener((message) => {
  if (message && message.type === "analyze") {
    return runAnalysis(Boolean(message.refresh), Boolean(message.forceGeneration));
  }
  if (message && message.type === "generate") {
    return runGenerate(message.slug);
  }
  return Promise.resolve({ status: "error", error: "Message inconnu" });
});
