# pyright: strict
"""Importatori dalle dogane: HMRC per il Regno Unito, CID per il Canada."""

import re
from datetime import date

from bs4 import BeautifulSoup

from .fonti_base import Esito, Ricerca, nel_luogo
from .json_sicuro import intero, lista, testo
from .lingua import scegli, t
from .modelli import Evidenza, Impresa
from .rete import NonRaggiungibile, Richiesta, chiedi, chiedi_json

HMRC = "https://api.uktradeinfo.com"
CID = "https://ised-isde.canada.ca/app/ixb/cid-bdic/productReport.html"
SOCIETA = re.compile(r"\b(?:LIMITED|LTD|PLC|LLP|CIC)\b\.?")
MESI = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"]
COLONNE_CID = 4


MESI_MAX = 24  # come Impresa.mesi


def sposta_mese(mese: int, quanti: int) -> int:
    indice = mese // 100 * 12 + mese % 100 - 1 + quanti
    return indice // 12 * 100 + indice % 12 + 1


def periodo_predefinito(oggi: date | None = None) -> tuple[int, int]:
    """Ultimi tre mesi pubblicati: HMRC esce con circa due mesi di ritardo."""
    oggi = oggi or date.today()
    ultimo = sposta_mese(oggi.year * 100 + oggi.month, -2)
    return sposta_mese(ultimo, -2), ultimo


MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def scrivi_mese(mese: int) -> str:
    nome = scegli(MESI[mese % 100 - 1], MONTHS[mese % 100 - 1])
    return f"{nome} {mese // 100}"


def _descrizione_hs(hs: str) -> str:
    dato = chiedi_json(
        Richiesta(HMRC + "/Commodity", {"$filter": f"Hs6Code eq '{hs}'", "$top": "1"}, pausa=1), 720
    )
    voci = lista(dato, "value")
    return testo(voci[0], "Hs6Description") if voci else ""


def _pagine_hmrc(hs: str, inizio: int, fine: int, cache_ore: int) -> tuple[list[object], bool]:
    """Voci lette e se l'elenco è completo: se HMRC rallenta restano valide le pagine già lette."""
    richiesta = Richiesta(
        HMRC + "/Import",
        {
            "$filter": f"MonthId ge {inizio} and MonthId le {fine} and Commodity/Hs6Code eq '{hs}'",
            "$expand": "Trader($select=CompanyName,Address1,Address2,Address3,PostCode)",
            "$select": "TraderId,MonthId",
        },
        pausa=1,
        attesa=45,
    )
    voci: list[object] = []
    for _ in range(20):
        try:
            dato = chiedi_json(richiesta, cache_ore)
        except NonRaggiungibile:
            if not voci:
                raise
            return voci, False
        voci.extend(lista(dato, "value"))
        seguito = testo(dato, "@odata.nextLink")
        if not seguito:
            return voci, True
        if not seguito.startswith(HMRC + "/"):
            raise NonRaggiungibile(t("HMRC: seguito non riconosciuto"))
        richiesta = Richiesta(seguito, pausa=1, attesa=45)
    return voci, False


def _impresa_hmrc(x: object, hs: str, descrizione: str) -> Impresa:
    # HMRC spezza a volte la forma giuridica («LI MITED»).
    nome = re.sub(r"\bLI MITED\b", "LIMITED", testo(x, "Trader", "CompanyName"))
    codice = testo(x, "TraderId")
    via = [testo(x, "Trader", k) for k in ("Address1", "Address2")]
    return Impresa(
        nome=re.sub(r"\s+", " ", nome),
        paese="GB",
        indirizzo=", ".join(p for p in via if p),
        citta=testo(x, "Trader", "Address3"),
        cap=testo(x, "Trader", "PostCode"),
        ruolo=t("Importatore"),
        attivita=t("Importazioni HS {hs} documentate", hs=hs),
        motivo=t("Importatore documentato dalla dogana. Identità da confermare nel registro."),
        evidenze=[
            Evidenza(
                titolo="HMRC UK Trade Info",
                url=f"https://www.uktradeinfo.com/traders/{codice}/",
                nota=f"HS {hs}: {descrizione}"[:600],
            )
        ],
    )


def cerca_hmrc(r: Ricerca) -> Esito:
    c = r.criteri
    inizio, fine = (c.da_mese, c.a_mese) if c.da_mese and c.a_mese else periodo_predefinito()
    # Una scheda tiene al massimo 24 mesi di importazioni: un periodo più lungo parte da lì.
    inizio = max(inizio, sposta_mese(fine, 1 - MESI_MAX))
    descrizione = _descrizione_hs(c.hs)
    if not descrizione:
        return Esito(
            "hmrc", avviso=t("Il codice HS {hs} non esiste nella nomenclatura HMRC.", hs=c.hs)
        )
    trovate: dict[str, Impresa] = {}
    mesi_usciti: set[int] = set()
    voci, completo = _pagine_hmrc(c.hs, inizio, fine, r.imp.cache_ore)
    for x in voci:
        mese = intero(x, "MonthId")
        mesi_usciti.add(mese)
        if not SOCIETA.search(testo(x, "Trader", "CompanyName").replace("LI MITED", "LIMITED")):
            continue
        codice = testo(x, "TraderId")
        if codice not in trovate:
            trovate[codice] = _impresa_hmrc(x, c.hs, descrizione)
        if mese not in trovate[codice].mesi:
            trovate[codice].mesi.append(mese)
    nella_zona = [i for i in trovate.values() if nel_luogo(i, c.luogo)]
    righe = sorted(nella_zona, key=lambda i: (-len(i.mesi), i.nome))
    for i in righe:
        i.mesi.sort()
        elenco = ", ".join(scrivi_mese(m) for m in i.mesi)
        i.evidenze[0].nota += t(
            ". Importazioni in {elenco}. Origine della merce non indicata.", elenco=elenco
        )
    periodo = t("da {inizio} a {fine}", inizio=scrivi_mese(inizio), fine=scrivi_mese(fine))
    mancanti = sum(1 for m in (inizio, fine) if m not in mesi_usciti)
    avviso = t("Parte del periodo non è ancora pubblicata da HMRC.") if mancanti else ""
    if not completo:
        avviso = t("HMRC ha risposto solo in parte. Restringi il periodo per un elenco completo.")
    passo = t(
        "HS {hs} ({descrizione}), {periodo}: {n_righe} società importatrici.",
        hs=c.hs,
        descrizione=descrizione,
        periodo=periodo,
        n_righe=len(righe),
    )
    return Esito("hmrc", righe[: r.massimo], passo, avviso)


def cerca_cid(r: Ricerca) -> Esito:
    hs = r.criteri.hs
    pagina = chiedi(Richiesta(CID, {"hsCode": hs, "lang": "eng"}, {"Accept": "text/html"}, pausa=3))
    documento = BeautifulSoup(pagina.text, "html.parser")
    righe: list[Impresa] = []
    anno = ""
    for tabella in documento.select("table"):
        titolo = tabella.caption.get_text(" ", strip=True) if tabella.caption else ""
        if "Major Canadian importers" not in titolo:
            continue
        trovato = re.search(r"20\d\d", titolo)
        anno = trovato[0] if trovato else ""
        for riga in tabella.select("tbody tr"):
            celle = [td.get_text(" ", strip=True) for td in riga.select("td")]
            if len(celle) != COLONNE_CID or not celle[0]:
                continue
            nota = t(
                "Tra i maggiori importatori per HS {hs} nel {anno}. Valori non pubblicati.",
                hs=hs,
                anno=anno,
            )
            righe.append(
                Impresa(
                    nome=celle[0][:300],
                    paese="CA",
                    indirizzo=celle[2],
                    citta=celle[1],
                    cap=celle[3],
                    ruolo=t("Importatore"),
                    attivita=t("Importazioni HS {hs} documentate", hs=hs),
                    motivo=t(
                        "Importatore documentato dal governo canadese. Identità da confermare."
                    ),
                    evidenze=[
                        Evidenza(
                            titolo="Canadian Importers Database", url=str(pagina.url), nota=nota
                        )
                    ],
                )
            )
    righe = [i for i in righe if nel_luogo(i, r.criteri.luogo)]
    return Esito("cid", righe[: r.massimo], f"HS {hs}, anno {anno}: {len(righe)} importatori.")
