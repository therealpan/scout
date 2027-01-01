# pyright: strict
"""Chiavi in uso per la richiesta corrente. Senza un mazzo dichiarato non ce n'è nessuna."""

import contextlib
import contextvars
import os
from collections.abc import Callable, Generator, Mapping
from contextvars import ContextVar
from dataclasses import dataclass, field

# Codice, nome mostrato, variabile d'ambiente della chiave comune.
SERVIZI = {
    "openrouter": ("OpenRouter", "OPENROUTER_API_KEY"),
    "nebius": ("Nebius Token Factory", "NEBIUS_API_KEY"),
    "google": ("Google Places", "GOOGLE_MAPS_API_KEY"),
    "companies_house": ("Companies House", "COMPANIES_HOUSE_API_KEY"),
    "infocamere": ("InfoCamere HVD", "HVD_TOKEN"),
    "exa": ("Exa", "EXA_API_KEY"),
}


@dataclass(frozen=True)
class Mazzo:
    utente: str = ""
    # Fuori da repr: un mazzo finito in un log non mostra le chiavi.
    comuni: Mapping[str, str] = field(default_factory=dict[str, str], repr=False)
    personali: Mapping[str, str] = field(default_factory=dict[str, str], repr=False)
    email: str = field(default="", repr=False)
    modello: str = ""


_in_uso: ContextVar[Mazzo | None] = ContextVar("mazzo", default=None)


def chiavi_comuni() -> dict[str, str]:
    return {k: v for k, (_, nome) in SERVIZI.items() if (v := os.getenv(nome, ""))}


def corrente() -> Mazzo:
    return _in_uso.get() or Mazzo()


def chiave(servizio: str) -> str:
    """La chiave personale vince su quella comune."""
    m = corrente()
    return m.personali.get(servizio) or m.comuni.get(servizio, "")


def proprietario(servizio: str) -> str:
    """Di chi è la chiave in uso: l'utente, «comune», o vuoto se manca."""
    m = corrente()
    if m.personali.get(servizio):
        return m.utente
    return "comune" if m.comuni.get(servizio) else ""


@contextlib.contextmanager
def usa(m: Mazzo) -> Generator[None]:
    gettone = _in_uso.set(m)
    try:
        yield
    finally:
        _in_uso.reset(gettone)


def nel_filo[**P, T](funzione: Callable[P, T]) -> Callable[P, T]:
    """I fili di un gruppo non ereditano il contesto: mazzo e lingua vanno consegnati."""
    contesto = contextvars.copy_context()

    def eseguita(*a: P.args, **k: P.kwargs) -> T:
        # Una copia per chiamata: lo stesso contesto non può girare in due fili insieme.
        return contesto.copy().run(funzione, *a, **k)

    return eseguita
