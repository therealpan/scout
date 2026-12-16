// Le stesse funzioni della pagina, per la batteria: righe visibili, differenza, risposta su un'impresa.
import { differenza, senzaControllo, spiega, visibili } from "../scout/js/filtri.js";

let dati = "";
for await (const pezzo of process.stdin) dati += pezzo;
const { righe, criteri, prima, nome, lingua = "it" } = JSON.parse(dati);
// La lingua della batteria, come la conserverebbe il browser.
globalThis.localStorage = { getItem: () => lingua, setItem: () => {} };
const stato = { righe, criteri };
const indici = (lista) => lista.map((x) => righe.indexOf(x));
const fuori = { visibili: indici(visibili(stato)), vecchia: senzaControllo(righe) };
if (prima) fuori.differenza = differenza(prima.map((k) => righe[k]), visibili(stato));
if (nome) fuori.spiega = spiega(stato, nome);
process.stdout.write(JSON.stringify(fuori));
