# pyright: strict
"""Registri nazionali delle imprese con API gratuita. Ognuno legge la propria risposta."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, replace

from .fonti_base import INDIZIO, Esito, Ricerca, nel_luogo, nome_locale
from .json_sicuro import intero, lista, nodo, testo
from .lingua import t
from .modelli import Evidenza, Impresa, nome_fonte
from .prodotti import NACE21, classi_francesi, nome_normale
from .rete import NonRaggiungibile, Richiesta, chiedi_json


@dataclass(frozen=True)
class Domanda:
    """Una pagina di richiesta a un registro: per nome, per codice attività o per entrambi."""

    termine: str = ""
    nace: str = ""
    pagina: int = 0
    luogo: str = ""

    @property
    def cinque(self) -> str:
        """NACE a quattro cifre scritto nella classificazione nazionale a cinque."""
        cifre = self.nace.replace(".", "")
        return cifre.ljust(5, "0")


@dataclass(frozen=True)
class Registro:
    fonte: str
    paese: str
    richiesta: Callable[[Domanda], Richiesta]
    leggi: Callable[[object], tuple[list[Impresa], int]]
    per_pagina: int
    per_nace: bool
    pausa: float = 0.3
    # Il registro classifica già le imprese con la NACE rev. 2.1.
    nuova_nace: bool = False


def _verificata(fonte: str, paese: str, nome: str, numero: str, url: str) -> Impresa:
    return Impresa(
        nome=nome[:300],
        paese=paese,
        registro=nome_fonte(fonte),
        numero=numero,
        stato="verificata",
        motivo=t(
            "Iscritta e attiva in {valore} con numero {numero}.",
            valore=nome_fonte(fonte),
            numero=numero,
        ),
        evidenze=[
            Evidenza(
                titolo=nome_fonte(fonte),
                url=url,
                nota=t("Numero {numero}, impresa attiva.", numero=numero),
            )
        ],
    )


def _cerca_francia(d: Domanda) -> Richiesta:
    p = {"etat_administratif": "A", "per_page": "25", "page": str(d.pagina + 1)}
    p |= {"minimal": "true", "include": "siege"}
    # La ricerca testuale francese comprende l'indirizzo della sede.
    if d.termine or d.luogo:
        p["q"] = f"{d.termine} {d.luogo}".strip()
    if d.nace:
        p["activite_principale"] = classi_francesi(d.nace) or d.nace
    return Richiesta("https://recherche-entreprises.api.gouv.fr/search", p)


def _leggi_francia(dato: object) -> tuple[list[Impresa], int]:
    righe: list[Impresa] = []
    for x in lista(dato, "results"):
        siren = testo(x, "siren")
        url = f"https://annuaire-entreprises.data.gouv.fr/entreprise/{siren}"
        i = _verificata("francia", "FR", testo(x, "nom_complet"), siren, url)
        i.indirizzo = testo(x, "siege", "adresse")[:300]
        i.citta, i.cap = testo(x, "siege", "libelle_commune"), testo(x, "siege", "code_postal")
        i.nace = testo(x, "siege", "activite_principale")
        # La chiave della partita IVA francese si calcola dal SIREN: VIES la conferma dopo.
        if re.fullmatch(r"\d{9}", siren):
            i.piva = f"FR{(12 + 3 * (int(siren) % 97)) % 97:02d}{siren}"
        righe.append(i)
    return righe, intero(dato, "total_results")


def _cerca_norvegia(d: Domanda) -> Richiesta:
    p = {"size": "100", "page": str(d.pagina), "konkurs": "false"}
    if d.termine:
        p["navn"] = d.termine
    if d.nace:
        p["naeringskode"] = d.nace  # La classe comprende le sottoclassi nazionali.
    return Richiesta("https://data.brreg.no/enhetsregisteret/api/enheter", p)


def _leggi_norvegia(dato: object) -> tuple[list[Impresa], int]:
    righe: list[Impresa] = []
    for x in lista(dato, "_embedded", "enheter"):
        if nodo(x, "underAvvikling") is True:
            continue
        numero = testo(x, "organisasjonsnummer")
        url = f"https://data.brreg.no/enhetsregisteret/api/enheter/{numero}"
        i = _verificata("norvegia", "NO", testo(x, "navn"), numero, url)
        via = ", ".join(str(v) for v in lista(x, "forretningsadresse", "adresse"))
        i.indirizzo = via[:300]
        i.citta = testo(x, "forretningsadresse", "poststed")
        i.cap = testo(x, "forretningsadresse", "postnummer")
        i.nace = testo(x, "naeringskode1", "kode")
        i.attivita = testo(x, "naeringskode1", "beskrivelse")[:300]
        sito = testo(x, "hjemmeside")
        i.sito = sito if sito.startswith("http") else f"https://{sito}" if sito else ""
        i.telefono = testo(x, "telefon")
        righe.append(i)
    return righe, intero(dato, "page", "totalElements")


def _cerca_cechia(d: Domanda) -> Richiesta:
    corpo: dict[str, object] = {"pocet": 100, "start": d.pagina * 100}
    if d.termine:
        corpo["obchodniJmeno"] = d.termine
    if d.nace:
        corpo["czNace"] = [d.cinque]
    base = "https://ares.gov.cz/ekonomicke-subjekty-v-be/rest/ekonomicke-subjekty"
    return Richiesta(base + "/vyhledat", corpo=corpo)


def _leggi_cechia(dato: object) -> tuple[list[Impresa], int]:
    righe: list[Impresa] = []
    for x in lista(dato, "ekonomickeSubjekty"):
        nome = testo(x, "obchodniJmeno")
        if "v likvidaci" in nome or testo(x, "datumZaniku"):
            continue
        ico = testo(x, "ico")
        url = f"https://ares.gov.cz/ekonomicke-subjekty?ico={ico}"
        i = _verificata("cechia", "CZ", nome, ico, url)
        i.indirizzo = testo(x, "sidlo", "textovaAdresa")[:300]
        i.citta, i.cap = testo(x, "sidlo", "nazevObce"), testo(x, "sidlo", "psc")
        i.piva = testo(x, "dic")
        righe.append(i)
    return righe, intero(dato, "pocetCelkem")


def _cerca_finlandia(d: Domanda) -> Richiesta:
    p = {"page": str(d.pagina + 1)}
    if d.termine:
        p["name"] = d.termine
    if d.nace:
        p["mainBusinessLine"] = d.cinque
    return Richiesta("https://avoindata.prh.fi/opendata-ytj-api/v3/companies", p)


def _leggi_finlandia(dato: object) -> tuple[list[Impresa], int]:
    righe: list[Impresa] = []
    for x in lista(dato, "companies"):
        nomi = [n for n in lista(x, "names") if not testo(n, "endDate") and testo(n, "type") == "1"]
        numero = testo(x, "businessId", "value")
        if not nomi or testo(x, "endDate"):
            continue
        url = f"https://avoindata.prh.fi/opendata-ytj-api/v3/companies?businessId={numero}"
        i = _verificata("finlandia", "FI", testo(nomi[0], "name"), numero, url)
        indirizzi = lista(x, "addresses")
        if indirizzi:
            a = indirizzi[0]
            i.indirizzo = f"{testo(a, 'street')} {testo(a, 'buildingNumber')}".strip()
            i.cap = testo(a, "postCode")
            uffici = lista(a, "postOffices")
            i.citta = testo(uffici[0], "city") if uffici else ""
        i.nace = testo(x, "mainBusinessLine", "type")
        sito = testo(x, "website", "url")
        i.sito = sito if sito.startswith("http") else f"https://{sito}" if sito else ""
        i.piva = "FI" + numero.replace("-", "")
        righe.append(i)
    return righe, intero(dato, "totalResults")


def _cerca_singapore(d: Domanda) -> Richiesta:
    p = {"resource_id": "d_3f960c10fed6145404ca7b821f263b87", "q": d.termine}
    p |= {"limit": "100", "offset": str(d.pagina * 100)}
    return Richiesta("https://data.gov.sg/api/action/datastore_search", p, pausa=3)


def _leggi_singapore(dato: object) -> tuple[list[Impresa], int]:
    record = lista(dato, "result", "records")
    righe: list[Impresa] = []
    for x in record:
        if testo(x, "uen_status_desc") != "Registered":
            continue
        uen = testo(x, "uen")
        url = "https://data.gov.sg/datasets/d_3f960c10fed6145404ca7b821f263b87/view"
        i = _verificata("singapore", "SG", testo(x, "entity_name"), uen, url)
        i.indirizzo, i.citta = testo(x, "reg_street_name"), "Singapore"
        i.cap = testo(x, "reg_postal_code")
        righe.append(i)
    totale = testo(record[0], "_full_count") if record else "0"
    return righe, int(totale) if totale.isdigit() else 0


def _cerca_estonia(d: Domanda) -> Richiesta:
    return Richiesta("https://ariregister.rik.ee/est/api/autocomplete", {"q": d.termine}, pausa=1)


def _leggi_estonia(dato: object) -> tuple[list[Impresa], int]:
    righe: list[Impresa] = []
    for x in lista(dato, "data"):
        if testo(x, "status") != "R":
            continue
        i = _verificata("estonia", "EE", testo(x, "name"), testo(x, "reg_code"), testo(x, "url"))
        i.indirizzo, i.cap = testo(x, "legal_address"), testo(x, "zip_code")
        righe.append(i)
    return righe, len(righe)


def _cerca_slovacchia(d: Domanda) -> Richiesta:
    return Richiesta(
        "https://api.statistics.sk/rpo/v1/search", {"fullName": d.termine}, pausa=1, attesa=40
    )


def _leggi_slovacchia(dato: object) -> tuple[list[Impresa], int]:
    righe: list[Impresa] = []
    for x in lista(dato, "results"):
        nomi = [n for n in lista(x, "fullNames") if not testo(n, "validTo")]
        numeri = lista(x, "identifiers")
        if testo(x, "termination") or not nomi or not numeri:
            continue
        ico = testo(numeri[0], "value")
        url = f"https://rpo.statistics.sk/rpo/#search?identifier={ico}"
        i = _verificata("slovacchia", "SK", testo(nomi[0], "value"), ico, url)
        attuali = [a for a in lista(x, "addresses") if not testo(a, "validTo")]
        if attuali:
            a = attuali[0]
            i.indirizzo = f"{testo(a, 'street')} {testo(a, 'buildingNumber')}".strip()
            i.citta = testo(a, "municipality", "value")
            i.cap = next((str(c) for c in lista(a, "postalCodes")), "")
        righe.append(i)
    return righe, len(righe)


def _cerca_lettonia(d: Domanda) -> Richiesta:
    p = {"resource_id": "25e80bf3-f107-4ab4-89ef-251b5b9374e9", "q": d.termine}
    p |= {"limit": "100", "offset": str(d.pagina * 100)}
    return Richiesta("https://data.gov.lv/dati/lv/api/3/action/datastore_search", p, pausa=1)


def _leggi_lettonia(dato: object) -> tuple[list[Impresa], int]:
    righe: list[Impresa] = []
    for x in lista(dato, "result", "records"):
        if testo(x, "terminated") or testo(x, "closed"):
            continue
        numero = testo(x, "regcode")
        url = f"https://info.ur.gov.lv/#/legal-entity/{numero}"
        i = _verificata("lettonia", "LV", testo(x, "name"), numero, url)
        i.indirizzo = testo(x, "address")
        i.citta = i.indirizzo.split(",")[0]
        i.piva = "LV" + numero
        righe.append(i)
    return righe, intero(dato, "result", "total")


def _cerca_irlanda(d: Domanda) -> Richiesta:
    filtri: dict[str, int] = {"company_status_code": 1151}
    if d.nace:
        filtri["nace_v2_code"] = int(d.nace.replace(".", ""))
    p = {"resource_id": "3fef41bc-b8f4-4b10-8434-ce51c29b1bba", "filters": json.dumps(filtri)}
    p |= {"limit": "100", "offset": str(d.pagina * 100)}
    if d.termine:
        p["q"] = d.termine
    return Richiesta("https://opendata.cro.ie/api/3/action/datastore_search", p, pausa=1, attesa=40)


def _leggi_irlanda(dato: object) -> tuple[list[Impresa], int]:
    righe: list[Impresa] = []
    for x in lista(dato, "result", "records"):
        numero = testo(x, "company_num")
        url = "https://opendata.cro.ie/dataset/companies"
        i = _verificata("irlanda", "IE", testo(x, "company_name"), numero, url)
        via = [testo(x, f"company_address_{n}") for n in range(1, 5)]
        i.indirizzo = ", ".join(v for v in via if v)[:300]
        i.cap, i.nace = testo(x, "eircode"), testo(x, "nace_v2_code")
        righe.append(i)
    return righe, intero(dato, "result", "total")


REGISTRI = {
    r.paese: r
    for r in (
        Registro("francia", "FR", _cerca_francia, _leggi_francia, 25, True),
        Registro("norvegia", "NO", _cerca_norvegia, _leggi_norvegia, 100, True, nuova_nace=True),
        Registro("cechia", "CZ", _cerca_cechia, _leggi_cechia, 100, True, nuova_nace=True),
        Registro(
            "finlandia", "FI", _cerca_finlandia, _leggi_finlandia, 100, True, 1, nuova_nace=True
        ),
        Registro("singapore", "SG", _cerca_singapore, _leggi_singapore, 100, False),
        Registro("estonia", "EE", _cerca_estonia, _leggi_estonia, 10, False),
        Registro("slovacchia", "SK", _cerca_slovacchia, _leggi_slovacchia, 5000, False),
        Registro("irlanda", "IE", _cerca_irlanda, _leggi_irlanda, 100, True),
        Registro("lettonia", "LV", _cerca_lettonia, _leggi_lettonia, 100, False),
    )
}


TETTO_FRANCIA = 10_000


def cerca(r: Ricerca) -> Esito:
    """Elenco dal registro del paese: per codice attività dove esiste, altrimenti per nome."""
    reg, c = REGISTRI[r.criteri.paese], r.criteri
    if not (reg.per_nace and c.nace):
        return _elenco(r, reg, Domanda(termine=c.termine))
    per_nome = Domanda(termine=c.termine)
    if reg.nuova_nace and not re.fullmatch(r"\d{2}\.\d{2}", c.nace):
        # Nella rev. 2.1 gli stessi gruppi indicano altri settori: si converte solo la classe intera.
        avviso = t(
            "{valore}: indica la classe NACE a quattro cifre, come 46.34.",
            valore=nome_fonte(reg.fonte),
        )
        return (
            replace(_elenco(r, reg, per_nome), avviso=avviso)
            if c.termine
            else Esito(reg.fonte, avviso=avviso)
        )
    nace = NACE21.get(c.nace, c.nace) if reg.nuova_nace else c.nace
    try:
        esito = _elenco(r, reg, Domanda(nace=nace))
    except NonRaggiungibile:
        # Anche il registro ceco, che rifiuta i settori con più di mille imprese.
        if not c.termine:
            raise
        avviso = t(
            "{valore}: ricerca per settore non riuscita, elenco per nome.",
            valore=nome_fonte(reg.fonte),
        )
        return replace(_elenco(r, reg, per_nome), avviso=avviso)
    return esito if esito.righe or not c.termine else _elenco(r, reg, per_nome)


def _elenco(r: Ricerca, reg: Registro, domanda: Domanda) -> Esito:
    per_nace = bool(domanda.nace)
    righe: list[Impresa] = []
    totale = 0
    avviso = ""
    luogo = nome_locale(r.criteri.luogo)
    for pagina in range(20):
        richiesta = reg.richiesta(Domanda(domanda.termine, domanda.nace, pagina, luogo))
        try:
            nuove, totale = reg.leggi(chiedi_json(richiesta, r.imp.cache_ore))
        except NonRaggiungibile:
            if not pagina:
                raise
            avviso = t("{valore} ha risposto solo in parte.", valore=nome_fonte(reg.fonte))
            break
        righe.extend(i for i in nuove if nel_luogo(i, luogo))
        if (pagina + 1) * reg.per_pagina >= totale or len(righe) >= r.massimo:
            break
    revisione = " rev. 2.1" if reg.nuova_nace else ""
    criterio = (
        t("NACE {nace}{revisione}", nace=domanda.nace, revisione=revisione)
        if per_nace
        else t("nome contenente «{termine}»", termine=domanda.termine)
    )
    for i in righe:
        i.ruolo = r.ruolo()
        if not i.attivita:
            i.attivita = t("Codice attività dichiarato") if per_nace else t(INDIZIO)
        i.evidenze[0].nota += t(" Criterio: {criterio}.", criterio=criterio)
    # L'API francese non conta oltre diecimila.
    almeno = t("almeno ") if reg.fonte == "francia" and totale == TETTO_FRANCIA else ""
    passo = t(
        "{criterio}, {almeno}{totale} iscrizioni trovate, {valore} attive in lista.",
        criterio=criterio,
        almeno=almeno,
        totale=totale,
        valore=min(len(righe), r.massimo),
    )
    passo += t(" Sede a {luogo}.", luogo=r.criteri.luogo) if luogo else ""
    return Esito(reg.fonte, righe[: r.massimo], passo, avviso)


def per_nome(paese: str, nome: str, cache_ore: int) -> Impresa | None:
    """L'unica impresa del registro con lo stesso nome normalizzato. Omonimi: nessuna risposta."""
    reg = REGISTRI[paese]
    righe, _ = reg.leggi(chiedi_json(reg.richiesta(Domanda(termine=nome)), cache_ore))
    uguali = [i for i in righe if nome_normale(i.nome) == nome_normale(nome)]
    return uguali[0] if len(uguali) == 1 else None
