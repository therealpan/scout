# pyright: strict
"""Nessuna prova esce in rete: chi ci prova fallisce."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import accesso, rete
from app.archivio import ArchivioFile

PASSWORD = {"admin": "prova-admin-1234", "guest": "prova-guest-1234"}
HASH = {utente: accesso.cifra(p) for utente, p in PASSWORD.items()}
CHIAVI = (
    "OPENROUTER_API_KEY NEBIUS_API_KEY COMPANIES_HOUSE_API_KEY GOOGLE_MAPS_API_KEY HVD_TOKEN EXA_API_KEY "
    "BLOB_READ_WRITE_TOKEN VERCEL_ENV"
)


@pytest.fixture(autouse=True)
def ambiente(monkeypatch: pytest.MonkeyPatch) -> None:
    for chiave in CHIAVI.split():
        monkeypatch.delenv(chiave, raising=False)
    monkeypatch.setenv("SCOUT_ADMIN_HASH", HASH["admin"])
    monkeypatch.setenv("SCOUT_GUEST_HASH", HASH["guest"])
    monkeypatch.setenv("SCOUT_SEGRETO", "s" * 40)

    def vietato(*_a: object, **_k: object) -> None:
        raise AssertionError("Le prove non escono in rete")

    def subito(_secondi: float) -> None:
        return None

    monkeypatch.setattr(rete.httpx, "request", vietato)
    monkeypatch.setattr(rete.socket, "getaddrinfo", vietato)
    monkeypatch.setattr(rete.time, "sleep", subito)
    monkeypatch.setattr(rete, "_cache", {})
    monkeypatch.setattr(rete, "_prossimo", {})


@pytest.fixture
def deposito(tmp_path: Path) -> ArchivioFile:
    return ArchivioFile(tmp_path / "stato")
