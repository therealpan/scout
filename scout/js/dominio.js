// Nomi di dominio leggibili: "xn--grden-mra.fi" diventa "gården.fi" (RFC 3492).
// Solo per il testo mostrato: i collegamenti usano sempre l’indirizzo originale.
// Come fanno i browser, un nome che mescola alfabeti diversi resta in forma xn--,
// perché lettere simili di alfabeti diversi possono imitare un altro sito. Restano xn--
// anche i nomi tutti in cirillico, greco o armeno: molte loro lettere imitano quelle latine.

const BASE = 36;
const T_MIN = 1;
const T_MAX = 26;
const SKEW = 38;
const DAMP = 700;
const ALFABETI = ["Latin", "Arabic", "Hebrew", "Hangul", "Thai", "Devanagari"]
  .map((a) => new RegExp(`^[\\p{Script=${a}}\\d-]+$`, "u"));
const GIAPPONESE_CINESE = /^[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\d-]+$/u;

function adatta(delta, punti, primo) {
  let d = primo ? Math.floor(delta / DAMP) : delta >> 1;
  d += Math.floor(d / punti);
  let k = 0;
  while (d > ((BASE - T_MIN) * T_MAX) >> 1) {
    d = Math.floor(d / (BASE - T_MIN));
    k += BASE;
  }
  return k + Math.floor(((BASE - T_MIN + 1) * d) / (d + SKEW));
}

function cifra(c) {
  if (c >= 48 && c <= 57) return c - 22;
  if (c >= 97 && c <= 122) return c - 97;
  return BASE;
}

/** Decodifica un'etichetta senza il prefisso xn--; null se non è valida. */
function decodifica(testo) {
  const fine = testo.lastIndexOf("-");
  const uscita = [...testo.slice(0, Math.max(fine, 0))].map((c) => c.codePointAt(0));
  if (uscita.some((c) => c >= 128)) return null;
  let [n, i, bias] = [128, 0, 72];
  for (let p = fine > 0 ? fine + 1 : 0; p < testo.length;) {
    const prima = i;
    for (let w = 1, k = BASE; ; k += BASE) {
      if (p >= testo.length) return null;
      const d = cifra(testo.charCodeAt(p++));
      if (d >= BASE) return null;
      i += d * w;
      const soglia = k <= bias ? T_MIN : k >= bias + T_MAX ? T_MAX : k - bias;
      if (d < soglia) break;
      w *= BASE - soglia;
      if (i > 0x10ffff * 64) return null;
    }
    bias = adatta(i - prima, uscita.length + 1, prima === 0);
    n += Math.floor(i / (uscita.length + 1));
    i %= uscita.length + 1;
    if (n > 0x10ffff) return null;
    uscita.splice(i++, 0, n);
  }
  return String.fromCodePoint(...uscita);
}

function etichetta(parte) {
  if (!/^xn--/i.test(parte)) return parte;
  let chiara = null;
  try { chiara = decodifica(parte.slice(4).toLowerCase()); } catch { chiara = null; }
  if (!chiara) return parte;
  return ALFABETI.some((r) => r.test(chiara)) || GIAPPONESE_CINESE.test(chiara) ? chiara : parte;
}

/** Il nome di dominio da mostrare: le etichette xn-- leggibili, il resto com'è. */
export const nomeDominio = (host) => String(host ?? "").split(".").map(etichetta).join(".");

/** L'indirizzo da mostrare: solo il dominio cambia, percorso e parametri restano. */
export function indirizzoLeggibile(url) {
  const testo = String(url ?? "");
  const m = /^(https?:\/\/)([^/?#:]+)/i.exec(testo);
  return m ? m[1] + nomeDominio(m[2]) + testo.slice(m[0].length) : testo;
}
