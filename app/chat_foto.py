# pyright: strict
"""Dalla foto letta alla conversazione: il prodotto visto apre la ricerca."""

from . import foto
from .dialogo import Messaggio, Risposta, componi, rispondi
from .foto import GENERICO, Lettura
from .interprete import DA_CAPO
from .lingua import t
from .modelli import Criteri, Impostazioni
from .prodotti import in_elenco, nome_prodotto


def rispondi_a_foto(letta: Lettura, testo: str, imp: Impostazioni) -> Risposta:
    """Il prodotto letto da una foto apre la ricerca; il testo che la accompagna la completa."""
    if not letta.prodotto:
        return _muta()
    noto = in_elenco(letta.prodotto)
    # I prodotti in elenco hanno codici verificati: quello letto dal modello serve agli altri e
    # alla voce generica, che da sola non dice quale alimento si vede.
    preciso = noto and noto.nome != GENERICO
    base = Criteri(prodotto=noto.nome if noto else letta.prodotto, hs="" if preciso else letta.hs)
    vista = t("Nella foto vedo: {prodotto}", prodotto=nome_prodotto(base.prodotto))
    vista += t(" (marca {marca})", marca=letta.marca) if letta.marca else ""
    # La foto apre già una ricerca nuova: dirlo anche a parole cancellerebbe il prodotto visto.
    testo = DA_CAPO.sub("", " ".join(testo.split())).strip(" ,.;:")
    m = Messaggio(testo=testo or base.prodotto, sospeso=base)
    motore = foto.modello(imp)
    risposta = rispondi(m, imp) if testo else componi(m, {}, motore)
    return risposta.model_copy(update={"testo": f"{vista}. {risposta.testo}", "motore": motore})


def _muta() -> Risposta:
    return Risposta(
        testo=t(
            "Nella foto non riconosco un prodotto. Inquadra il prodotto o la sua etichetta, "
            "oppure descrivilo a parole."
        ),
        criteri=Criteri(),
    )
