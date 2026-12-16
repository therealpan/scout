"""Catalogo inglese completo e risposte nella lingua scelta."""

import ast
import re
from pathlib import Path

from app import lingua
from app.dialogo import Messaggio, rispondi
from app.lingua import INGLESE
from app.modelli import Impostazioni

APP = Path(__file__).parent.parent / "app"
SEGNAPOSTI = re.compile(r"(?<!\{)\{(\w+)[^{}]*\}(?!\})")


def chiavi_nel_codice() -> set[str]:
    """I testi passati a t() o segnati con da_tradurre(), e i messaggi dei rifiuti."""
    trovate: set[str] = set()
    for file in APP.glob("*.py"):
        for nodo in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            if not isinstance(nodo, ast.Call):
                continue
            nome = ast.unparse(nodo.func)
            indice = {"t": 0, "da_tradurre": 0, "Rifiutato": 1}.get(nome)
            if indice is None or len(nodo.args) <= indice:
                continue
            arg = nodo.args[indice]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                trovate.add(arg.value)
    return trovate


def test_ogni_testo_ha_la_traduzione() -> None:
    mancanti = sorted(chiavi_nel_codice() - INGLESE.keys())
    assert not mancanti, mancanti


def test_nessuna_traduzione_orfana() -> None:
    assert not sorted(INGLESE.keys() - chiavi_nel_codice())


def test_stessi_segnaposti() -> None:
    diversi = [
        k for k, v in INGLESE.items() if set(SEGNAPOSTI.findall(k)) != set(SEGNAPOSTI.findall(v))
    ]
    assert not diversi, diversi


def _chiedi(testo: str, **altro: object) -> object:
    imp = Impostazioni(modello_attivo=False)
    with lingua.usa("en"):
        return rispondi(Messaggio(testo=testo, **altro), imp)  # type: ignore[arg-type]


def test_saluto_in_inglese() -> None:
    r = _chiedi("hello")
    assert r.testo.startswith("Tell me who you are looking for")  # type: ignore[attr-defined]
    assert "Coffee importers in the United Kingdom" in r.suggerimenti  # type: ignore[attr-defined]


def test_ricerca_scritta_in_inglese() -> None:
    r = _chiedi("Coffee importers in the United Kingdom")
    assert r.azione == "cerca"  # type: ignore[attr-defined]
    c = r.criteri  # type: ignore[attr-defined]
    assert (c.prodotto, c.paese, c.ruolo) == ("caffè", "GB", "buyer")
    assert r.testo.startswith("Searching for potential customers for coffee, United Kingdom")  # type: ignore[attr-defined]


def test_domanda_in_inglese_con_suggerimenti_inglesi() -> None:
    r = _chiedi("wine")
    assert r.testo == "In which country are you looking?"  # type: ignore[attr-defined]
    assert "United Kingdom" in r.suggerimenti  # type: ignore[attr-defined]


def test_italiano_resta_com_era() -> None:
    imp = Impostazioni(modello_attivo=False)
    r = rispondi(Messaggio(testo="Importatori di caffè nel Regno Unito"), imp)
    assert r.testo.startswith("Cerco potenziali clienti per caffè, Regno Unito")


def test_comandi_in_inglese_sulla_lista() -> None:
    assert _chiedi("export to excel", imprese=3).formato == "xlsx"  # type: ignore[attr-defined]
    assert _chiedi("undo", imprese=3).azione == "annulla"  # type: ignore[attr-defined]
    assert _chiedi("verify them", imprese=3).azione == "verifica"  # type: ignore[attr-defined]
    r = _chiedi("only companies with a website", imprese=3)
    assert (r.azione, r.criteri.con_sito) == ("filtra", True)  # type: ignore[attr-defined]


def test_periodo_e_limite_in_inglese() -> None:
    from app.interprete import leggi

    with lingua.usa("en"):
        campi = leggi("first 20 coffee importers in the UK, March 2025").campi
    assert campi["limite"] == 20
    assert (campi["da_mese"], campi["a_mese"]) == (202503, 202503)


def test_paese_scritto_in_inglese() -> None:
    from app.prodotti import nome_paese, trova_paesi

    assert trova_paesi("wine distributors in the netherlands") == ["NL"]
    with lingua.usa("en"):
        assert nome_paese("DE") == "Germany"
    assert nome_paese("DE") == "Germania"
