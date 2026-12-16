# pyright: strict
"""Archivi di imprese nei portali di dati aperti CKAN e Socrata."""

import logging
import re
from urllib.parse import urlencode, urlsplit

from .catalogo import solo_https
from .json_sicuro import Json, intero, lista, nodo, testo
from .rete import NonRaggiungibile, scarica_json

CSV_MAX = 8_000_000


def _base(url: str) -> str:
    """Origine del portale, con l'eventuale sottocartella: niente query e niente percorso API."""
    url = solo_https(url.strip()).split("?")[0].rstrip("/")
    return re.sub(r"/(api|dataset|datasets)(/.*)?$", "", url)


def _da_ckan(paese: str, base: str, parola: str) -> list[Json]:
    dato = scarica_json(
        f"{base}/api/3/action/package_search?" + urlencode({"q": parola, "rows": "10"})
    )
    trovate: list[Json] = []
    for p in lista(dato, "result", "results"):
        pagina = f"{base}/dataset/{testo(p, 'name')}"
        descrizione = testo(p, "notes")[:200]
        for x in lista(p, "resources")[:20]:
            titolo = " · ".join(t for t in (testo(p, "title"), testo(x, "name")) if t)[:200]
            comune: Json = {
                "paese": paese,
                "nome": titolo,
                "pagina": pagina,
                "descrizione": descrizione,
            }
            if nodo(x, "datastore_active") is True:
                trovate.append(
                    comune
                    | {
                        "accesso": "JSON",
                        "url": f"{base}/api/3/action/datastore_search",
                        "parametri": {"resource_id": testo(x, "id")},
                        "parametro_testo": "q",
                        "parametro_limite": "limit",
                        "parametro_salto": "offset",
                        "percorso": ["result", "records"],
                    }
                )
            elif testo(x, "format").lower().strip(". ") == "csv":
                grande = intero(x, "size") > CSV_MAX
                trovate.append(
                    comune | {"accesso": "" if grande else "CSV", "url": testo(x, "url")}
                )
    return trovate


def _da_socrata(paese: str, base: str, parola: str) -> list[Json]:
    host = urlsplit(base).hostname or ""
    domanda = {"domains": host, "search_context": host, "q": parola, "only": "datasets"}
    dato = scarica_json(
        "https://api.us.socrata.com/api/catalog/v1?" + urlencode(domanda | {"limit": "10"})
    )
    trovate: list[Json] = []
    for x in lista(dato, "results"):
        codice = testo(x, "resource", "id")
        colonne = ", ".join(str(c) for c in lista(x, "resource", "columns_field_name")[:25])
        if re.fullmatch(r"[a-z0-9]{4}-[a-z0-9]{4}", codice):
            voce: Json = {
                "paese": paese,
                "nome": testo(x, "resource", "name")[:200],
                "descrizione": f"{testo(x, 'resource', 'description')[:200]} {colonne}",
                "pagina": f"https://{host}/d/{codice}",
                "accesso": "JSON",
                "url": f"https://{host}/resource/{codice}.json",
                "parametro_testo": "$q",
                "parametro_limite": "$limit",
                "parametro_salto": "$offset",
            }
            trovate.append(voce)
    return trovate


def dai_portali(paese: str, proposta: Json) -> tuple[list[Json], bool]:
    """Archivi trovati, e se qualche portale non ha risposto."""
    guasti = False
    trovate: dict[str, Json] = {}
    for portale in lista(proposta, "portali")[:4]:
        leggi = _da_ckan if testo(portale, "tipo") == "ckan" else _da_socrata
        for parola in lista(proposta, "parole")[:4]:
            try:
                voci = leggi(paese, _base(testo(portale, "base")), str(parola)[:80])
            except (NonRaggiungibile, ValueError) as e:
                logging.info("scoperta %s: portale %s: %s", paese, testo(portale, "base"), e)
                guasti = True
                break
            for v in voci:
                trovate.setdefault(f"{v['url']}{v.get('parametri', '')}", v)
    return list(trovate.values())[:60], guasti
