# pyright: strict
"""Chiavi, email e modello di ciascun utente: lettura, modifica e prova della chiave."""

import base64
import logging
from dataclasses import replace
from typing import Annotated, cast

from pydantic import BaseModel, StringConstraints

from . import cassaforte, modello_ai
from .accesso import Utente
from .archivio import Archivio, ArchivioNonDisponibile, aggiorna
from .json_sicuro import Json, nodo, testo
from .lingua import da_tradurre, t
from .mazzo import SERVIZI, Mazzo, chiave, chiavi_comuni, usa
from .modelli import Impostazioni
from .rete import NonRaggiungibile, Richiesta, RispostaRifiutata, chiedi
from .territorio import GOOGLE, uso_google

VISIBILI = 4


class Profilo(BaseModel):
    email: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True,
            max_length=120,
            pattern=r"^([A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+)?$",
        ),
    ] = ""
    modello: Annotated[
        str,
        StringConstraints(strip_whitespace=True, max_length=100, pattern=r"^([\w.-]+/[\w.:-]+)?$"),
    ] = ""


class NuovaChiave(BaseModel):
    valore: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, min_length=16, max_length=4000, pattern=r"^[\x21-\x7e]+$"
        ),
    ]


def condiviso(chi: Utente) -> bool:
    """Il guest è un account condiviso: chiavi ed email salvate le vedrebbe chiunque altro entri."""
    return chi == "guest"


def _nome(chi: Utente) -> str:
    return f"personale-{chi}.json"


def _cifrate(dato: object) -> Json:
    return cast(Json, nodo(dato, "chiavi") or {})


def usa_comuni(chi: Utente, imp: Impostazioni) -> bool:
    return chi == "admin" or imp.guest_chiavi_comuni


def _ricifra(archivio: Archivio, chi: Utente) -> None:
    """Porta al formato attuale le chiavi ancora nel precedente. Quelle illeggibili restano lì."""

    def rifai(d: Json) -> list[str]:
        chiavi, fatte = dict(_cifrate(d)), list[str]()
        for servizio in SERVIZI:
            cifrata, posto = testo(chiavi, servizio), f"{chi}/{servizio}"
            if cassaforte.da_ricifrare(cifrata) and (aperta := cassaforte.apri(cifrata, posto)):
                chiavi[servizio] = cassaforte.chiudi(aperta, posto)
                fatte.append(servizio)
        d["chiavi"] = chiavi
        return fatte

    try:
        fatte = aggiorna(archivio, _nome(chi), rifai)
        logging.warning("Chiavi personali ricifrate: %s, %s", chi, ", ".join(fatte) or "nessuna")
    except (ArchivioNonDisponibile, OSError):
        logging.warning("Chiavi personali non ancora ricifrate: %s", chi)


def mazzo_di(archivio: Archivio, chi: Utente, imp: Impostazioni) -> Mazzo:
    dato, _ = archivio.leggi(_nome(chi))
    personali: dict[str, str] = {}
    vecchie = False
    if condiviso(chi):
        # Chiavi ed email salvate prima di questa regola restano cifrate e inutilizzate.
        dato = {"modello": testo(dato, "modello")}
    for servizio in SERVIZI:
        cifrata = testo(_cifrate(dato), servizio)
        aperta = cassaforte.apri(cifrata, f"{chi}/{servizio}") if cifrata else ""
        if aperta:
            personali[servizio] = aperta
            vecchie = vecchie or cassaforte.da_ricifrare(cifrata)
        elif cifrata:
            logging.warning("Chiave personale illeggibile: %s, %s", chi, servizio)
    if vecchie:
        _ricifra(archivio, chi)
    m = Mazzo(
        utente=chi,
        comuni=chiavi_comuni() if usa_comuni(chi, imp) else {},
        personali=personali,
        email=testo(dato, "email"),
        modello=testo(dato, "modello"),
    )
    return m if modello_ammesso(m, m.modello) else replace(m, modello="")


def modello_ammesso(m: Mazzo, modello: str) -> bool:
    """Con la chiave comune il guest sceglie fra i modelli provati, dal costo noto."""
    return m.utente == "admin" or "openrouter" in m.personali or modello in modello_ai.MODELLI


def scheda(archivio: Archivio, chi: Utente, imp: Impostazioni) -> dict[str, object]:
    """Ciò che il browser può sapere: di ogni chiave soltanto le ultime quattro cifre."""
    m = mazzo_di(archivio, chi, imp)
    dato = {} if condiviso(chi) else archivio.leggi(_nome(chi))[0]
    with usa(m):
        usate = uso_google(archivio) if chiave("google") else None
    return {
        "email": m.email,
        "modello": m.modello,
        "modelli": modello_ai.MODELLI,
        "google_usate": usate,
        "modello_comune": imp.modello,
        "condiviso": condiviso(chi),
        "chiavi": [
            {
                "codice": codice,
                "nome": nome,
                "finale": m.personali.get(codice, "")[-VISIBILI:],
                "illeggibile": bool(testo(_cifrate(dato), codice)) and codice not in m.personali,
                "comune": codice in m.comuni,
            }
            for codice, (nome, _) in SERVIZI.items()
        ],
    }


def salva_profilo(archivio: Archivio, chi: Utente, nuovo: Profilo) -> None:
    campi = nuovo.model_dump(include={"modello"} if condiviso(chi) else None)
    aggiorna(archivio, _nome(chi), lambda d: d.update(campi))


def salva_chiave(archivio: Archivio, chi: Utente, servizio: str, valore: str) -> None:
    cifrata = cassaforte.chiudi(valore, f"{chi}/{servizio}")
    aggiorna(archivio, _nome(chi), lambda d: d.update(chiavi=_cifrate(d) | {servizio: cifrata}))


def elimina_chiave(archivio: Archivio, chi: Utente, servizio: str) -> None:
    def togli(d: Json) -> None:
        d["chiavi"] = {k: v for k, v in _cifrate(d).items() if k != servizio}

    aggiorna(archivio, _nome(chi), togli)


def _prova_di(servizio: str, valore: str) -> Richiesta | None:
    """Solo chiamate gratuite. Exa è a consumo e InfoCamere vuole un codice fiscale: niente prova."""
    if servizio == "openrouter":
        return Richiesta(
            "https://openrouter.ai/api/v1/key", intestazioni={"Authorization": f"Bearer {valore}"}
        )
    if servizio == "nebius":
        return Richiesta(
            f"{modello_ai.BASI['nebius']}/models",
            intestazioni={"Authorization": f"Bearer {valore}"},
        )
    if servizio == "companies_house":
        credenziale = base64.b64encode(f"{valore}:".encode()).decode()
        return Richiesta(
            "https://api.company-information.service.gov.uk/search/companies",
            {"q": "tesco", "items_per_page": "1"},
            {"Authorization": f"Basic {credenziale}"},
        )
    if servizio == "google":
        # Con il solo identificativo la ricerca non consuma la quota mensile.
        return Richiesta(
            GOOGLE,
            intestazioni={"X-Goog-Api-Key": valore, "X-Goog-FieldMask": "places.id"},
            corpo={"textQuery": "gelaterie a Vienna", "pageSize": 1},
        )
    return None


MOTIVI = {
    "BILLING_DISABLED": da_tradurre(
        "sul progetto Google Cloud manca la fatturazione. Collegala e la chiave funzionerà."
    ),
    "SERVICE_DISABLED": da_tradurre("sul progetto Google Cloud va attivata «Places API (New)»."),
    "API_KEY_SERVICE_BLOCKED": da_tradurre(
        "le restrizioni della chiave escludono «Places API (New)»."
    ),
    "API_KEY_HTTP_REFERRER_BLOCKED": da_tradurre(
        "la chiave è limitata a siti web, quindi funziona solo nel "
        "browser. Scout la usa dal server: crea una chiave dedicata, limitata alla sola «Places API (New)»."
    ),
    "API_KEY_IP_ADDRESS_BLOCKED": da_tradurre(
        "la chiave è limitata ad alcuni indirizzi IP che non includono "
        "Scout. Crea per Scout una chiave limitata alla sola «Places API (New)»."
    ),
}


def prova_chiave(servizio: str, valore: str) -> tuple[str, str]:
    """Esito e frase per l'utente. Solo «rifiutata» impedisce di salvare."""
    nome = SERVIZI[servizio][0]
    richiesta = _prova_di(servizio, valore)
    if richiesta is None:
        return "non_provata", t(
            "Chiave {nome} salvata. Si verifica alla prima ricerca che la usa.", nome=nome
        )
    try:
        with usa(Mazzo()):
            confermata = chiedi(richiesta).is_success
    except RispostaRifiutata as e:
        if e.motivo in MOTIVI:
            motivo = t(MOTIVI[e.motivo])
            return "da_sistemare", t("Chiave {nome} salvata, ma {motivo}", nome=nome, motivo=motivo)
        frase = t(
            "{nome} non riconosce questa chiave (codice {codice}), quindi non l'ho salvata.",
            nome=nome,
            codice=e.codice,
        )
        return "rifiutata", t("{frase} Controlla di averla copiata per intero.", frase=frase)
    except NonRaggiungibile:
        confermata = False
    if not confermata:
        return "non_provata", t(
            "Chiave {nome} salvata. Il servizio non l'ha ancora confermata.", nome=nome
        )
    return "valida", t("Chiave {nome} salvata e funzionante.", nome=nome)
