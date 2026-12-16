# pyright: strict
"""Companies House, GLEIF e VIES: registri interrogabili per nome, numero o partita IVA."""

import base64
import re

from .fonti_base import INDIZIO, Esito, Ricerca, nel_luogo
from .json_sicuro import intero, lista, testo
from .lingua import t
from .mazzo import chiave
from .modelli import Evidenza, Impresa, nome_fonte
from .prodotti import nome_normale, nome_paese, piano
from .rete import Richiesta, chiedi_json
from .zone_it import Zona, zona

CH = "https://api.company-information.service.gov.uk"
CH_PAGINA = "https://find-and-update.company-information.service.gov.uk/company/"
LEI = "https://api.gleif.org/api/v1/lei-records"
VIES = "https://ec.europa.eu/taxation_customs/vies"
# Classi NACE che il SIC britannico divide in sottoclassi.
SIC = {"46.34": "46341,46342", "46.36": "46360", "10.51": "10511,10512,10519"}


def chiave_uk() -> str:
    return chiave("companies_house")


def _chiedi_uk(percorso: str, parametri: dict[str, str], cache_ore: int) -> object:
    credenziale = base64.b64encode(f"{chiave_uk()}:".encode()).decode()
    intestazioni = {"Authorization": f"Basic {credenziale}"}
    return chiedi_json(Richiesta(CH + percorso, parametri, intestazioni, pausa=0.55), cache_ore)


def _impresa_uk(x: object, nome: str, sede: str) -> Impresa:
    numero = testo(x, "company_number")
    indirizzo = [testo(x, sede, k) for k in ("address_line_1", "address_line_2")]
    return Impresa(
        nome=nome,
        paese="GB",
        indirizzo=", ".join(p for p in indirizzo if p)[:300],
        citta=testo(x, sede, "locality"),
        cap=testo(x, sede, "postal_code"),
        registro=nome_fonte("companies_house"),
        numero=numero,
        stato="verificata",
        motivo=t("Iscritta e attiva in Companies House con numero {numero}.", numero=numero),
        evidenze=[
            Evidenza(
                titolo=nome_fonte("companies_house"),
                url=CH_PAGINA + numero,
                nota=t("{nome}, numero {numero}, società attiva.", nome=nome, numero=numero),
            )
        ],
    )


def cerca_uk(r: Ricerca) -> Esito:
    c = r.criteri
    parametri = {"company_status": "active", "size": str(min(r.massimo, 1000))}
    if c.nace:
        codice = c.nace.replace(".", "")
        parametri["sic_codes"] = SIC.get(c.nace, codice.ljust(5, "0"))
    else:
        parametri["company_name_includes"] = c.termine
    if c.luogo:
        parametri["location"] = c.luogo
    dato = _chiedi_uk("/advanced-search/companies", parametri, r.imp.cache_ore)
    righe: list[Impresa] = []
    for x in lista(dato, "items"):
        i = _impresa_uk(x, testo(x, "company_name"), "registered_office_address")
        i.nace = ", ".join(str(s) for s in lista(x, "sic_codes"))
        i.ruolo = r.ruolo()
        i.attivita = t("Codice attività dichiarato") if c.nace else t(INDIZIO)
        righe.append(i)
    criterio = (
        t("SIC {sic_codes}", sic_codes=parametri["sic_codes"])
        if c.nace
        else t("nome contenente «{termine}»", termine=c.termine)
    )
    passo = t(
        "{criterio}, {valore} società attive, {n_righe} in lista.",
        criterio=criterio,
        valore=intero(dato, "hits"),
        n_righe=len(righe),
    )
    return Esito("companies_house", righe, passo)


def uk_per_nome(nome: str, cache_ore: int) -> Impresa | None:
    dato = _chiedi_uk("/search/companies", {"q": nome, "items_per_page": "20"}, cache_ore)
    uguali = [
        x
        for x in lista(dato, "items")
        if testo(x, "company_status") == "active"
        and nome_normale(testo(x, "title")) == nome_normale(nome)
    ]
    return (
        _impresa_uk(uguali[0], testo(uguali[0], "title"), "address") if len(uguali) == 1 else None
    )


def _impresa_lei(x: object) -> Impresa | None:
    soggetto = ("attributes", "entity")
    nome = testo(x, *soggetto, "legalName", "name")
    codice = testo(x, "id")
    if testo(x, *soggetto, "status") != "ACTIVE" or not re.fullmatch(r"[A-Z0-9]{20}", codice):
        return None
    # Un LEI non rinnovato non prova che l'impresa sia ancora quella.
    if testo(x, "attributes", "registration", "status") != "ISSUED":
        return None
    if testo(x, *soggetto, "category") not in ("GENERAL", ""):
        return None
    sede = (*soggetto, "legalAddress")
    if testo(x, *sede, "country") == "IT" and re.search(r"\bin liquidazione\b", piano(nome)):
        return None
    nazionale = testo(x, *soggetto, "registeredAs")
    # In Italia l'iscrizione riportata è il codice fiscale.
    italiana = testo(x, *sede, "country") == "IT" and re.fullmatch(r"\d{11}", nazionale)
    return Impresa(
        nome=nome[:300],
        paese=testo(x, *sede, "country"),
        indirizzo=", ".join(str(v) for v in lista(x, *sede, "addressLines"))[:300],
        citta=testo(x, *sede, "city"),
        cap=testo(x, *sede, "postalCode"),
        registro=nome_fonte("gleif"),
        numero=codice,
        cf=nazionale if italiana else "",
        stato="verificata",
        motivo=t("Codice LEI {codice} attivo, nome coincidente.", codice=codice),
        evidenze=[
            Evidenza(
                titolo=nome_fonte("gleif"),
                url=f"https://search.gleif.org/#/record/{codice}",
                nota=t(
                    "LEI {codice}, iscrizione nazionale {nazionale}.",
                    codice=codice,
                    nazionale=nazionale,
                ),
            )
        ],
    )


def _chiedi_lei(nome: str, paese: str, pagina: int, cache_ore: int) -> object:
    parametri = {
        "filter[entity.legalName]": nome,
        "filter[entity.legalAddress.country]": paese,
        "page[size]": "100",
        "page[number]": str(pagina),
    }
    return chiedi_json(Richiesta(LEI, parametri, pausa=1), cache_ore)


def _in_zona(x: object, i: Impresa, luogo: str, z: Zona | None) -> bool:
    if z is None:
        return nel_luogo(i, luogo)
    suddivisione = testo(x, "attributes", "entity", "legalAddress", "region")
    return z.contiene(suddivisione, i.cap, i.citta)


def _lei_con_parola(r: Ricerca, parola: str, z: Zona | None) -> tuple[list[Impresa], int]:
    """Imprese attive con la parola nel nome e nella zona, e occorrenze nel paese."""
    c = r.criteri
    righe: list[Impresa] = []
    totale = 0
    for pagina in range(1, 6):
        dato = _chiedi_lei(f"*{parola}*", c.paese, pagina, r.imp.cache_ore)
        totale = intero(dato, "meta", "pagination", "total")
        for x in lista(dato, "data"):
            i = _impresa_lei(x)
            nel_nome = i and i.paese == c.paese and piano(parola) in piano(i.nome)
            if i and nel_nome and _in_zona(x, i, c.luogo, z):
                i.ruolo, i.attivita = r.ruolo(), t(INDIZIO)
                righe.append(i)
        if pagina >= intero(dato, "meta", "pagination", "lastPage") or len(righe) >= r.massimo:
            break
    return righe, totale


def cerca_lei(r: Ricerca) -> Esito:
    c = r.criteri
    z = zona(c.luogo) if c.paese == "IT" else None
    trovate: dict[str, Impresa] = {}
    totale = 0
    for parola in r.parole:
        righe, occorrenze = _lei_con_parola(r, parola, z)
        totale += occorrenze
        trovate |= {i.numero: i for i in righe if i.numero not in trovate}
    parole = t(" o ").join(f"«{p}»" for p in r.parole)
    dove = f" in {z.descrizione}" if z else ""
    passo = t(
        "Nome contenente {parole} in {valore}, {totale} occorrenze, {n_trovate} attive{dove}. Copre solo le imprese con codice LEI.",
        parole=parole,
        valore=nome_paese(c.paese),
        totale=totale,
        n_trovate=len(trovate),
        dove=dove,
    )
    return Esito("gleif", list(trovate.values())[: r.massimo], passo)


def lei_per_nome(nome: str, paese: str, cache_ore: int) -> Impresa | None:
    trovate = [_impresa_lei(x) for x in lista(_chiedi_lei(nome, paese, 1, cache_ore), "data")]
    uguali = [i for i in trovate if i and nome_normale(i.nome) == nome_normale(nome)]
    return uguali[0] if len(uguali) == 1 else None


def controlla_iva(piva: str, cache_ore: int) -> tuple[bool, str, str]:
    """Esito VIES: valida, nome e indirizzo registrati. Alcuni Stati non comunicano il nome."""
    paese, numero = piva[:2], piva[2:]
    url = f"{VIES}/rest-api/ms/{paese}/vat/{numero}"
    dato = chiedi_json(Richiesta(url, pausa=1), cache_ore)
    esito = testo(dato, "userError")
    if esito not in ("VALID", "INVALID"):
        raise ValueError(t("VIES: {esito}", esito=esito or t("nessun esito")))
    nome, sede = testo(dato, "name"), testo(dato, "address")
    return (
        esito == "VALID",
        "" if nome == "---" else nome,
        "" if sede == "---" else re.sub(r"\s+", " ", sede),
    )
