# pyright: strict
"""Lingua della richiesta. Il testo italiano scritto nel codice è anche la chiave della traduzione."""

import contextlib
import json
from collections.abc import Generator
from contextvars import ContextVar
from pathlib import Path
from typing import Literal, cast

Lingua = Literal["it", "en"]
_in_uso: ContextVar[Lingua] = ContextVar("lingua", default="it")
INGLESE = cast(
    dict[str, str],
    json.loads((Path(__file__).parent / "dati" / "en.json").read_text(encoding="utf-8")),
)


def corrente() -> Lingua:
    return _in_uso.get()


def da_intestazione(valore: str) -> Lingua:
    """«en», «en-GB»: inglese. Tutto il resto, e l'intestazione assente, italiano."""
    valore = valore.strip().lower()
    return "en" if valore == "en" or valore.startswith("en-") else "it"


@contextlib.contextmanager
def usa(lingua: Lingua) -> Generator[None]:
    gettone = _in_uso.set(lingua)
    try:
        yield
    finally:
        _in_uso.reset(gettone)


def t(testo: str, /, **valori: object) -> str:
    """Il testo nella lingua della richiesta, con i valori al loro posto."""
    modello = INGLESE.get(testo, testo) if corrente() == "en" else testo
    return modello.format(**valori) if valori else modello


def in_ogni_lingua(testo: str) -> tuple[str, str]:
    """Il testo in italiano e in inglese: per riconoscere un testo salvato in un'altra lingua."""
    return testo, INGLESE.get(testo, testo)


def da_tradurre(testo: str) -> str:
    """Segna un testo che passa da t() più avanti, così la prova del catalogo lo trova."""
    return testo


def scegli(italiano: str, inglese: str) -> str:
    """Per i testi che non passano dal catalogo, come i nomi di paesi e prodotti."""
    return inglese if corrente() == "en" and inglese else italiano
