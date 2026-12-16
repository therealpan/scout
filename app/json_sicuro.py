# pyright: strict
"""Lettura tipizzata di JSON esterni: un campo assente o di tipo inatteso vale vuoto."""

from typing import cast

type Json = dict[str, object]


def nodo(dato: object, *percorso: str) -> object:
    for chiave in percorso:
        if not isinstance(dato, dict):
            return None
        dato = cast(Json, dato).get(chiave)
    return dato


def testo(dato: object, *percorso: str) -> str:
    valore = nodo(dato, *percorso)
    return str(valore).strip() if isinstance(valore, str | int) else ""


def lista(dato: object, *percorso: str) -> list[object]:
    valore = nodo(dato, *percorso)
    return cast(list[object], valore) if isinstance(valore, list) else []


def numero(dato: object, *percorso: str) -> float:
    valore = nodo(dato, *percorso)
    return (
        float(valore) if isinstance(valore, int | float) and not isinstance(valore, bool) else 0.0
    )


def intero(dato: object, *percorso: str) -> int:
    valore = nodo(dato, *percorso)
    return valore if isinstance(valore, int) else 0
