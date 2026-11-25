/**
 * popup.js — UI du plugin.
 *
 * Gère :
 * - bouton "Analyser" → envoie un message au service worker
 * - affichage des états idle/loading/success/error
 * - formulaire de configuration du token (stocké dans storage.local)
 */

const analyzeBtn = document.getElementById("analyze-btn");
const reanalyzeBtn = document.getElementById("reanalyze-btn");
const generateBtn = document.getElementById("generate-btn");
const optRefresh = document.getElementById("opt-refresh");
const optForceGeneration = document.getElementById("opt-force-generation");
const statusBox = document.getElementById("status");
const statusMsg = statusBox.querySelector(".status-message");
const resultBox = document.getElementById("result");
const resultCompany = document.getElementById("result-company");
const resultPosition = document.getElementById("result-position");
const resultDecision = document.getElementById("result-decision");
const resultScore = document.getElementById("result-score");
const resultCost = document.getElementById("result-cost");
const resultVault = document.getElementById("result-vault");

const backendUrlInput = document.getElementById("backend-url");
const authTokenInput = document.getElementById("auth-token");
const saveSettingsBtn = document.getElementById("save-settings-btn");
const settingsStatus = document.getElementById("settings-status");

// -----------------------------------------------------------------------------
// Helpers UI
// -----------------------------------------------------------------------------

function setStatus(kind, message) {
  statusBox.className = `status ${kind}`;
  statusMsg.textContent = message;
}

function showResult(data) {
  resultCompany.textContent = data.company || "—";
  resultPosition.textContent = data.position || "—";
  resultDecision.textContent = data.decision ? "✅ Postuler" : "❌ Passer";
  resultScore.textContent = data.score_total ?? "—";
  resultCost.textContent =
    data.cost_usd != null ? `$${data.cost_usd.toFixed(4)}` : "—";
  resultVault.textContent = data.vault_path || "";
  resultBox.classList.remove("hidden");
}

function hideResult() {
  resultBox.classList.add("hidden");
}

function showReanalyze() {
  reanalyzeBtn.classList.remove("hidden");
}

function hideReanalyze() {
  reanalyzeBtn.classList.add("hidden");
}

// Slug de l'analyse affichée, utilisé par le bouton de génération.
let currentSlug = null;

function showGenerate() {
  generateBtn.disabled = false;
  generateBtn.classList.remove("hidden");
}

function hideGenerate() {
  generateBtn.classList.add("hidden");
}

// -----------------------------------------------------------------------------
// Analyse
// -----------------------------------------------------------------------------

// Envoie la demande d'analyse au background. Une seule reprise après 200 ms
// si l'envoi rejette (page d'événement arrêtée, pas encore réveillée). La
// reprise ne porte que sur l'envoi du message, donc avant tout POST : jamais
// de boucle, le pipeline backend n'est pas idempotent côté coût.
async function sendAnalyzeMessage(refresh, forceGeneration) {
  const message = { type: "analyze", refresh, forceGeneration };
  try {
    return await browser.runtime.sendMessage(message);
  } catch {
    await new Promise((resolve) => setTimeout(resolve, 200));
    return await browser.runtime.sendMessage(message);
  }
}

// `refresh=true` force la ré-analyse côté backend (bypass de l'anti-doublon) :
// case "Forcer la ré-analyse" ou bouton "Ré-analyser quand même". La case
// "Produire les documents même si NO-GO" est lue à chaque envoi.
async function handleAnalyze(refresh = false) {
  analyzeBtn.disabled = true;
  hideResult();
  hideReanalyze();
  hideGenerate();
  currentSlug = null;
  setStatus("loading", "Analyse en cours (peut prendre 30–60s)…");

  try {
    const response = await sendAnalyzeMessage(refresh, optForceGeneration.checked);

    if (!response) {
      setStatus("error", "Pas de réponse du service worker");
      return;
    }

    if (response.status === "success") {
      const documentsProduced =
        response.letter_generated === true ||
        response.outreach_generated === true;
      setStatus(
        "success",
        documentsProduced
          ? "Analyse terminée — documents produits."
          : "Analyse terminée — dossier créé."
      );
      showResult(response);
      // NO-GO sans document produit : on propose de les forcer.
      if (response.decision === false && !documentsProduced && response.slug) {
        currentSlug = response.slug;
        showGenerate();
      }
    } else if (response.status === "deduplicated") {
      setStatus("idle", "URL déjà analysée récemment (anti-doublon).");
      showReanalyze();
    } else if (response.status === "not_an_offer") {
      setStatus(
        "idle",
        `Cette page n'est pas une offre d'emploi. ${response.error || ""}`.trim()
      );
    } else {
      setStatus("error", response.error || "Erreur inconnue");
    }
  } catch (err) {
    // Seul l'envoi du message vers le background peut lever ici. La cause
    // brute va dans la console du popup : le message affiché dit quoi faire,
    // la console dit ce qui s'est passé.
    console.warn("sendMessage vers le background a échoué :", err);
    setStatus(
      "error",
      "Service de fond injoignable — recharge l'extension depuis about:debugging"
    );
  } finally {
    analyzeBtn.disabled = false;
  }
}

// -----------------------------------------------------------------------------
// Génération forcée (analyse NO-GO)
// -----------------------------------------------------------------------------

async function handleGenerate() {
  if (!currentSlug) return;
  generateBtn.disabled = true;
  setStatus("loading", "Génération en cours (peut prendre ~60s)…");

  try {
    const response = await browser.runtime.sendMessage({
      type: "generate",
      slug: currentSlug,
    });

    if (!response) {
      setStatus("error", "Pas de réponse du service worker");
      generateBtn.disabled = false;
      return;
    }

    if (response.status === "success") {
      const parts = [];
      if (response.letter_generated) parts.push("lettre");
      if (response.outreach_generated) parts.push("message d'approche");
      const what = parts.length ? parts.join(" + ") : "aucun document";
      const cost =
        response.cost_usd != null ? ` ($${response.cost_usd.toFixed(4)})` : "";
      setStatus("success", `Documents générés : ${what}${cost}.`);
      if (response.vault_path) resultVault.textContent = response.vault_path;
      hideGenerate();
    } else {
      // Message serveur affiché tel quel ; le bouton reste dispo pour réessayer.
      setStatus("error", response.error || "Erreur inconnue");
      generateBtn.disabled = false;
    }
  } catch (err) {
    setStatus("error", String(err.message || err));
    generateBtn.disabled = false;
  }
}

// -----------------------------------------------------------------------------
// Gestion du token
// -----------------------------------------------------------------------------

// Backend en loopback uniquement : seul 127.0.0.1 est couvert par
// host_permissions du manifest. Le port reste libre.
function isLoopbackUrl(url) {
  try {
    return new URL(url).hostname === "127.0.0.1";
  } catch {
    return false;
  }
}

async function loadSettings() {
  const { backendUrl, authToken } = await browser.storage.local.get([
    "backendUrl",
    "authToken",
  ]);
  if (backendUrl) backendUrlInput.value = backendUrl;
  if (authToken) authTokenInput.value = authToken;
  if (authToken || backendUrl) {
    settingsStatus.textContent = "Paramètres chargés.";
  }
}

async function saveSettings() {
  const token = authTokenInput.value.trim();
  const url = backendUrlInput.value.trim().replace(/\/+$/, "");
  if (!token) {
    settingsStatus.textContent = "Token vide.";
    settingsStatus.style.color = "#b00020";
    return;
  }
  // Les en-têtes HTTP sont ASCII : on rejette explicitement plutôt que de muter
  // le token silencieusement (ce qui ferait échouer l'auth sans message clair).
  if (/[^\x00-\x7F]/.test(token)) {
    settingsStatus.textContent = "Token invalide : caractères ASCII uniquement.";
    settingsStatus.style.color = "#b00020";
    return;
  }
  if (url && !isLoopbackUrl(url)) {
    settingsStatus.textContent =
      "URL invalide : backend local uniquement (127.0.0.1).";
    settingsStatus.style.color = "#b00020";
    return;
  }
  const data = { authToken: token };
  if (url) data.backendUrl = url;
  await browser.storage.local.set(data);
  settingsStatus.textContent = "Paramètres enregistrés ✓";
  settingsStatus.style.color = "#0a7a0a";
}

// -----------------------------------------------------------------------------
// Bootstrap
// -----------------------------------------------------------------------------

// Wrappers explicites : addEventListener passe l'objet Event en 1er argument,
// qui serait interprété comme `refresh` truthy si on branchait handleAnalyze nu.
analyzeBtn.addEventListener("click", () => handleAnalyze(optRefresh.checked));
reanalyzeBtn.addEventListener("click", () => handleAnalyze(true));
generateBtn.addEventListener("click", handleGenerate);
saveSettingsBtn.addEventListener("click", saveSettings);
loadSettings();
