# pyright: strict
"""Contratto comune delle fonti."""

import re
from dataclasses import dataclass, field

from .lingua import da_tradurre, t
from .modelli import Criteri, Impostazioni, Impresa
from .prodotti import piano

INDIZIO = da_tradurre("Indizio dal nome")
# I registri scrivono le città nella lingua del paese.
CITTA = {
    "parigi": "Paris", "marsiglia": "Marseille", "lione": "Lyon", "nizza": "Nice", "tolosa": "Toulouse",
    "strasburgo": "Strasbourg", "lilla": "Lille", "londra": "London", "edimburgo": "Edinburgh",
    "dublino": "Dublin", "praga": "Praha", "vienna": "Wien", "salisburgo": "Salzburg",
    "berlino": "Berlin", "amburgo": "Hamburg", "francoforte": "Frankfurt", "colonia": "Köln",
    "monaco di baviera": "München", "stoccarda": "Stuttgart", "zurigo": "Zürich", "ginevra": "Genève",
    "copenaghen": "København", "stoccolma": "Stockholm", "varsavia": "Warszawa", "cracovia": "Kraków",
    "barcellona": "Barcelona", "siviglia": "Sevilla", "lisbona": "Lisboa", "anversa": "Antwerpen",
    "tallin": "Tallinn", "reggio emilia": "Reggio nell'Emilia", "reggio calabria": "Reggio di Calabria",
    # Nomi inglesi: chi scrive in inglese dice «Prague», il registro ceco scrive «Praha».
    "prague": "Praha", "munich": "München", "cologne": "Köln", "zurich": "Zürich",
    "geneva": "Genève", "copenhagen": "København", "warsaw": "Warszawa", "krakow": "Kraków",
    "seville": "Sevilla", "lisbon": "Lisboa", "antwerp": "Antwerpen", "milan": "Milano", "rome": "Roma",
    "turin": "Torino", "naples": "Napoli", "florence": "Firenze", "venice": "Venezia", "genoa": "Genova",
}  # fmt: skip


def nome_locale(luogo: str) -> str:
    return CITTA.get(piano(luogo), luogo)


def nel_luogo(i: Impresa, luogo: str) -> bool:
    """La sede dichiarata riporta il luogo chiesto, in italiano o nella lingua del paese."""
    sede = piano(f"{i.citta} {i.indirizzo}")
    nomi = {piano(luogo), piano(nome_locale(luogo))}
    return not luogo or any(re.search(rf"\b{re.escape(n)}\b", sede) for n in nomi)


@dataclass
class Esito:
    """Imprese trovate e racconto di come sono state cercate."""

    fonte: str
    righe: list[Impresa] = field(default_factory=list[Impresa])
    passo: str = ""
    avviso: str = ""


@dataclass(frozen=True)
class Ricerca:
    criteri: Criteri
    imp: Impostazioni

    @property
    def massimo(self) -> int:
        return self.imp.risultati_max

    @property
    def parole(self) -> list[str]:
        """Termine e varianti, senza ripetizioni."""
        tutte = [self.criteri.termine, *self.criteri.varianti.split()]
        return list(dict.fromkeys(p for p in tutte if p))[:4]

    def ruolo(self) -> str:
        return {"buyer": t("Potenziale cliente"), "supplier": t("Potenziale fornitore")}.get(
            self.criteri.ruolo, t("Impresa del settore")
        )
