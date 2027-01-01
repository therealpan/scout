# pyright: strict
"""Chiavi, email e modello di ciascun utente: le rotte."""

from typing import Annotated

from fastapi import APIRouter, Depends

from . import personali
from .accesso import Rifiutato
from .dipendenze import Chi, Deposito, Imp
from .mazzo import SERVIZI

rotte = APIRouter(prefix="/scout/api")


@rotte.get("/personali")
def leggi_personali(chi: Chi, deposito: Deposito, imp: Imp) -> dict[str, object]:
    return personali.scheda(deposito, chi, imp)


@rotte.put("/personali")
def salva_personali(
    nuovo: personali.Profilo, chi: Chi, deposito: Deposito, imp: Imp
) -> dict[str, object]:
    suo = personali.mazzo_di(deposito, chi, imp)
    if nuovo.modello and not personali.modello_ammesso(suo, nuovo.modello):
        raise Rifiutato(422, "Con la chiave comune scegli uno dei modelli in elenco.")
    personali.salva_profilo(deposito, chi, nuovo)
    return personali.scheda(deposito, chi, imp)


def servizio_noto(servizio: str) -> str:
    if servizio not in SERVIZI:
        raise Rifiutato(404, "Servizio sconosciuto.")
    return servizio


Servizio = Annotated[str, Depends(servizio_noto)]


@rotte.put("/personali/chiavi/{servizio}")
def salva_chiave(
    servizio: Servizio, nuova: personali.NuovaChiave, chi: Chi, deposito: Deposito, imp: Imp
) -> dict[str, object]:
    if personali.condiviso(chi):
        raise Rifiutato(
            403, "L'account guest è condiviso: usa le chiavi comuni e non ne salva di proprie."
        )
    # Prima la prova: un refuso non cancella la chiave che funziona.
    esito, frase = personali.prova_chiave(servizio, nuova.valore)
    if esito != "rifiutata":
        personali.salva_chiave(deposito, chi, servizio, nuova.valore)
    return personali.scheda(deposito, chi, imp) | {"esito": esito, "messaggio": frase}


@rotte.delete("/personali/chiavi/{servizio}")
def elimina_chiave(servizio: Servizio, chi: Chi, deposito: Deposito, imp: Imp) -> dict[str, object]:
    if personali.condiviso(chi):
        raise Rifiutato(403, "L'account guest è condiviso e non ha chiavi proprie.")
    personali.elimina_chiave(deposito, chi, servizio)
    return personali.scheda(deposito, chi, imp)
