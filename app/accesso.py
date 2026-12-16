# pyright: strict
"""Account, sessioni firmate, limite ai tentativi di accesso e consumo del guest."""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import UTC, datetime
from typing import Literal, cast

from .archivio import Archivio, aggiorna
from .json_sicuro import Json, intero, lista, nodo, testo
from .modelli import Impostazioni, Impresa

Utente = Literal["admin", "guest"]
TENTATIVI_MAX = 5
FINESTRA = 15 * 60
MESSAGGI_PER_RICERCA = 10
N, R, P = 2**15, 8, 1


class Rifiutato(Exception):
    def __init__(self, codice: int, messaggio: str) -> None:
        super().__init__(messaggio)
        self.codice = codice
        self.messaggio = messaggio


def _scrypt(password: str, sale: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=sale, n=N, r=R, p=P, maxmem=2**26, dklen=32)


def cifra(password: str) -> str:
    sale = secrets.token_bytes(16)
    return f"scrypt:{sale.hex()}:{_scrypt(password, sale).hex()}"


def _corrisponde(password: str, registrata: str) -> bool:
    try:
        schema, sale, attesa = registrata.split(":")
        calcolata = _scrypt(password, bytes.fromhex(sale))
        return schema == "scrypt" and hmac.compare_digest(calcolata, bytes.fromhex(attesa))
    except ValueError:
        return False


SEGRETO_MIN = 32


def _segreto() -> bytes:
    segreto = os.getenv("SCOUT_SEGRETO", "")
    if len(segreto) < SEGRETO_MIN:
        raise Rifiutato(503, "Scout non è ancora configurato.")
    return segreto.encode()


def chiave_derivata(contesto: str) -> bytes:
    return hmac.digest(_segreto(), contesto.encode(), hashlib.sha256)


def configurato() -> bool:
    presenti = all(os.getenv(f"SCOUT_{u}_HASH") for u in ("ADMIN", "GUEST"))
    return presenti and len(os.getenv("SCOUT_SEGRETO", "")) >= SEGRETO_MIN


def _firma(contesto: str, dato: bytes) -> str:
    cifrata = hmac.new(_segreto(), contesto.encode() + b"\0" + dato, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(cifrata).decode().rstrip("=")


def _impronta_password(utente: str) -> str:
    """Lega la sessione alla password: cambiandola, le sessioni aperte decadono."""
    return hashlib.sha256(os.getenv(f"SCOUT_{utente.upper()}_HASH", "").encode()).hexdigest()[:12]


def crea_sessione(utente: Utente, ore: int) -> str:
    corpo = {"u": utente, "s": int(time.time()) + ore * 3600, "p": _impronta_password(utente)}
    dato = base64.urlsafe_b64encode(json.dumps(corpo).encode()).decode()
    return f"{dato}.{_firma('sessione', dato.encode())}"


def leggi_sessione(gettone: str) -> Utente | None:
    dato, _, firma = gettone.partition(".")
    if not firma or not hmac.compare_digest(
        firma.encode(), _firma("sessione", dato.encode()).encode()
    ):
        return None
    corpo: object = json.loads(base64.urlsafe_b64decode(dato))
    utente = testo(corpo, "u")
    if utente not in ("admin", "guest") or intero(corpo, "s") < time.time():
        return None
    return utente if testo(corpo, "p") == _impronta_password(utente) else None


def entra(archivio: Archivio, utente: str, password: str, indirizzo: str) -> Utente:
    """Il tentativo si registra prima di controllare la password, così richieste parallele contano."""
    _segreto()
    valido = utente in ("admin", "guest")
    # Un conteggio per account: entrare come guest non azzera i tentativi falliti su admin.
    origine = _firma("origine", f"{utente if valido else '-'}\0{indirizzo}".encode())[:16]
    adesso = int(time.time())

    def prenota(dato: Json) -> None:
        for chiave in list(dato):
            recenti = [
                t for t in lista(dato, chiave) if isinstance(t, int) and t > adesso - FINESTRA
            ]
            if recenti:
                dato[chiave] = recenti
            else:
                del dato[chiave]
        usati = lista(dato, origine)
        if len(usati) >= TENTATIVI_MAX:
            raise Rifiutato(429, "Troppi tentativi. Riprova tra 15 minuti.")
        dato[origine] = [*usati, adesso]

    aggiorna(archivio, "tentativi.json", prenota)
    registrata = os.getenv(f"SCOUT_{utente.upper()}_HASH", "") if valido else ""
    # Con un utente inesistente si calcola comunque l'hash: il tempo di risposta non lo rivela.
    corretta = _corrisponde(password, registrata or f"scrypt:{'00' * 16}:{'00' * 32}")
    if not (valido and registrata and corretta):
        raise Rifiutato(401, "Utente o password non corretti.")

    def libera(dato: Json) -> None:
        dato.pop(origine, None)

    aggiorna(archivio, "tentativi.json", libera)
    return utente


AGGIUNTI = (
    "pertinenza",
    "perche",
    "sito_titolo",
    "sito_immagine",
    "sito_icona",
    "lat",
    "lon",
    "social",
)


def _campi_firmati(i: Impresa) -> bytes:
    # I campi aggiunti dopo restano fuori se vuoti: le liste firmate prima restano valide.
    fuori = {"firma"} | {k for k in AGGIUNTI if not getattr(i, k)}
    if i.pertinenza or i.perche:
        fuori -= {"pertinenza", "perche"}
    return json.dumps(i.model_dump(exclude=fuori), ensure_ascii=False, sort_keys=True).encode()


def firma_impresa(impresa: Impresa) -> Impresa:
    impresa.firma = _firma("impresa", _campi_firmati(impresa))
    return impresa


def impresa_autentica(impresa: Impresa) -> bool:
    """La riga è quella uscita dal server: stato, prove e sito non si cambiano dal browser."""
    attesa = _firma("impresa", _campi_firmati(impresa))
    return hmac.compare_digest(impresa.firma.encode(), attesa.encode())


def _inizio_periodo(periodo: str) -> str:
    ora = datetime.now(UTC)
    if periodo == "settimana":
        anno, settimana, _ = ora.isocalendar()
        return f"{anno}-S{settimana:02d}"
    formati = {"ora": "%Y-%m-%dT%H", "giorno": "%Y-%m-%d", "mese": "%Y-%m"}
    return ora.strftime(formati[periodo]) if periodo in formati else "sempre"


def _consumo_corrente(dato: object, imp: Impostazioni) -> Json:
    if testo(dato, "periodo") != _inizio_periodo(imp.guest_periodo):
        return {}
    return cast(Json, nodo(dato, "usati") or {})


def tetti_guest(imp: Impostazioni) -> dict[str, int]:
    return {
        "ricerche": imp.guest_limite,
        "scoperte": imp.guest_limite,
        "messaggi": imp.guest_limite * MESSAGGI_PER_RICERCA,
        "verifiche": imp.guest_limite * imp.guest_risultati,
    }


def consuma_guest(archivio: Archivio, imp: Impostazioni, voce: str, quanti: int = 1) -> None:
    """Scala dal credito del guest prima di eseguire. Se il tetto è raggiunto non scrive."""

    def modifica(dato: Json) -> None:
        usati = _consumo_corrente(dato, imp)
        nuovo = intero(usati, voce) + quanti
        if not imp.guest_attivo or nuovo > tetti_guest(imp)[voce]:
            raise Rifiutato(429, "Hai usato tutte le richieste disponibili per l'account guest.")
        dato["periodo"] = _inizio_periodo(imp.guest_periodo)
        dato["usati"] = usati | {voce: nuovo}

    aggiorna(archivio, "guest.json", modifica)


def ricerche_guest(archivio: Archivio, imp: Impostazioni) -> int:
    return intero(_consumo_corrente(archivio.leggi("guest.json")[0], imp), "ricerche")


def azzera_guest(archivio: Archivio) -> None:
    aggiorna(archivio, "guest.json", lambda dato: dato.clear())


def conta_esportazione(archivio: Archivio, imp: Impostazioni, chi: Utente) -> None:
    """Un file esportato in più per oggi. Oltre il tetto dell'utente rifiuta senza scrivere."""
    tetto = imp.guest_esporta_giorno if chi == "guest" else imp.esporta_giorno

    def modifica(dato: Json) -> None:
        # La data si legge a ogni tentativo: un nuovo tentativo dopo mezzanotte non torna a ieri.
        oggi = _inizio_periodo("giorno")
        fatti = cast(Json, nodo(dato, "fatti") or {}) if testo(dato, "giorno") == oggi else {}
        nuovo = intero(fatti, chi) + 1
        if nuovo > tetto:
            raise Rifiutato(
                429, "Hai raggiunto il numero di file esportabili oggi. Riprova domani."
            )
        dato.clear()
        dato.update(giorno=oggi, fatti=fatti | {chi: nuovo})

    aggiorna(archivio, "esportazioni.json", modifica)
