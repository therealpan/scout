// Pagina Impostazioni: parte personale per tutti, parte di sistema per l’amministratore.
import { $, apriPannello, avvisa, chiudiPannello, esc, json } from "./comune.js";
import { cambiaLingua, lingua, sceltaLingua, t } from "./lingua.js";
import { attivaPersonale, sezionePersonale } from "./personali.js";
import { attivaCatalogo, sezioneCatalogo } from "./scoperta.js";

const NUMERI = {
  pausa_dominio: ["Pausa fra due richieste allo stesso sito (secondi)", 0.5, 30, 0.5],
  pagine_sito: ["Pagine lette per sito", 1, 10, 1],
  cache_ore: ["Conservazione delle ricerche (ore, 0 per disattivarla)", 0, 720, 1],
  risultati_max: ["Imprese per ricerca", 10, 2000, 10],
  verifica_auto: ["Imprese verificate subito dopo la ricerca", 0, 200, 1],
  sessione_ore: ["Durata della sessione (ore)", 1, 720, 1],
  guest_limite: ["Ricerche disponibili", 0, 1000, 1],
  guest_risultati: ["Imprese per ricerca del guest", 5, 500, 5],
  guest_esporta_giorno: ["File esportabili al giorno dal guest", 0, 1000, 1],
  esporta_giorno: ["File esportabili al giorno dall'amministratore", 0, 10000, 1],
  google_tetto_mese: ["Tetto mensile di chiamate", 0, 100000, 50],
  google_risultati: ["Schede per ricerca", 20, 60, 20],
  google_scheda_mese: ["Tetto mensile di schede Google aperte", 0, 100000, 1],
};
const PERIODI = { mai: "Mai, solo a mano", ora: "Ogni ora", giorno: "Ogni giorno", settimana: "Ogni settimana", mese: "Ogni mese" };
const FORMATI = { csv: "CSV", xlsx: "Excel", pdf: "PDF", json: "JSON" };

const casella = (nome, testo, attiva, gruppo = "") => `<label class="spunta"><input type="checkbox" name="${nome}" data-gruppo="${gruppo}" ${attiva ? "checked" : ""}>${esc(testo)}</label>`;

function modulo(d) {
  const v = d.valori;
  const numero = (k) => {
    const [testo, min, max, passo] = NUMERI[k];
    return `<label>${t(testo)}<input type="number" name="${k}" min="${min}" max="${max}" step="${passo}" value="${v[k]}" required></label>`;
  };
  return `<form id="modulo" class="modulo">
<h2>${t("Impostazioni di sistema")}</h2>
<h3>${t("Modello")}</h3>${casella("modello_attivo", t("Usa il modello quando le regole non bastano"), v.modello_attivo)}
<label>${t("Modello predefinito")}<input name="modello" list="modelli" value="${esc(v.modello)}" required maxlength="100" pattern="[\\w.\\-]+/[\\w.:\\-]+" title="${t("Formato: fornitore/modello")}"></label>
<datalist id="modelli">${d.modelli.map((m) => `<option value="${esc(m)}">`).join("")}</datalist>
<h3>${t("Account guest")}</h3>${casella("guest_attivo", t("Account attivo"), v.guest_attivo)}${numero("guest_limite")}
<label>${t("Azzeramento del conteggio")}<select name="guest_periodo">${Object.entries(PERIODI).map(([k, nome]) => `<option value="${k}" ${k === v.guest_periodo ? "selected" : ""}>${t(nome)}</option>`).join("")}</select></label>
${numero("guest_risultati")}${numero("guest_esporta_giorno")}${casella("guest_chiavi_comuni", t("Il guest può usare le chiavi comuni"), v.guest_chiavi_comuni)}<p class="conta">${t("Ricerche usate:")} <b id="usate">${d.guest_usate}</b><button type="button" class="second" id="azzera">${t("Azzera ora")}</button></p>
<h3>${t("Fonti attive")}</h3><div class="griglia">${Object.entries(d.fonti).map(([k, nome]) => casella(k, t(nome), v.fonti[k] ?? true, "fonti")).join("")}</div>
<h3>Google Maps</h3><p class="conta">${t("Chiamate di questo mese:")} <b>${d.google_usate}</b></p>${numero("google_tetto_mese")}${numero("google_risultati")}
<p class="conta">${t("Schede Google aperte questo mese:")} <b>${d.google_scheda_usate ?? 0}</b></p>${numero("google_scheda_mese")}
${casella("google_arricchisce", t("Cerca su Google il sito delle imprese che non lo indicano"), v.google_arricchisce)}
<h3>${t("Ritmo e risultati")}</h3>${["pausa_dominio", "pagine_sito", "cache_ore", "risultati_max", "verifica_auto", "sessione_ore"].map(numero).join("")}
<h3>${t("Formati di esportazione")}</h3><div class="griglia">${Object.entries(FORMATI).map(([k, nome]) => casella(k, nome, v.formati.includes(k), "formati")).join("")}</div>${numero("esporta_giorno")}
<h3>${t("Chiavi comuni")}</h3><p>${t("Servono a chi non ha una chiave propria. Si impostano su Vercel e qui non sono leggibili.")}</p><dl>${Object.entries(d.chiavi).map(([k, ok]) => `<dt>${esc(k)}</dt><dd>${ok ? t("Configurata") : t("Non configurata")}</dd>`).join("")}</dl>
<div class="salva"><button class="primary">${t("Salva impostazioni")}</button></div></form>`;
}

function raccogli(form) {
  const valori = { fonti: {}, formati: [] };
  for (const campo of form.elements) {
    if (!campo.name) continue;
    if (campo.dataset.gruppo === "fonti") valori.fonti[campo.name] = campo.checked;
    else if (campo.dataset.gruppo === "formati") { if (campo.checked) valori.formati.push(campo.name); }
    else if (campo.type === "checkbox") valori[campo.name] = campo.checked;
    else valori[campo.name] = campo.type === "number" ? Number(campo.value) : campo.value.trim();
  }
  return valori;
}

export async function apriImpostazioni(admin, alSalvataggio) {
  const [mie, sistema, catalogo] = await Promise.all([json("personali"), ...(admin ? [json("impostazioni"), json("fonti")] : [])]);
  const scelta = `<form class="modulo" id="scelta-lingua">${sceltaLingua()}</form>`;
  apriPannello(t("Impostazioni"), scelta + sezionePersonale(mie) + (sistema ? sezioneCatalogo(catalogo) + modulo(sistema) : ""));
  $("#lingua").onchange = (e) => { if (e.target.value !== lingua()) cambiaLingua(e.target.value); };
  attivaPersonale();
  if (!sistema) return;
  attivaCatalogo();
  $("#azzera").onclick = async () => {
    try {
      $("#usate").textContent = (await json("guest/azzera", {})).guest_usate;
      avvisa(t("Conteggio del guest azzerato."));
    } catch (e) { avvisa(e.message); }
  };
  $("#modulo").onsubmit = async (e) => {
    e.preventDefault();
    const valori = raccogli(e.target);
    if (!valori.formati.length) { avvisa(t("Lascia attivo almeno un formato di esportazione.")); return; }
    try {
      await json("impostazioni", valori, { metodo: "PUT" });
      chiudiPannello();
      avvisa(t("Impostazioni salvate."));
      alSalvataggio();
    } catch (errore) { avvisa(errore.message); }
  };
}
