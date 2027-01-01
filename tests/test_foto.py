# pyright: strict
"""Modelli di Nebius e ricerca a partire dalla foto di un prodotto."""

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
NEBIUS = "https://api.tokenfactory.nebius.com/v1/chat/completions"
ROUTER = "https://openrouter.ai/api/v1/chat/completions"


def modello_finto(
    monkeypatch: pytest.MonkeyPatch, contenuto: Mapping[str, object] | None
) -> list[dict[str, Any]]:
    """Registra ogni chiamata al modello e risponde col contenuto dato, o con un errore."""
    viste: list[dict[str, Any]] = []

    def finto(url: str, **k: Any) -> httpx.Response:
        viste.append({"url": url, "chiave": k["headers"]["Authorization"], **k["json"]})
        corpo = {"choices": [{"message": {"content": json.dumps(contenuto)}}]}
        stato = 503 if contenuto is None else 200
        return httpx.Response(stato, json=corpo, request=httpx.Request("POST", url))

    monkeypatch.setattr(modello_ai.httpx, "post", finto)
    return viste


@pytest.mark.parametrize(
    ("chiavi", "scelto", "atteso"),
    [
        ("openrouter", "openai/gpt-6-luna", ("openrouter", "openai/gpt-6-luna")),
        ("openrouter", modello_ai.VISTA, ("openrouter", "openai/gpt-6-luna")),
        ("nebius", "openai/gpt-6-luna", ("nebius", modello_ai.VISTA)),
        ("nebius", "nvidia/Nemotron-3_5-Lightning", ("nebius", "nvidia/Nemotron-3_5-Lightning")),
        ("openrouter nebius", "openai/gpt-6-luna", ("openrouter", "openai/gpt-6-luna")),
        ("openrouter nebius", modello_ai.VISTA, ("nebius", modello_ai.VISTA)),
    ],
)
def test_ogni_modello_va_al_suo_servizio(chiavi: str, scelto: str, atteso: tuple[str, str]) -> None:
    with usa(Mazzo("admin", comuni=dict.fromkeys(chiavi.split(), "x"))):
        assert modello_ai.percorso(scelto) == atteso


def test_nebius_si_chiama_direttamente(monkeypatch: pytest.MonkeyPatch) -> None:
    viste = modello_finto(monkeypatch, {"a": "b"})
    with usa(Mazzo("admin", comuni={"openrouter": "chiave-r", "nebius": "chiave-n"})):
        modello_ai.chiedi("i", {}, {}, modello_ai.VISTA)
        modello_ai.chiedi("i", {}, {}, "openai/gpt-6-luna")
    assert [(v["url"], v["chiave"]) for v in viste] == [
        (NEBIUS, "Bearer chiave-n"),
        (ROUTER, "Bearer chiave-r"),
    ]
    # L'instradamento è un campo di OpenRouter: a Nebius non va mandato.
    assert "provider" not in viste[0] and viste[1]["provider"]["data_collection"] == "deny"


def test_salute_di_nebius_legge_solo_il_catalogo(monkeypatch: pytest.MonkeyPatch) -> None:
    visti: list[str] = []

    def finto(url: str, **_: object) -> httpx.Response:
        visti.append(url)
        dato = {"data": [{"id": modello_ai.VISTA}]}
        return httpx.Response(200, json=dato, request=httpx.Request("GET", url))

    monkeypatch.setattr(modello_ai.httpx, "get", finto)
    with usa(Mazzo(comuni={"nebius": "x"})):
        assert modello_ai.raggiungibile("openai/gpt-6-luna")
        assert not modello_ai.raggiungibile("nvidia/Nemotron-3_5-Lightning")
    assert set(visti) == {"https://api.tokenfactory.nebius.com/v1/models"}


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
    with usa(Mazzo("admin", comuni={"nebius": "x"})):
        assert foto.leggi(JPEG) == Lettura(prodotto="sciroppo d'acero")
    immagine = viste[0]["messages"][1]["content"][1]["image_url"]["url"]
    assert viste[0]["model"] == modello_ai.VISTA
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
    monkeypatch.setenv("NEBIUS_API_KEY", "chiave-nebius")
    assert cliente.get("/scout/api/stato").json()["foto"] is True
    viste = modello_finto(monkeypatch, {"prodotto": "caffè", "hs6": "", "marca": ""})
    assert manda(cliente, b"non una foto").status_code == 422 and not viste
    r = manda(cliente)
    assert r.status_code == 200 and r.json()["risposta"]["criteri"]["prodotto"] == "caffè"
    # La foto non resta in archivio.
    assert not any(JPEG in f.read_bytes() for f in deposito.cartella.rglob("*") if f.is_file())
    modello_finto(monkeypatch, None)
    assert manda(cliente).status_code == 503
