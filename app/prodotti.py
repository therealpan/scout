# pyright: strict
"""Paesi e prodotti noti al motore a regole, con i codici usati dalle fonti."""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import NotRequired, TypedDict, cast

from pydantic import TypeAdapter

from .lingua import corrente, scegli

DATI = Path(__file__).parent / "dati"
_PAESI = cast(dict[str, list[str]], json.loads((DATI / "paesi.json").read_text()))
# Nome inglese dei prodotti in elenco: si mostra e si riconosce, il codice usa quello italiano.
_IN_INGLESE = cast(dict[str, str], json.loads((DATI / "prodotti_en.json").read_text()))


def piano(s: str) -> str:
    """Minuscolo, senza accenti."""
    scomposto = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in scomposto if not unicodedata.combining(c))


_FORME = [
    (r"\blimited\b", "ltd"),
    (r"\bpublic ltd company\b|\bp ?l ?c\b", "plc"),
    (r"\bs ?r ?l ?s\b|\bsocieta a responsabilita limitata semplificata\b", "srls"),
    (r"\bs ?r ?l\b|\bsocieta a responsabilita limitata\b", "srl"),
    (r"\bs ?p ?a\b|\bsocieta per azioni\b", "spa"),
    (r"\bpte\b|\bprivate\b", "pte"),
    (r"\bs ?r ?o\b", "sro"),
    (r"\ba ?/? ?s\b", "as"),
    (r"\bgesellschaft mit beschrankter haftung\b", "gmbh"),
]
_SUFFISSI = re.compile(
    r"\b(ltd|plc|llp|srls?|spa|snc|sas|gmbh|ag|kg|co|sarl|sa|sasu|eurl|bv|nv|as|asa|oy|oyj|ab|"
    r"aps|ou|sia|uab|sro|pte|inc|corp|llc|sl|slu|lda|kft|doo|company|societa|unipersonale)\b"
)


def nome_normale(nome: str) -> str:
    """Nome confrontabile: stessa forma giuridica comunque sia scritta, niente punteggiatura."""
    s = re.sub(r"[^\w/ ]+", " ", piano(nome).replace("&", " and ").replace("'", ""))
    # «s.r.l.» diventa «s r l»: le forme si ricompongono dopo aver tolto i punti.
    s = re.sub(r"\s+", " ", s).strip()
    for modello, forma in _FORME:
        s = re.sub(modello, forma, s)
    return re.sub(r"[ /]", "", s)


def nome_breve(nome: str) -> str:
    """Parole distintive del nome, senza forma giuridica."""
    s = re.sub(r"[^\w ]+", " ", re.sub(r"(?<=\b\w)\.(?=\w\b)", "", piano(nome)))
    return re.sub(r"\s+", " ", _SUFFISSI.sub(" ", s)).strip()


def nome_paese(codice: str) -> str:
    nomi = _PAESI.get(codice, [codice])
    return scegli(nomi[0], nomi[-1])


def nome_prodotto(nome: str) -> str:
    """Il prodotto come lo legge l'utente: in inglese se è in elenco e la lingua è l'inglese."""
    return scegli(nome, _IN_INGLESE.get(nome, ""))


_ALIAS = {
    "GB": r"uk|gb|regno unito|gran bretagna|inghilterra|ingles[ei]|british|britannic\w*|londra|"
    r"united kingdom|great britain|britain|england|english",
    "IT": r"italia|italy|italian[aeio]?",
    "FR": r"francia|france|frances[ei]|french(?! guiana| polynesia)",
    "DE": r"germania|germany|tedesc\w+|german",
    "ES": r"spagna|spain|spagnol\w+|spanish",
    "US": r"usa|stati uniti|united states|america|american[aeio]",
    "AE": r"emirati(?: arabi(?: uniti)?)?|uae|dubai|abu dhabi|united arab emirates|emirates",
    "NL": r"paesi bassi|olanda|olandes[ei]|netherlands|holland|dutch",
    "CH": r"svizzera|svizzer[aeio]|switzerland|swiss",
    "AT": r"austria|austriac\w+|austrian",
    "CA": r"canada|canades[ei]|canadian",
    "SG": r"singapore",
    "NO": r"norvegia|norveges[ei]|norway|norwegian",
    "FI": r"finlandia|finlandes[ei]|finland|finnish",
    "CZ": r"repubblica ceca|cechia|cec(?:a|o|he|hi)|czech republic|czechia|czech",
    "SK": r"slovacchia|slovacc\w+|slovakia|slovak",
    "EE": r"estonia|estone|estoni|estonian",
    "LV": r"lettonia|lettone|lettoni|latvia|latvian",
    "MC": r"monaco|principato di monaco|montecarlo|monte carlo",
    "TR": r"turchia|turc\w+|turkey|turkiye|turkish",
    "KR": r"corea del sud|corea|south korea|korea|korean",
    "BE": r"belgio|belgium|belg[aei]|belgian",
    "PT": r"portogallo|portugal|portoghes[ei]|portuguese",
    "PL": r"polonia|poland|polacc\w+|polish",
    "SE": r"svezia|sweden|svedes[ei]|swedish",
    "DK": r"danimarca|denmark|danes[ei]|danish",
    "IE": r"irlanda|ireland|irlandes[ei]|irish",
    "GR": r"grecia|greece|grec[oai]|greche|greek",
    "JP": r"giappone|japan|giappones[ei]|japanese",
    "CN": r"cina|china|cines[ei]|chinese",
}


def _modelli_paesi() -> list[tuple[str, re.Pattern[str]]]:
    trovati = [(c, re.compile(rf"\b(?:{m})\b")) for c, m in _ALIAS.items()]
    for codice, nomi in _PAESI.items():
        if codice not in _ALIAS:
            voci = "|".join(re.escape(piano(n)) for n in nomi if n[3:])
            if voci:
                trovati.append((codice, re.compile(rf"\b(?:{voci})\b")))
    return trovati


_MODELLI = _modelli_paesi()


def trova_paesi(testo: str) -> list[str]:
    normale = re.sub(r"\bmonaco di baviera\b", "munchen", piano(testo))
    trovati = [codice for codice, modello in _MODELLI if modello.search(normale)]
    # «US» solo in maiuscolo: in minuscolo è il pronome inglese.
    if "US" not in trovati and re.search(r"\bU\.?S\.?\b", testo):
        trovati.append("US")
    return trovati


def parole_paesi(testo: str) -> set[str]:
    """Parole con cui la frase nomina un paese, anche composte come «Regno Unito»."""
    s = piano(testo)
    return {p for _, m in _MODELLI for trovato in m.finditer(s) for p in trovato[0].split()}


_CODICI = TypeAdapter(dict[str, str]).validate_json((DATI / "codici.json").read_bytes())
# Classi NACE rev. 2 con il titolo inglese, dall'istituto di statistica norvegese (SSB).
NACE = TypeAdapter(dict[str, str]).validate_json((DATI / "nace.json").read_bytes())
# Classi rinumerate nella NACE rev. 2.1, dalle corrispondenze SN2007-SN2025 dello stesso istituto.
NACE21 = TypeAdapter(dict[str, str]).validate_json((DATI / "nace21.json").read_bytes())
_VALIDI = {nome: frozenset(voci.split()) for nome, voci in _CODICI.items()} | {
    "nace": frozenset(NACE)
}


def codice_valido(tipo: str, codice: str) -> bool:
    """Vero se il codice esiste: classi NACE rev. 2 oppure sottovoci HS 2022."""
    return codice in _VALIDI[tipo]


def classi_francesi(nace: str) -> str:
    """Sottoclassi NAF di un codice NACE, separate da virgole: 46.73 diventa 46.73A,46.73B."""
    return ",".join(sorted(c for c in _VALIDI["naf"] if c.startswith(nace)))


def paese_valido(codice: str) -> bool:
    return codice in _PAESI


@dataclass(frozen=True)
class Prodotto:
    nome: str
    modello: str
    hs: str = ""
    nace_produzione: str = ""
    nace_ingrosso: str = ""
    osm: str = ""
    parole: dict[str, str] = field(default_factory=dict[str, str])
    # Altre classi della stessa produzione, separate da spazi: per i farmaci i principi attivi.
    nace_affini: str = ""

    @property
    def di_servizio(self) -> bool:
        """Uffici ed esercizi, che si cercano senza distinguere clienti e fornitori."""
        return self.osm.startswith("office=") or not self.nace_ingrosso


class _Voce(TypedDict):
    nome: str
    modello: str
    hs: str
    nace_produzione: str
    nace_ingrosso: str
    osm: str
    nace_affini: NotRequired[str]
    parole: dict[str, str]


_PRIMI = [
    Prodotto(
        "gelaterie",
        r"\bgelateri\w*",
        nace_produzione="10.52",
        osm="amenity=ice_cream",
        parole={"en": "gelato", "de": "eis", "fr": "glacier", "it": "gelateria"},
    ),
    Prodotto(
        "hotel",
        r"\b(?:hotel|alberg\w+)\b",
        osm="tourism=hotel",
        parole={"en": "hotel", "it": "hotel"},
    ),
    Prodotto(
        "gastronomie",
        r"\b(?:gastronomi\w*|salumeri\w*|negozi\w* gourmet)\b",
        osm="shop=deli",
        parole={"en": "deli", "de": "feinkost", "fr": "épicerie", "it": "gastronomia"},
    ),
    Prodotto(
        "ingredienti per gelato",
        r"gelat|ice cream",
        "210690",
        "10.52",
        "46.36",
        "amenity=ice_cream",
        {"en": "gelato", "de": "eis", "fr": "glace", "it": "gelato"},
    ),
    Prodotto(
        "ristoranti italiani",
        r"ristorant\w* italian|pizzeri|trattori",
        osm="amenity=restaurant",
        parole={"en": "italian restaurant", "it": "ristorante italiano"},
    ),
    Prodotto(
        "pasta",
        r"\b(?:pasta|pastific\w*|spaghetti|maccheroni|fusilli)\b",
        "190219",
        "10.73",
        "46.38",
        parole={"en": "pasta", "it": "pastificio"},
    ),
    Prodotto(
        "vino",
        r"\b(?:vino|vini|wine|enoteche?|cantin[ae])\b",
        "220421",
        "11.02",
        "46.34",
        "shop=wine",
        {"en": "wine", "de": "wein", "fr": "vin", "it": "vini", "no": "vin", "cs": "víno"},
    ),
    Prodotto(
        "olio di oliva",
        r"\boli[oi]\b|\bevo\b|olive oil",
        "150920",
        "10.41",
        "46.33",
        parole={"en": "olive", "fr": "olive", "it": "oliva"},
    ),
    Prodotto(
        "caffè",
        r"\b(?:caffe|coffee|torrefazion\w+)\b",
        "090121",
        "10.83",
        "46.37",
        "shop=coffee",
        {
            "en": "coffee",
            "de": "kaffee",
            "fr": "café",
            "it": "caffè",
            "no": "kaffe",
            "fi": "kahvi",
            "cs": "káva",
            "sk": "káva",
            "et": "kohv",
            "lv": "kafija",
        },
    ),
    Prodotto(
        "cioccolato",
        r"\b(?:cioccolat\w*|chocolate)\b",
        "180690",
        "10.82",
        "46.36",
        "shop=chocolate",
        {"en": "chocolate", "de": "schokolade", "fr": "chocolat", "it": "cioccolato"},
    ),
    Prodotto(
        "formaggio",
        r"\b(?:formagg\w*|cheese|caseific\w*)\b",
        "040690",
        "10.51",
        "46.33",
        "shop=cheese",
        {"en": "cheese", "de": "käse", "fr": "fromage", "it": "formaggi"},
    ),
    Prodotto(
        "birra",
        r"\b(?:birr[ae]|birrific\w*|beer)\b",
        "220300",
        "11.05",
        "46.34",
        "shop=beverages",
        {"en": "beer", "de": "bier", "fr": "bière", "it": "birra", "no": "øl", "cs": "pivo"},
    ),
    Prodotto(
        "salumi",
        r"\b(?:salum[ei]\w*|salam[ei]|salsicc\w*)\b",
        "160100",
        "10.13",
        "46.32",
        parole={"en": "meat", "de": "fleisch", "fr": "charcuterie", "it": "salumi"},
    ),
    Prodotto(
        "biscotti",
        r"\bbiscott\w*",
        "190531",
        "10.72",
        "46.36",
        parole={"en": "biscuit", "fr": "biscuit", "it": "biscotti"},
    ),
    Prodotto(
        "calzature",
        r"\b(?:calzatur\w*|scarpe)\b",
        "640399",
        "15.20",
        "46.42",
        "shop=shoes",
        {"en": "shoes", "de": "schuhe", "fr": "chaussures", "it": "calzature"},
    ),
    Prodotto("pomodori", r"\bpomodor\w*", "200210", "10.39", "46.31", parole={"en": "tomato"}),
    Prodotto(
        "cosmetici",
        r"\b(?:cosmetic\w*|profumeri\w*)\b",
        "330499",
        "20.42",
        "46.45",
        "shop=cosmetics",
        {"en": "cosmetic", "it": "cosmetici"},
    ),
    Prodotto(
        "arredamento",
        r"\b(?:arredament\w*|mobili|furniture)\b",
        "940360",
        "31.09",
        "46.47",
        "shop=furniture",
        {"en": "furniture", "de": "möbel", "fr": "meubles", "it": "arredamenti"},
    ),
    Prodotto(
        "tessuti",
        r"\b(?:tessut\w*|tessil\w*|textile)\b",
        "520812",
        "13.20",
        "46.41",
        "shop=fabric",
        {"en": "textile", "it": "tessuti"},
    ),
    Prodotto(
        "macchinari alimentari",
        r"\bmacchin\w+ (?:alimentar|per gelat|per alim)\w*",
        "843890",
        "28.93",
        "46.69",
        parole={"en": "food machinery"},
    ),
]

PRODOTTI = _PRIMI + [
    Prodotto(**p)
    for p in TypeAdapter(list[_Voce]).validate_json((DATI / "settori.json").read_bytes())
]

_LINGUE = {
    "DE": "de",
    "AT": "de",
    "CH": "de",
    "FR": "fr",
    "MC": "fr",
    "IT": "it",
    "NO": "no",
    "FI": "fi",
    "CZ": "cs",
    "SK": "sk",
    "EE": "et",
    "LV": "lv",
}


_INGLESE = {"GB", "IE", "US", "CA", "AU", "NZ", "SG", "MT"}
_SPECIFICI = {"macchinari alimentari", "macchine per imballaggio", "software", "acciughe", "tonno"}


def trova_prodotto(testo: str) -> Prodotto | None:
    normale = piano(testo)
    # I macchinari e i ristoranti sono più specifici dell'alimento che nominano.
    specifico = next(
        (p for p in PRODOTTI if p.nome in _SPECIFICI and re.search(p.modello, normale)), None
    )
    # Poi il nome inglese intero: «ice cream shops» sono gelaterie, non ingredienti per gelato.
    # A parità vince il nome più lungo: «Italian restaurants» prima di «Italian».
    per_lunghezza = sorted(PRODOTTI, key=lambda p: -len(_IN_INGLESE.get(p.nome, "")))
    inglese = next((p for p in per_lunghezza if _in_inglese(p, normale)), None)
    italiano = next((p for p in PRODOTTI if re.search(p.modello, normale)), None)
    # In italiano decidono le forme italiane, come prima: «pizzerie che servono pasta» sono ristoranti.
    return specifico or (inglese or italiano if corrente() == "en" else italiano or inglese)


def _in_inglese(p: Prodotto, normale: str) -> bool:
    """«Coffee importers», «e-bikes»: il nome inglese, anche al plurale."""
    nome = _IN_INGLESE.get(p.nome, "")
    return bool(nome) and re.search(rf"\b{re.escape(piano(nome))}s?\b", normale) is not None


def classi_produzione(nace: str, prodotto: str) -> list[str]:
    """La classe indicata e, se è quella di produzione del prodotto, le classi affini."""
    p = in_elenco(prodotto)
    affini = p.nace_affini.split() if p and nace and nace == p.nace_produzione else []
    return [nace, *affini] if nace else []


def in_elenco(nome: str) -> Prodotto | None:
    """Il prodotto con questo nome esatto: «sacchetti per caffè» non è caffè."""
    n = nome.lower()
    return next((p for p in PRODOTTI if n in (p.nome, _IN_INGLESE.get(p.nome, "").lower())), None)


def senza_parola(prodotto: Prodotto, paese: str) -> bool:
    """Vero se per la lingua del paese manca la parola, e quella inglese non servirebbe."""
    return paese not in _INGLESE and _LINGUE.get(paese, "") not in prodotto.parole


def parola_locale(prodotto: Prodotto, paese: str) -> str:
    return prodotto.parole.get(_LINGUE.get(paese, "en")) or prodotto.parole.get("en", "")
