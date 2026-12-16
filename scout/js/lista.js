// Lista di imprese: filtri, tabella, scheda.
import { $, $$, apriPannello, esc, frase, icona, json, link } from "./comune.js";
import { indirizzoLeggibile, nomeDominio } from "./dominio.js";
import { visibili } from "./filtri.js";
import { aggiornaMappa, alternaMappa } from "./mappa.js";
import { lingua, locale, t } from "./lingua.js";

export { visibili };

const PER_PAGINA = 25;
const STATI = { verificata: ["check", "Verificata"], parziale: ["half", "Parziale"], non_verificata: ["clock", "Non verificata"] };
// Letti all’uso: al primo avvio la lingua si sceglie dopo il caricamento dei moduli.
const mesi = () => (lingua() === "en" ? "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec" : "gen feb mar apr mag giu lug ago set ott nov dic").split(" ");
const regioni = () => new Intl.DisplayNames([locale()], { type: "region" });
let pagina = 0;
let stato = "";
let corrente = { righe: [], criteri: {}, messaggi: [] };

export const paese = (codice) => (codice ? regioni().of(codice) : "");
const mese = (m) => `${mesi()[(m % 100) - 1]} ${Math.floor(m / 100)}`;

/** Righe che rispettano i criteri scelti in conversazione. */
/** Ciò che l’utente vede ora, compresi scheda di stato e ricerca nella tabella. */
export function inTabella() {
  const q = $("#search").value.toLocaleLowerCase(locale()).trim();
  return visibili(corrente).filter((r) => (!stato || r.stato === stato)
    && [r.nome, r.citta, r.cap, r.numero, r.piva, r.email, r.sito, indirizzoLeggibile(r.sito)].join(" ").toLocaleLowerCase(locale()).includes(q));
}

export function titolo(c) {
  const chi = { buyer: t("Potenziali clienti"), supplier: t("Potenziali fornitori") }[c.ruolo] ?? t("Imprese");
  // Il prodotto in elenco ha il suo nome inglese nel catalogo; quello libero resta come è scritto.
  const cosa = c.prodotto ? t(c.prodotto) : c.termine;
  return [cosa ? `${chi} · ${cosa}` : chi,
    [c.luogo, paese(c.paese)].filter(Boolean).join(", ")].filter(Boolean).join(" · ");
}

const etichetta = (s) => `<span class="status ${s}">${icona(STATI[s][0])}${t(STATI[s][1])}</span>`;

function criteri(c) {
  const fissi = [c.hs && `HS ${c.hs}`, c.nace && `NACE ${c.nace}`, c.termine && `${t("Nome")} · ${c.termine}`, c.cf && `CF ${c.cf}`,
    c.da_mese && `${mese(c.da_mese)} – ${mese(c.a_mese)}`].filter(Boolean);
  const filtri = { ricorrenti: t("Ogni mese"), con_sito: t("Con sito"), con_contatti: t("Con contatti"), solo_verificate: t("Solo verificate"), scartate: t("Con le scartate") };
  const attivi = Object.entries(filtri).filter(([k]) => c[k]);
  if (c.cap) attivi.push(["cap", t("CAP {cap}", { cap: c.cap })]);
  if (c.limite) attivi.push(["limite", t("Prime {n}", { n: c.limite })]);
  if (c.escludi) attivi.push(["escludi", t("Senza {voci}", { voci: c.escludi })]);
  return fissi.map((testo) => `<span class="chip">${esc(testo)}</span>`).join("")
    + attivi.map(([k, testo]) => `<button class="chip active" data-togli="${k}" aria-label="${esc(t("Togli il filtro {filtro}", { filtro: testo }))}">${esc(testo)}${icona("close")}</button>`).join("");
}

function riga(r, k) {
  const iniziali = r.nome.split(/[\s-]+/).slice(0, 2).map((p) => p.charAt(0)).join("").toUpperCase();
  const luogo = [r.cap, r.citta, paese(r.paese)].filter(Boolean).join(" ");
  const contatti = [r.email, r.telefono].filter(Boolean)[0] ?? "";
  const sito = URL.canParse(r.sito) ? nomeDominio(new URL(r.sito).hostname.replace(/^www\./, "")) : "";
  const mesi = !r.mesi.length ? "" : r.mesi.length === 1 ? t("Importa in 1 mese") : t("Importa in {n} mesi", { n: r.mesi.length });
  const google = r.solo_google ? "Google Maps" : "";
  const giudizio = { incerta: t("Da confermare"), non_pertinente: t("Scartata") }[r.pertinenza];
  return `<tr data-k="${k}" tabindex="0" aria-label="${esc(t("Apri la scheda di {nome}", { nome: r.nome }))}"><td><div class="name"><i class="initial c${k % 6}">${esc(iniziali)}</i><div><b>${esc(r.nome)}</b><span>${esc(luogo)}</span></div></div></td>
<td class="signal">${frase(r.ruolo || r.attivita || t("Da definire"))}<small>${frase(giudizio ? `${giudizio}: ${r.perche}` : mesi || (r.ruolo ? r.attivita : "") || google)}</small></td>
<td class="signal">${esc(sito || (r.controllata ? t("Sito non trovato") : t("Da cercare")))}<small>${esc(contatti)}</small></td>
<td>${etichetta(r.stato)}</td><td class="arrow">${icona("right")}</td></tr>`;
}

function vuota() {
  const [testo, nota] = corrente.righe.length ? [t("Nessuna corrispondenza"), t("Modifica i filtri per rivedere le imprese.")]
    : corrente.messaggi.length ? [t("Nessuna impresa in lista"), t("Continua la conversazione per completare o cambiare la ricerca.")]
      : [t("Qui appariranno le imprese"), t("Per ogni impresa trovi fonti, date, contatti e stato di verifica.")];
  return `<div class="empty">${icona("list")}<h3>${testo}</h3><p>${nota}</p></div>`;
}

export function disegna() {
  const tutte = visibili(corrente);
  const conta = (s) => tutte.filter((r) => r.stato === s).length;
  $("#tabs").innerHTML = [["", t("Tutte"), tutte.length], ["verificata", t("Verificate"), conta("verificata")],
    ["parziale", t("Parziali"), conta("parziale")], ["non_verificata", t("Non verificate"), conta("non_verificata")]]
    .map(([k, nome, n]) => `<button data-stato="${k}" aria-pressed="${k === stato}" class="${k === stato ? "on" : ""}">${nome} <small>${n}</small></button>`).join("");
  const righe = inTabella();
  const pagine = Math.max(1, Math.ceil(righe.length / PER_PAGINA));
  pagina = Math.max(0, Math.min(pagine - 1, pagina));
  const inizio = pagina * PER_PAGINA;
  const mostrate = righe.slice(inizio, inizio + PER_PAGINA);
  $("#table").innerHTML = righe.length ? `<table><thead><tr><th>${t("Impresa")}</th><th>${t("Ruolo e attività")}</th><th>${t("Contatti")}</th><th>${t("Verifica")}</th><th></th></tr></thead><tbody>${
    mostrate.map((r) => riga(r, corrente.righe.indexOf(r))).join("")}</tbody></table>` : vuota();
  $("#counts").textContent = righe.length ? t("{da}–{a} di {n} imprese", { da: inizio + 1, a: inizio + mostrate.length, n: righe.length }) : t("0 imprese");
  $("#pager").innerHTML = righe.length ? `<button aria-label="${t("Pagina precedente")}" data-pagina="-1" ${pagina ? "" : "disabled"}>${icona("left")}</button>${pagina + 1} / ${pagine}<button aria-label="${t("Pagina successiva")}" data-pagina="1" ${pagina + 1 === pagine ? "disabled" : ""}>${icona("right")}</button>` : "";
  $("#mobile button:last-child").textContent = t("Lista ({n})", { n: tutte.length });
  $("#title").textContent = corrente.criteri.paese || corrente.righe.length ? titolo(corrente.criteri) : t("Elenco di imprese");
  $("#criteria").innerHTML = criteri(corrente.criteri);
  aggiornaMappa(righe, scheda);
}

export function mostra(ricerca, daCapo = true) {
  corrente = ricerca;
  if (daCapo) { pagina = 0; stato = ""; $("#search").value = ""; $("#table").scrollTop = 0; }
  disegna();
}

let chiaveMappa = "";
/** Chiave pubblica della Maps Embed API, dallo stato: senza, la scheda offre solo il collegamento. */
export const usaMappa = (chiave) => { chiaveMappa = chiave ?? ""; };
const sicura = (u) => (/^https:\/\//.test(u ?? "") ? u : "");
const ospite = (u) => { try { return /^https?:\/\//.test(u ?? "") ? new URL(u).hostname : ""; } catch { return ""; } };

/** Anteprima del sito dalle pagine già lette: immagine o icona, titolo e descrizione breve. */
function anteprima(r) {
  const host = nomeDominio(ospite(r.sito));
  if (!host || !(r.sito_titolo || r.sito_immagine || r.sito_icona || r.descrizione)) return "";
  const immagine = sicura(r.sito_immagine) || sicura(r.sito_icona);
  const testo = (r.descrizione ?? "").length > 200 ? `${r.descrizione.slice(0, 199)}…` : r.descrizione ?? "";
  return `<a class="anteprima" href="${esc(r.sito)}" target="_blank" rel="noopener noreferrer">${
    immagine ? `<img src="${esc(immagine)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}<span><b>${
    frase(r.sito_titolo || host)}</b><small>${frase(testo)}</small><small>${esc(host)}</small></span></a>`;
}

/** Mappa di Google per il luogo dell'impresa, caricata solo con la scheda aperta. */
function mappa(r) {
  const luogo = [r.nome, r.indirizzo, r.cap, r.citta, paese(r.paese)].filter(Boolean).join(", ");
  if (!r.google_id && !r.indirizzo) return "";
  const q = r.google_id ? `place_id:${r.google_id}` : luogo;
  const apri = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(luogo)}${
    r.google_id ? `&query_place_id=${encodeURIComponent(r.google_id)}` : ""}`;
  const quadro = chiaveMappa ? `<iframe class="mappa" title="${esc(t("Mappa: {nome}", { nome: r.nome }))}" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" src="https://www.google.com/maps/embed/v1/place?key=${
    encodeURIComponent(chiaveMappa)}&q=${encodeURIComponent(q)}&language=${lingua()}"></iframe>` : "";
  return `<div class="ref">${quadro}${link(apri, t("Apri in Google Maps"))}</div>`;
}

const SOCIAL = { linkedin: "LinkedIn", instagram: "Instagram", facebook: "Facebook", youtube: "YouTube", tiktok: "TikTok", x: "X", twitter: "X" };
// Solo profili su un dominio esatto del social: anche per le liste salvate prima del controllo.
const social = (u) => SOCIAL[/^(?:www\.|m\.|[a-z]{2}\.)?(linkedin|instagram|facebook|youtube|tiktok|x|twitter)\.com$/.exec(ospite(u))?.[1]];
const profili = (r) => (r.social ?? []).filter((u) => u.startsWith("https://") && social(u)).map((u) => link(u, social(u))).join(" · ");

// Scheda Google ufficiale (Places UI Kit): voto, recensioni, orari e foto li mostra Google, come
// chiedono i termini per lo Spazio economico europeo. Lo script si carica alla prima scheda aperta.
let libreriaGoogle = null;
function caricaLibreria() {
  libreriaGoogle ??= new Promise((fatto, errore) => {
    window.__scoutGoogle = () => google.maps.importLibrary("places").then(fatto, (e) => { libreriaGoogle = null; errore(e); });
    const s = document.createElement("script");
    s.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(chiaveMappa)}&v=weekly&loading=async&language=${lingua()}${lingua() === "it" ? "&region=IT" : ""}&callback=__scoutGoogle`;
    s.async = true;
    s.onerror = () => { libreriaGoogle = null; errore(new Error(t("Google non raggiungibile"))); };
    document.head.append(s);
  });
  return libreriaGoogle;
}

async function caricaGoogle(r) {
  if (!chiaveMappa || !r.google_id) return;
  // Prima la libreria: un'apertura si conta solo se il componente può davvero partire.
  if (!(await caricaLibreria().then(() => true, () => false))) return;
  // La scheda può essere cambiata nel frattempo: si conta e si scrive solo in quella dell'impresa chiesta.
  const stessa = () => $("#google-dati")?.dataset.id === r.google_id;
  if (!stessa()) return;
  const permesso = await json("google", { impresa: r }).catch(() => null);
  const posto = $("#google-dati");
  if (!permesso || !stessa()) return;
  if (!permesso.ok) {
    posto.innerHTML = permesso.avviso ? `<small>${frase(permesso.avviso)}</small>` : "";
    posto.hidden = !permesso.avviso;
    return;
  }
  const elemento = document.createElement("gmp-place-details");
  const richiesta = document.createElement("gmp-place-details-place-request");
  richiesta.setAttribute("place", r.google_id);
  elemento.append(richiesta, document.createElement("gmp-place-all-content"));
  elemento.addEventListener("gmp-error", () => { posto.hidden = true; });
  posto.replaceChildren(elemento);
  posto.hidden = false;
}

export function scheda(r) {
  const giudizi = { pertinente: t("Adatta"), incerta: t("Da confermare"), non_pertinente: t("Scartata") };
  const voci = [[t("Registro"), [r.registro, r.numero].filter(Boolean).join(", ")], [t("Partita IVA"), r.piva], [t("Codice fiscale"), r.cf !== r.numero && r.cf],
    [t("Indirizzo"), [r.indirizzo, r.cap, r.citta, paese(r.paese)].filter(Boolean).join(", ")], [t("Attività"), r.attivita],
    ["NACE", r.nace],
    [t("Pertinenza"), r.pertinenza && `${giudizi[r.pertinenza]}: ${r.perche}`], [t("Mesi di importazione"), r.mesi.map(mese).join(", ")], [t("Email"), r.email], [t("Telefono"), r.telefono]]
    .filter(([, v]) => v).map(([k, v]) => `<dt>${k}</dt><dd>${frase(v)}</dd>`).join("");
  const social = profili(r) ? `<dt>${t("Profili")}</dt><dd>${profili(r)}</dd>` : "";
  const sito = r.sito ? `<dt>${t("Sito")}</dt><dd>${link(r.sito, esc(indirizzoLeggibile(r.sito)))}${r.sito_confermato ? "" : `<small>${t("Da confermare: il sito non riporta un numero o un indirizzo dell’impresa.")}</small>`}</dd>` : "";
  apriPannello(t("Scheda impresa"), `${etichetta(r.stato)}<h2>${esc(r.nome)}</h2><p>${frase(r.motivo)}</p>
${r.descrizione ? `<p class="citata">${frase(r.descrizione)}</p>` : ""}<dl>${voci}${sito}${social}</dl><h3>${t("Fonti")}</h3>${anteprima(r)}${mappa(r)}${
    chiaveMappa && r.google_id ? `<div class="ref" id="google-dati" data-id="${esc(r.google_id)}" hidden></div>` : ""}${
    r.evidenze.map((e) => `<div class="ref">${link(e.url, frase(e.titolo))}<p>${frase(e.nota)}</p><small>${esc(e.data.split("-").reverse().join("/"))}</small></div>`).join("")}`);
  // Un'immagine che non arriva si nasconde: resta il testo dell'anteprima.
  $$("#detail img").forEach((i) => i.addEventListener("error", () => { i.hidden = true; }));
  caricaGoogle(r);
}

$("#mappa").onclick = () => alternaMappa(inTabella(), scheda);
$("#search").oninput = () => { pagina = 0; disegna(); };
$("#table").onkeydown = (e) => { if (e.key === "Enter") e.target.closest("tr")?.click(); };
document.addEventListener("click", (e) => {
  const t = e.target.closest("[data-stato],[data-pagina],[data-k]");
  if (!t || t.disabled) return;
  if (t.dataset.stato !== undefined) { stato = t.dataset.stato; pagina = 0; disegna(); }
  if (t.dataset.pagina) { pagina += Number(t.dataset.pagina); disegna(); }
  if (t.dataset.k) scheda(corrente.righe[Number(t.dataset.k)]);
});
$$("[data-i]").forEach((n) => { n.outerHTML = icona(n.dataset.i); });
