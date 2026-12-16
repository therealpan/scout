# pyright: strict
"""Accesso alla rete con ritmo lento per dominio, attese crescenti e cache."""

import contextlib
import hashlib
import ipaddress
import json
import logging
import re
import socket
import threading
import time
from collections.abc import Callable, Generator, Mapping
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from .lingua import t
from .mazzo import corrente

AGENTE = "ScoutLab/1.0 (+https://lab.pallanca.net/scout)"
PESO_MAX = 2_500_000
PAUSA_MAX = 15.0
TENTATIVI = 3
OK = 200
VOCI_CACHE = 500
RIPROVA = {429, 500, 502, 503, 504}

_prossimo: dict[str, float] = {}
_blocco = threading.Lock()
# Istante entro cui il lavoro di questo filo deve finire: la funzione su Vercel dura 300 secondi.
_limite = threading.local()
_cache: dict[str, tuple[float, object]] = {}


class NonRaggiungibile(Exception):
    pass


class RispostaRifiutata(NonRaggiungibile):
    def __init__(self, dominio: str, codice: int, motivo: str) -> None:
        super().__init__(f"{dominio}: HTTP {codice}{f' {motivo}' if motivo else ''}")
        self.codice = codice
        self.motivo = motivo


def firma_agente() -> str:
    """L'email di contatto scelta dall'utente, se c'è, sta accanto al nome di Scout."""
    email = corrente().email
    return f"{AGENTE[:-1]}; {email})" if email else AGENTE


@contextlib.contextmanager
def entro(istante: float) -> Generator[None]:
    """Vale solo per questo blocco: i fili del server si riusano per altre richieste."""
    prima = getattr(_limite, "fine", float("inf"))
    _limite.fine = istante
    try:
        yield
    finally:
        _limite.fine = prima


def tempo_rimasto() -> float:
    return getattr(_limite, "fine", float("inf")) - time.monotonic()


def attendi_turno(dominio: str, pausa: float) -> None:
    """Prenota il prossimo istante utile per il dominio, poi aspetta fuori dal blocco."""
    with _blocco:
        adesso = time.monotonic()
        turno = max(adesso, _prossimo.get(dominio, 0.0))
        if turno > adesso + tempo_rimasto():
            raise NonRaggiungibile(t("{dominio}: tempo esaurito", dominio=dominio))
        _prossimo[dominio] = turno + pausa
    if turno > adesso:
        time.sleep(turno - adesso)


def _attesa(risposta: httpx.Response | None, tentativo: int) -> float:
    indicata = risposta.headers.get("retry-after", "") if risposta is not None else ""
    return min(float(indicata), PAUSA_MAX) if indicata.isdigit() else 1.5 * 2**tentativo


@dataclass
class Richiesta:
    url: str
    parametri: Mapping[str, str] = field(default_factory=dict[str, str])
    intestazioni: Mapping[str, str] = field(default_factory=dict[str, str])
    corpo: object = None
    modulo: Mapping[str, str] | None = None
    pausa: float = 0.3
    attesa: float = 25.0
    # Chiamata prima di ogni invio, ripetizioni comprese: serve a contare le quote.
    prima: Callable[[], None] | None = None


def _invia(r: Richiesta) -> httpx.Response:
    metodo = "POST" if r.corpo is not None or r.modulo is not None else "GET"
    return httpx.request(
        metodo,
        r.url,
        params=r.parametri or None,
        headers={"User-Agent": firma_agente(), "Accept": "application/json"} | dict(r.intestazioni),
        json=r.corpo,
        data=dict(r.modulo) if r.modulo is not None else None,
        timeout=min(r.attesa, tempo_rimasto()),
        trust_env=False,
        follow_redirects=False,
    )


def chiedi(r: Richiesta) -> httpx.Response:
    """Chiamata a un'API nota. Riprova su 429 e 5xx, poi dichiara la fonte non raggiungibile."""
    dominio = urlsplit(r.url).hostname or ""
    for tentativo in range(TENTATIVI):
        attendi_turno(dominio, r.pausa)
        if tempo_rimasto() <= 1:
            raise NonRaggiungibile(t("{dominio}: tempo esaurito", dominio=dominio))
        if r.prima:
            r.prima()
        risposta: httpx.Response | None = None
        with contextlib.suppress(httpx.HTTPError):
            risposta = _invia(r)
        if risposta is not None and risposta.status_code not in RIPROVA:
            if risposta.is_error:
                # Google spiega il rifiuto con un codice, per esempio BILLING_DISABLED.
                trovato = re.search(r'"reason":\s*"([A-Z_]{3,60})"', risposta.text)
                rifiuto = RispostaRifiutata(
                    dominio, risposta.status_code, trovato[1] if trovato else ""
                )
                logging.warning("%s", rifiuto)
                raise rifiuto
            return risposta
        if tentativo < TENTATIVI - 1:
            time.sleep(_attesa(risposta, tentativo))
    raise NonRaggiungibile(t("{dominio}: nessuna risposta utile", dominio=dominio))


def chiedi_json(r: Richiesta, cache_ore: int = 0) -> object:
    # ponytail: cache nella singola istanza; le ricerche intere si conservano nell'archivio.
    impronta = json.dumps(
        [r.url, dict(r.parametri), dict(r.intestazioni), r.corpo, r.modulo], default=str
    )
    chiave = hashlib.sha256(impronta.encode()).hexdigest()
    trovata = _cache.get(chiave)
    if trovata and trovata[0] > time.time():
        return trovata[1]
    try:
        dato: object = chiedi(r).json()
    except ValueError as e:
        raise NonRaggiungibile(t("Risposta non leggibile")) from e
    if cache_ore:
        if len(_cache) > VOCI_CACHE:
            _cache.clear()
        _cache[chiave] = (time.time() + cache_ore * 3600, dato)
    return dato


def indirizzo_pubblico(host: str) -> str:
    """Primo IP dell'host, solo se tutti gli IP sono pubblici."""
    try:
        trovati = {str(x[4][0]) for x in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError) as e:
        raise NonRaggiungibile(t("Dominio inesistente")) from e
    if not trovati or not all(ipaddress.ip_address(x).is_global for x in trovati):
        raise NonRaggiungibile(t("Indirizzo non pubblico"))
    return sorted(trovati, key=lambda x: (":" in x, x))[0]


class TroppoGrande(NonRaggiungibile):
    """Il contenuto supera il peso ammesso."""


class AccessoRiservato(NonRaggiungibile):
    """La fonte chiede una chiave o una registrazione."""


@dataclass
class Pagina:
    url: str
    html: str
    stato: int


def _scarica(
    url: str,
    attesa: float,
    peso: int = PESO_MAX,
    accetta: str = "text/html,application/xhtml+xml,text/plain;q=0.5",
) -> tuple[int, httpx.Headers, bytes]:
    """Si collega all'IP già controllato: un DNS che cambia risposta non sposta la richiesta."""
    parti = urlsplit(url)
    host = parti.hostname or ""
    if parti.scheme not in ("http", "https") or parti.port not in (None, 80, 443) or parti.username:
        raise NonRaggiungibile(t("Indirizzo non ammesso"))
    ip = indirizzo_pubblico(host)
    bersaglio = httpx.URL(url).copy_with(host=ip)
    intestazioni = {
        "Host": host,
        "User-Agent": firma_agente(),
        "Accept": accetta,
        "Accept-Language": "it,en;q=0.8",
    }
    estensioni = {"sni_hostname": host}
    scadenza = time.monotonic() + attesa
    try:
        with (
            httpx.Client(timeout=attesa, trust_env=False) as rete,
            rete.stream("GET", bersaglio, headers=intestazioni, extensions=estensioni) as r,
        ):
            dati = bytearray()
            for pezzo in r.iter_bytes():
                dati.extend(pezzo)
                if len(dati) > peso:
                    raise TroppoGrande(t("Contenuto troppo grande"))
                if time.monotonic() > scadenza:
                    raise NonRaggiungibile(t("Risposta troppo lenta"))
            return r.status_code, r.headers, bytes(dati)
    except (httpx.HTTPError, httpx.InvalidURL) as e:
        raise NonRaggiungibile(type(e).__name__) from e


class Lettore:
    """Legge poche pagine di un sito: robots.txt e crawl-delay regolano il ritmo."""

    def __init__(self, pausa: float, pagine: int, secondi: float = 60.0) -> None:
        self.pausa = pausa
        self.restanti = pagine
        self.scadenza = time.monotonic() + min(secondi, tempo_rimasto())
        self._robots: dict[str, RobotFileParser | None] = {}

    def _tempo(self) -> float:
        rimasto = self.scadenza - time.monotonic()
        if rimasto <= 1:
            raise NonRaggiungibile(t("Tempo esaurito"))
        return min(rimasto, 12.0)

    def _regole(self, origine: str, host: str) -> RobotFileParser | None:
        if origine not in self._robots:
            regole: RobotFileParser | None = None
            attendi_turno(host, self.pausa)
            stato, _, corpo = self._segui(origine + "/robots.txt")
            if stato == OK:
                regole = RobotFileParser()
                regole.parse(corpo.decode("utf-8", "replace").splitlines())
            elif stato in RIPROVA:
                # robots.txt in errore: il sito è in affanno, si rallenta invece di rinunciare.
                self.pausa = min(self.pausa * 2, PAUSA_MAX)
            self._robots[origine] = regole
        return self._robots[origine]

    def _segui(self, url: str, contenuto: bool = False) -> tuple[int, str, bytes]:
        """Segue i reindirizzamenti. Per le pagine, robots.txt e ritmo valgono a ogni passaggio."""
        for _ in range(5):
            if contenuto:
                self._turno(url)
            stato, intestazioni, corpo = _scarica(url, self._tempo())
            if stato not in (301, 302, 303, 307, 308) or not intestazioni.get("location"):
                return stato, url, corpo
            url = urljoin(url, intestazioni["location"])
        raise NonRaggiungibile(t("Troppi reindirizzamenti"))

    def _turno(self, url: str) -> None:
        parti = urlsplit(url)
        host = parti.hostname or ""
        regole = self._regole(f"{parti.scheme}://{parti.netloc}", host)
        pausa = self.pausa
        if regole is not None:
            if not regole.can_fetch(AGENTE, url):
                raise NonRaggiungibile(t("Pagina esclusa da robots.txt"))
            pausa = min(max(pausa, float(regole.crawl_delay(AGENTE) or 0)), PAUSA_MAX)
        attendi_turno(host, pausa)

    def pagina(self, url: str) -> Pagina:
        if self.restanti <= 0:
            raise NonRaggiungibile(t("Numero massimo di pagine raggiunto"))
        self.restanti -= 1
        stato, finale, corpo = self._segui(url, contenuto=True)
        if stato in RIPROVA:
            time.sleep(min(_attesa(None, 1), self._tempo()))
            stato, finale, corpo = self._segui(url, contenuto=True)
        if stato != OK:
            raise NonRaggiungibile(f"HTTP {stato}")
        return Pagina(finale, corpo.decode("utf-8", "replace"), stato)


def scarica_dati(url: str, peso: int = 8_000_000) -> bytes:
    """Dati da un indirizzo non scritto nel codice: solo https, solo IP pubblici, peso limitato."""
    scadenza = time.monotonic() + min(45.0, tempo_rimasto())
    tentativo = 0
    for _ in range(6):
        if not url.startswith("https://"):
            raise NonRaggiungibile(t("Serve un indirizzo https"))
        rimasto = scadenza - time.monotonic()
        if rimasto <= 1:
            raise NonRaggiungibile(t("Tempo esaurito"))
        stato, intestazioni, corpo = _scarica(url, rimasto, peso, "application/json,text/csv,*/*")
        if stato in (301, 302, 303, 307, 308) and intestazioni.get("location"):
            url = urljoin(url, intestazioni["location"])
        elif stato in RIPROVA and tentativo == 0:
            tentativo = 1
            time.sleep(min(_attesa(None, 1), max(0.0, scadenza - time.monotonic())))
        elif stato == OK:
            return corpo
        elif stato in (401, 403):
            raise AccessoRiservato(f"HTTP {stato}")
        else:
            raise NonRaggiungibile(f"HTTP {stato}")
    raise NonRaggiungibile(t("Troppi reindirizzamenti"))


def scarica_json(url: str) -> object:
    attendi_turno(urlsplit(url).hostname or "", 1.0)
    try:
        dato: object = json.loads(scarica_dati(url))
    except ValueError as e:
        raise NonRaggiungibile(t("Risposta non leggibile")) from e
    return dato


def raggiungibile(url: str) -> bool:
    try:
        attendi_turno(urlsplit(url).hostname or "", 1.0)
        return bool(scarica_dati(url, PESO_MAX))
    except NonRaggiungibile:
        return False
