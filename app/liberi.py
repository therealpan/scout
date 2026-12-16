# pyright: strict
"""Prodotti fuori dall'elenco: si ricavano dalle parole che la frase non spiega altrimenti."""

import re

from pydantic import TypeAdapter

from .interprete import CITTA, CLIENTE, FORNITORE, LOCALI
from .prodotti import DATI, parole_paesi, piano

_COMUNI = frozenset(
    TypeAdapter(list[str]).validate_json((DATI / "parole_comuni.json").read_bytes())
)
# Parole inglesi di servizio: «importers and distributors» non nomina un prodotto «and».
_INGLESI = frozenset({
    "a", "an", "and", "or", "the", "of", "for", "in", "on", "at", "to", "from", "with", "by",
    "me", "us", "we", "i", "you", "some", "any", "all", "new", "find", "search", "look",
    "looking", "want", "need", "list", "show", "get", "give", "please", "who", "which", "that",
    "are", "is", "companies", "company", "firms", "businesses",
})  # fmt: skip
_MASSIMO = 4  # oltre, è un discorso e non il nome di un prodotto
_RUMORE = re.compile(
    r"\d|iamo$|^(?:e?mail|telefon\w*|contatt\w*|sit[oi]|verificat\w*|export\w*|esport\w*)$"
)


def parola_utile(termine: str) -> bool:
    """Falso se manca o se è una parola italiana di servizio, che nei nomi delle imprese non dice nulla."""
    return bool(termine) and piano(termine) not in _COMUNI


def prodotto_libero(testo: str, *, frase_intera: bool = False) -> str:
    """Fino a quattro parole di contenuto, com'erano scritte. Vuoto se la frase non ne ha.

    Con «frase_intera» la frase nomina già chi si cerca: se è più lunga valgono le prime parole.
    """
    parole: list[str] = re.findall(r"[^\W\d_][\w-]*", testo)
    luoghi = {p for nome in CITTA for p in nome.split()} | parole_paesi(testo)
    utili = [
        p
        for p in parole
        if p[1:]
        and (s := piano(p)) not in _COMUNI
        and s not in _INGLESI
        and s not in luoghi
        and not _RUMORE.search(s)
        and not any(m.search(s) for m in (CLIENTE, FORNITORE, LOCALI))
    ]
    if len(utili) > _MASSIMO and not frase_intera:
        return ""
    return " ".join(utili[:_MASSIMO]).lower()[:60].strip()
