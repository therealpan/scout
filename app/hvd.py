# pyright: strict
"""InfoCamere HVD: file CSV o XML scaricati dal portale, e interrogazione per codice fiscale."""

import csv
import io
import re
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from .fonti_base import Esito, Ricerca
from .lingua import da_tradurre, t
from .mazzo import chiave
from .modelli import Criteri, Evidenza, Impresa, nome_fonte
from .prodotti import classi_produzione, piano
from .rete import NonRaggiungibile, Richiesta, chiedi

PORTALE = "https://hvdataset.infocamere.it/#/research"
API = "https://api-hvdataset.os.infocamere.it/ricercaImpresePuntuale"
RIGHE_MAX = 30_000
CARICATO = da_tradurre("File InfoCamere caricato")
CESSATE = {"cessata", "cancellata", "inattiva", "sospesa", "in liquidazione"}
COLONNE = {
    "cf": ("codicefiscale", "cf", "cfiscale"),
    "nome": ("ragionesociale", "denominazione"),
    "stato": ("statoattivita", "statoimpresa", "cstatoimpresa", "stato"),
    "indirizzo": ("indirizzodellasedelegale", "indirizzosedelegale", "indirizzo", "sedelegale"),
    "nace": ("codicenace", "nace", "cnace"),
    "cap": ("cap", "capsedelegale"),
    "comune": ("comune",),
    "data": ("datadiaggiornamento", "dataaggiornamento"),
}


class FileNonValido(Exception):
    pass


type Riga = dict[str, str]


def _da_csv(grezzo: bytes) -> list[Riga]:
    try:
        contenuto = grezzo.decode("utf-8-sig")
    except UnicodeDecodeError:
        contenuto = grezzo.decode("cp1252", "replace")
    contenuto = contenuto.lstrip()
    if not contenuto:
        raise FileNonValido(t("Il file è vuoto."))
    separatore = max(";,\t|", key=contenuto.splitlines()[0].count)
    righe: list[Riga] = []
    for r in csv.DictReader(io.StringIO(contenuto), delimiter=separatore):
        piatta = {
            re.sub(r"[^a-z0-9]", "", piano(str(k))): str(v or "").strip() for k, v in r.items()
        }
        righe.append(
            {
                campo: next((piatta[a] for a in alias if piatta.get(a)), "")
                for campo, alias in COLONNE.items()
            }
        )
    return righe


def _da_xml(grezzo: bytes) -> list[Riga]:
    try:
        radice: Element = fromstring(grezzo)
    except (ParseError, DefusedXmlException) as e:
        raise FileNonValido(t("Il file XML non è leggibile.")) from e
    if radice.tag != "imprese":
        raise FileNonValido(t("Il file XML non è un'estrazione InfoCamere HVD."))
    righe: list[Riga] = []
    for e in radice.findall("dati-impresa"):
        sede = e.find("indirizzo")
        a = {} if sede is None else sede.attrib
        via = " ".join(a.get(k, "") for k in ("toponimo", "via", "n-civico"))
        righe.append(
            {
                "cf": e.get("c-fiscale", ""),
                "nome": e.get("denominazione", ""),
                "stato": e.get("c-statoimpresa", ""),
                "indirizzo": re.sub(r"\s+", " ", via).strip(),
                "nace": e.get("c-nace", ""),
                "cap": a.get("cap", ""),
                "comune": a.get("comune", ""),
                "data": "",
            }
        )
    return righe


def _da_confermare(i: Impresa) -> Impresa:
    """Un file caricato può essere stato modificato: vale come indizio fino a un riscontro ufficiale."""
    i.stato, i.registro = "parziale", t(CARICATO)
    i.motivo = t("Riportata nel file caricato. Manca un riscontro ufficiale su numero e nome.")
    i.evidenze[0].titolo = t(CARICATO)
    return i


def _impresa(r: Riga) -> Impresa:
    attiva = bool(r["stato"]) and piano(r["stato"]) not in CESSATE
    nota = t(
        "Codice fiscale {cf}. Stato dichiarato: {valore}.",
        cf=r["cf"],
        valore=r["stato"] or t("assente"),
    )
    nota += t(" Dati al {data}.", data=r["data"]) if r["data"] else ""
    nota += t(" Fonte Unioncamere e InfoCamere, CC BY 4.0, campi normalizzati.")
    return Impresa(
        nome=r["nome"][:300],
        paese="IT",
        indirizzo=r["indirizzo"][:300],
        citta=r["comune"][:300],
        cap=r["cap"][:10],
        registro=nome_fonte("infocamere"),
        numero=r["cf"],
        nace=r["nace"][:20],
        stato="verificata" if attiva else "parziale",
        motivo=(
            t("Iscritta nel registro imprese con codice fiscale {cf}.", cf=r["cf"])
            if attiva
            else t(
                "Iscritta nel registro imprese, con stato «{stato}».",
                stato=r["stato"] or t("non indicato"),
            )[:300]
        ),
        attivita=t("Codice attività dichiarato") if r["nace"] else "",
        evidenze=[Evidenza(titolo=nome_fonte("infocamere"), url=PORTALE, nota=nota)],
    )


def _imprese(grezzo: bytes) -> list[Impresa]:
    xml = grezzo.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"<")
    righe = _da_xml(grezzo) if xml else _da_csv(grezzo)
    if len(righe) > RIGHE_MAX:
        raise FileNonValido(t("Il file supera le 30.000 righe. Dividilo per provincia o CAP."))
    trovate: dict[str, Impresa] = {}
    for r in righe:
        if not re.fullmatch(r"\d{11}", r["cf"]) or not r["nome"]:
            continue
        if not r["cap"]:
            cap = re.search(r"\b\d{5}\b", r["indirizzo"])
            r["cap"] = cap[0] if cap else ""
        trovate[r["cf"]] = _impresa(r)
    if not trovate:
        raise FileNonValido(
            t(
                "Non trovo imprese. Servono ragione sociale e codice fiscale di 11 cifre, zeri compresi."
            )
        )
    return list(trovate.values())


def leggi_file(grezzo: bytes) -> list[Impresa]:
    return [_da_confermare(i) for i in _imprese(grezzo)]


def filtra(imprese: list[Impresa], c: Criteri) -> list[Impresa]:
    classi = [n.replace(".", "") for n in classi_produzione(c.nace, c.prodotto)] or [""]
    return [
        i
        for i in imprese
        if i.cap.startswith(c.cap) and any(i.nace.replace(".", "").startswith(n) for n in classi)
    ]


def per_cf(cf: str) -> list[Impresa]:
    """Interrogazione puntuale: risponde InfoCamere, non un file. Richiede il token."""
    richiesta = Richiesta(
        API, {"cf": cf}, {"Id-Token": chiave("infocamere"), "Accept": "*/*"}, pausa=1
    )
    contenuto = chiedi(richiesta).content
    if b"<imprese" not in contenuto:
        raise NonRaggiungibile(t("InfoCamere: risposta non leggibile"))
    try:
        return [i for i in _imprese(contenuto) if i.numero == cf]
    except FileNonValido:
        return []


def cerca_cf(r: Ricerca) -> Esito:
    righe = per_cf(r.criteri.cf)
    for i in righe:
        i.ruolo = r.ruolo()
    return Esito(
        "infocamere",
        righe,
        t("Codice fiscale {cf}: {n_righe} iscrizioni.", cf=r.criteri.cf, n_righe=len(righe)),
    )
