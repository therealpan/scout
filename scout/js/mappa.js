// Mappa delle imprese della lista: Leaflet nel pacchetto, mappe di fondo di OpenStreetMap.
// Si carica solo quando si apre: chi non la usa non scarica né la libreria né le tessere.
import { $, esc } from "./comune.js";
import { t } from "./lingua.js";

const BASE = "/scout/vendor/leaflet/";
let L = null;
let carta = null;
let strato = null;

async function libreria() {
  if (L) return L;
  const foglio = document.createElement("link");
  foglio.rel = "stylesheet";
  foglio.href = `${BASE}leaflet.css`;
  document.head.append(foglio);
  L = await import(`${BASE}leaflet-src.esm.js`).catch((e) => { foglio.remove(); throw e; });
  return L;
}

const aperta = () => !$("#mappa-area").hidden;

/** Ridisegna i punti delle imprese visibili; `apri` mostra la scheda di quella cliccata. */
export async function aggiornaMappa(righe, apri) {
  if (!aperta()) return;
  const l = await libreria().catch(() => null);
  if (!l) {
    $("#mappa-nota").textContent = t("Mappa non disponibile in questo momento.");
    return;
  }
  const posti = righe.filter((r) => Math.abs(r.lat) <= 90 && Math.abs(r.lon) <= 180 && r.lat && r.lon);
  $("#mappa-nota").textContent = posti.length === 1 ? t("1 impresa su {tutte} sulla mappa", { tutte: righe.length })
    : t("{n} imprese su {tutte} sulla mappa", { n: posti.length, tutte: righe.length });
  if (!carta) {
    carta = l.map($("#mappa-carta"), { scrollWheelZoom: false });
    l.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18,
      // La politica delle tessere chiede un Referer valido: la pagina altrimenti non ne manda.
      referrerPolicy: "strict-origin-when-cross-origin",
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a>',
    }).addTo(carta);
  }
  strato?.remove();
  strato = l.layerGroup(posti.map((r) => l.circleMarker([r.lat, r.lon], {
    radius: 7, weight: 2, color: "#0f3d5c", fillColor: "#e1bc74", fillOpacity: 0.9,
  }).bindTooltip(esc(r.nome)).on("click", () => apri(r)))).addTo(carta);
  carta.invalidateSize();
  if (posti.length) carta.fitBounds(l.latLngBounds(posti.map((r) => [r.lat, r.lon])).pad(0.2), { maxZoom: 13 });
  else carta.setView([45, 10], 4);
}

/** Apre o chiude la mappa sopra la lista. */
export function alternaMappa(righe, apri) {
  const area = $("#mappa-area");
  area.hidden = !area.hidden;
  $("#mappa").setAttribute("aria-pressed", String(!area.hidden));
  return aggiornaMappa(righe, apri);
}
