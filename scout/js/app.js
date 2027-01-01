// Accesso, conversazione, verifica progressiva, esportazione.
import { $, $$, apertaPer, apriPannello, avvisa, chiama, chiudiPannello, esc, frase, icona, json, orb } from "./comune.js";
import { elenca, elimina, leggi, salva } from "./deposito.js";
import { FONTI } from "./fonti.js";
import { apriImpostazioni } from "./impostazioni.js";
import { scopri } from "./scoperta.js";
import { differenza, senzaControllo, spiega } from "./filtri.js";
import { disegna, inTabella, mostra, scheda, titolo, usaMappa, visibili } from "./lista.js";
import { chiediLingua, locale, t, traduciPagina } from "./lingua.js";

const LOTTO = 4;
const LATO_FOTO = 1600;
const PIXEL_FOTO = 60_000_000;
const FORMATI = { csv: "CSV", xlsx: "Excel", pdf: "PDF", json: "JSON" };
const vuoti = { ricorrenti: false, con_sito: false, con_contatti: false, solo_verificate: false, cap: "", limite: 0, escludi: "", scartate: false };
const vecchia = (righe) => (senzaControllo(righe) ? t(" Questa lista è stata fatta prima del controllo di pertinenza: scrivi «ripeti la ricerca» per rifarla con il controllo.") : "");
let io = null;
let r = null;
let lavoro = null;

const nuova = () => ({ id: crypto.randomUUID(), utente: io.utente, quando: Date.now(), messaggi: [], criteri: {}, righe: [], passi: [], avvisi: [], prima: null, sospeso: null });
const imprese = (n) => (n === 1 ? t("1 impresa") : t("{n} imprese", { n }));

function dico(testo, altro = {}) { r.messaggi.push({ da: "scout", testo, ...altro }); }

async function conserva() {
  r.quando = Date.now();
  try { await salva(r); } catch { avvisa(t("Il browser non ha salvato la ricerca. Esportala prima di chiudere.")); }
}

function bolla(m) {
  const formati = m.formati ? `<div class="formati">${io.formati.map((f) => `<button data-formato="${f}">${icona("download")}${FORMATI[f]}</button>`).join("")}</div>` : "";
  return m.da === "utente" ? `<div class="bubble user">${esc(m.testo)}</div>`
    : `<div class="bubble assistant"><div class="face">Scout</div>${frase(m.testo)}${formati}</div>`;
}

function conversazione() {
  const inizio = t("Chi cerchi? Indica prodotto, paese o città e se ti servono clienti o fornitori. Verifico le imprese, completo i contatti e preparo il file.");
  const passi = r.passi.length ? `<details><summary>${t("Fonti consultate")}${icona("right")}</summary>${r.passi.map(([k, v]) => `<p><b>${esc(k)}</b>${frase(v)}</p>`).join("")}</details>` : "";
  $("#thread").innerHTML = (r.messaggi.length ? r.messaggi.map(bolla).join("") : bolla({ testo: inizio })) + passi;
  const suggerite = r.messaggi.length ? r.messaggi.at(-1).suggerimenti ?? [] : io.esempi;
  $("#suggest").innerHTML = suggerite.map((x) => `<button data-invia="${esc(x)}">${esc(x)}</button>`).join("");
  $("#nota").textContent = io.utente === "guest" ? t("Ricerche rimaste: {rimaste} di {limite}", { rimaste: io.rimaste, limite: io.limite }) : "";
  $("#thread").scrollTop = $("#thread").scrollHeight;
}

function aggiorna(daCapo = true) { conversazione(); mostra(r, daCapo); comandi(); }

function comandi() {
  for (const id of ["submit", "upload", "foto", "nuova", "ricerche"]) $(`#${id}`).disabled = Boolean(lavoro);
  $("#export").disabled = Boolean(lavoro) || !inTabella().length;
  $("#verifica").disabled = Boolean(lavoro) || !daVerificare().length;
}

/** Mostra l’attività in corso e permette di fermarla. */
async function durante(testo, stato, azione, ferma = t("Ferma")) {
  lavoro = new AbortController();
  const riga = document.createElement("div");
  riga.className = "waiting";
  riga.innerHTML = `<span>${frase(testo)}</span><button class="quiet">${ferma}</button>`;
  riga.prepend(orb(stato));
  riga.lastChild.onclick = () => lavoro?.abort();
  $("#thread").append(riga);
  $("#thread").scrollTop = $("#thread").scrollHeight;
  comandi();
  try { return await azione(lavoro.signal, (x) => { riga.children[1].textContent = x; }); } finally { lavoro = null; riga.remove(); comandi(); }
}

/** Da controllare, ignorando i filtri che dipendono dall’esito del controllo. */
const daVerificare = () => visibili({ ...r, criteri: { ...r.criteri, solo_verificate: false, con_sito: false, con_contatti: false } }).filter((x) => !x.controllata);

async function verifica(quante) {
  const scelte = daVerificare().slice(0, quante);
  if (!scelte.length) return true;
  return durante(t("Verifico {fatte} di {tutte}", { fatte: 0, tutte: scelte.length }), "connecting", async (segnale, scrivi) => {
    for (let i = 0; i < scelte.length; i += LOTTO) {
      const lotto = scelte.slice(i, i + LOTTO);
      const { righe } = await json("verifica", { imprese: lotto, criteri: { ...vuoti, ...r.criteri } }, { segnale });
      lotto.forEach((vecchia, k) => { r.righe[r.righe.indexOf(vecchia)] = righe[k]; });
      scrivi(t("Verifico {fatte} di {tutte}", { fatte: Math.min(i + LOTTO, scelte.length), tutte: scelte.length }));
      disegna();
    }
    return true;
  });
}

/** Verifica e poi chiede il formato. Un’interruzione lascia valido ciò che è già verificato. */
async function verificaEChiedi(quante) {
  try { await verifica(quante); } catch (e) {
    dico(e.name === "AbortError" ? t("Ho fermato la verifica. Le imprese già controllate restano aggiornate.") : e.message);
  }
  const tutte = visibili(r);
  const n = (s) => tutte.filter((x) => x.stato === s).length;
  const restanti = daVerificare().length;
  const conSito = tutte.filter((x) => x.sito).length;
  dico(t("Lista pronta: {imprese}, {verificate} verificate, {parziali} parziali, {altre} non verificate. Sito trovato per {siti}.",
    { imprese: imprese(tutte.length), verificate: n("verificata"), parziali: n("parziale"), altre: n("non_verificata"), siti: conSito })
    + (restanti ? t(" Restano {n} imprese da controllare.", { n: restanti }) : "") + `\n${t("In quale formato vuoi la lista?")}`,
  { formati: true, suggerimenti: [restanti && t("Verifica le altre"), t("Solo quelle verificate"), t("Solo quelle con contatti")].filter(Boolean) });
  await conserva();
  aggiorna(false);
}

function nuovaLista(d, criteri) {
  r.prima = r.righe.length ? { righe: r.righe, criteri: r.criteri, passi: r.passi } : null;
  Object.assign(r, { criteri, righe: d.righe, passi: d.passi, avvisi: d.avvisi });
  d.avvisi.forEach((a) => dico(a, { esterno: true }));
  if (!d.righe.length) dico(t("Non ho trovato imprese con questi criteri. Prova un altro paese, una città o un prodotto vicino."), { suggerimenti: io.esempi });
}

async function esporta(formato) {
  const righe = inTabella();
  if (!righe.length) { avvisa(t("Non ci sono imprese da esportare.")); return; }
  try {
    const dati = await durante(t("Preparo il file {formato}", { formato: FORMATI[formato] }), "composing", async (segnale) => (await chiama("esporta", { formato, criteri: r.criteri, imprese: righe }, { segnale })).blob());
    const a = document.createElement("a");
    a.href = URL.createObjectURL(dati);
    a.download = `${titolo(r.criteri).toLowerCase().normalize("NFD").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || t("imprese")}.${formato}`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    const google = righe.filter((x) => x.solo_google).length;
    dico(t("File {formato} pronto con {imprese}.", { formato: FORMATI[formato], imprese: imprese(righe.length) })
      + (google ? t(" Per {n} note solo da Google Maps il file contiene il collegamento alla scheda: i dati compaiono dopo la verifica.", { n: google }) : ""));
    await conserva();
    aggiorna(false);
  } catch (e) { if (e.name !== "AbortError") avvisa(e.message); }
}

function annulla() {
  if (!r.prima) { r.messaggi.at(-1).testo = t("Non c’è una lista precedente."); return; }
  const { righe, criteri, passi } = r;
  Object.assign(r, r.prima, { prima: { righe, criteri, passi } });
}

const AZIONI = {
  filtra(d) {
    r.prima = { righe: r.righe, criteri: r.criteri, passi: r.passi };
    const prima = visibili(r);
    r.criteri = d.risposta.criteri;
    r.messaggi.at(-1).testo += ` ${differenza(prima, visibili(r))}${vecchia(r.righe)}`;
  },
  perche(d) {
    const { testo, escludi } = spiega(r, d.risposta.nome);
    const m = r.messaggi.at(-1);
    m.testo = testo;
    if (!escludi) return;
    r.prima = { righe: r.righe, criteri: r.criteri, passi: r.passi };
    const prima = visibili(r);
    r.criteri = { ...r.criteri, escludi: [r.criteri.escludi, escludi].filter(Boolean).join(", ").slice(0, 120) };
    m.testo += ` ${differenza(prima, visibili(r))}${vecchia(r.righe)}`;
  },
  annulla,
  scegli_formato() { r.messaggi.at(-1).formati = true; },
  scheda(d) {
    const cercata = d.risposta.nome.toLocaleLowerCase(locale());
    const trovata = r.righe.find((x) => x.nome.toLocaleLowerCase(locale()).includes(cercata));
    if (trovata) scheda(trovata); else r.messaggi.at(-1).testo = t("Nella lista non trovo un’impresa con questo nome.");
  },
};

/** Paese senza fonti: le cerca, racconta che cosa trova, poi esegue la ricerca comunque. */
async function scopriECerca(paese, criteri) {
  // I nomi delle fonti vengono da fuori: restano a schermo e non tornano al modello.
  const racconta = (testo) => { dico(testo, { esterno: true }); conversazione(); };
  try {
    await scopri(paese, durante, racconta);
  } catch (e) {
    racconta(e.name === "AbortError" ? t("Salto la ricerca di nuove fonti. Continuo con quelle che ho.")
      : e.name === "TimeoutError" ? t("La ricerca di nuove fonti richiede più tempo del previsto. Riprendo la prossima volta, ora continuo con quelle che ho.")
        : t("La ricerca di nuove fonti si è interrotta. Continuo con quelle che ho."));
  }
  return durante(t("Consulto le fonti"), "searching", (segnale) => json("ricerca", { criteri }, { segnale }));
}

async function ricevi(d, daFoto = false) {
  const { azione, testo, suggerimenti, criteri, formato, in_sospeso } = d.risposta;
  // Una domanda in attesa resta valida finché la ricerca parte o la lista cambia.
  if (in_sospeso) r.sospeso = criteri; else if (daFoto || ["cerca", "filtra", "annulla"].includes(azione)) r.sospeso = null;
  // Prodotto e marca letti da una foto vengono da fuori, come i nomi delle fonti.
  dico(testo, { suggerimenti, esterno: daFoto });
  if (d.scoperta) Object.assign(d, await scopriECerca(d.scoperta, criteri));
  if (azione === "cerca") { io.rimaste = Math.max(0, io.rimaste - 1); nuovaLista(d, criteri); }
  else if (AZIONI[azione]) AZIONI[azione](d);
  else if (azione === "nessuna") r.criteri = r.righe.length ? r.criteri : criteri;
  await conserva();
  aggiorna(["cerca", "filtra", "perche"].includes(azione));
  if (azione === "cerca" && r.righe.length) await verificaEChiedi(io.verifica_auto);
  if (azione === "verifica") await verificaEChiedi(Infinity);
  if (azione === "esporta") await esporta(formato);
}

/** Foto ridotta prima dell’invio: pesa meno e perde i dati nascosti, come il luogo dello scatto. */
async function riduci(file) {
  const foto = new Image();
  // Indirizzo «data:» e non «blob:»: le regole di sicurezza della pagina ammettono solo il primo.
  foto.src = await new Promise((fatto, no) => {
    const lettore = new FileReader();
    lettore.onload = () => fatto(lettore.result);
    lettore.onerror = () => no(new Error(t("Il browser non apre questa foto. Usa un file JPEG, PNG o WebP.")));
    lettore.readAsDataURL(file);
  });
  try { return await rimpicciolisci(foto); } finally { foto.src = ""; }
}

async function rimpicciolisci(foto) {
  // Qui si legge solo la misura: una foto enorme si rifiuta prima di aprirla in memoria.
  await new Promise((fatto, no) => { foto.onload = fatto; foto.onerror = () => no(new Error(t("Il browser non apre questa foto. Usa un file JPEG, PNG o WebP."))); });
  if (foto.naturalWidth * foto.naturalHeight > PIXEL_FOTO) throw new Error(t("La foto è troppo grande. Riducila e riprova."));
  const scala = Math.min(1, LATO_FOTO / Math.max(foto.naturalWidth, foto.naturalHeight));
  const tela = document.createElement("canvas");
  tela.width = Math.max(1, Math.round(foto.naturalWidth * scala));
  tela.height = Math.max(1, Math.round(foto.naturalHeight * scala));
  const ctx = tela.getContext("2d");
  // Il JPEG non ha trasparenza: senza fondo bianco, le foto ritagliate diventano nere.
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, tela.width, tela.height);
  ctx.drawImage(foto, 0, 0, tela.width, tela.height);
  return new Promise((fatto) => { tela.toBlob(fatto, "image/jpeg", 0.85); });
}

async function mandaFoto(foto, testo, segnale) {
  const modulo = new FormData();
  modulo.append("file", await riduci(foto), "foto.jpg");
  modulo.append("testo", testo.trim());
  return json("foto", modulo, { segnale });
}

async function invia(testo, file, foto) {
  if (lavoro || (!file && !foto && !testo.trim())) return;
  schermo(false);
  let arrivata = false;
  const storia = r.messaggi.filter((m) => !m.esterno).map((m) => ({ da: m.da, testo: (m.detto ?? m.testo).slice(0, 1500) })).filter((m) => m.testo).slice(-8);
  r.messaggi.push({ da: "utente", testo: file ? t("Importa {file}", { file: file.name }) : foto ? `${t("Foto: {file}", { file: foto.name })}\n${testo.trim()}`.trim() : testo.trim(), ...(foto && { detto: testo.trim() }) });
  $("#msg").value = "";
  conversazione();
  try {
    const d = await durante(file ? t("Leggo il file") : foto ? t("Guardo la foto") : t("Consulto le fonti"), "searching", (segnale) => {
      if (foto) return mandaFoto(foto, testo, segnale);
      if (!file) return json("chat", { testo, criteri: { ...vuoti, ...r.criteri }, imprese: r.righe.length, sospeso: r.sospeso ?? null, storia }, { segnale });
      const modulo = new FormData();
      modulo.append("file", file);
      modulo.append("criteri", JSON.stringify(r.criteri));
      return json("infocamere", modulo, { segnale });
    });
    if (file) d.risposta = { azione: "cerca", testo: t("Ho letto il file."), criteri: { ...r.criteri, paese: "IT" } };
    arrivata = true;
    await ricevi(d, Boolean(foto));
  } catch (e) {
    if (!arrivata) { r.messaggi.pop(); $("#msg").value = file ? "" : testo; }
    aggiorna(false);
    if (e.name !== "AbortError") avvisa(e.message);
  }
  if (io?.utente === "guest") { io = { ...io, ...await json("stato").catch(() => ({})) }; conversazione(); }
}

function schermo(lista) {
  document.body.classList.toggle("list", lista);
  $$("#mobile button").forEach((b, i) => b.classList.toggle("on", i === Number(lista)));
}

async function apriRicerche() {
  const tutte = await elenca(io.utente);
  apriPannello(t("Ricerche"), tutte.length ? `<p>${t("Salvate in questo browser.")}</p>${tutte.map((x) => `<div class="salvata"><button class="history" data-apri="${x.id}"><b>${esc(x.criteri.paese ? titolo(x.criteri) : x.messaggi[0]?.testo)}</b><small>${new Date(x.quando).toLocaleDateString(locale())} · ${imprese(x.righe.length)}</small></button><button data-elimina="${x.id}" aria-label="${t("Elimina la ricerca")}">${icona("close")}</button></div>`).join("")}`
    : `<p>${t("Non ci sono ricerche salvate in questo browser.")}</p>`);
}

function apriFonti() {
  const voci = FONTI.map(([nome, testo, url]) => `<div class="ref"><a href="${url}" target="_blank" rel="noopener noreferrer">${t(nome)}${icona("ext")}</a><small>${io.fonti.includes(t(nome)) ? t("Attiva") : t("Non attiva")}</small><p>${t(testo)}</p></div>`);
  apriPannello(t("Fonti"), `<p>${t("Scout sceglie le fonti in base a paese, ruolo e prodotto.")}</p>${voci.join("")}`);
}

document.addEventListener("click", async (e) => {
  const bottone = e.target.closest("button");
  if (!bottone || bottone.disabled || lavoro) return;
  const d = bottone.dataset;
  if (d.invia) invia(d.invia);
  if (d.formato) esporta(d.formato);
  if (d.togli) { r.criteri = { ...r.criteri, [d.togli]: vuoti[d.togli] }; await conserva(); aggiorna(); }
  if (d.apri) { r = await leggi(d.apri); chiudiPannello(); schermo(false); aggiorna(); }
  if (d.elimina) { await elimina(d.elimina); if (d.elimina === r.id) { r = nuova(); aggiorna(); } apriRicerche(); }
});
$("#send").onsubmit = (e) => { e.preventDefault(); invia($("#msg").value); };
$("#msg").onkeydown = (e) => { if (!e.isComposing && e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#send").requestSubmit(); } };
$("#upload").onclick = () => $("#file").click();
$("#file").onchange = (e) => { const f = e.target.files[0]; if (f) invia("", f); e.target.value = ""; };
$("#foto").onclick = () => $("#immagine").click();
$("#immagine").onchange = (e) => { const f = e.target.files[0]; if (f) invia($("#msg").value, null, f); e.target.value = ""; };
$("#nuova").onclick = () => { r = nuova(); schermo(false); aggiorna(); $("#msg").focus(); };
$("#export").onclick = () => { schermo(false); dico(t("In quale formato vuoi la lista?"), { formati: true }); conversazione(); };
$("#verifica").onclick = () => { schermo(false); verificaEChiedi(Infinity); };
$("#ricerche").onclick = apriRicerche;
$("#fonti").onclick = apriFonti;
$("#impostazioni").onclick = () => apriImpostazioni(io.utente === "admin", async () => { io = await json("stato"); usaMappa(io.mappa); $("#foto").hidden = !io.foto; conversazione(); }).catch((e) => avvisa(e.message));
$("#close").onclick = chiudiPannello;
$("#drawer").onclick = (e) => { if (e.target === $("#drawer")) chiudiPannello(); };
$$("#mobile button").forEach((b, i) => { b.onclick = () => schermo(i === 1); });

function mostraAccesso() {
  io = null;
  if ($("#drawer").open) chiudiPannello();
  $("#strumento").hidden = true;
  $("#accesso").hidden = false;
  document.body.classList.remove("attesa");
}
/** Ricaricare la pagina ferma ogni lavoro in corso: nulla passa da un account all’altro. */
document.addEventListener("sessione-scaduta", async () => {
  if (!io) return;
  await conserva();
  location.reload();
});
$("#esci").onclick = async () => {
  try { await chiama("uscita", {}); } catch { avvisa(t("Uscita non riuscita. Controlla la rete e riprova.")); return; }
  location.reload();
};
$("#login").onsubmit = async (e) => {
  e.preventDefault();
  const modulo = new FormData(e.target);
  $("#errore").textContent = "";
  try {
    await json("accesso", { utente: modulo.get("utente"), password: modulo.get("password") });
    e.target.reset();
    await entra();
  } catch (errore) { $("#errore").innerHTML = frase(errore.message); }
};

async function entra() {
  io = await json("stato"); usaMappa(io.mappa);
  apertaPer(io.utente);
  r = (await elenca(io.utente).catch(() => []))[0] ?? nuova();
  $("#accesso").hidden = true;
  $("#strumento").hidden = false;
  $("#impostazioni").hidden = false;
  $("#foto").hidden = !io.foto;
  document.body.classList.remove("attesa");
  aggiorna();
}
traduciPagina();
// La lingua si sceglie prima di tutto il resto: la pagina e il server rispondono già in quella.
chiediLingua().then(() => { traduciPagina(); return entra(); })
  .catch((e) => { mostraAccesso(); if (e.codice !== 401) $("#errore").innerHTML = frase(e.message); });
