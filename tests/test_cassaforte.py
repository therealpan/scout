# pyright: strict
"""Passaggio delle chiavi salvate dal primo formato ad AES-GCM."""

import pytest
from test_accesso import cliente
from test_personali import MIA

from app import cassaforte, personali
from app.archivio import ArchivioFile, ArchivioNonDisponibile, Conflitto
from app.json_sicuro import Json
from app.modelli import Impostazioni

__all__ = ["cliente"]
SEGRETO = "segreto-fisso-per-il-formato-precedente"
# Prodotta dalla prima versione di cassaforte.py con SEGRETO, posto «admin/google», valore MIA.
PRIMA = "obx+Xf/cCRrEM1Q01PKLVd8YH1g41DOYoxhuSNgqNj+hhN8ba+Vgnc12oyCvHqKGMJsnLcNEyl3JJ4jJwvXVlEvsioAX7gcuLM/XZWu7"


@pytest.fixture
def vecchio(deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch) -> ArchivioFile:
    monkeypatch.setenv("SCOUT_SEGRETO", SEGRETO)
    dato: Json = {"email": "a@example.com", "chiavi": {"google": PRIMA, "exa": PRIMA}}
    deposito.scrivi("personale-admin.json", dato, "")
    return deposito


def salvate(deposito: ArchivioFile) -> dict[str, str]:
    chiavi = deposito.leggi("personale-admin.json")[0]["chiavi"]
    assert isinstance(chiavi, dict)
    return {str(k): str(v) for k, v in chiavi.items()}


def test_ricifra_al_primo_uso_e_una_volta_sola(vecchio: ArchivioFile) -> None:
    for _ in range(2):
        m = personali.mazzo_di(vecchio, "admin", Impostazioni())
        assert (m.personali, m.email) == ({"google": MIA}, "a@example.com")
        nuove = salvate(vecchio)
        assert nuove["google"].startswith(cassaforte.FORMATO)
        assert cassaforte.apri(nuove["google"], "admin/google") == MIA
        # Cifrata per un altro servizio: non si apre, quindi non si tocca.
        assert nuove["exa"] == PRIMA
    prima = salvate(vecchio)
    personali.mazzo_di(vecchio, "admin", Impostazioni())
    assert salvate(vecchio) == prima


@pytest.mark.parametrize("guasto", [ArchivioNonDisponibile("fermo"), OSError("disco pieno")])
def test_archivio_fermo_non_toglie_la_chiave(
    vecchio: ArchivioFile, monkeypatch: pytest.MonkeyPatch, guasto: Exception
) -> None:
    def ferma(*_a: object) -> None:
        raise guasto

    monkeypatch.setattr(vecchio, "scrivi", ferma)
    assert personali.mazzo_di(vecchio, "admin", Impostazioni()).personali == {"google": MIA}
    assert salvate(vecchio)["google"] == PRIMA


def test_chiave_sostituita_nel_frattempo_resta(
    vecchio: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    scrivi, nuova = vecchio.scrivi, cassaforte.chiudi("sostituita-intanto", "admin/google")
    volte: list[int] = []

    def contesa(nome: str, dato: Json, versione: str) -> None:
        volte.append(1)
        if len(volte) == 1:
            scrivi(nome, {"chiavi": {"google": nuova}}, versione)
            raise Conflitto
        scrivi(nome, dato, versione)

    monkeypatch.setattr(vecchio, "scrivi", contesa)
    personali.mazzo_di(vecchio, "admin", Impostazioni())
    assert salvate(vecchio) == {"google": nuova}


def test_testo_nuovo_troncato_o_spostato_non_si_apre() -> None:
    chiusa = cassaforte.chiudi(MIA, "admin/google")
    assert cassaforte.apri(chiusa, "guest/google") == ""
    for rotta in (cassaforte.FORMATO, chiusa[:15], chiusa[:-4], chiusa.removeprefix("v2:")):
        assert cassaforte.apri(rotta, "admin/google") == ""
