# pyright: strict
"""OpenStreetMap interrogato per nome in una zona italiana, con il servizio pubblico Photon."""

import re
from urllib.parse import urlencode

from .fonti_base import Esito, Ricerca, nel_luogo
from .json_sicuro import lista, nodo, testo
from .lingua import da_tradurre, t
from .modelli import Evidenza, Impresa
from .prodotti import piano
from .rete import NonRaggiungibile, Richiesta, chiedi_json
from .zone_it import Zona, zona

PHOTON = "https://photon.komoot.io/api/"
ITALIA = "6.6,35.4,18.6,47.1"
RIGHE = 50  # Massimo concesso dal servizio per ogni richiesta.
TIPI = {"N": "node", "W": "way", "R": "relation"}
# Prima chi produce e gli uffici, poi i negozi.
CATEGORIE = {
    "man_made": da_tradurre("Stabilimento"),
    "industrial": da_tradurre("Stabilimento"),
    "craft": da_tradurre("Laboratorio"),
    "building": da_tradurre("Stabilimento"),
    "landuse": da_tradurre("Stabilimento"),
    "office": da_tradurre("Ufficio"),
    "shop": da_tradurre("Negozio"),
}
# Un gruppo per richiesta: ognuna restituisce al massimo 50 luoghi.
ETICHETTE = [["office", "craft", "man_made", "building:industrial", "landuse:industrial"], ["shop"]]
# Chi cerca produttori o distributori non cerca il negozio, salvo che il nome dica altro.
NON_SOLO_NEGOZIO = re.compile(
    r"\w{3,}ific(?:io|i)\b|\b(?:fabbric\w+|industri\w+|torrefazion\w+|produ\w+|ingrosso|grossist\w+|"
    r"distribu\w+|import\w*|s\.?r\.?l|s\.?p\.?a|s\.?n\.?c|s\.?a\.?s)\b"
)
# Negozi che non producono né distribuiscono, qualunque sia il nome.
DETTAGLIO = {
    "supermarket",
    "convenience",
    "chemist",
    "department_store",
    "mall",
    "general",
    "kiosk",
}
PRODUTTIVI = {"industrial", "works", "warehouse"}


def _riquadro(luogo: str, z: Zona | None, cache_ore: int) -> str:
    """Estensione della zona. Vuota se il servizio non la riconosce."""
    if not luogo:
        return ITALIA
    strato = "city" if z is None else "state" if z.regione else "county"
    nome = z.nome if z else luogo
    parametri = {"q": nome, "layer": strato, "countrycode": "IT", "limit": "1"}
    trovati = lista(chiedi_json(Richiesta(PHOTON, parametri, pausa=1), cache_ore), "features")
    estremi = lista(trovati[0], "properties", "extent") if trovati else []
    match [x for x in estremi if isinstance(x, int | float)]:
        case [ovest, nord, est, sud]:
            return f"{ovest},{sud},{est},{nord}"
        case _:
            return ""


def _impresa(x: object, r: Ricerca, z: Zona | None, parola: str) -> Impresa | None:
    p = nodo(x, "properties")
    nome, gruppo, valore = testo(p, "name"), testo(p, "osm_key"), testo(p, "osm_value")
    if testo(p, "countrycode") != "IT" or gruppo not in CATEGORIE:
        return None
    if gruppo in ("building", "landuse", "man_made") and valore not in PRODUTTIVI:
        return None
    # «Pastificio» e basta non identifica un'impresa.
    cercata, scritto = piano(parola), piano(nome)
    if not re.search(rf"\b{re.escape(cercata)}\b", scritto) or len(scritto) <= len(cercata) + 2:
        return None
    if re.match(r"(?:area )?ex\b", scritto):
        return None
    negozio = valore in DETTAGLIO or not NON_SOLO_NEGOZIO.search(scritto)
    if gruppo == "shop" and r.criteri.ruolo != "tutti" and negozio:
        return None
    tipo = TIPI.get(testo(p, "osm_type"), "node")
    # GeoJSON: longitudine, poi latitudine.
    lon, lat, *_ = [
        *(v for v in lista(x, "geometry", "coordinates") if isinstance(v, int | float)),
        0,
        0,
    ]
    i = Impresa(
        nome=nome[:300],
        lon=float(lon),
        lat=float(lat),
        paese="IT",
        indirizzo=f"{testo(p, 'street')} {testo(p, 'housenumber')}".strip()[:300],
        citta=testo(p, "city")[:300],
        cap=testo(p, "postcode")[:10],
        ruolo=r.ruolo(),
        attivita=t("{valore}, indizio dal nome", valore=t(CATEGORIE[gruppo])),
        motivo=t("Presente su OpenStreetMap. Identità legale da confermare."),
        evidenze=[
            Evidenza(
                titolo="OpenStreetMap",
                url=f"https://www.openstreetmap.org/{tipo}/{testo(p, 'osm_id')}",
                nota=t("Scheda redatta dai contributori di OpenStreetMap, licenza ODbL."),
            )
        ],
    )
    luoghi = f"{i.citta} {testo(p, 'county')} {testo(p, 'state')}"
    dentro = z.contiene("", i.cap, luoghi) if z else nel_luogo(i, r.criteri.luogo)
    return i if dentro else None


def _etichette(parola: str, riquadro: str, gruppo: list[str], cache_ore: int) -> list[object]:
    # Le etichette si ripetono nell'indirizzo, cosa che un dizionario di parametri non sa dire.
    voci = [("q", parola), ("bbox", riquadro), ("limit", str(RIGHE))]
    voci += [("osm_tag", e) for e in gruppo]
    return lista(
        chiedi_json(Richiesta(f"{PHOTON}?{urlencode(voci)}", pausa=1), cache_ore), "features"
    )


def cerca(r: Ricerca) -> Esito:
    c = r.criteri
    z = zona(c.luogo)
    dove = z.descrizione if z else c.luogo or "Italia"
    riquadro = _riquadro(c.luogo, z, r.imp.cache_ore)
    if not riquadro:
        return Esito("osm", passo=t("Zona «{dove}» non riconosciuta.", dove=dove))
    righe: dict[tuple[str, str], Impresa] = {}
    guaste = 0
    richieste = [(parola, gruppo) for parola in r.parole for gruppo in ETICHETTE]
    for parola, gruppo in richieste:
        try:
            luoghi = _etichette(parola, riquadro, gruppo, r.imp.cache_ore)
        except NonRaggiungibile:
            guaste += 1
            continue
        for i in (_impresa(x, r, z, parola) for x in luoghi):
            if i:
                righe.setdefault((piano(i.nome), i.citta), i)
    if guaste == len(richieste):
        raise NonRaggiungibile(t("photon.komoot.io: nessuna risposta utile"))
    # L'attività è già tradotta: l'ordine si confronta con le etichette nella stessa lingua.
    ordine = [t(v) for v in dict.fromkeys(CATEGORIE.values())]

    def posto(i: Impresa) -> int:
        etichetta = i.attivita.partition(",")[0]
        return ordine.index(etichetta) if etichetta in ordine else len(ordine)

    trovate = sorted(righe.values(), key=posto)
    parole = t(" o ").join(f"«{p}»" for p in r.parole)
    passo = t(
        "Nome contenente {parole}, {dove}: {n_trovate} attività.",
        parole=parole,
        dove=dove,
        n_trovate=len(trovate),
    )
    avviso = t("OpenStreetMap ha risposto solo in parte: la lista può essere incompleta.")
    return Esito("osm", trovate[: r.massimo], passo, avviso if guaste else "")
