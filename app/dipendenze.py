# pyright: strict
"""Dipendenze comuni delle rotte: archivio, impostazioni, utente e sue chiavi."""

import logging
from functools import lru_cache
from typing import Annotated

from fastapi import Cookie, Depends, Header
from pydantic import ValidationError

from . import accesso, personali
from .accesso import Rifiutato, Utente
from .archivio import Archivio, apri
from .mazzo import Mazzo
from .modelli import Impostazioni

BISCOTTO = "__Secure-scout"


@lru_cache(maxsize=1)
def archivio() -> Archivio:
    return apri()


Deposito = Annotated[Archivio, Depends(archivio)]


def impostazioni(deposito: Deposito) -> Impostazioni:
    dato, _ = deposito.leggi("impostazioni.json")
    try:
        return Impostazioni.model_validate(dato)
    except ValidationError:
        logging.error("Impostazioni salvate non valide: uso quelle predefinite")
        return Impostazioni()


Imp = Annotated[Impostazioni, Depends(impostazioni)]


def utente(
    imp: Imp,
    biscotto: Annotated[str, Cookie(alias=BISCOTTO)] = "",
    atteso: Annotated[str, Header(alias="X-Scout-Utente")] = "",
) -> Utente:
    trovato = accesso.leggi_sessione(biscotto) if biscotto else None
    if trovato is None:
        raise Rifiutato(401, "Accedi per continuare.")
    if trovato == "guest" and not imp.guest_attivo:
        raise Rifiutato(401, "L'account guest non è attivo.")
    # La pagina dice per chi è aperta: un accesso da un'altra scheda non cambia il destinatario.
    if atteso and atteso != trovato:
        raise Rifiutato(401, "L'account è cambiato in un'altra scheda.")
    return trovato


Chi = Annotated[Utente, Depends(utente)]


def mazzo_utente(chi: Chi, deposito: Deposito, imp: Imp) -> Mazzo:
    return personali.mazzo_di(deposito, chi, imp)


Suo = Annotated[Mazzo, Depends(mazzo_utente)]


def solo_admin(chi: Chi) -> None:
    if chi != "admin":
        raise Rifiutato(403, "Funzione riservata all'amministratore.")


def col_suo_modello(imp: Impostazioni, suo: Mazzo) -> Impostazioni:
    return imp.model_copy(update={"modello": suo.modello or imp.modello})
