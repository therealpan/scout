# pyright: strict
"""API di Scout. Il browser conserva le ricerche, il server account, impostazioni e contatori."""

import hashlib
import json
import logging
import os
import time
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Form, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints, ValidationError

from . import (
    accesso,
    catalogo,
    dialogo,
    esporta,
    google_scheda,
    hvd,
    lingua,
    modello_ai,
    personali,
    pertinenza,
    ricerca,
    scoperta,
    territorio,
    verifica,
    web_fonti,
)
from .accesso import Rifiutato, Utente
from .archivio import Archivio, ArchivioNonDisponibile, Conflitto, aggiorna
from .dipendenze import BISCOTTO, Chi, Deposito, Imp, Suo, col_suo_modello, impostazioni, solo_admin
from .fonti_base import Ricerca
from .json_sicuro import Json, intero, nodo, testo
from .lingua import da_tradurre, t
from .mazzo import SERVIZI, Mazzo, chiavi_comuni, nel_filo, proprietario, usa
from .modelli import FONTI, Criteri, Formato, Impostazioni, Impresa, nome_fonte
from .prodotti import nome_paese

PESO_RICHIESTA = 4_400_000
TROPPO_GRANDE = da_tradurre(
    "Superi i 4 MB per file. Riduci la lista con un filtro, oppure dividi il file."
)
IN_PRODUZIONE = os.getenv("VERCEL_ENV") == "production"
OSPITI = {"lab.pallanca.net", "scout.pallanca.net"}
SECONDI_RICERCA = 270  # sotto i 300 s della funzione, con margine per firmare e rispondere
OSPITI_PROVA = {"localhost", "127.0.0.1", "testserver", os.getenv("VERCEL_URL", "localhost")}

app = FastAPI(title="Scout", docs_url=None, redoc_url=None, openapi_url=None)
rotte = APIRouter(prefix="/scout/api")


def _rifiuto_iniziale(richiesta: Request) -> tuple[int, str] | None:
    """Host ammesso, stessa origine per ogni scrittura, peso massimo."""
    host = richiesta.url.hostname or ""
    if host not in (OSPITI if IN_PRODUZIONE else OSPITI | OSPITI_PROVA):
        return 421, da_tradurre("Indirizzo non ammesso.")
    if richiesta.method in ("GET", "HEAD"):
        return None
    origine = richiesta.headers.get("origin", "")
    ospite = richiesta.headers.get("host", "")
    if origine not in (f"https://{ospite}", f"http://{ospite}"):
        return 403, da_tradurre("Origine non ammessa.")
    if richiesta.headers.get("sec-fetch-site", "same-origin") != "same-origin":
        return 403, da_tradurre("Origine non ammessa.")
    peso = richiesta.headers.get("content-length", "")
    if not peso.isdigit() or int(peso) > PESO_RICHIESTA:
        return 413, TROPPO_GRANDE
    return None


@app.middleware("http")
async def protezioni(
    richiesta: Request, prosegui: Callable[[Request], Awaitable[Response]]
) -> Response:
    with lingua.usa(lingua.da_intestazione(richiesta.headers.get("x-lingua", ""))):
        rifiuto = _rifiuto_iniziale(richiesta)
        if rifiuto:
            risposta: Response = JSONResponse({"errore": t(rifiuto[1])}, rifiuto[0])
        else:
            risposta = await prosegui(richiesta)
    risposta.headers["Cache-Control"] = "no-store"
    risposta.headers["X-Content-Type-Options"] = "nosniff"
    risposta.headers["Referrer-Policy"] = "no-referrer"
    risposta.headers["X-Robots-Tag"] = "noindex, nofollow"
    return risposta


@app.exception_handler(Rifiutato)
async def su_rifiuto(_: Request, e: Rifiutato) -> JSONResponse:
    return JSONResponse({"errore": t(e.messaggio)}, e.codice)


@app.exception_handler(ArchivioNonDisponibile)
async def su_archivio(_: Request, e: ArchivioNonDisponibile) -> JSONResponse:
    logging.error("Archivio: %s", e)
    return JSONResponse(
        {"errore": t("Servizio momentaneamente non disponibile. Riprova tra poco.")}, 503
    )


@app.exception_handler(RequestValidationError)
async def su_dati(_: Request, e: RequestValidationError) -> JSONResponse:
    campi = {str(x["loc"][-1]) for x in e.errors()}
    return JSONResponse(
        {"errore": t("Valore non valido: {campi}.", campi=", ".join(sorted(campi)))}, 422
    )


class Credenziali(BaseModel):
    utente: Annotated[str, StringConstraints(max_length=20, to_lower=True, strip_whitespace=True)]
    password: Annotated[str, StringConstraints(max_length=200)]


@rotte.post("/accesso")
def entra(dati: Credenziali, richiesta: Request, deposito: Deposito, imp: Imp) -> Response:
    # Su Vercel x-real-ip la scrive la piattaforma; il client non può sostituirla.
    indirizzo = richiesta.headers.get("x-real-ip") or (
        richiesta.client.host if richiesta.client else ""
    )
    chi = accesso.entra(deposito, dati.utente, dati.password, indirizzo)
    if chi == "guest" and not imp.guest_attivo:
        raise Rifiutato(403, "L'account guest non è attivo.")
    risposta = JSONResponse({"utente": chi})
    risposta.set_cookie(
        BISCOTTO,
        accesso.crea_sessione(chi, imp.sessione_ore),
        max_age=imp.sessione_ore * 3600,
        path="/scout",
        secure=True,
        httponly=True,
        samesite="strict",
    )
    return risposta


@rotte.post("/uscita")
def esci() -> Response:
    risposta = JSONResponse({})
    risposta.delete_cookie(BISCOTTO, path="/scout", secure=True, httponly=True, samesite="strict")
    return risposta


def _prenota_salute(deposito: Archivio, attivo: str) -> bool:
    """Vero per una sola richiesta all'ora: il controllo si ripete sul dato appena letto, dentro la scrittura."""
    ora = int(time.time())

    def scaduta(d: Json) -> bool:
        return intero(d, "quando") < ora - 3600 or testo(d, "modello") != attivo

    if not scaduta(deposito.leggi("salute.json")[0]):
        return False
    preso = False

    def prenota(d: Json) -> None:
        nonlocal preso
        preso = scaduta(d)
        if preso:
            d.update(quando=ora, modello=attivo, risponde=False)

    aggiorna(deposito, "salute.json", prenota)
    return preso


@rotte.get("/salute")
def salute(deposito: Deposito, imp: Imp) -> dict[str, bool]:
    """Controllo pubblico: archivio, account e modello funzionanti. Nessun dato."""
    attivo = ""
    comune = Mazzo(comuni=chiavi_comuni())
    if imp.modello_attivo and comune.comuni.get("openrouter"):
        # La versione pubblicata fa parte della chiave: ogni pubblicazione si prova da capo.
        attivo = f"{imp.modello}@{os.getenv('VERCEL_DEPLOYMENT_ID', '')}"
    with usa(comune):
        if _prenota_salute(deposito, attivo) and attivo and modello_ai.raggiungibile(imp.modello):
            # Vale solo se nel frattempo nessuno ha cambiato modello o versione.
            aggiorna(
                deposito,
                "salute.json",
                lambda d: d.update(risponde=True) if testo(d, "modello") == attivo else None,
            )
    dato, _ = deposito.leggi("salute.json")
    return {
        "archivio": True,
        "account": accesso.configurato(),
        "modello": nodo(dato, "risponde") is True,
    }


@rotte.get("/stato")
def stato(chi: Chi, deposito: Deposito, imp: Imp) -> dict[str, object]:
    base: dict[str, object] = {
        "utente": chi,
        "formati": imp.formati,
        "verifica_auto": imp.verifica_auto,
        "fonti": [nome_fonte(codice) for codice in FONTI if imp.attiva(codice)],
        "esempi": dialogo.esempi(),
        # Chiave pubblica della sola Maps Embed API, limitata ai domini di Scout: va nel browser.
        "mappa": os.getenv("SCOUT_MAPPA_CHIAVE", ""),
    }
    if chi == "guest":
        usate = accesso.ricerche_guest(deposito, imp)
        base |= {"rimaste": max(0, imp.guest_limite - usate), "limite": imp.guest_limite}
    return base


class Chat(dialogo.Messaggio):
    """Un messaggio. Se porta a una ricerca, la risposta contiene già le imprese."""


def _per_utente(imp: Impostazioni, chi: Utente) -> Impostazioni:
    if chi == "admin":
        return imp
    return imp.model_copy(update={"risultati_max": min(imp.risultati_max, imp.guest_risultati)})


def _cerca(criteri: Criteri, imp: Impostazioni, deposito: Archivio) -> ricerca.Risultato:
    """Ricerca intera in archivio per la durata scelta, salvo i contenuti di Google."""
    impronta: list[object] = [
        criteri.model_dump(include={*dialogo.RICERCA, "varianti"}),
        imp.risultati_max,
        imp.fonti,
        lingua.corrente(),  # passi, motivi e attività sono scritti nella lingua della richiesta
    ]
    # Le ricerche fatte con chiavi personali restano a chi le possiede.
    impronta.append([proprietario(s) for s in SERVIZI])
    guasto: list[str] = []
    aggiunte = catalogo.attive(deposito, criteri.paese, guasto)
    impronta.append([f.model_dump() for f in aggiunte])
    codice = hashlib.sha256(json.dumps(impronta, sort_keys=True).encode()).hexdigest()[:32]
    nome = f"ricerche/{codice}.json"
    dato, versione = deposito.leggi(nome) if imp.cache_ore else ({}, "")
    if intero(dato, "scade") > time.time():
        salvato = Salvato.model_validate(nodo(dato, "risultato"))
        return ricerca.Risultato(salvato.righe, salvato.passi, salvato.avvisi)
    r = ricerca.cerca(Ricerca(criteri, imp), deposito, aggiunte)
    r.avvisi += guasto
    completo = bool(r.righe) and not r.avvisi
    if imp.cache_ore and completo and not any(i.google_id for i in r.righe):
        salvato = Salvato(righe=r.righe, passi=r.passi, avvisi=r.avvisi)
        nuovo: Json = {
            "scade": int(time.time()) + imp.cache_ore * 3600,
            "risultato": salvato.model_dump(),
        }
        try:
            deposito.scrivi(nome, nuovo, versione)
        except (Conflitto, ArchivioNonDisponibile):
            logging.warning("Ricerca non conservata in archivio")
    return r


class Salvato(BaseModel):
    righe: list[Impresa]
    passi: list[tuple[str, str]]
    avvisi: list[str]


@rotte.post("/chat")
def chat(m: Chat, chi: Chi, deposito: Deposito, imp: Imp, suo: Suo) -> dict[str, object]:
    with usa(suo):
        return _conversa(m, chi, deposito, col_suo_modello(imp, suo))


def _conversa(m: Chat, chi: Utente, deposito: Archivio, imp: Impostazioni) -> dict[str, object]:
    if chi == "guest":
        accesso.consuma_guest(deposito, imp, "messaggi")
    risposta = dialogo.rispondi(m, imp)
    esito: dict[str, object] = {"risposta": risposta.model_dump()}
    if risposta.azione != "cerca":
        return esito
    disponibili = chi == "admin" or accesso.ricerche_guest(deposito, imp) < imp.guest_limite
    if disponibili and scoperta.serve(deposito, risposta.criteri, imp):
        # Prima si cercano le fonti del paese, poi la pagina chiede la ricerca a /ricerca.
        paese = risposta.criteri.paese
        return esito | {"scoperta": {"paese": paese, "nome": nome_paese(paese)}}
    return esito | _esegui(risposta.criteri, chi, deposito, imp)


class RichiestaRicerca(BaseModel):
    criteri: Criteri


@rotte.post("/ricerca")
def cerca_imprese(
    dati: RichiestaRicerca, chi: Chi, deposito: Deposito, imp: Imp, suo: Suo
) -> dict[str, object]:
    with usa(suo):
        return _esegui(dati.criteri, chi, deposito, col_suo_modello(imp, suo))


def _esegui(
    criteri: Criteri, chi: Utente, deposito: Archivio, imp: Impostazioni
) -> dict[str, object]:
    if chi == "guest":
        accesso.consuma_guest(deposito, imp, "ricerche")
    # Fonti, giudizio e lettura dei siti stanno insieme sotto il limite della funzione (300 s).
    fine = time.monotonic() + SECONDI_RICERCA
    trovato = _cerca(criteri, _per_utente(imp, chi), deposito)
    righe = pertinenza.valuta(criteri, trovato.righe, imp, deposito, fine)
    tolte = pertinenza.scartate(righe)
    return {
        "righe": [accesso.firma_impresa(i).model_dump() for i in righe],
        "passi": trovato.passi,
        "avvisi": [*trovato.avvisi, *ricerca.note(criteri, trovato), *([tolte] if tolte else [])],
    }


class Lotto(BaseModel):
    imprese: Annotated[list[Impresa], Field(min_length=1, max_length=4)]
    # Con i criteri, le imprese incerte si giudicano di nuovo con la descrizione letta dal sito.
    criteri: Criteri | None = None


@rotte.post("/verifica")
def verifica_lotto(
    lotto: Lotto, chi: Chi, deposito: Deposito, imp: Imp, suo: Suo
) -> dict[str, object]:
    """Poche imprese per chiamata: domini diversi in parallelo, pagine dello stesso sito in fila."""
    if not all(accesso.impresa_autentica(i) for i in lotto.imprese):
        raise Rifiutato(409, "La lista non è più valida. Ripeti la ricerca.")
    if chi == "guest":
        accesso.consuma_guest(deposito, imp, "verifiche", len(lotto.imprese))
    with usa(suo), ThreadPoolExecutor(max_workers=4) as gruppo:
        completa = nel_filo(partial(verifica.completa, imp=imp, archivio=deposito))
        fatte = list(gruppo.map(completa, lotto.imprese))
        fatte = _rigiudica(fatte, lotto.criteri, col_suo_modello(imp, suo))
    return {"righe": [accesso.firma_impresa(i).model_dump() for i in fatte]}


def _rigiudica(fatte: list[Impresa], c: Criteri | None, imp: Impostazioni) -> list[Impresa]:
    """Le incerte con una descrizione nuova tornano al controllo di pertinenza."""
    dubbie = [i for i in fatte if i.pertinenza == "incerta" and i.descrizione]
    if not (c and dubbie and imp.modello_attivo):
        return fatte
    nuove = iter(pertinenza.giudica(c, dubbie, imp.modello))
    return [next(nuove) if i in dubbie else i for i in fatte]


@rotte.post("/infocamere")
def carica(
    file: UploadFile,
    criteri: Annotated[str, Form(max_length=2000)],
    chi: Chi,
    deposito: Deposito,
    imp: Imp,
) -> dict[str, object]:
    try:
        scelti = Criteri.model_validate_json(criteri)
        imprese = hvd.filtra(hvd.leggi_file(file.file.read()), scelti)
    except hvd.FileNonValido as e:
        raise Rifiutato(422, str(e)) from e
    except ValidationError as e:
        raise Rifiutato(422, "Criteri non validi.") from e
    if chi == "guest":
        accesso.consuma_guest(deposito, imp, "ricerche")
    massimo = _per_utente(imp, chi).risultati_max
    righe = imprese[:massimo]
    passo = t(
        "{tutte} iscrizioni nel file, {righe} in lista.", tutte=len(imprese), righe=len(righe)
    )
    return {
        "righe": [accesso.firma_impresa(i).model_dump() for i in righe],
        "passi": [(nome_fonte("infocamere"), passo)],
        "avvisi": []
        if len(righe) == len(imprese)
        else [
            t(
                "Il file ha {tutte} imprese: mostro le prime {massimo}. Indica CAP o NACE e ricaricalo.",
                tutte=len(imprese),
                massimo=massimo,
            )
        ],
    }


class Esportazione(BaseModel):
    formato: Formato
    criteri: Criteri
    imprese: Annotated[list[Impresa], Field(min_length=1, max_length=2000)]


@rotte.post("/esporta")
def scarica(dati: Esportazione, chi: Chi, deposito: Deposito, imp: Imp) -> Response:
    if dati.formato not in imp.formati:
        raise Rifiutato(403, "Formato non attivo.")
    if not all(accesso.impresa_autentica(i) for i in dati.imprese):
        raise Rifiutato(409, "La lista non è più valida. Ripeti la ricerca.")
    contenuto = esporta.crea(dati.formato, dati.imprese, dati.criteri)
    if len(contenuto) > PESO_RICHIESTA:
        raise Rifiutato(413, TROPPO_GRANDE)
    # Conta solo i file consegnati: un file troppo grande non consuma il tetto.
    accesso.conta_esportazione(deposito, imp, chi)
    nome = f"scout-{time.strftime('%Y-%m-%d')}.{dati.formato}"
    return Response(
        contenuto,
        media_type=esporta.TIPI[dati.formato],
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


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


class SchedaGoogle(BaseModel):
    impresa: Impresa


@rotte.post("/google")
def apri_google(dati: SchedaGoogle, chi: Chi, deposito: Deposito, imp: Imp) -> dict[str, object]:
    """Permesso di aprire la scheda Google nel browser: ogni apertura conta contro il tetto."""
    # Solo per righe uscite dal server; il guest non consuma il tetto mensile di Google.
    valida = chi != "guest" and accesso.impresa_autentica(dati.impresa)
    return google_scheda.apertura(deposito, imp, dati.impresa.google_id if valida else "")


@rotte.get("/impostazioni", dependencies=[Depends(solo_admin)])
def leggi_impostazioni(deposito: Deposito, imp: Imp) -> dict[str, object]:
    return {
        "valori": imp.model_dump(),
        "fonti": {codice: nome_fonte(codice) for codice in FONTI},
        "modelli": modello_ai.MODELLI,
        "chiavi": {nome: bool(os.getenv(var)) for nome, var in SERVIZI.values()},
        "guest_usate": accesso.ricerche_guest(deposito, imp),
        "google_usate": territorio.uso_google(deposito),
        "google_scheda_usate": territorio.uso_google(deposito, "-scheda"),
    }


@rotte.put("/impostazioni", dependencies=[Depends(solo_admin)])
def salva_impostazioni(nuove: Impostazioni, deposito: Deposito) -> dict[str, object]:
    nuove.fonti = {k: v for k, v in nuove.fonti.items() if k in FONTI}

    def sostituisci(dato: Json) -> None:
        # Una pagina aperta prima di un aggiornamento non conosce i campi nuovi: restano com'erano.
        noti = {k: v for k, v in dato.items() if k in Impostazioni.model_fields}
        dato.clear()
        dato.update(noti | nuove.model_dump(exclude_unset=True))

    aggiorna(deposito, "impostazioni.json", sostituisci)
    return {"valori": impostazioni(deposito).model_dump()}


@rotte.post("/guest/azzera", dependencies=[Depends(solo_admin)])
def azzera(deposito: Deposito) -> dict[str, object]:
    accesso.azzera_guest(deposito)
    return {"guest_usate": 0}


app.include_router(rotte)
app.include_router(web_fonti.rotte)
