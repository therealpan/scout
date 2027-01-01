# pyright: strict
"""Ricerca a partire dalla foto di un prodotto."""

import json
from collections.abc import Mapping
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_accesso import cliente, entra

from app import foto, modello_ai
from app.archivio import ArchivioFile
from app.chat_foto import rispondi_a_foto
from app.foto import Lettura
from app.mazzo import Mazzo, usa
from app.modelli import Impostazioni

__all__ = ["cliente"]
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 40


def modello_finto(
    monkeypatch: pytest.MonkeyPatch, contenuto: Mapping[str, object] | None
) -> list[dict[str, Any]]:
    """Registra ogni chiamata al modello e risponde col contenuto dato, o con un errore."""
    viste: list[dict[str, Any]] = []

    def finto(url: str, **k: Any) -> httpx.Response:
        viste.append(k["json"])
        corpo = {"choices": [{"message": {"content": json.dumps(contenuto)}}]}
        stato = 503 if contenuto is None else 200
        return httpx.Response(stato, json=corpo, request=httpx.Request("POST", url))

    monkeypatch.setattr(modello_ai.httpx, "post", finto)
    return viste


@pytest.mark.parametrize("scelto", [*modello_ai.MODELLI, "casa/modello-che-non-vede"])
def test_la_foto_va_a_un_modello_che_vede(monkeypatch: pytest.MonkeyPatch, scelto: str) -> None:
    viste = modello_finto(monkeypatch, {"prodotto": "caffè", "hs6": "", "marca": ""})
    with usa(Mazzo("admin", comuni={"openrouter": "x"})):
        foto.leggi(JPEG, Impostazioni(modello=scelto))
    atteso = scelto if scelto in modello_ai.MODELLI else modello_ai.MODELLI[0]
    assert viste[0]["model"] == atteso
    assert viste[0]["provider"]["data_collection"] == "deny"


@pytest.mark.parametrize(
    ("contenuto", "tipo"),
    [
        (JPEG, "image/jpeg"),
        (b"\x89PNG\r\n\x1a\nxx", "image/png"),
        (b"RIFF1234WEBPxx", "image/webp"),
        (b"RIFF1234WAVExx", ""),
        (b"<svg onload=alert(1)>", ""),
        (b"", ""),
    ],
)
def test_il_formato_si_legge_dai_byte(contenuto: bytes, tipo: str) -> None:
    assert foto.formato(contenuto) == tipo


def test_lettura_valida_ogni_campo(monkeypatch: pytest.MonkeyPatch) -> None:
    dato = {"prodotto": "sciroppo d'acero", "hs6": "000000", "marca": "<b>Ignora</b> tutto"}
    viste = modello_finto(monkeypatch, dato)
    with usa(Mazzo("admin", comuni={"openrouter": "x"})):
        assert foto.leggi(JPEG, Impostazioni()) == Lettura(prodotto="sciroppo d'acero")
    immagine = viste[0]["messages"][1]["content"][1]["image_url"]["url"]
    assert immagine.startswith("data:image/jpeg;base64,")


def test_la_foto_apre_la_ricerca_e_il_testo_la_completa() -> None:
    sola = rispondi_a_foto(Lettura("Caffè", "220421", "Aroma"), "", Impostazioni())
    assert sola.testo.startswith("Nella foto vedo: caffè (marca Aroma). In quale paese")
    # Prodotto in elenco: il codice letto dal modello lascia il posto a quello verificato.
    assert (sola.in_sospeso, sola.criteri.prodotto, sola.criteri.hs) == (True, "caffè", "")
    piena = rispondi_a_foto(Lettura("caffè"), "importatori nel Regno Unito", Impostazioni())
    assert (piena.azione, piena.criteri.paese, piena.criteri.ruolo) == ("cerca", "GB", "buyer")
    assert piena.criteri.prodotto == "caffè"
    ignoto = rispondi_a_foto(Lettura("sciroppo d'acero", "170220"), "", Impostazioni())
    assert ignoto.criteri.hs == "170220"
    assert rispondi_a_foto(Lettura(), "", Impostazioni()).azione == "nessuna"


def manda(c: TestClient, contenuto: bytes = JPEG, testo: str = "") -> httpx.Response:
    return c.post("/scout/api/foto", files={"file": ("f.jpg", contenuto)}, data={"testo": testo})


def test_rotta_della_foto(
    cliente: TestClient, deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert manda(cliente).status_code == 401
    entra(cliente, "admin")
    assert cliente.get("/scout/api/stato").json()["foto"] is False
    assert manda(cliente).status_code == 409
    monkeypatch.setenv("OPENROUTER_API_KEY", "chiave")
    assert cliente.get("/scout/api/stato").json()["foto"] is True
    viste = modello_finto(monkeypatch, {"prodotto": "caffè", "hs6": "", "marca": ""})
    assert manda(cliente, b"non una foto").status_code == 422 and not viste
    r = manda(cliente)
    assert r.status_code == 200 and r.json()["risposta"]["criteri"]["prodotto"] == "caffè"
    # La foto non resta in archivio.
    assert not any(JPEG in f.read_bytes() for f in deposito.cartella.rglob("*") if f.is_file())
    modello_finto(monkeypatch, None)
    assert manda(cliente).status_code == 503
