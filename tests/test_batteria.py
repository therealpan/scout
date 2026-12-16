# pyright: strict
"""Frasi di prova con le risposte registrate del modello (GPT-6 Luna, 14/12/2026)."""

import re
from pathlib import Path

import pytest
from pydantic import BaseModel, TypeAdapter

from app import dialogo, modello_ai
from app.modelli import Criteri, Impostazioni
from app.prodotti import piano


class Caso(BaseModel):
    frasi: list[str]
    attesi: dict[str, str]
    risposte: list[dict[str, object]]


CASI = TypeAdapter(list[Caso]).validate_json((Path(__file__).parent / "batteria.json").read_bytes())


@pytest.mark.parametrize("caso", CASI, ids=[" / ".join(c.frasi)[:70] for c in CASI])
def test_batteria(caso: Caso, monkeypatch: pytest.MonkeyPatch) -> None:
    risposte = iter(caso.risposte)

    def registrata(*_: object) -> dict[str, object]:
        return dict(next(risposte))

    monkeypatch.setattr(dialogo.modello_ai, "interpreta", registrata)
    criteri, sospeso, imprese = Criteri(), None, 0
    r = None
    for frase in caso.frasi:
        m = dialogo.Messaggio(testo=frase, criteri=criteri, sospeso=sospeso, imprese=imprese)
        r = dialogo.rispondi(m, Impostazioni())
        sospeso = r.criteri if r.in_sospeso else None
        if r.azione == "cerca":
            criteri, imprese = r.criteri, 10
    assert r
    finali = {**r.criteri.model_dump(), "azione": r.azione, "testo": r.testo}
    for campo, atteso in caso.attesi.items():
        assert re.search(atteso, piano(str(finali[campo]))), (campo, finali[campo])


REVISIONE: list[tuple[str, dict[str, object], Criteri, dict[str, object]]] = [
    # Codici, filtri e limite restano quando si deve scegliere il paese.
    ("Importatori HS 220421 in Francia e Germania con sito, prime 20", {"paese": "FR", "altri_paesi": ["DE"], "ruolo": "buyer", "prodotto": "vino"}, Criteri(), {"hs": "220421", "con_sito": True, "limite": 20, "paese": ""}),
    # Il codice scritto dall'utente segue la ricerca in un altro paese.
    ("e in Canada?", {"paese": "CA", "ruolo": "buyer", "prodotto": "caffè", "luogo": ""}, Criteri(paese="GB", ruolo="buyer", hs="090111"), {"paese": "CA", "hs": "090111"}),
    # Un prodotto riscritto dal modello non è un prodotto nuovo.
    ("a Berlino", {"paese": "DE", "ruolo": "buyer", "prodotto": "sedie per ufficio", "luogo": "Berlino"}, Criteri(paese="DE", ruolo="buyer", prodotto="sedie da ufficio", termine="stuhl", con_sito=True), {"prodotto": "sedie da ufficio", "termine": "stuhl", "con_sito": True, "luogo": "Berlino"}),
    # Senza ruolo il settore non si fissa.
    ("pasta in Repubblica Ceca", {"paese": "CZ", "prodotto": "pasta", "termine": "těstoviny", "nace": "46.38", "luogo": ""}, Criteri(), {"nace": "", "osm": "", "ruolo": ""}),
    ("cioccolato in Repubblica Ceca", {"paese": "CZ", "prodotto": "cioccolato", "termine": "čokoláda", "luogo": ""}, Criteri(), {"nace": "", "osm": "", "ruolo": ""}),
    # Un luogo scartato non cancella la città letta nella frase; una regione non è il paese vicino.
    ("Distributori di vino a Lione", {"paese": "FR", "ruolo": "buyer", "prodotto": "vino"}, Criteri(), {"luogo": "Lione"}),
    ("Distributori di vino in Irlanda del Nord", {"paese": "GB", "ruolo": "buyer", "prodotto": "vino", "luogo": "Irlanda del Nord"}, Criteri(), {"paese": "GB", "luogo": "Irlanda del Nord"}),
]  # fmt: skip


@pytest.mark.parametrize(("frase", "proposta", "base", "attesi"), REVISIONE)
def test_casi_della_revisione_del_modello(
    frase: str,
    proposta: dict[str, object],
    base: Criteri,
    attesi: dict[str, object],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def finto(*_: object) -> dict[str, object]:
        return dict(proposta)

    monkeypatch.setattr(dialogo.modello_ai, "interpreta", finto)
    m = dialogo.Messaggio(testo=frase, criteri=base, imprese=10 if base.paese else 0)
    r = dialogo.rispondi(m, Impostazioni())
    assert attesi.items() <= r.criteri.model_dump().items()


@pytest.mark.parametrize(("risposta", "campo"), [("46.69", "nace"), ("drone", "termine")])
def test_la_risposta_dell_utente_prevale(
    risposta: str, campo: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def finto(*_: object) -> dict[str, object]:
        return {
            "paese": "FR",
            "ruolo": "buyer",
            "prodotto": "droni",
            "nace": "46.52",
            "termine": "aero",
        }

    monkeypatch.setattr(dialogo.modello_ai, "interpreta", finto)
    sospeso = Criteri(paese="FR", ruolo="buyer", prodotto="droni")
    r = dialogo.rispondi(dialogo.Messaggio(testo=risposta, sospeso=sospeso), Impostazioni())
    assert (r.azione, getattr(r.criteri, campo)) == ("cerca", risposta)
    assert r.criteri.nace != "46.52"


def test_risposta_del_modello_incoerente() -> None:
    valida = modello_ai._valida  # pyright: ignore[reportPrivateUsage]
    assert "altri_paesi" not in valida({"paese": "XX", "prodotto": "XX", "altri_paesi": "FR"})
    assert valida({"luogo": "Lione, Francia"}) == {"luogo": "Lione"}
    assert valida({"luogo": ""}) == {"luogo": ""}
