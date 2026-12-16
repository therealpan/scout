# pyright: strict
"""Archivio JSON con scrittura condizionata: Vercel Blob privato in linea, file in locale.

Ogni documento porta un'etichetta di versione. `aggiorna` rilegge e riprova se un altro
processo ha scritto nel frattempo: è ciò che rende affidabili i contatori del guest e di Google.
"""

import fcntl
import hashlib
import json
import os
import re
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Protocol, cast
from urllib.parse import quote

import httpx

from .json_sicuro import Json

RADICE = "scout"
TENTATIVI = 8
ASSENTE = {404}
NON_VALIDA = {400}


class ArchivioNonDisponibile(Exception):
    pass


class Conflitto(Exception):
    pass


class Archivio(Protocol):
    def leggi(self, nome: str) -> tuple[Json, str]: ...
    def scrivi(self, nome: str, dato: Json, versione: str) -> None: ...


class ArchivioFile:
    """Per lo sviluppo e le prove. Non usare su più macchine."""

    def __init__(self, cartella: Path) -> None:
        self.cartella = cartella
        cartella.mkdir(mode=0o700, parents=True, exist_ok=True)

    def leggi(self, nome: str) -> tuple[Json, str]:
        try:
            grezzo = (self.cartella / nome.replace("/", "_")).read_bytes()
        except FileNotFoundError:
            return {}, ""
        return cast(Json, json.loads(grezzo)), hashlib.sha256(grezzo).hexdigest()

    def scrivi(self, nome: str, dato: Json, versione: str) -> None:
        with (self.cartella / ".blocco").open("w") as blocco:
            fcntl.flock(blocco, fcntl.LOCK_EX)
            if self.leggi(nome)[1] != versione:
                raise Conflitto
            destinazione = self.cartella / nome.replace("/", "_")
            provvisorio = destinazione.with_suffix(".tmp")
            provvisorio.write_text(json.dumps(dato, ensure_ascii=False))
            provvisorio.replace(destinazione)


class ArchivioBlob:
    """Protocollo HTTP di @vercel/blob 2.9 (API 13), accesso privato."""

    def __init__(self, token: str, rete: httpx.Client | None = None) -> None:
        self.token = token
        self.deposito = token.split("_")[3] if re.match(r"(?:[^_]+_){4}", token) else ""
        if not self.deposito:
            raise ArchivioNonDisponibile("Token Blob non riconosciuto")
        self.rete = rete or httpx.Client(timeout=10, trust_env=False)

    def _intestazioni(self) -> dict[str, str]:
        return {"authorization": f"Bearer {self.token}"}

    def leggi(self, nome: str) -> tuple[Json, str]:
        indirizzo = f"https://{self.deposito}.private.blob.vercel-storage.com/{RADICE}/{nome}"
        try:
            r = self.rete.get(indirizzo, params={"cache": "0"}, headers=self._intestazioni())
            if r.status_code in ASSENTE:
                return {}, ""
            r.raise_for_status()
            return cast(Json, r.json()), r.headers.get("etag", "")
        except (httpx.HTTPError, ValueError) as e:
            raise ArchivioNonDisponibile(type(e).__name__) from e

    def scrivi(self, nome: str, dato: Json, versione: str) -> None:
        intestazioni = self._intestazioni() | {
            "x-api-version": "13",
            "x-vercel-blob-store-id": self.deposito,
            "x-vercel-blob-access": "private",
            "x-content-type": "application/json",
            "x-add-random-suffix": "0",
            "x-allow-overwrite": "1" if versione else "0",
        }
        if versione:
            intestazioni["x-if-match"] = versione
        try:
            r = self.rete.put(
                f"https://vercel.com/api/blob/?pathname={quote(f'{RADICE}/{nome}', safe='')}",
                content=json.dumps(dato, ensure_ascii=False).encode(),
                headers=intestazioni,
            )
        except httpx.HTTPError as e:
            raise ArchivioNonDisponibile(type(e).__name__) from e
        if r.status_code in (409, 412) or (
            r.status_code in NON_VALIDA and ("already exists" in r.text or "precondition" in r.text)
        ):
            raise Conflitto
        if r.is_error:
            raise ArchivioNonDisponibile(f"HTTP {r.status_code}")


def apri() -> Archivio:
    token = os.getenv("BLOB_READ_WRITE_TOKEN", "")
    if token:
        return ArchivioBlob(token)
    if os.getenv("VERCEL_ENV") == "production":
        raise ArchivioNonDisponibile("Archivio non configurato")
    predefinita = Path(tempfile.gettempdir()) / "scout-lab"
    return ArchivioFile(Path(os.getenv("SCOUT_STATO", str(predefinita))))


def aggiorna[T](archivio: Archivio, nome: str, modifica: Callable[[Json], T]) -> T:
    """Applica `modifica` al documento. Se solleva, non scrive nulla."""
    for tentativo in range(TENTATIVI):
        dato, versione = archivio.leggi(nome)
        esito = modifica(dato)
        try:
            archivio.scrivi(nome, dato, versione)
            return esito
        except Conflitto:
            time.sleep(0.05 * 2**tentativo)
    raise ArchivioNonDisponibile("Troppe scritture contemporanee")
