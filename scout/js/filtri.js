// Filtri sulla lista già trovata. Si prova anche fuori dal browser: la lingua vi resta l’italiano.
import { lingua, t } from "./lingua.js";

const piano = (s) => (s ?? "").toLocaleLowerCase("it").normalize("NFD").replace(/[\u0300-\u036f]/g, "");
// Si confronta la parola senza l’ultima vocale: «farmacie» toglie «Farmacia Rossi» e lascia «Farmaci Srl».
// In inglese prima il plurale: «pharmacies» toglie «Pharmacy Ltd», «supermarkets» toglie «Supermarket».
// Il plurale inglese si toglie solo in inglese: in italiano «Metis» e «Avis» restano intere.
const radice = (parola) => {
  const p = lingua() === "en" && parola.length > 3 ? parola.replace(/ies$/, "y").replace(/(?<=[^s])s$/, "") : parola;
  return p.length > 4 ? p.replace(/[aeiou]$/, "") : p;
};
const radici = (c) => (c.escludi ?? "").split(",").map((v) => piano(v).trim()).filter(Boolean);
function esclusa(r, voci) {
  // Dell’attività conta la prima parola: «Farmacia» sì, «Forniture per farmacie» no.
  const testo = piano(`${r.nome} ${(r.attivita ?? "").split(/[\s(]/)[0]}`).replace(/[^a-z0-9']+/g, " ");
  const parole = testo.split(" ").map(radice);
  return voci.some((v) => (v.includes(" ") ? testo.includes(v) : parole.includes(radice(v))));
}

export function visibili({ righe, criteri: c }) {
  const mesi = new Set(righe.flatMap((r) => r.mesi)).size;
  const voci = radici(c);
  const trovate = righe.filter((r) => (!c.ricorrenti || (mesi > 0 && r.mesi.length === mesi))
    && (!c.con_sito || r.sito) && (!c.con_contatti || r.email || r.telefono)
    && (!c.solo_verificate || r.stato === "verificata")
    && (!c.cap || r.cap.replaceAll(" ", "").startsWith(c.cap.replaceAll(" ", "")))
    && (c.scartate || r.pertinenza !== "non_pertinente") && !esclusa(r, voci));
  return c.limite ? trovate.slice(0, c.limite) : trovate;
}

const imprese = (n) => (n === 1 ? t("1 impresa") : t("{n} imprese", { n }));

/** Cosa è cambiato nella lista, contando le imprese e non solo il totale. */
export function differenza(prima, dopo) {
  const restano = new Set(dopo), cerano = new Set(prima);
  const tolte = prima.filter((x) => !restano.has(x)).length;
  const entrate = dopo.filter((x) => !cerano.has(x)).length;
  const quante = dopo.length === 1 ? t("resta {imprese}", { imprese: imprese(1) }) : t("restano {imprese}", { imprese: imprese(dopo.length) });
  if (tolte && entrate) return t("Ne ho tolte {tolte} e ne sono entrate {entrate}: {quante}.", { tolte, entrate, quante });
  if (tolte) return t("Ne ho tolte {tolte}: {quante}.", { tolte, quante });
  if (entrate) return t("Ne sono entrate {entrate}: {quante}.", { entrate, quante });
  return t("Nessuna impresa è cambiata: {quante}.", { quante });
}

/** Lista fatta prima del controllo di pertinenza: nessuna impresa porta il giudizio. */
export const senzaControllo = (righe) => righe.length > 0 && righe.every((x) => x.pertinenza === undefined);

const GIUDIZI = {
  incerta: (x) => t(" Il controllo di pertinenza non ha potuto confermare che corrisponda alla richiesta ({perche}).", { perche: x.perche }),
  non_pertinente: (x) => t(" Il controllo di pertinenza l’aveva già scartata: {perche}.", { perche: x.perche }),
};

/** Risposta a «ma la coop?»: perché l’impresa è in lista e, se non è certo che serva, la toglie. */
export function spiega(r, nome) {
  const cercata = piano(nome).replace(/[^a-z0-9']+/g, " ").trim();
  const normale = (x) => piano(x.nome).replace(/[^a-z0-9']+/g, " ").trim();
  const parole = (x) => normale(x).split(" ").map(radice);
  const chiave = cercata.split(" ").filter((p) => p.length >= 3).map(radice);
  const cerca = (righe) => righe.find((x) => normale(x) === cercata)
    ?? righe.find((x) => normale(x).includes(cercata))
    ?? righe.find((x) => chiave.length && chiave.every((p) => parole(x).includes(p)));
  // Prima fra le imprese che si vedono: è di quelle che si chiede.
  const trovata = cerca(visibili(r)) ?? cerca(r.righe);
  if (!trovata) return { testo: t("Nella lista non trovo un’impresa con questo nome.") };
  const fonte = trovata.evidenze?.[0]?.titolo || trovata.registro || t("la fonte");
  const perche = trovata.attivita
    ? t("«{nome}» è in lista perché {fonte} la indica come «{attivita}».", { nome: trovata.nome, fonte, attivita: trovata.attivita })
    : t("«{nome}» è in lista perché {fonte} la indica.", { nome: trovata.nome, fonte });
  if (trovata.pertinenza === "pertinente") {
    return { testo: `${perche} ${t("Il controllo di pertinenza la considera adatta: {perche}. Se non ti serve, scrivi «escludi {nome}».", { perche: trovata.perche, nome: normale(trovata) })}` };
  }
  const giudizio = GIUDIZI[trovata.pertinenza]?.(trovata) ?? t(" La lista è stata fatta prima del controllo di pertinenza.");
  return { testo: `${perche}${giudizio}${t(" La tolgo dalla lista.")}`, escludi: normale(trovata) };
}
