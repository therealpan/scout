// Nuove fonti per paese: ricerca con avanzamento in chat e gestione per l’amministratore.
import { $, avvisa, esc, frase, json } from "./comune.js";

// Oltre questo tempo le altre candidate si provano alla prossima ricerca nel paese.
const TEMPO = 180000;

export async function scopri({ paese, nome }, durante, racconta) {
  racconta(`${nome}: non ho ancora una fonte dedicata. Cerco registri e dati aperti ufficiali.`);
  const inizio = Date.now();
  const entro = (segnale) => AbortSignal.any([segnale, AbortSignal.timeout(Math.max(1, TEMPO - (Date.now() - inizio)))]);
  const { candidate } = await durante(`Cerco fonti ufficiali: ${nome}`, "searching", (segnale) => json("fonti/scopri", { paese }, { segnale: entro(segnale) }), "Salta");
  for (const { id, nome: fonte } of candidate) {
    if (Date.now() - inizio > TEMPO) break;
    const d = await durante(`Provo «${fonte}» su un campione`, "connecting", (segnale) => json("fonti/prova", { paese, candidata: id }, { segnale: entro(segnale) }), "Salta");
    if (d.esito === "aggiunta") {
      racconta(`Ho trovato e aggiunto «${fonte}». Da ora la uso per ogni ricerca in questo paese.`);
      return;
    }
    racconta(d.esito === "da_integrare" ? `«${fonte}» è utile ma non subito. ${d.messaggio} L’ho messa tra le fonti da integrare.` : `«${fonte}» non è utilizzabile. ${d.messaggio}`);
  }
  racconta(`${nome}: nessuna fonte aperta utilizzabile subito. Continuo con le fonti internazionali.`);
}

const STATI = { attiva: "Attiva", disattivata: "Disattivata", da_integrare: "Da integrare", approvata: "Integrazione approvata" };
const AZIONI = { attiva: ["disattivata", "Disattiva"], disattivata: ["attiva", "Riattiva"], da_integrare: ["approvata", "Approva integrazione"] };

const data = (d) => (d ? new Date(d).toLocaleDateString("it") : "");
const scheda = (f) => `<div class="ref" data-codice="${esc(f.codice)}"><b>${esc(f.nome_paese)}</b>
<a href="${esc(f.pagina)}" target="_blank" rel="noopener noreferrer">${esc(f.nome)}</a>
<small>${[STATI[f.stato], f.accesso, f.provata && `prova del ${data(f.provata)}`].filter(Boolean).join(" · ")}</small>
<p>${frase([f.esito, f.limiti].filter(Boolean).join(" ")).replace(/«(.*?)»/g, "«<bdi>$1</bdi>»")}</p>
${AZIONI[f.stato] ? `<button type="button" class="second" data-cambio="${AZIONI[f.stato][0]}">${AZIONI[f.stato][1]}</button>` : ""}
<button type="button" class="second" data-cambio="">Elimina</button></div>`;

const elenco = (d) => (d.fonti.length ? d.fonti.map(scheda).join("")
  : "<p>Nessuna fonte aggiunta finora. Scout le cerca alla prima ricerca in un paese che non copre ancora.</p>");

export const sezioneCatalogo = (d) => `<section class="modulo"><h2>Fonti aggiunte per paese</h2>
<p>Quelle attive sono già in uso. Quelle da integrare richiedono un lavoro dedicato: approvale per metterle in programma.</p><div id="catalogo">${elenco(d)}</div></section>`;

export function attivaCatalogo() {
  $("#catalogo").onclick = async (e) => {
    const { cambio: stato } = e.target.dataset;
    if (stato === undefined) return;
    if (!stato && !confirm("Eliminare questa fonte? Alla prossima ricerca Scout potrà cercarne altre per il paese.")) return;
    const percorso = `fonti/${e.target.closest("[data-codice]").dataset.codice}`;
    try {
      const d = await json(percorso, stato ? { stato } : {}, { metodo: stato ? "PUT" : "DELETE" });
      $("#catalogo").innerHTML = elenco(d);
      avvisa("Fonti aggiornate.");
    } catch (errore) { avvisa(errore.message); }
  };
}
