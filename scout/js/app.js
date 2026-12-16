// Accesso, conversazione, verifica progressiva, esportazione.
import { $, $$, apertaPer, apriPannello, avvisa, chiama, chiudiPannello, esc, frase, icona, json, orb } from "./comune.js";
import { elenca, elimina, leggi, salva } from "./deposito.js";
import { FONTI } from "./fonti.js";
import { apriImpostazioni } from "./impostazioni.js";
import { scopri } from "./scoperta.js";
import { differenza, senzaControllo, spiega } from "./filtri.js";
import { disegna, inTabella, mostra, scheda, titolo, usaMappa, visibili } from "./lista.js";

const LOTTO = 4;
const FORMATI = { csv: "CSV", xlsx: "Excel", pdf: "PDF", json: "JSON" };
const vuoti = { ricorrenti: false, con_sito: false, con_contatti: false, solo_verificate: false, cap: "", limite: 0, escludi: "", scartate: false };
const VECCHIA = " Questa lista è stata fatta prima del controllo di pertinenza: scrivi «ripeti la ricerca» per rifarla con il controllo.";
let io = null;
let r = null;
let lavoro = null;

const nuova = () => ({ id: crypto.randomUUID(), utente: io.utente, quando: Date.now(), messaggi: [], criteri: {}, righe: [], passi: [], avvisi: [], prima: null, sospeso: null });
const imprese = (n) => (n === 1 ? "1 impresa" : `${n} imprese`);

function dico(testo, altro = {}) { r.messaggi.push({ da: "scout", testo, ...altro }); }

async function conserva() {
  r.quando = Date.now();
  try { await salva(r); } catch { avvisa("Il browser non ha salvato la ricerca. Esportala prima di chiudere."); }
}

function bolla(m) {
  const formati = m.formati ? `<div class="formati">${io.formati.map((f) => `<button data-formato="${f}">${icona("download")}${FORMATI[f]}</button>`).join("")}</div>` : "";
  return m.da === "utente" ? `<div class="bubble user">${esc(m.testo)}</div>`
    : `<div class="bubble assistant"><div class="face">Scout</div>${frase(m.testo)}${formati}</div>`;
}

function conversazione() {
  const inizio = "Chi cerchi? Indica prodotto, paese o città e se ti servono clienti o fornitori. Verifico le imprese, completo i contatti e preparo il file.";
  const passi = r.passi.length ? `<details><summary>Fonti consultate${icona("right")}</summary>${r.passi.map(([k, v]) => `<p><b>${esc(k)}</b>${frase(v)}</p>`).join("")}</details>` : "";
  $("#thread").innerHTML = (r.messaggi.length ? r.messaggi.map(bolla).join("") : bolla({ testo: inizio })) + passi;
  const suggerite = r.messaggi.length ? r.messaggi.at(-1).suggerimenti ?? [] : io.esempi;
  $("#suggest").innerHTML = suggerite.map((x) => `<button data-invia="${esc(x)}">${esc(x)}</button>`).join("");
  $("#nota").textContent = io.utente === "guest" ? `Ricerche rimaste: ${io.rimaste} di ${io.limite}` : "";
  $("#thread").scrollTop = $("#thread").scrollHeight;
}

function aggiorna(daCapo = true) { conversazione(); mostra(r, daCapo); comandi(); }

function comandi() {
  for (const id of ["submit", "upload", "nuova", "ricerche"]) $(`#${id}`).disabled = Boolean(lavoro);
  $("#export").disabled = Boolean(lavoro) || !inTabella().length;
  $("#verifica").disabled = Boolean(lavoro) || !daVerificare().length;
}

/** Mostra l’attività in corso e permette di fermarla. */
async function durante(testo, stato, azione, ferma = "Ferma") {
  lavoro = new AbortController();
  const riga = document.createElement("div");
  riga.className = "waiting";
  riga.innerHTML = `<span>${frase(testo)}</span><button class="quiet">${ferma}</button>`;
  riga.prepend(orb(stato));
  riga.lastChild.onclick = () => lavoro?.abort();
  $("#thread").append(riga);
  $("#thread").scrollTop = $("#thread").scrollHeight;
  comandi();
  try { return await azione(lavoro.signal, (t) => { riga.children[1].textContent = t; }); } finally { lavoro = null; riga.remove(); comandi(); }
}

/** Da controllare, ignorando i filtri che dipendono dall’esito del controllo. */
const daVerificare = () => visibili({ ...r, criteri: { ...r.criteri, solo_verificate: false, con_sito: false, con_contatti: false } }).filter((x) => !x.controllata);

async function verifica(quante) {
  const scelte = daVerificare().slice(0, quante);
  if (!scelte.length) return true;
  return durante(`Verifico 0 di ${scelte.length}`, "connecting", async (segnale, scrivi) => {
    for (let i = 0; i < scelte.length; i += LOTTO) {
      const lotto = scelte.slice(i, i + LOTTO);
      const { righe } = await json("verifica", { imprese: lotto, criteri: { ...vuoti, ...r.criteri } }, { segnale });
      lotto.forEach((vecchia, k) => { r.righe[r.righe.indexOf(vecchia)] = righe[k]; });
      scrivi(`Verifico ${Math.min(i + LOTTO, scelte.length)} di ${scelte.length}`);
      disegna();
    }
    return true;
  });
}

/** Verifica e poi chiede il formato. Un’interruzione lascia valido ciò che è già verificato. */
async function verificaEChiedi(quante) {
  try { await verifica(quante); } catch (e) {
    dico(e.name === "AbortError" ? "Ho fermato la verifica. Le imprese già controllate restano aggiornate." : e.message);
  }
  const tutte = visibili(r);
  const n = (s) => tutte.filter((x) => x.stato === s).length;
  const restanti = daVerificare().length;
  const conSito = tutte.filter((x) => x.sito).length;
  dico(`Lista pronta: ${imprese(tutte.length)}, ${n("verificata")} verificate, ${n("parziale")} parziali, ${n("non_verificata")} non verificate. Sito trovato per ${conSito}.`
    + (restanti ? ` Restano ${restanti} imprese da controllare.` : "") + "\nIn quale formato vuoi la lista?",
  { formati: true, suggerimenti: [restanti && "Verifica le altre", "Solo quelle verificate", "Solo quelle con contatti"].filter(Boolean) });
  await conserva();
  aggiorna(false);
}

function nuovaLista(d, criteri) {
  r.prima = r.righe.length ? { righe: r.righe, criteri: r.criteri, passi: r.passi } : null;
  Object.assign(r, { criteri, righe: d.righe, passi: d.passi, avvisi: d.avvisi });
  d.avvisi.forEach((a) => dico(a, { esterno: true }));
  if (!d.righe.length) dico("Non ho trovato imprese con questi criteri. Prova un altro paese, una città o un prodotto vicino.", { suggerimenti: io.esempi });
}

async function esporta(formato) {
  const righe = inTabella();
  if (!righe.length) { avvisa("Non ci sono imprese da esportare."); return; }
  try {
    const dati = await durante(`Preparo il file ${FORMATI[formato]}`, "composing", async (segnale) => (await chiama("esporta", { formato, criteri: r.criteri, imprese: righe }, { segnale })).blob());
    const a = document.createElement("a");
    a.href = URL.createObjectURL(dati);
    a.download = `${titolo(r.criteri).toLowerCase().normalize("NFD").replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "imprese"}.${formato}`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    const google = righe.filter((x) => x.solo_google).length;
    dico(`File ${FORMATI[formato]} pronto con ${imprese(righe.length)}.` + (google ? ` Per ${google} note solo da Google Maps il file contiene il collegamento alla scheda: i dati compaiono dopo la verifica.` : ""));
    await conserva();
    aggiorna(false);
  } catch (e) { if (e.name !== "AbortError") avvisa(e.message); }
}

function annulla() {
  if (!r.prima) { r.messaggi.at(-1).testo = "Non c’è una lista precedente."; return; }
  const { righe, criteri, passi } = r;
  Object.assign(r, r.prima, { prima: { righe, criteri, passi } });
}

const AZIONI = {
  filtra(d) {
    r.prima = { righe: r.righe, criteri: r.criteri, passi: r.passi };
    const prima = visibili(r);
    r.criteri = d.risposta.criteri;
    r.messaggi.at(-1).testo += ` ${differenza(prima, visibili(r))}${senzaControllo(r.righe) ? VECCHIA : ""}`;
  },
  perche(d) {
    const { testo, escludi } = spiega(r, d.risposta.nome);
    const m = r.messaggi.at(-1);
    m.testo = testo;
    if (!escludi) return;
    r.prima = { righe: r.righe, criteri: r.criteri, passi: r.passi };
    const prima = visibili(r);
    r.criteri = { ...r.criteri, escludi: [r.criteri.escludi, escludi].filter(Boolean).join(", ").slice(0, 120) };
    m.testo += ` ${differenza(prima, visibili(r))}${senzaControllo(r.righe) ? VECCHIA : ""}`;
  },
  annulla,
  scegli_formato() { r.messaggi.at(-1).formati = true; },
  scheda(d) {
    const cercata = d.risposta.nome.toLocaleLowerCase("it");
    const trovata = r.righe.find((x) => x.nome.toLocaleLowerCase("it").includes(cercata));
    if (trovata) scheda(trovata); else r.messaggi.at(-1).testo = "Nella lista non trovo un’impresa con questo nome.";
  },
};

/** Paese senza fonti: le cerca, racconta che cosa trova, poi esegue la ricerca comunque. */
async function scopriECerca(paese, criteri) {
  // I nomi delle fonti vengono da fuori: restano a schermo e non tornano al modello.
  const racconta = (testo) => { dico(testo, { esterno: true }); conversazione(); };
  try {
    await scopri(paese, durante, racconta);
  } catch (e) {
    racconta(e.name === "AbortError" ? "Salto la ricerca di nuove fonti. Continuo con quelle che ho." : e.name === "TimeoutError" ? "La ricerca di nuove fonti richiede più tempo del previsto. Riprendo la prossima volta, ora continuo con quelle che ho." : "La ricerca di nuove fonti si è interrotta. Continuo con quelle che ho.");
  }
  return durante("Consulto le fonti", "searching", (segnale) => json("ricerca", { criteri }, { segnale }));
}

async function ricevi(d) {
  const { azione, testo, suggerimenti, criteri, formato, in_sospeso } = d.risposta;
  // Una domanda in attesa resta valida finché la ricerca parte o la lista cambia.
  if (in_sospeso) r.sospeso = criteri; else if (["cerca", "filtra", "annulla"].includes(azione)) r.sospeso = null;
  dico(testo, { suggerimenti });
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

async function invia(testo, file) {
  if (lavoro || (!file && !testo.trim())) return;
  schermo(false);
  let arrivata = false;
  const storia = r.messaggi.filter((m) => !m.esterno).slice(-8).map((m) => ({ da: m.da, testo: m.testo.slice(0, 1500) }));
  r.messaggi.push({ da: "utente", testo: file ? `Importa ${file.name}` : testo.trim() });
  $("#msg").value = "";
  conversazione();
  try {
    const d = await durante(file ? "Leggo il file" : "Consulto le fonti", "searching", (segnale) => {
      if (!file) return json("chat", { testo, criteri: { ...vuoti, ...r.criteri }, imprese: r.righe.length, sospeso: r.sospeso ?? null, storia }, { segnale });
      const modulo = new FormData();
      modulo.append("file", file);
      modulo.append("criteri", JSON.stringify(r.criteri));
      return json("infocamere", modulo, { segnale });
    });
    if (file) d.risposta = { azione: "cerca", testo: "Ho letto il file.", criteri: { ...r.criteri, paese: "IT" } };
    arrivata = true;
    await ricevi(d);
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
  apriPannello("Ricerche", tutte.length ? `<p>Salvate in questo browser.</p>${tutte.map((x) => `<div class="salvata"><button class="history" data-apri="${x.id}"><b>${esc(x.criteri.paese ? titolo(x.criteri) : x.messaggi[0]?.testo)}</b><small>${new Date(x.quando).toLocaleDateString("it")} · ${imprese(x.righe.length)}</small></button><button data-elimina="${x.id}" aria-label="Elimina la ricerca">${icona("close")}</button></div>`).join("")}`
    : "<p>Non ci sono ricerche salvate in questo browser.</p>");
}

function apriFonti() {
  const voci = FONTI.map(([nome, testo, url]) => `<div class="ref"><a href="${url}" target="_blank" rel="noopener noreferrer">${nome}${icona("ext")}</a><small>${io.fonti.includes(nome) ? "Attiva" : "Non attiva"}</small><p>${testo}</p></div>`);
  apriPannello("Fonti", `<p>Scout sceglie le fonti in base a paese, ruolo e prodotto.</p>${voci.join("")}`);
}

document.addEventListener("click", async (e) => {
  const t = e.target.closest("button");
  if (!t || t.disabled || lavoro) return;
  const d = t.dataset;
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
$("#nuova").onclick = () => { r = nuova(); schermo(false); aggiorna(); $("#msg").focus(); };
$("#export").onclick = () => { schermo(false); dico("In quale formato vuoi la lista?", { formati: true }); conversazione(); };
$("#verifica").onclick = () => { schermo(false); verificaEChiedi(Infinity); };
$("#ricerche").onclick = apriRicerche;
$("#fonti").onclick = apriFonti;
$("#impostazioni").onclick = () => apriImpostazioni(io.utente === "admin", async () => { io = await json("stato"); usaMappa(io.mappa); conversazione(); }).catch((e) => avvisa(e.message));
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
  try { await chiama("uscita", {}); } catch { avvisa("Uscita non riuscita. Controlla la rete e riprova."); return; }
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
  document.body.classList.remove("attesa");
  aggiorna();
}
entra().catch((e) => { mostraAccesso(); if (e.codice !== 401) $("#errore").innerHTML = frase(e.message); });
