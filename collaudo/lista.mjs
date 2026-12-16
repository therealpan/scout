// Le stesse funzioni della pagina, per la batteria: righe visibili, differenza, risposta su un'impresa.
import { differenza, senzaControllo, spiega, visibili } from "../scout/js/filtri.js";

let dati = "";
for await (const pezzo of process.stdin) dati += pezzo;
const { righe, criteri, prima, nome } = JSON.parse(dati);
const stato = { righe, criteri };
const indici = (lista) => lista.map((x) => righe.indexOf(x));
const fuori = { visibili: indici(visibili(stato)), vecchia: senzaControllo(righe) };
if (prima) fuori.differenza = differenza(prima.map((k) => righe[k]), visibili(stato));
if (nome) fuori.spiega = spiega(stato, nome);
process.stdout.write(JSON.stringify(fuori));
