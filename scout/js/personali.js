// Chiavi, email e modello dell’utente. Le chiavi salvate non tornano mai al browser.
import { $, avvisa, esc, frase, json } from "./comune.js";
import { t } from "./lingua.js";

const GUIDE = {
  openrouter: ["Interpreta le tue richieste.", "https://openrouter.ai/settings/keys"],
  nebius: ["Legge le foto dei prodotti e interpreta le richieste con i modelli Nemotron.", "https://tokenfactory.nebius.com/"],
  google: ["Trova imprese su Google Maps. Serve «Places API (New)» con fatturazione attiva: limita la chiave a questa sola API.", "https://console.cloud.google.com/google/maps-apis/credentials"],
  companies_house: ["Registro imprese britannico, gratuito.", "https://developer.company-information.service.gov.uk/manage-applications"],
  infocamere: ["Registro imprese italiano, per codice fiscale.", "https://accessoallebanchedati.registroimprese.it/"],
  exa: ["Ricerca web a consumo, usata quando le altre fonti non trovano nulla.", "https://dashboard.exa.ai/api-keys"],
};

function stato(c) {
  if (c.finale) return t("La tua chiave termina con {finale}", { finale: `<b>${esc(c.finale)}</b>` });
  if (c.illeggibile) return t("La tua chiave non è più leggibile: inseriscila di nuovo");
  return c.comune ? t("Usi la chiave comune") : t("Nessuna chiave");
}

const riga = (c) => `<form class="chiave" data-servizio="${c.codice}">
<label for="k-${c.codice}">${esc(c.nome)}</label><p>${frase(t(GUIDE[c.codice][0]))} <a href="${GUIDE[c.codice][1]}" target="_blank" rel="noopener noreferrer">${t("Ottieni la chiave")}</a></p>
<p class="stato">${stato(c)}</p>
<div><input id="k-${c.codice}" type="password" autocomplete="off" spellcheck="false" minlength="16" maxlength="4000" required placeholder="${c.finale ? t("Incolla la nuova chiave") : t("Incolla la tua chiave")}">
<button class="primary">${c.finale ? t("Sostituisci") : t("Salva")}</button>${c.finale || c.illeggibile ? `<button type="button" class="second" data-via>${t("Elimina")}</button>` : ""}</div>
<p class="esito" role="status"></p></form>`;

const conto = (d) => (d.google_usate === null ? "" : `${t("Chiamate a Google di questo mese:")} <b>${d.google_usate}</b>`);

const EMAIL = (d) => `<label>${t("Email di contatto")}<input type="email" name="email" value="${esc(d.email)}" maxlength="120" autocomplete="email"></label>
<p>${t("Facoltativa. Scout la indica ai registri e ai siti che consulta per te, così chi li gestisce può contattarti.")}</p>`;

const CHIAVI = (d) => `<div class="modulo"><h3>${t("Le tue chiavi")}</h3><p>${t("Valgono solo per le tue ricerche. Sono cifrate sul server e dopo il salvataggio si vedono soltanto le ultime quattro cifre.")}</p>
<p id="conto-google">${conto(d)}</p></div><div id="chiavi">${d.chiavi.map(riga).join("")}</div>`;

const CONDIVISO = (d) => `<div class="modulo"><h3>${t("Chiavi")}</h3><p>${t("L’account guest è condiviso: non conserva chiavi né email personali.")} ${d.chiavi.some((c) => c.comune) ? t("Usa le chiavi comuni.") : t("Le chiavi comuni non sono attive per il guest.")}</p></div>`;

export function sezionePersonale(d) {
  return `<section id="personali"><form id="profilo" class="modulo"><h3>${t("Il tuo profilo")}</h3>
${d.condiviso ? "" : EMAIL(d)}
<label>${t("Modello")}<input name="modello" list="modelli-miei" value="${esc(d.modello)}" placeholder="${esc(d.modello_comune)}" maxlength="100" pattern="[\\w.\\-]+/[\\w.:\\-]+" title="${t("Formato: fornitore/modello")}"></label>
<datalist id="modelli-miei">${d.modelli.map((m) => `<option value="${esc(m)}">`).join("")}</datalist>
<p>${t("Lascia vuoto per usare quello predefinito.")} ${d.condiviso ? t("La scelta vale per tutti gli ospiti.") : t("Con la tua chiave OpenRouter puoi indicare qualsiasi modello.")}</p>
<button class="primary">${t("Salva profilo")}</button></form>
${d.condiviso ? CONDIVISO(d) : CHIAVI(d)}</section>`;
}

/** Cambia solo la riga toccata: ciò che si sta scrivendo altrove resta. */
function ridisegna(d, servizio) {
  $(`[data-servizio="${servizio}"]`).outerHTML = riga(d.chiavi.find((c) => c.codice === servizio));
  $("#conto-google").innerHTML = conto(d);
}

export function attivaPersonale() {
  $("#profilo").onsubmit = async (e) => {
    e.preventDefault();
    const { email, modello } = e.target.elements;
    try {
      await json("personali", { email: email?.value.trim() ?? "", modello: modello.value.trim() }, { metodo: "PUT" });
      avvisa(t("Profilo salvato."));
    } catch (errore) { avvisa(errore.message); }
  };
  if (!$("#chiavi")) return;
  $("#chiavi").onsubmit = async (e) => {
    e.preventDefault();
    const { servizio } = e.target.dataset;
    const bottone = e.target.querySelector(".primary");
    const etichetta = bottone.textContent;
    bottone.disabled = true;
    bottone.textContent = t("Verifico…");
    try {
      const d = await json(`personali/chiavi/${servizio}`, { valore: e.target.querySelector("input").value.trim() }, { metodo: "PUT" });
      ridisegna(d, servizio);
      const esito = $(`[data-servizio="${servizio}"] .esito`);
      esito.innerHTML = frase(d.messaggio);
      esito.dataset.esito = d.esito;
    } catch (errore) {
      bottone.disabled = false;
      bottone.textContent = etichetta;
      avvisa(errore.message);
    }
  };
  $("#chiavi").onclick = async (e) => {
    if (!e.target.matches("[data-via]")) return;
    if (!confirm(t("Eliminare questa chiave? Per usarla di nuovo dovrai reinserirla."))) return;
    const { servizio } = e.target.closest("form").dataset;
    try {
      ridisegna(await json(`personali/chiavi/${servizio}`, {}, { metodo: "DELETE" }), servizio);
      avvisa(t("Chiave eliminata."));
    } catch (errore) { avvisa(errore.message); }
  };
}
