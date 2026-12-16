# pyright: strict
"""Regioni e province italiane: i registri scrivono il comune, chi cerca dice «Campania»."""

import re
from collections import Counter
from dataclasses import dataclass

from .lingua import t
from .prodotti import piano

# Sigla, nome e prefissi CAP, riscontrati il 14/12/2026 sugli indirizzi pubblicati da GLEIF.
_PROVINCE = """
AG Agrigento 920 921|AL Alessandria 150 151|AN Ancona 600 601|AO Aosta 110 111|AP Ascoli Piceno 630 631
AQ L'Aquila 670 671|AR Arezzo 520 521|AT Asti 140 141|AV Avellino 830 831|BA Bari 700 701
BG Bergamo 240 241|BI Biella 138 139|BL Belluno 320 321|BN Benevento 820 821|BO Bologna 400 401
BR Brindisi 720 721|BS Brescia 250 251|BT Barletta-Andria-Trani 760 761|BZ Bolzano 390 391
CA Cagliari 090 091|CB Campobasso 860 861|CE Caserta 810 811|CH Chieti 660 661|CL Caltanissetta 930 931
CN Cuneo 120 121|CO Como 220 221|CR Cremona 260 261|CS Cosenza 870 871|CT Catania 950 951
CZ Catanzaro 880 881|EN Enna 940 941|FC Forlì-Cesena 470 471 475|FE Ferrara 440 441|FG Foggia 710 711
FI Firenze 500 501|FM Fermo 638 639|FR Frosinone 030 031|GE Genova 160 161|GO Gorizia 340 341
GR Grosseto 580 581|IM Imperia 180 181|IS Isernia 860 861|KR Crotone 888 889|LC Lecco 238 239
LE Lecce 730 731|LI Livorno 570 571|LO Lodi 268 269|LT Latina 040 041|LU Lucca 550 551
MB Monza e Brianza 208 209|MC Macerata 620 621|ME Messina 980 981|MI Milano 200 201|MN Mantova 460 461
MO Modena 410 411|MS Massa-Carrara 540 541|MT Matera 750 751|NA Napoli 800 801|NO Novara 280 281
NU Nuoro 080 081|OR Oristano 090 091|PA Palermo 900 901|PC Piacenza 290 291|PD Padova 350 351
PE Pescara 650 651|PG Perugia 060 061|PI Pisa 560 561|PN Pordenone 330 331|PO Prato 590 591
PR Parma 430 431|PT Pistoia 510 511|PU Pesaro e Urbino 610 611|PV Pavia 270 271|PZ Potenza 850 851
RA Ravenna 480 481|RC Reggio Calabria 890 891|RE Reggio Emilia 420 421|RG Ragusa 970 971|RI Rieti 020 021
RM Roma 000 001|RN Rimini 478 479|RO Rovigo 450 451|SA Salerno 840 841|SI Siena 530 531
SO Sondrio 230 231|SP La Spezia 190 191|SR Siracusa 960 961|SS Sassari 070 071|SU Sud Sardegna 090
SV Savona 170 171|TA Taranto 740 741|TE Teramo 640 641|TN Trento 380 381|TO Torino 100 101
TP Trapani 910 911|TR Terni 050 051|TS Trieste 340 341|TV Treviso 310 311|UD Udine 330 331
VA Varese 210 211|VB Verbano-Cusio-Ossola 288 289|VC Vercelli 130 131|VE Venezia 300 301
VI Vicenza 360 361|VR Verona 370 371|VT Viterbo 010 011|VV Vibo Valentia 898 899
"""
# Codice ISO 3166-2, nome e province.
_REGIONI = """
21 Piemonte: AL AT BI CN NO TO VB VC|23 Valle d'Aosta: AO|25 Lombardia: BG BS CO CR LC LO MB MI MN PV SO VA
32 Trentino-Alto Adige: BZ TN|34 Veneto: BL PD RO TV VE VI VR|36 Friuli-Venezia Giulia: GO PN TS UD
42 Liguria: GE IM SP SV|45 Emilia-Romagna: BO FC FE MO PC PR RA RE RN|52 Toscana: AR FI GR LI LU MS PI PO PT SI
55 Umbria: PG TR|57 Marche: AN AP FM MC PU|62 Lazio: FR LT RI RM VT|65 Abruzzo: AQ CH PE TE|67 Molise: CB IS
72 Campania: AV BN CE NA SA|75 Puglia: BA BR BT FG LE TA|77 Basilicata: MT PZ|78 Calabria: CS CZ KR RC VV
82 Sicilia: AG CL CT EN ME PA RG SR TP|88 Sardegna: CA NU OR SS SU
"""
# Nomi d'uso che non sono comuni.
_ALIAS = {
    "brianza": "monza e brianza",
    "alto adige": "bolzano",
    "trentino": "trento",
    "salento": "lecce",
    "emilia": "emilia romagna",
    # Nomi inglesi delle regioni.
    "lombardy": "lombardia", "piedmont": "piemonte", "tuscany": "toscana", "sardinia": "sardegna",
    "sicily": "sicilia", "apulia": "puglia", "aosta valley": "valle d aosta", "latium": "lazio",
    "south tyrol": "bolzano", "the marches": "marche", "friuli venezia giulia": "friuli venezia giulia",
}  # fmt: skip
# Solo dopo «provincia di»: da soli sono comuni.
_CAPOLUOGHI = {
    "monza": "monza e brianza",
    "monza e della brianza": "monza e brianza",
    "reggio nell emilia": "reggio emilia",
    "reggio di calabria": "reggio calabria",
    "pesaro": "pesaro e urbino",
    "forli": "forli cesena",
    "cesena": "forli cesena",
    "massa": "massa carrara",
}
_SOLO_PROVINCE = {
    "monza e brianza", "forli cesena", "pesaro e urbino", "massa carrara", "sud sardegna",
    "barletta andria trani", "verbano cusio ossola",
}  # fmt: skip


@dataclass(frozen=True)
class Zona:
    nome: str
    regione: str  # Codice ISO, vuoto per una provincia.
    sigle: frozenset[str]
    prefissi: frozenset[str]

    @property
    def descrizione(self) -> str:
        return self.nome if self.regione else t("provincia di {nome}", nome=self.nome)

    def contiene(self, suddivisione: str, cap: str, testo: str = "") -> bool:
        """«IT-MI», «IT-25» o vuota, secondo la fonte; poi il CAP; per ultimo il nome scritto."""
        sigla = suddivisione.removeprefix("IT-")
        if sigla in _SIGLE:
            return sigla in self.sigle
        if sigla and self.regione:
            return sigla == self.regione
        if re.fullmatch(r"\d{5}", cap) and (self.regione or cap[:3] not in _CONDIVISI):
            return cap[:3] in self.prefissi
        return re.search(rf"\b{re.escape(_chiave(self.nome))}\b", _chiave(testo)) is not None


def _chiave(nome: str) -> str:
    return re.sub(r"[\s'\u2019-]+", " ", piano(nome)).strip()


def _voci(testo: str) -> list[str]:
    return [v for v in re.split(r"[|\n]", testo) if v]


def _leggi() -> tuple[dict[str, Zona], frozenset[str]]:
    zone: dict[str, Zona] = {}
    prefissi: dict[str, frozenset[str]] = {}
    for voce in _voci(_PROVINCE):
        sigla, resto = voce.split(" ", 1)
        cap = frozenset(re.findall(r"\d{3}", resto))
        nome = re.sub(r"[ \d]+$", "", resto)
        prefissi[sigla] = cap
        zone[_chiave(nome)] = Zona(nome, "", frozenset({sigla}), cap)
    for voce in _voci(_REGIONI):
        testa, sigle = voce.split(": ")
        codice, nome = testa.split(" ", 1)
        tutte = frozenset(sigle.split())
        cap = frozenset(p for s in tutte for p in prefissi[s])
        zone[_chiave(nome)] = Zona(nome, codice, tutte, cap)
    return zone, frozenset(prefissi)


_ZONE, _SIGLE = _leggi()
_USATI = Counter(p for z in _ZONE.values() if not z.regione for p in z.prefissi)
# «330» vale per Udine e per Pordenone: lì decide il nome scritto.
_CONDIVISI = frozenset(p for p, volte in _USATI.items() if volte > 1)


def zona(luogo: str) -> Zona | None:
    """Regione o provincia. «Milano» è il comune, «provincia di Milano» la provincia."""
    intero = _chiave(luogo)
    nome = re.sub(r"^(?:provincia|regione)(?: (?:di|del|della|dell))? ", "", intero)
    if nome in _ALIAS:
        return _ZONE[_ALIAS[nome]]
    trovata = _ZONE.get(_CAPOLUOGHI.get(nome, nome))
    if trovata and (trovata.regione or nome in _SOLO_PROVINCE or intero.startswith("provincia")):
        return trovata
    return None


def provincia_intorno(comune: str) -> Zona | None:
    """La provincia del capoluogo indicato, per proporre di allargare la ricerca."""
    return None if zona(comune) else zona(f"provincia di {comune}")


def nominata(testo: str) -> str:
    """Regione o zona d'uso scritta nella frase, vuota se manca."""
    s = _chiave(testo)
    nomi = [*(k for k, z in _ZONE.items() if z.regione), *_ALIAS]
    trovati = [n for n in sorted(nomi, key=len, reverse=True) if re.search(rf"\b{n}\b", s)]
    if not trovati:
        return ""
    z = _ZONE.get(trovati[0])
    return z.nome if z else trovati[0].title()
