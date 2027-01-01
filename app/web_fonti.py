# pyright: strict
"""Scoperta delle fonti per paese e loro gestione da parte dell'amministratore."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, StringConstraints

from . import accesso, catalogo, modello_ai, scoperta
from .accesso import Rifiutato
from .dipendenze import Chi, Deposito, Imp, Suo, col_suo_modello, solo_admin
from .mazzo import usa
from .modelli import Impostazioni
from .prodotti import nome_paese, paese_valido
from .rete import NonRaggiungibile

rotte = APIRouter(prefix="/scout/api/fonti")
Paese = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
Codice = Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,60}$")]


class Scoperta(BaseModel):
    paese: Paese


class Collaudo(Scoperta):
    candidata: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")]


def _ammesso(paese: str, imp: Impostazioni) -> None:
    if not paese_valido(paese) or paese in scoperta.COPERTI:
        raise Rifiutato(422, "Per questo paese Scout ha già le sue fonti.")
    if not (imp.modello_attivo and modello_ai.configurato()):
        raise Rifiutato(409, "Per cercare nuove fonti serve il modello attivo.")


@rotte.post("/scopri")
def scopri(dati: Scoperta, chi: Chi, deposito: Deposito, imp: Imp, suo: Suo) -> dict[str, object]:
    with usa(suo):
        _ammesso(dati.paese, imp)
        # Riprendere un elenco già pagato non consuma altro.
        if chi == "guest" and not scoperta.in_sospeso(deposito, dati.paese):
            if accesso.ricerche_guest(deposito, imp) >= imp.guest_limite:
                raise Rifiutato(429, "Hai usato tutte le ricerche dell'account guest.")
            accesso.consuma_guest(deposito, imp, "scoperte")
        try:
            trovate = scoperta.candidati(deposito, dati.paese, col_suo_modello(imp, suo))
        except NonRaggiungibile as e:
            raise Rifiutato(503, "La ricerca di nuove fonti non è disponibile ora.") from e
        return {"candidate": trovate}


@rotte.post("/prova")
def prova(dati: Collaudo, _: Chi, deposito: Deposito, imp: Imp, suo: Suo) -> dict[str, str]:
    with usa(suo):
        _ammesso(dati.paese, imp)
        p = scoperta.prova(deposito, dati.paese, dati.candidata, col_suo_modello(imp, suo))
    return {"esito": p.esito, "nome": p.nome, "messaggio": p.messaggio}


def _elenco(deposito: Deposito) -> dict[str, object]:
    fonti = [f.model_dump() | {"nome_paese": nome_paese(f.paese)} for f in catalogo.tutte(deposito)]
    return {"fonti": sorted(fonti, key=lambda f: (str(f["nome_paese"]), str(f["nome"])))}


@rotte.get("", dependencies=[Depends(solo_admin)])
def elenco(deposito: Deposito) -> dict[str, object]:
    return _elenco(deposito)


class Cambio(BaseModel):
    stato: Literal["attiva", "disattivata", "approvata"]


@rotte.put("/{codice}", dependencies=[Depends(solo_admin)])
def cambia(codice: Codice, dati: Cambio, deposito: Deposito) -> dict[str, object]:
    if not catalogo.cambia_stato(deposito, codice, dati.stato):
        raise Rifiutato(409, "Questa fonte non si può modificare così. Riapri le impostazioni.")
    return _elenco(deposito)


@rotte.delete("/{codice}", dependencies=[Depends(solo_admin)])
def cancella(codice: Codice, deposito: Deposito) -> dict[str, object]:
    """Cancellata la fonte, alla prossima ricerca il paese si può esplorare di nuovo."""
    paese = next((f.paese for f in catalogo.tutte(deposito) if f.codice == codice), "")
    if not catalogo.cambia_stato(deposito, codice, None):
        raise Rifiutato(404, "Fonte non trovata.")
    scoperta.dimentica(deposito, paese)
    return _elenco(deposito)
