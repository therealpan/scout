# pyright: strict
"""Elenchi per zona: Google Places con API ufficiale, OpenStreetMap, e Exa facoltativa."""

import hashlib
import re
from datetime import datetime
from functools import partial
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from .archivio import Archivio, aggiorna
from .fonti_base import Esito, Ricerca
from .json_sicuro import Json, intero, lista, nodo, numero, testo
from .lingua import corrente, t
from .mazzo import chiave, chiavi_comuni
from .modelli import Criteri, Evidenza, Impresa
from .prodotti import in_elenco, nome_paese, nome_prodotto
from .rete import Richiesta, chiedi_json

GOOGLE = "https://places.googleapis.com/v1/places:searchText"
# Con questi campi ogni chiamata conta come «Text Search Enterprise»: 1.000 al mese gratuite.
CAMPI = (
    "id displayName formattedAddress addressComponents businessStatus primaryType primaryTypeDisplayName "
    "googleMapsUri websiteUri internationalPhoneNumber"
)
OVERPASS = "https://overpass-api.de/api/interpreter"
CHIAVI_OSM = {"amenity", "craft", "industrial", "office", "shop", "tourism"}
POCHI_LUOGHI = 10  # sotto, si ripete la ricerca nella lingua del paese
# Distributori e produttori, come li chiama chi cerca in quel paese.
_TEDESCO = ("Großhandel", "Hersteller")
_SPAGNOLO = ("distribuidores", "fabricantes")
RUOLI_LOCALI = {
    "DE": _TEDESCO,
    "AT": _TEDESCO,
    "FR": ("distributeurs", "fabricants"),
    "ES": _SPAGNOLO,
    "MX": _SPAGNOLO,
    "AR": _SPAGNOLO,
    "CL": _SPAGNOLO,
    "CO": _SPAGNOLO,
    "PE": _SPAGNOLO,
    "PT": ("distribuidores", "fabricantes"),
    "BR": ("distribuidores", "fabricantes"),
    "NL": ("groothandel", "producenten"),
    "PL": ("hurtownia", "producenci"),
}
# Vendita al dettaglio: esclusa quando si cercano produttori o distributori.
DETTAGLIO = {
    "pharmacy", "drugstore", "supermarket", "grocery_store", "convenience_store", "hypermarket",
    "discount_store", "department_store", "shopping_mall", "liquor_store",
}  # fmt: skip
PICCOLI = {"SG", "MC", "SM", "LI", "MT", "LU", "AD", "VA", "HK"}


class TettoGoogle(Exception):
    pass


def mese_google() -> str:
    """Le quote Google si azzerano il primo del mese, ora del Pacifico."""
    return datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m")


def _conto_google(voce: str = "") -> str:
    """Un conteggio per chiave e per voce di costo, chiunque la usi: la quota è del progetto Google."""
    in_uso = chiave("google")
    nome = f"google{voce}"
    if not in_uso or in_uso == chiavi_comuni().get("google"):
        return f"{nome}.json"
    return f"{nome}-{hashlib.sha256(in_uso.encode()).hexdigest()[:16]}.json"


def uso_google(archivio: Archivio, voce: str = "") -> int:
    dato, _ = archivio.leggi(_conto_google(voce))
    return intero(dato, "chiamate") if testo(dato, "mese") == mese_google() else 0


def prenota_google(archivio: Archivio, tetto: int, voce: str = "") -> None:
    """Conta la chiamata prima di farla: il tetto non si supera nemmeno con richieste parallele."""

    def modifica(dato: Json) -> None:
        usate = intero(dato, "chiamate") if testo(dato, "mese") == mese_google() else 0
        if usate >= tetto:
            raise TettoGoogle
        dato["mese"], dato["chiamate"] = mese_google(), usate + 1

    aggiorna(archivio, _conto_google(voce), modifica)


def _componente(x: object, tipo: str) -> str:
    for c in lista(x, "addressComponents"):
        if tipo in lista(c, "types"):
            return testo(c, "shortText" if tipo == "country" else "longText")
    return ""


def _impresa_google(x: object) -> Impresa:
    return Impresa(
        nome=testo(x, "displayName", "text")[:300],
        paese=_componente(x, "country")[:2],
        indirizzo=testo(x, "formattedAddress")[:300],
        citta=_componente(x, "locality") or _componente(x, "postal_town"),
        cap=_componente(x, "postal_code"),
        sito=testo(x, "websiteUri").split("?")[0],
        telefono=testo(x, "internationalPhoneNumber"),
        attivita=testo(x, "primaryTypeDisplayName", "text"),
        google_id=testo(x, "id"),
        solo_google=True,
        sito_da_google=True,
        motivo=t("Presente su Google Maps. Identità legale da confermare."),
        evidenze=[
            Evidenza(
                titolo=t("Google Maps"),
                url=testo(x, "googleMapsUri"),
                nota=t("Scheda su Google Maps."),
            )
        ],
    )


def _pagina_google(archivio: Archivio, tetto: int, corpo: dict[str, object]) -> object:
    maschera = ",".join(f"places.{c}" for c in CAMPI.split()) + ",nextPageToken"
    intestazioni = {
        "X-Goog-Api-Key": chiave("google"),
        "X-Goog-FieldMask": maschera,
    }
    # I contenuti di Google non vanno in cache: si può conservare solo l'identificativo.
    prenota = partial(prenota_google, archivio, tetto)
    return chiedi_json(Richiesta(GOOGLE, intestazioni=intestazioni, corpo=corpo, prima=prenota))


def _richieste_google(c: Criteri) -> list[str]:
    """La frase nella lingua dell'utente e quella nella lingua del paese, dove la conosciamo."""
    ruolo = {"buyer": "distributori", "supplier": "produttori"}.get(c.ruolo, "")
    frasi = [(ruolo, c.prodotto or c.termine)]
    locali = RUOLI_LOCALI.get(c.paese)
    if locali and c.termine and ruolo:
        frasi.append((locali[c.ruolo == "supplier"], c.termine))
    luogo = (c.luogo, nome_paese(c.paese))
    return [" ".join(p for p in (*frase, *luogo) if p) for frase in frasi]


def _luoghi(r: Ricerca, archivio: Archivio, richiesta: str) -> tuple[list[Impresa], str]:
    """Le imprese aperte trovate con una frase, e l'avviso se la quota è finita."""
    c = r.criteri
    corpo: dict[str, object] = {
        "textQuery": richiesta,
        "languageCode": corrente(),
        "regionCode": c.paese,
        "pageSize": 20,
    }
    righe: list[Impresa] = []
    noto = in_elenco(c.prodotto)
    negozi = c.ruolo == "tutti" or (noto is not None and noto.di_servizio)
    for _ in range(min(r.imp.google_risultati, r.massimo + 19) // 20):
        try:
            dato = _pagina_google(archivio, r.imp.google_tetto_mese, corpo)
        except TettoGoogle:
            return righe, t(
                "Tetto mensile di Google raggiunto: la fonte riprende il mese prossimo."
            )
        aperti = [
            _impresa_google(x)
            for x in lista(dato, "places")
            if testo(x, "businessStatus") in ("OPERATIONAL", "")
            and (negozi or testo(x, "primaryType") not in DETTAGLIO)
        ]
        righe.extend(i for i in aperti if i.nome and i.paese == c.paese)
        seguito = testo(dato, "nextPageToken")
        if not seguito:
            break
        corpo["pageToken"] = seguito
    return righe, ""


def cerca_google(r: Ricerca, archivio: Archivio) -> Esito:
    richieste = _richieste_google(r.criteri)
    richiesta = richieste[0]
    righe, avviso = _luoghi(r, archivio, richiesta)
    # Pochi luoghi: nella lingua del paese Google trova imprese che la frase italiana non trova.
    if len(righe) < POCHI_LUOGHI and not avviso and len(richieste) > 1:
        richiesta = "», «".join(richieste)
        altre, avviso = _luoghi(r, archivio, richieste[1])
        viste = {i.google_id for i in righe}
        righe += [i for i in altre if i.google_id not in viste]
    for i in righe:
        i.ruolo = r.ruolo()
    return Esito(
        "google",
        righe,
        t(
            "Ricerca «{richiesta}»: {n_righe} luoghi aperti.",
            richiesta=richiesta,
            n_righe=len(righe),
        ),
        avviso,
    )


def sito_da_google(archivio: Archivio, tetto: int, impresa: Impresa) -> tuple[str, str]:
    """Sito e identificativo per un'impresa già nota. Il sito va poi confermato leggendolo."""
    return luogo_google(archivio, tetto, impresa)[:2]


def luogo_google(archivio: Archivio, tetto: int, impresa: Impresa) -> tuple[str, str, str]:
    """Sito, identificativo e tipo di attività secondo Google, con una sola chiamata."""
    corpo: dict[str, object] = {
        "textQuery": f"{impresa.nome} {impresa.citta} {nome_paese(impresa.paese)}",
        "languageCode": corrente(),
        "pageSize": 1,
    }
    luoghi = lista(_pagina_google(archivio, tetto, corpo), "places")
    if not luoghi:
        return "", "", ""
    primo = luoghi[0]
    # «Punto d'interesse» non dice che cosa fa l'impresa.
    generico = testo(primo, "primaryType") in ("", "point_of_interest", "establishment")
    tipo = "" if generico else testo(primo, "primaryTypeDisplayName", "text")
    return testo(primo, "websiteUri").split("?")[0], testo(primo, "id"), tipo


def etichetta_osm_valida(etichetta: str) -> bool:
    chiave, _, valore = etichetta.partition("=")
    return chiave in CHIAVI_OSM and re.fullmatch(r"[a-z_]{2,40}", valore) is not None


def _interrogazione(r: Ricerca) -> str:
    c = r.criteri
    chiave, _, valore = c.osm.partition("=")
    cucina = '["cuisine"~"italian|pizza"]' if c.prodotto == "ristoranti italiani" else ""
    paese = f'area["ISO3166-1"="{c.paese}"]["admin_level"="2"]->.z;'
    # Il nome del luogo è già ridotto a lettere, cifre, spazi, apostrofi e trattini.
    luogo = re.sub(r"[^\w '-]", "", c.luogo)
    zona = (
        f'{paese}rel(area.z)["boundary"="administrative"][~"^name(:it|:en)?$"~"^{luogo}$",i];'
        "map_to_area->.z;"
        if luogo
        else paese
    )
    massimo = min(r.massimo, 1000)
    return (
        f'[out:json][timeout:50];{zona}nwr["{chiave}"="{valore}"]{cucina}["name"](area.z);'
        f"out tags center {massimo};"
    )


def _impresa_osm(x: object, paese: str) -> Impresa:
    e = nodo(x, "tags")
    sito = testo(e, "website") or testo(e, "contact:website")
    via = f"{testo(e, 'addr:street')} {testo(e, 'addr:housenumber')}".strip()
    url = f"https://www.openstreetmap.org/{testo(x, 'type')}/{testo(x, 'id')}"
    return Impresa(
        nome=testo(e, "name")[:300],
        paese=paese,
        indirizzo=via,
        citta=testo(e, "addr:city"),
        cap=testo(e, "addr:postcode"),
        sito=sito if sito.startswith("http") else f"https://{sito}" if sito else "",
        telefono=(testo(e, "phone") or testo(e, "contact:phone"))[:60],
        lat=numero(x, "lat") or numero(x, "center", "lat"),
        lon=numero(x, "lon") or numero(x, "center", "lon"),
        motivo=t("Presente su OpenStreetMap. Identità legale da confermare."),
        evidenze=[
            Evidenza(
                titolo="OpenStreetMap",
                url=url,
                nota=t("Scheda redatta dai contributori di OpenStreetMap, licenza ODbL."),
            )
        ],
    )


def cerca_osm(r: Ricerca) -> Esito:
    c = r.criteri
    richiesta = Richiesta(OVERPASS, modulo={"data": _interrogazione(r)}, pausa=5, attesa=60)
    dato = chiedi_json(richiesta, r.imp.cache_ore)
    righe = [_impresa_osm(x, c.paese) for x in lista(dato, "elements")]
    for i in righe:
        i.ruolo = r.ruolo()
        i.attivita = (
            f"{nome_prodotto(c.prodotto).capitalize()} (OpenStreetMap {c.osm})"
            if c.prodotto
            else t("Categoria {osm}", osm=c.osm)
        )
    zona = c.luogo or nome_paese(c.paese)
    passo = t(
        "Categoria {osm} a {zona}: {quante} attività.", osm=c.osm, zona=zona, quante=len(righe)
    )
    return Esito("osm", righe, passo)


def cerca_exa(r: Ricerca) -> Esito:
    c = r.criteri
    ruolo = "manufacturer" if c.ruolo == "supplier" else "importer distributor wholesale"
    dato = chiedi_json(
        Richiesta(
            "https://api.exa.ai/search",
            intestazioni={"x-api-key": chiave("exa")},
            corpo={
                "query": f"{c.prodotto or c.termine} {ruolo} {c.luogo} {nome_paese(c.paese)}",
                "numResults": 10,
                "category": "company",
            },
        ),
        r.imp.cache_ore,
    )
    righe: dict[str, Impresa] = {}
    for x in lista(dato, "results"):
        parti = urlsplit(testo(x, "url"))
        dominio = (parti.hostname or "").removeprefix("www.")
        if (
            parti.scheme != "https"
            or not dominio
            or re.search(r"(google|facebook|linkedin|instagram|wikipedia)\.", dominio)
        ):
            continue
        righe[dominio] = Impresa(
            nome=(testo(x, "title") or dominio)[:300],
            paese=c.paese,
            sito=f"https://{parti.hostname}/",
            ruolo=r.ruolo(),
            attivita=t("Da confermare"),
            motivo=t("Dominio proposto da una ricerca web. Identità da confermare."),
            evidenze=[
                Evidenza(titolo="Exa", url=testo(x, "url"), nota=t("Risultato di ricerca web."))
            ],
        )
    return Esito(
        "exa",
        list(righe.values()),
        t("Ricerca web: {n_righe} domini candidati.", n_righe=len(righe)),
    )
