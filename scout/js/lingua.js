// Lingua dell’interfaccia: scelta al primo avvio, conservata nel browser, cambiabile in Impostazioni.
// Il testo italiano scritto nel codice è anche la chiave della traduzione.
import EN from "./en.js";

const CHIAVE = "scout-lingua";
// Fuori dal browser, o con la memoria bloccata, la lingua resta l’italiano.
const memoria = () => { try { return globalThis.localStorage ?? null; } catch { return null; } };

// Vale per questa pagina anche se il browser rifiuta di salvarla.
let inUso = "";
const valida = (v) => (v === "en" || v === "it" ? v : "");
const salva = (v) => { inUso = v; try { memoria()?.setItem(CHIAVE, v); } catch { /* resta per questa pagina */ } };

/** Lingua scelta, oppure vuoto se la pagina non l’ha ancora chiesta o il valore salvato non vale. */
export const scelta = () => { if (inUso) return inUso; try { return valida(memoria()?.getItem(CHIAVE)); } catch { return ""; } };
export const lingua = () => (scelta() === "en" ? "en" : "it");
/** Per date, nomi di paesi e confronti: «en-GB» oppure «it». */
export const locale = () => (lingua() === "en" ? "en-GB" : "it");

/** Il testo nella lingua scelta, con i valori al posto di {nome}. */
export function t(testo, valori = {}) {
  // Solo voci proprie del catalogo: «constructor» non è una traduzione.
  const modello = lingua() === "en" && Object.hasOwn(EN, testo) ? EN[testo] : testo;
  return modello.replace(/\{(\w+)\}/g, (tutto, k) => (k in valori ? String(valori[k]) : tutto));
}

/** Testi fissi della pagina: elementi con data-t, attributi elencati in data-t-attr. */
export function traduciPagina(radice = document) {
  document.documentElement.lang = lingua();
  for (const el of radice.querySelectorAll("[data-t]")) el.textContent = t(el.dataset.t || el.textContent.trim());
  for (const el of radice.querySelectorAll("[data-t-attr]")) {
    for (const nome of el.dataset.tAttr.split(" ")) el.setAttribute(nome, t(el.getAttribute(nome)));
  }
}

/** Salva la lingua e ricarica: ogni testo della pagina riparte nella lingua nuova. */
export function cambiaLingua(nuova) {
  salva(nuova === "en" ? "en" : "it");
  location.reload();
}

/** Selettore per la pagina Impostazioni. */
export const sceltaLingua = () => `<label>${t("Lingua")}<select id="lingua">${[["it", "Italiano"], ["en", "English"]]
  .map(([k, nome]) => `<option value="${k}" lang="${k}" ${k === lingua() ? "selected" : ""}>${nome}</option>`).join("")}</select></label>`;

/** Al primo avvio chiede la lingua, proponendo quella del browser. Risolve quando è scelta. */
export function chiediLingua() {
  if (scelta()) return Promise.resolve();
  const proposta = (navigator.language ?? "").toLowerCase().startsWith("it") ? "it" : "en";
  const finestra = document.createElement("dialog");
  finestra.className = "lingua";
  finestra.setAttribute("aria-labelledby", "lingua-titolo");
  const voci = [["it", "Italiano", "Usa Scout in italiano"], ["en", "English", "Use Scout in English"]];
  if (proposta === "en") voci.reverse();
  finestra.innerHTML = `<h2 id="lingua-titolo">Scegli la lingua · Choose your language</h2>
<p>Puoi cambiarla in seguito da Impostazioni. · You can change it later in Settings.</p>
<div>${voci.map(([k, nome, nota]) => `<button type="button" class="${k === proposta ? "primary" : "second"}" data-lingua="${k}" lang="${k}"><b>${nome}</b><small>${nota}</small></button>`).join("")}</div>`;
  document.body.append(finestra);
  return new Promise((fatto) => {
    // Senza scelta esplicita, Esc vale la lingua proposta.
    const scegli = (k) => { salva(k); finestra.close(); finestra.remove(); fatto(); };
    finestra.addEventListener("cancel", (e) => { e.preventDefault(); scegli(proposta); });
    finestra.addEventListener("click", (e) => { const b = e.target.closest("[data-lingua]"); if (b) scegli(b.dataset.lingua); });
    finestra.showModal();
    finestra.querySelector(".primary").focus();
  });
}

// Un cambio di lingua in un’altra scheda vale anche qui: si ricarica invece di restare a metà.
// Non se la scheda ha un messaggio a metà: si aggiorna al prossimo caricamento.
globalThis.addEventListener?.("storage", (e) => {
  if (e.key === CHIAVE && !globalThis.document?.querySelector("#msg")?.value) location.reload();
});
