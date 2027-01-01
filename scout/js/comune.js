// Elementi condivisi: icone, testo sicuro, chiamate al server, avvisi, pannello laterale, orb.
import { MODE_FRAMES, paintFrame, resolvePreset } from "/scout/vendor/thinking-orbs/engine.es.js";
import { lingua, t } from "./lingua.js";

export const $ = (s) => document.querySelector(s);
export const $$ = (s) => [...document.querySelectorAll(s)];

const forme = {
  history: "M3 11a9 9 0 1 1 2 7M3 4v7h7M12 7v5l3 2", stack: "M2 7l10-5 10 5-10 5Z M2 12l10 5 10-5M2 17l10 5 10-5",
  plus: "M5 12h14M12 5v14", up: "M12 20V4m-7 7 7-7 7 7",
  clip: "M20 11l-9 9a6 6 0 0 1-8-8L13 2a4 4 0 0 1 6 6L9 18a2.1 2.1 0 0 1-3-3l9-9",
  camera: "M4 7h4l2-3h4l2 3h4v13H4ZM16 13a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5", search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0ZM15 15l6 6",
  close: "M6 6l12 12M6 18 18 6", right: "M9 5l7 7-7 7", left: "M15 5l-7 7 7 7",
  check: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM7.5 12l3 3 6-6", clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l3 2",
  half: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM7.5 12h9", ext: "M13 3h8v8M21 3 10 14M10 5H4v15h15v-6",
  list: "M8 6h13M8 12h13M8 18h13M3 6h.1M3 12h.1M3 18h.1", exit: "M14 4h6v16h-6M3 12h12m-4-4 4 4-4 4",
  gear: "M4 7h9m5 0h2M4 17h2m5 0h9M18 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0ZM11 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Z",
};
export const icona = (k) => `<i aria-hidden="true"><svg viewBox="0 0 24 24"><path d="${forme[k]}"/></svg></i>`;
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
/** Testo del server pronto per la pagina: neutralizzato e con l’apostrofo tipografico. */
export const frase = (s) => esc(String(s ?? "").replace(/(?<=\p{L})'(?=\p{L})/gu, "’"));
/** Solo indirizzi web: uno schema diverso non diventa mai un collegamento. */
export const link = (url, testo) => (/^https?:\/\//.test(url)
  ? `<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${testo}${icona("ext")}</a>` : testo);

export class ErroreServer extends Error {
  constructor(messaggio, codice) { super(messaggio); this.codice = codice; }
}

let aperta = "";
/** Account per cui la pagina è aperta: il server rifiuta se nel frattempo è cambiato in un’altra scheda. */
export const apertaPer = (utente) => { aperta = utente; };

export async function chiama(percorso, corpo, { metodo, segnale } = {}) {
  const modulo = corpo instanceof FormData;
  const r = await fetch(`/scout/api/${percorso}`, {
    method: metodo ?? (corpo === undefined ? "GET" : "POST"), signal: segnale,
    headers: { "X-Lingua": lingua(), ...(aperta && { "X-Scout-Utente": aperta }), ...(corpo !== undefined && !modulo && { "Content-Type": "application/json" }) },
    body: corpo === undefined || modulo ? corpo : JSON.stringify(corpo),
  }).catch((e) => {
    if (["AbortError", "TimeoutError"].includes(e.name)) throw e;
    throw new ErroreServer(t("Connessione assente. Controlla la rete e riprova."), 0);
  });
  if (r.ok) return r;
  const dato = await r.json().catch(() => ({}));
  const generico = r.status === 504 ? t("La ricerca ha superato il tempo massimo. Restringi i criteri e riprova.")
    : t("Il servizio non ha risposto. Riprova tra poco.");
  if (r.status === 401) document.dispatchEvent(new Event("sessione-scaduta"));
  throw new ErroreServer(dato.errore ?? generico, r.status);
}
export const json = async (...dati) => (await chiama(...dati)).json();

let timer;
export function avvisa(testo) {
  $("#toast").innerHTML = frase(testo);
  $("#toast").hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => { $("#toast").hidden = true; }, 6000);
}

export function apriPannello(titolo, html) {
  $("#dtitle").textContent = titolo;
  $("#detail").innerHTML = html;
  if (!$("#drawer").open) $("#drawer").showModal();
  $("#drawer").scrollTop = 0;
}
export const chiudiPannello = () => $("#drawer").close();

/** Orb di attività, 20 o 64 pixel: le altre misure mancano nella libreria. Con movimento ridotto resta un fotogramma fermo. */
export function orb(stato = "searching", lato = 20) {
  const tela = document.createElement("canvas");
  const scala = Math.min(2, window.devicePixelRatio || 1);
  tela.width = tela.height = lato * scala;
  tela.style.width = tela.style.height = `${lato}px`;
  tela.setAttribute("aria-hidden", "true");
  const ctx = tela.getContext("2d");
  const { mode, speed, opts } = resolvePreset(stato, lato);
  const fermo = matchMedia("(prefers-reduced-motion: reduce)");
  const disegna = (t) => {
    ctx.setTransform(scala, 0, 0, scala, 0, 0);
    ctx.clearRect(0, 0, lato, lato);
    paintFrame(ctx, MODE_FRAMES[mode](lato, t * speed, opts), true, { r: 8, g: 111, b: 98 });
  };
  let visto = false;
  const passo = (ora) => {
    if (visto && !tela.isConnected) return;
    visto ||= tela.isConnected;
    disegna(fermo.matches ? 0.6 : ora / 1000);
    if (!fermo.matches) requestAnimationFrame(passo);
  };
  requestAnimationFrame(passo);
  return tela;
}
