# pyright: strict
"""Archivio Blob: scrittura condizionata secondo il protocollo di @vercel/blob."""

import json

import httpx
import pytest

from app.archivio import ArchivioBlob, ArchivioNonDisponibile, Conflitto, aggiorna, apri
from app.json_sicuro import Json, intero


class Finto:
    """Un documento con etichetta di versione, come fa il servizio."""

    def __init__(self) -> None:
        self.corpo: bytes | None = None
        self.versione = 0
        self.intrusi = 0

    def __call__(self, r: httpx.Request) -> httpx.Response:
        assert r.headers["authorization"] == "Bearer vercel_blob_rw_Deposito_segreto"
        if r.method == "GET":
            if self.corpo is None:
                return httpx.Response(404)
            return httpx.Response(200, content=self.corpo, headers={"etag": f'"{self.versione}"'})
        if self.intrusi:
            # Un altro processo scrive fra lettura e scrittura.
            self.intrusi -= 1
            self.corpo, self.versione = b'{"n": 10}', self.versione + 1
        attesa = r.headers.get("x-if-match")
        if (self.corpo is not None and attesa is None) or (
            attesa and attesa != f'"{self.versione}"'
        ):
            return httpx.Response(412)
        self.corpo, self.versione = r.content, self.versione + 1
        return httpx.Response(200, json={})


def blob(finto: Finto) -> ArchivioBlob:
    rete = httpx.Client(transport=httpx.MockTransport(finto))
    return ArchivioBlob("vercel_blob_rw_Deposito_segreto", rete)


def piu_uno(dato: Json) -> None:
    dato["n"] = intero(dato, "n") + 1


def test_conta_senza_perdere_scritture_altrui() -> None:
    finto = Finto()
    archivio = blob(finto)
    aggiorna(archivio, "a.json", piu_uno)
    finto.intrusi = 1
    aggiorna(archivio, "a.json", piu_uno)
    assert json.loads(finto.corpo or b"") == {"n": 11}


def test_scrittura_senza_versione_non_sovrascrive() -> None:
    archivio = blob(Finto())
    archivio.scrivi("a.json", {"n": 1}, "")
    with pytest.raises(Conflitto):
        archivio.scrivi("a.json", {"n": 2}, "")


def test_in_produzione_senza_archivio_non_si_parte(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERCEL_ENV", "production")
    with pytest.raises(ArchivioNonDisponibile):
        apri()
