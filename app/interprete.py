# pyright: strict
"""Motore a regole: traduce una frase in criteri. Funziona anche senza modello."""

import re
from dataclasses import dataclass, field
from datetime import date

from .dogane import MESI, sposta_mese
from .modelli import Criteri
from .prodotti import (
    in_elenco,
    nome_paese,
    paese_valido,
    parola_locale,
    piano,
    trova_paesi,
    trova_prodotto,
)
from .zone_it import nominata

FORNITORE = re.compile(r"\b(fornitor\w*|produttor\w*|produc(?:e|ono|ers?)\b|supplier\w*|manufacturer\w*|fabbric\w*|pastifici\w*|"
                       r"torrefazion\w*|caseific\w*|cantin[ae])\b")  # fmt: skip
CLIENTE = re.compile(r"\b(buyer\w*|comprator\w*|client[ei]|acquirent\w*|importat\w*|importa(?:no)?|"
                     r"grossist\w*|distribut\w*|chi (?:compra|acquista|importa)|rivenditor\w*|"
                     r"wholesale\w*)\b")  # fmt: skip
# «Imprese farmaceutiche», «industrie alimentari»: chi produce. Un negozio nominato vale di più.
INDUSTRIA = re.compile(r"\b(?:industri[ae]|manifattur\w+|farmaceutic\w+)\b")
# Chi vuole vendere cerca clienti, anche se nomina un produttore.
VENDERE = re.compile(r"\b(?:a chi|cui) (?:\w+ )?vend\w+|\bchi potrebbe (?:compr|acquist|import)\w+|"
                     r"\b(?:voglio|vorrei|vorremmo|vogliamo|devo|dobbiamo|posso|possiamo) vender(?:e|l[oaie])\b|"
                     r"\b(?:per|dove) vendere\b")  # fmt: skip
MANDANTE = re.compile(r"(?:seguo|seguendo|siamo|sono|rappresento|lavoro per|per)\s+(?:un[ao]?|il|la)?\s*"
                      r"(?:pastific|produttor|fornitor|importator|distributor|torrefazion)")  # fmt: skip
# Paesi con elenchi doganali di imprese consultabili per codice HS.
CON_DOGANE = ("GB", "CA")
LOCALI = re.compile(
    r"\b(gelateri[ea]|enotec(?:a|he)|ristorant[ei]|pizzeri[ea]|trattori[ea]|negozi\w*|caffetteri[ea]|"
    r"hotel|alberg\w+|gastronomi[ea]|salumeri[ea])\b"
)
CITTA = {
    "londra": "GB", "manchester": "GB", "parigi": "FR", "lione": "FR", "nizza": "FR",
    "marsiglia": "FR", "berlino": "DE", "amburgo": "DE", "francoforte": "DE", "colonia": "DE",
    "monaco di baviera": "DE", "vienna": "AT", "zurigo": "CH", "ginevra": "CH", "lugano": "CH",
    "madrid": "ES", "barcellona": "ES", "lisbona": "PT", "amsterdam": "NL", "bruxelles": "BE",
    "praga": "CZ", "oslo": "NO", "helsinki": "FI", "dublino": "IE", "varsavia": "PL",
    "roma": "IT", "milano": "IT", "torino": "IT", "napoli": "IT", "bologna": "IT", "genova": "IT",
    "firenze": "IT", "venezia": "IT", "prato": "IT", "parma": "IT", "bari": "IT", "palermo": "IT", "catania": "IT",
    "stoccarda": "DE", "dusseldorf": "DE", "lipsia": "DE", "dresda": "DE", "salisburgo": "AT", "graz": "AT",
    "basilea": "CH", "losanna": "CH", "berna": "CH", "bordeaux": "FR", "tolosa": "FR", "strasburgo": "FR",
    "cannes": "FR", "valencia": "ES", "siviglia": "ES", "anversa": "BE", "rotterdam": "NL",
    "brno": "CZ", "bergen": "NO", "stoccolma": "SE", "copenaghen": "DK", "atene": "GR", "edimburgo": "GB",
    "birmingham": "GB", "cracovia": "PL", "budapest": "HU", "bratislava": "SK", "riga": "LV", "tallinn": "EE", "verona": "IT", "sanremo": "IT", "imperia": "IT",
    "dubai": "AE", "toronto": "CA", "montreal": "CA", "new york": "US",
}  # fmt: skip
NOMI_MESI = [
    "gennaio",
    "febbraio",
    "marzo",
    "aprile",
    "maggio",
    "giugno",
    "luglio",
    "agosto",
    "settembre",
    "ottobre",
    "novembre",
    "dicembre",
]
TRIMESTRI = ["primo", "secondo", "terzo", "quarto"]
FILTRI = (
    "ricorrenti",
    "con_sito",
    "con_contatti",
    "solo_verificate",
    "cap",
    "limite",
    "escludi",
    "scartate",
)
RICERCA = (
    "paese",
    "ruolo",
    "prodotto",
    "termine",
    "luogo",
    "hs",
    "nace",
    "osm",
    "cf",
    "da_mese",
    "a_mese",
)


@dataclass
class Lettura:
    """Campi riconosciuti nella frase, e domanda da porre se la frase è ambigua."""

    campi: dict[str, object] = field(default_factory=dict[str, object])
    domanda: str = ""
    ruolo_incerto: bool = False
    scelte: list[str] = field(default_factory=list[str])


def _leggi_ruolo(s: str, lettura: Lettura) -> None:
    if CLIENTE.search(s):
        lettura.campi["ruolo"] = "buyer"
    elif FORNITORE.search(s):
        lettura.campi["ruolo"] = "supplier"
    elif LOCALI.search(s):
        lettura.campi["ruolo"] = "tutti"
    elif INDUSTRIA.search(s):
        lettura.campi["ruolo"] = "supplier"
    # L'impresa per cui si lavora non è quella cercata.
    if MANDANTE.search(s) and not re.search(
        r"\b(importatori|distributori|grossisti|buyer|client[ei]|compratori|acquirenti)\b", s
    ):
        lettura.campi.pop("ruolo", None)
        lettura.ruolo_incerto = True
    if VENDERE.search(s):
        lettura.campi["ruolo"] = "buyer"
        lettura.ruolo_incerto = False


def _leggi_paese(s: str, originale: str, lettura: Lettura) -> None:
    citta = next((c for c in sorted(CITTA, key=len, reverse=True) if re.search(rf"\b{c}\b", s)), "")
    paesi = trova_paesi(s)
    if len(paesi) > 1 and "IT" in paesi and not re.search(r"\be (?:in )?italia\b|italia e ", s):
        # «Pasta italiana nel Regno Unito»: l'Italia è l'origine del prodotto, non il mercato.
        paesi.remove("IT")
    if len(paesi) > 1:
        lettura.domanda = "Lavoro su un paese alla volta. Da quale cominciamo?"
        lettura.scelte = [nome_paese(p) for p in paesi]
        return
    regione = "" if citta else nominata(re.split(r"\b(?:siamo|sono|azienda) (?:di|in|a)\b", s)[0])
    if regione and paesi in ([], ["IT"]):
        lettura.campi |= {"luogo": regione, "paese": "IT"}
        return
    if citta:
        lettura.campi["luogo"] = citta.title().replace(" Di ", " di ")
        if re.search(rf"\bprovincia di {citta}\b", s):
            lettura.campi["luogo"] = f"provincia di {lettura.campi['luogo']}"
        if not paesi or paesi == ["IT"]:
            paesi = [CITTA[citta]]
    if paesi:
        lettura.campi["paese"] = paesi[0]
    if not citta:
        zona = re.search(
            r"\b(?:a|ad|zona|città di|provincia di) ([A-ZÀ-Ü][\w'\u2019-]+(?: [A-ZÀ-Ü][\w'\u2019-]+)?)",
            originale,
        )
        if zona and not trova_paesi(zona[1]):
            lettura.campi["luogo"] = zona[1]


def _leggi_codici(s: str, lettura: Lettura) -> None:
    modelli = {
        "hs": r"\bhs(?:6)?[ :\-]*(\d{6})\b",
        "nace": r"\b(?:nace|ateco|naf|sic)[ :]*(\d{2}(?:\.?\d{1,2})?)\b",
        "cap": r"\bcap[ :]*(\d{2,5})\b",
        "cf": r"\b(?:cf|codice fiscale|partita iva|p\.? ?iva)[ :]*(\d{11})\b",
    }
    for campo, modello in modelli.items():
        m = re.search(modello, s)
        if m:
            lettura.campi[campo] = m[1]
    nace = str(lettura.campi.get("nace", ""))
    if nace[2:] and "." not in nace:
        lettura.campi["nace"] = f"{nace[:2]}.{nace[2:]}"
    if "cf" in lettura.campi:
        lettura.campi.setdefault("paese", "IT")
        lettura.campi.setdefault("ruolo", "tutti")
    if "hs" in lettura.campi:
        lettura.campi.setdefault("ruolo", "buyer")


def _leggi_periodo(s: str, lettura: Lettura, oggi: date) -> None:
    ultimi = re.search(r"ultim[io] (\d{1,2}) mesi", s)
    if ultimi:
        fine = sposta_mese(oggi.year * 100 + oggi.month, -2)
        quanti = max(1, min(12, int(ultimi[1])))
        lettura.campi |= {"da_mese": sposta_mese(fine, 1 - quanti), "a_mese": fine}
        return
    anno = re.search(r"\b(20[12]\d)\b", s)
    if not anno:
        return
    trovati = [
        n
        for n, (lungo, corto) in enumerate(zip(NOMI_MESI, MESI, strict=True), 1)
        if re.search(rf"\b(?:{lungo}|{corto})\b", s)
    ]
    trimestre = re.search(r"\b(primo|secondo|terzo|quarto) trimestre|\bq([1-4])\b", s)
    if trimestre:
        n = int(trimestre[2] or TRIMESTRI.index(str(trimestre[1])) + 1)
        trovati = [n * 3 - 2, n * 3]
    primo, ultimo = (trovati[0], trovati[-1]) if trovati else (1, 12)
    lettura.campi |= {"da_mese": int(anno[1]) * 100 + primo, "a_mese": int(anno[1]) * 100 + ultimo}


_FILTRI_SI = {
    "ricorrenti": r"ogni mese|tutti i mesi|continuativ|regolar|ricorrent|costant|mensil",
    "con_sito": r"con (?:un |il )?sito|solo .*\bsito|hanno (?:il |un )?sito",
    "con_contatti": r"con (?:una? |la |i )?(?:e-?mail|contatt|telefono)|hanno (?:una? )?(?:e-?mail|telefono)",
    "solo_verificate": r"(?:solo|soltanto|mostra\w*|quelle|imprese|aziende)\b.*\bverificat",
    "scartate": r"\bscartat[ei]\b",
}


# «Escludi le farmacie dalla lista», «togli supermercati e coop»: voci da nascondere dalla lista.
ESCLUDI = re.compile(
    r"(?<!non )\b(?:escludi|escludere|togli|rimuovi|tranne)\s+(?:anche\s+)?(?:tutt[ie]\s+)?"
    r"([a-z][a-z' ,]{1,80}?)\s*(?:dalla lista|dall'elenco|dai risultati|[.;!?]|$)"
)
ARTICOLI = re.compile(r"^(?:(?:le|la|il|i|gli|lo|dei|delle|degli)\s+|l')+")
VOCE_MIN = 3
NON_VOCI = re.compile(
    r"\bfiltr|\blimit|\bcap\b|\bsito\b|contatt|verificat|ricorrent|duplicat|doppion|scartat|senza\b"
)
# «Escludi le farmacie, lascia solo le farmaceutiche»: dopo la virgola non è più una voce.
FINE_VOCI = re.compile(
    r"^(?:lascia\w*|tien\w*|tenendo|mantien\w*|sol[oa]|soltanto|ma|mostra\w*|voglio|cerca\w*|rest\w*)\b"
)
# «Non farmacie», «non le farmacie»: ciò che si nega non è il settore cercato.
NEGATO = re.compile(r"\bnon\s+(?:(?:le|la|il|i|gli|lo)\s+|l')?[a-z]+")
# «Togli le imprese senza sito»: resta il filtro che chiede il sito.
TOGLI_SENZA = re.compile(
    r"\b(?:togli|escludi|rimuovi|nascondi)\w*\b.*\bsenza\s+(?:(?:il|un|una|i)\s+|l')?(\w+)"
)


def senza_esclusi(s: str) -> str:
    """Il testo senza le voci escluse o negate, da cui si leggono ruolo, paese e prodotto."""
    return NEGATO.sub(" ", ESCLUDI.sub(" ", s))


def _leggi_esclusi(s: str, lettura: Lettura) -> None:
    m = ESCLUDI.search(s)
    if not m or NON_VOCI.search(m[1]):
        return
    voci: list[str] = []
    for parte in re.split(r",|\be\b|\bed\b", m[1]):
        voce = ARTICOLI.sub("", parte.strip())
        if FINE_VOCI.match(voce):
            break
        voci.append(voce)
    if voci := [v for v in voci if len(v) >= VOCE_MIN]:
        lettura.campi["escludi"] = ", ".join(voci)[:120]


def _leggi_filtri(s: str, lettura: Lettura) -> None:
    _leggi_esclusi(s, lettura)
    senza = TOGLI_SENZA.search(s)
    if senza and re.match(r"sito|contatt|e-?mail|telefon", senza[1]):
        lettura.campi["con_sito" if senza[1] == "sito" else "con_contatti"] = True
        return
    toglie = re.search(r"\b(togli|rimuovi|senza il filtro|anche (?:quelle )?(?:non|senza))\b", s)
    for campo, modello in _FILTRI_SI.items():
        if re.search(modello, s) or (toglie and re.search(campo.split("_")[-1][:6], s)):
            lettura.campi[campo] = not toglie
    if toglie and re.search(r"\bcap\b", s):
        lettura.campi["cap"] = ""
    if re.search(r"(?:togli|senza).*limit", s):
        lettura.campi["limite"] = 0
        return
    n = re.search(
        r"\b(?:prim[ie]|massimo|fino a|limita a|dammi|sol[oi]|top|cerca\w*|trova\w*|mostra\w*|voglio)"
        r"\s+(\d{1,4})\b(?! mes)|\b(\d{1,4})\s+(?:imprese|aziende|produttori|buyer|importatori|"
        r"distributori|risultati|fornitori)\b",
        s,
    )
    if n:
        lettura.campi["limite"] = max(1, min(2000, int(n[1] or n[2])))


def leggi(testo: str, oggi: date | None = None) -> Lettura:
    tutto = piano(testo)
    s = senza_esclusi(tutto)
    lettura = Lettura()
    _leggi_ruolo(s, lettura)
    _leggi_paese(s, testo, lettura)
    prodotto = trova_prodotto(s)
    if prodotto:
        lettura.campi["prodotto"] = prodotto.nome
    nome = re.search(
        r"(?:nel nome|nome contiene|ragione sociale contiene|con la parola)[ :]*[«“\"']?([\w-]{3,42})",
        s,
    )
    if nome:
        lettura.campi["termine"] = nome[1]
    _leggi_codici(s, lettura)
    _leggi_periodo(s, lettura, oggi or date.today())
    _leggi_filtri(tutto, lettura)
    return lettura


def completa_da_prodotto(c: Criteri) -> Criteri:
    """Aggiunge i codici noti del prodotto, senza toccare quelli indicati dall'utente."""
    p = in_elenco(c.prodotto)
    if p is None:
        return c
    ufficio = p.osm.startswith("office=")
    produce = c.ruolo == "supplier" or (ufficio and c.ruolo != "buyer")
    nace = p.nace_produzione if produce else p.nace_ingrosso
    if c.ruolo == "tutti" and p.osm and not ufficio:
        nace = ""
    return c.model_copy(
        update={
            "hs": c.hs or (p.hs if c.ruolo == "buyer" and c.paese in CON_DOGANE else ""),
            "nace": c.nace or ("" if c.termine else nace),
            "termine": c.termine or parola_locale(p, c.paese),
            "osm": c.osm or p.osm,
        }
    )


def senza_mercato(c: Criteri) -> Criteri:
    """Prodotto e ruolo restano, il resto valeva solo per il paese precedente."""
    return Criteri(prodotto=c.prodotto, ruolo=c.ruolo)


def _decadono(c: Criteri, campi: dict[str, object]) -> set[str]:
    """Criteri vecchi che non valgono più dopo un cambio di paese, ruolo o prodotto."""
    attuali = c.model_dump()
    cambiati = {
        k
        for k in ("paese", "ruolo", "prodotto")
        if campi.get(k) and attuali[k] and campi[k] != attuali[k]
    }
    via: set[str] = set()
    if cambiati:
        via = {"hs", "nace", "termine", "varianti", "osm", "cf", *FILTRI}
        if not c.prodotto and not campi.get("prodotto"):
            # Il settore è noto solo dal suo codice, che vale in ogni paese.
            via -= {"hs", "nace"}
        elif cambiati == {"ruolo"} and not in_elenco(c.prodotto):
            # La parola indicata dall'utente per un prodotto fuori elenco.
            via -= {"termine"}
    if "prodotto" not in cambiati:
        # Le voci escluse riguardano il settore: valgono anche in un altro paese o con un altro ruolo.
        via.discard("escludi")
    # Una richiesta intera, o un altro paese, non eredita la città di quella prima.
    if c.paese and campi.get("paese") and (campi.get("prodotto") or "paese" in cambiati):
        via.add("luogo")
    return via


def applica(c: Criteri, campi: dict[str, object]) -> Criteri:
    """Nuovi criteri validati. Se cambia il prodotto, il paese o il ruolo decadono i codici vecchi."""
    vuoto = Criteri().model_dump()
    nuovi = c.model_dump() | {k: vuoto[k] for k in _decadono(c, campi)} | campi
    if nuovi["paese"] and not paese_valido(str(nuovi["paese"])):
        nuovi["paese"] = ""
    return Criteri.model_validate(nuovi)
