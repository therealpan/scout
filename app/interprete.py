# pyright: strict
"""Motore a regole: traduce una frase in criteri. Funziona anche senza modello."""

import re
from dataclasses import dataclass, field
from datetime import date

from .dogane import MESI, sposta_mese
from .lingua import corrente, t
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

FORNITORE = re.compile(r"\b(fornitor\w*|produttor\w*|produc(?:e|ono|ers?)\b|supplier\w*|manufacturer\w*|exporters?|esportator\w*|fabbric\w*|pastifici\w*|"
                       r"torrefazion\w*|caseific\w*|cantin[ae])\b")  # fmt: skip
CLIENTE = re.compile(r"\b(buyer\w*|comprator\w*|client[ei]|acquirent\w*|importat\w*|importa(?:no)?|"
                     r"grossist\w*|distribut\w*|chi (?:compra|acquista|importa)|rivenditor\w*|"
                     r"wholesale\w*|importer\w*|customer\w*|retailer\w*|resellers?|who (?:buys?|imports?))\b")  # fmt: skip
# «Imprese farmaceutiche», «industrie alimentari»: chi produce. Un negozio nominato vale di più.
INDUSTRIA = re.compile(
    r"\b(?:industri[ae]|manifattur\w+|farmaceutic\w+|industr(?:y|ies|ial)|pharmaceutical\w*)\b"
)
# Chi vuole vendere cerca clienti, anche se nomina un produttore.
VENDERE = re.compile(r"\b(?:a chi|cui) (?:\w+ )?vend\w+|\bchi potrebbe (?:compr|acquist|import)\w+|"
                     r"\b(?:voglio|vorrei|vorremmo|vogliamo|devo|dobbiamo|posso|possiamo) vender(?:e|l[oaie])\b|"
                     r"\b(?:per|dove) vendere\b|\bwho (?:could|would|might|will) (?:buy|import)\b|"
                     r"\b(?:want|need|would like) to sell\b|\bwhere to sell\b")  # fmt: skip
MANDANTE = re.compile(r"(?:seguo|seguendo|siamo|sono|rappresento|lavoro per|per)\s+(?:un[ao]?|il|la)?\s*"
                      r"(?:pastific|produttor|fornitor|importator|distributor|torrefazion)")  # fmt: skip
# Paesi con elenchi doganali di imprese consultabili per codice HS.
CON_DOGANE = ("GB", "CA")
LOCALI = re.compile(
    r"\b(gelateri[ea]|enotec(?:a|he)|ristorant[ei]|pizzeri[ea]|trattori[ea]|negozi\w*|caffetteri[ea]|"
    r"hotel|alberg\w+|gastronomi[ea]|salumeri[ea]|ice cream (?:shops?|parlou?rs?)|wine (?:bars?|shops?)|"
    r"restaurants?|pizzerias?|shops?|stores?|cafes?|hotels?|delis?|delicatessens?)\b"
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
    # I nomi inglesi delle stesse città.
    "london": "GB", "paris": "FR", "lyon": "FR", "marseille": "FR", "toulouse": "FR", "strasbourg": "FR",
    "berlin": "DE", "hamburg": "DE", "frankfurt": "DE", "cologne": "DE", "munich": "DE", "stuttgart": "DE",
    "leipzig": "DE", "dresden": "DE", "zurich": "CH", "geneva": "CH", "basel": "CH", "lausanne": "CH",
    "bern": "CH", "salzburg": "AT", "barcelona": "ES", "seville": "ES", "lisbon": "PT", "brussels": "BE",
    "antwerp": "BE", "prague": "CZ", "warsaw": "PL", "krakow": "PL", "copenhagen": "DK", "stockholm": "SE",
    "athens": "GR", "edinburgh": "GB", "dublin": "IE", "rome": "IT", "milan": "IT", "turin": "IT",
    "naples": "IT", "florence": "IT", "venice": "IT", "genoa": "IT",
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
MONTHS = [
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
]
TRIMESTRI = ["primo", "secondo", "terzo", "quarto"]
QUARTERS = ["first", "second", "third", "fourth"]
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


def _paesi(s: str, originale: str) -> list[str]:
    paesi = trova_paesi(s)
    # «US» si riconosce solo nel testo originale, in maiuscolo.
    if (
        "US" not in paesi
        and "VI" not in paesi
        and not originale.isupper()
        and re.search(r"\bU\.?S\.?(?:A\.?)?\b", originale)
    ):
        paesi.append("US")
    return paesi


def _leggi_paese(s: str, originale: str, lettura: Lettura) -> None:
    citta = next((c for c in sorted(CITTA, key=len, reverse=True) if re.search(rf"\b{c}\b", s)), "")
    paesi = _paesi(s, originale)
    italia_mercato = r"\be (?:in )?italia\b|italia e |\band (?:in )?italy\b|italy and "
    if len(paesi) > 1 and "IT" in paesi and not re.search(italia_mercato, s):
        # «Pasta italiana nel Regno Unito»: l'Italia è l'origine del prodotto, non il mercato.
        paesi.remove("IT")
    if len(paesi) > 1:
        lettura.domanda = t("Lavoro su un paese alla volta. Da quale cominciamo?")
        lettura.scelte = [nome_paese(p) for p in paesi]
        return
    mittente = r"\b(?:siamo|sono|azienda) (?:di|in|a)\b|\bwe are (?:in|from)\b|\bbased in\b"
    regione = "" if citta else nominata(re.split(mittente, s)[0])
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
        # In inglese anche «in» introduce il luogo: «in Bavaria». Il paese si scarta subito dopo.
        prima = (
            r"in|around|near|city of|provincia di"
            if corrente() == "en"
            else r"a|ad|zona|città di|provincia di"
        )
        zona = re.search(
            rf"\b(?:{prima}) ([A-ZÀ-Ü][\w'\u2019-]+(?: [A-ZÀ-Ü][\w'\u2019-]+)?)",
            originale,
        )
        if zona and not trova_paesi(zona[1]):
            lettura.campi["luogo"] = zona[1]


def _leggi_codici(s: str, lettura: Lettura) -> None:
    modelli = {
        "hs": r"\bhs(?:6)?[ :\-]*(\d{6})\b",
        "nace": r"\b(?:nace|ateco|naf|sic)[ :]*(\d{2}(?:\.?\d{1,2})?)\b",
        "cap": r"\b(?:cap|postcode|post code|postal code|zip(?: code)?)[ :]*(\d{2,5})\b",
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
    ultimi = re.search(r"ultim[io] (\d{1,2}) mesi|last (\d{1,2}) months", s)
    if ultimi:
        fine = sposta_mese(oggi.year * 100 + oggi.month, -2)
        quanti = max(1, min(12, int(ultimi[1] or ultimi[2])))
        lettura.campi |= {"da_mese": sposta_mese(fine, 1 - quanti), "a_mese": fine}
        return
    anno = re.search(r"\b(20[12]\d)\b", s)
    if not anno:
        return
    trovati = [
        n
        for n, (lungo, corto, inglese) in enumerate(zip(NOMI_MESI, MESI, MONTHS, strict=True), 1)
        if re.search(rf"\b(?:{lungo}|{corto}|{inglese}|{inglese[:3]})\b", s)
    ]
    trimestre = re.search(
        r"\b(primo|secondo|terzo|quarto) trimestre|\bq([1-4])\b|\b(first|second|third|fourth) quarter",
        s,
    )
    if trimestre:
        n = int(
            trimestre[2]
            or (TRIMESTRI.index(trimestre[1]) if trimestre[1] else QUARTERS.index(trimestre[3])) + 1
        )
        trovati = [n * 3 - 2, n * 3]
    primo, ultimo = (trovati[0], trovati[-1]) if trovati else (1, 12)
    anni = re.findall(r"\b(20[12]\d)\b", s)
    inizio, fine = int(anni[0]), int(anni[-1])
    # «Da dicembre 2024 a gennaio 2025»: il primo mese nominato va col primo anno, l'ultimo con l'ultimo.
    if fine > inizio and trovati[1:]:
        primo, ultimo = _mese_di(s, anni[0]), _mese_di(s, anni[-1])
    lettura.campi |= {"da_mese": inizio * 100 + primo, "a_mese": fine * 100 + ultimo}


def _mese_di(s: str, anno: str) -> int:
    """Il mese scritto subito prima dell'anno: «dicembre 2024» dà 12."""
    voci = [
        (n, rf"\b(?:{lungo}|{corto}|{inglese}|{inglese[:3]})\b")
        for n, (lungo, corto, inglese) in enumerate(zip(NOMI_MESI, MESI, MONTHS, strict=True), 1)
    ]
    davanti = s[: s.index(anno)]
    posti = [(m.start(), n) for n, v in voci for m in re.finditer(v, davanti)]
    return max(posti)[1] if posti else 1


_FILTRI_SI = {
    "ricorrenti": r"ogni mese|tutti i mesi|continuativ|regolar|ricorrent|costant|mensil|every month|recurring",
    "con_sito": r"con (?:un |il )?sito|solo .*\bsito|hanno (?:il |un )?sito|with (?:a |the )?(?:web)?site|"
    r"(?:have|has) (?:a )?(?:web)?site",
    "con_contatti": r"con (?:una? |la |i )?(?:e-?mail|contatt|telefono)|hanno (?:una? )?(?:e-?mail|telefono)|"
    r"with (?:an? |the )?(?:e-?mails?|contacts?|phones?)",
    "solo_verificate": r"(?:solo|soltanto|mostra\w*|quelle|imprese|aziende)\b.*\bverificat|"
    r"(?:only|show)\b.*\bverified|verified only",
    "scartate": r"\bscartat[ei]\b|\bdiscarded\b",
}


# «Escludi le farmacie dalla lista», «togli supermercati e coop»: voci da nascondere dalla lista.
ESCLUDI = re.compile(
    r"(?<!non )(?<!not )(?<!n't )(?<!never )\b(?:escludi|escludere|togli|rimuovi|tranne|exclude|remove|except)\s+"
    r"(?:anche\s+)?(?:tutt[ie]\s+|all\s+)?"
    r"([a-z][a-z' ,]{1,80}?)\s*(?:dalla lista|dall'elenco|dai risultati|from the (?:list|results)|[.;!?]|$)"
)
ARTICOLI = re.compile(r"^(?:(?:le|la|il|i|gli|lo|dei|delle|degli|the)\s+|l')+")
VOCE_MIN = 3
NON_VOCI = re.compile(
    r"\bfiltr|\bfilter|\blimit|\bcap\b|\bsito\b|contatt|verificat|ricorrent|duplicat|doppion|scartat|"
    r"senza\b|\bwebsite|\bcontact|\bverified|\brecurring|\bdiscarded|\bwithout\b"
)
# «Escludi le farmacie, lascia solo le farmaceutiche»: dopo la virgola non è più una voce.
FINE_VOCI = re.compile(
    r"^(?:lascia\w*|tien\w*|tenendo|mantien\w*|sol[oa]|soltanto|ma|mostra\w*|voglio|cerca\w*|rest\w*|"
    r"keep\w*|only|but|show\w*|want|search\w*)\b"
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
    for parte in re.split(r",|\be\b|\bed\b|\band\b", m[1]):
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
    toglie = re.search(
        r"\b(togli|rimuovi|senza il filtro|anche (?:quelle )?(?:non|senza)|remove|also (?:those )?without)\b",
        s,
    )
    for campo, modello in _FILTRI_SI.items():
        if re.search(modello, s) or (toglie and re.search(campo.split("_")[-1][:6], s)):
            lettura.campi[campo] = not toglie
    if toglie and re.search(r"\bcap\b", s):
        lettura.campi["cap"] = ""
    if re.search(r"(?:togli|senza).*limit", s):
        lettura.campi["limite"] = 0
        return
    n = re.search(
        r"\b(?:prim[ie]|massimo|fino a|limita a|dammi|sol[oi]|top|cerca\w*|trova\w*|mostra\w*|voglio|"
        r"first|max(?:imum)?|up to|limit to|give me|only|find|show(?: me)?|want)"
        r"\s+(\d{1,4})\b(?! mes| month)|\b(\d{1,4})\s+(?:imprese|aziende|produttori|buyer|importatori|"
        r"distributori|risultati|fornitori|compan(?:y|ies)|firms|producers|buyers|importers|distributors|"
        r"results|suppliers)\b",
        s,
    )
    if n:
        lettura.campi["limite"] = max(1, min(2000, int(n[1] or n[2])))


def leggi(testo: str, oggi: date | None = None) -> Lettura:
    # «Province of Milano», proposto dalla chat in inglese, è la provincia e non il comune.
    testo = re.sub(r"\b[Pp]rovince of\b", "provincia di", testo)
    tutto = piano(testo)
    s = senza_esclusi(tutto)
    lettura = Lettura()
    _leggi_ruolo(s, lettura)
    _leggi_paese(s, testo, lettura)
    prodotto = trova_prodotto(s)
    if prodotto:
        lettura.campi["prodotto"] = prodotto.nome
    nome = re.search(
        r"(?:nel nome|nome contiene|ragione sociale contiene|con la parola|in the name|name contains|"
        r"with the word)[ :]*[«“\"']?([\w-]{3,42})",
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
    elif c.ruolo == "tutti" and p.nome == "prodotti alimentari":
        nace = "47.11"  # «Negozi di alimentari»: con il codice dell'ingrosso sarebbero scartati.
    return c.model_copy(
        update={
            "hs": c.hs or (p.hs if c.ruolo == "buyer" and c.paese in CON_DOGANE else ""),
            "nace": c.nace or ("" if c.termine else nace),
            "termine": c.termine or parola_locale(p, c.paese),
            "osm": c.osm or p.osm,
        }
    )


DA_CAPO = re.compile(
    r"\b(?:nuova ricerca|ricominci\w+|da capo|new search|start over|from scratch)\b", re.IGNORECASE
)


def senza_mercato(c: Criteri) -> Criteri:
    """Prodotto e ruolo restano, il resto valeva solo per il paese precedente."""
    # Il codice doganale di un prodotto fuori elenco non si ricava altrove e vale in ogni paese.
    hs = c.hs if c.prodotto and not in_elenco(c.prodotto) else ""
    return Criteri(prodotto=c.prodotto, ruolo=c.ruolo, hs=hs)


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


_NOMI_FILTRI = {
    "con_sito": r"sito|website|site",
    "con_contatti": r"contatti|contacts?",
    "solo_verificate": r"verificat[ei]|verified",
    "ricorrenti": r"ogni mese|every month|ricorrent[ei]|recurring",
    "cap": r"cap|postcode|zip",
    "limite": r"prime|limite|first|limit",
    "escludi": r"esclusion[ei]|exclusions?",
    "scartate": r"scartat[ei]|discarded",
}


def filtri_da_togliere(s: str) -> set[str]:
    """«Togli il filtro sito» toglie quello; «togli i filtri» o «show all» li tolgono tutti."""
    if re.search(
        r"\b(?:non escludere|non escluderle|do not exclude|don't exclude|stop excluding)\b", s
    ):
        return {"escludi"}
    if not re.search(
        r"(?:togli|azzera|rimuovi|remove|clear|reset).*\b(?:filtr[oi]|filters?)\b|"
        r"^mostra(?:mi)? tutt[ie]$|^show (?:me )?(?:them )?all$",
        s,
    ):
        return set()
    nominati = {k for k, v in _NOMI_FILTRI.items() if re.search(rf"\b(?:{v})\b", s)}
    plurale = re.search(r"\b(?:filtri|filters)\b", s)
    if nominati and not plurale:
        return nominati
    # «Togli il filtro e-mail»: un filtro singolo che non conosco non li toglie tutti.
    singolo = re.search(r"\b(?:filtro|filter)\b", s) and not plurale
    return set() if singolo else set(FILTRI)
