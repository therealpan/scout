# pyright: strict
"""Chiavi personali: cifrate, mai visibili, mai usate da altri."""

import logging
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from fastapi.testclient import TestClient
from test_accesso import cerca, cliente, entra, impresa

from app import cassaforte, mazzo, modello_ai, personali, rete, ricerca, territorio, web
from app.archivio import ArchivioFile, aggiorna
from app.fonti_base import Ricerca
from app.mazzo import Mazzo
from app.modelli import Criteri, Impostazioni

__all__ = ["cliente"]
MIA = "chiave-personale-di-prova-WXYZ"
COMUNE = "chiave-comune-di-prova-ABCD"


def rispondi(monkeypatch: pytest.MonkeyPatch, stato: int, corpo: object) -> list[dict[str, str]]:
    viste: list[dict[str, str]] = []

    def finta(*_a: object, headers: dict[str, str], **_k: object) -> httpx.Response:
        viste.append(headers)
        return httpx.Response(stato, json=corpo)

    monkeypatch.setattr(rete.httpx, "request", finta)
    return viste


def salva(c: TestClient, servizio: str = "google", valore: str = MIA) -> httpx.Response:
    return c.put(f"/scout/api/personali/chiavi/{servizio}", json={"valore": valore})


def test_cassaforte_apre_solo_al_suo_posto(monkeypatch: pytest.MonkeyPatch) -> None:
    for valore in ("x", "a" * 32, "b" * 4000):
        assert cassaforte.apri(cassaforte.chiudi(valore, "p"), "p") == valore
    chiusa = cassaforte.chiudi(MIA, "admin/google")
    assert chiusa != cassaforte.chiudi(MIA, "admin/google")
    alterata = chiusa[:30] + ("A" if chiusa[30] != "A" else "B") + chiusa[31:]
    assert (
        cassaforte.apri(chiusa, "guest/google") == cassaforte.apri(alterata, "admin/google") == ""
    )
    assert cassaforte.apri("non base64", "p") == cassaforte.apri("", "p") == ""
    monkeypatch.setenv("SCOUT_SEGRETO", "altro" * 10)
    assert cassaforte.apri(chiusa, "admin/google") == ""


def test_chiave_salvata_non_si_rilegge(
    cliente: TestClient,
    deposito: ArchivioFile,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    viste = rispondi(monkeypatch, 200, {"places": []})
    entra(cliente, "admin")
    r = salva(cliente)
    assert r.json()["esito"] == "valida"
    assert viste[0]["X-Goog-Api-Key"] == MIA and viste[0]["X-Goog-FieldMask"] == "places.id"
    letta = cliente.get("/scout/api/personali")
    sistema = cliente.get("/scout/api/impostazioni")
    google = next(c for c in letta.json()["chiavi"] if c["codice"] == "google")
    assert google["finale"] == "WXYZ"
    salvato = "".join(f.read_text() for f in deposito.cartella.iterdir())
    for testo in (r.text, letta.text, sistema.text, salvato, caplog.text):
        assert MIA not in testo
    assert MIA not in repr(personali.mazzo_di(deposito, "admin", Impostazioni()))


def test_ognuno_vede_solo_le_proprie(
    cliente: TestClient, deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    rispondi(monkeypatch, 200, {})
    entra(cliente, "admin")
    salva(cliente)
    entra(cliente, "guest")
    assert all(not c["finale"] for c in cliente.get("/scout/api/personali").json()["chiavi"])
    r = cliente.request("DELETE", "/scout/api/personali/chiavi/google", json={})
    assert r.status_code == 403
    assert personali.mazzo_di(deposito, "admin", Impostazioni()).personali == {"google": MIA}
    assert personali.mazzo_di(deposito, "guest", Impostazioni()).personali == {}


def test_senza_accesso_niente_chiavi(cliente: TestClient) -> None:
    assert cliente.get("/scout/api/personali").status_code == 401
    assert salva(cliente).status_code == 401


@pytest.mark.parametrize("valore", ["corta", "con spazio dentro la chiave", "a" * 20 + "\r\nX: y"])
def test_chiave_malformata_rifiutata(cliente: TestClient, valore: str) -> None:
    entra(cliente, "admin")
    r = salva(cliente, valore=valore)
    assert r.status_code == 422 and valore not in r.text


def test_servizio_sconosciuto_e_email_malformata(cliente: TestClient) -> None:
    entra(cliente, "admin")
    assert salva(cliente, "altro").status_code == 404
    for email in ("a@b.it\r\nX: y", "senza-chiocciola", "a@b", "josé@example.org"):
        r = cliente.put("/scout/api/personali", json={"email": email, "modello": ""})
        assert r.status_code == 422


def test_elimina_e_torna_alla_comune(
    cliente: TestClient, deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", COMUNE)
    rispondi(monkeypatch, 200, {})
    entra(cliente, "admin")
    salva(cliente)
    with mazzo.usa(personali.mazzo_di(deposito, "admin", Impostazioni())):
        assert (mazzo.chiave("google"), mazzo.proprietario("google")) == (MIA, "admin")
    cliente.request("DELETE", "/scout/api/personali/chiavi/google", json={})
    with mazzo.usa(personali.mazzo_di(deposito, "admin", Impostazioni())):
        assert (mazzo.chiave("google"), mazzo.proprietario("google")) == (COMUNE, "comune")


def test_guest_usa_le_comuni_solo_se_consentito(
    deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", COMUNE)
    for consentito in (True, False):
        imp = Impostazioni(guest_chiavi_comuni=consentito)
        assert bool(personali.mazzo_di(deposito, "guest", imp).comuni) is consentito
        assert personali.mazzo_di(deposito, "admin", imp).comuni


def test_modello_fuori_elenco_solo_con_la_propria_chiave(
    cliente: TestClient, deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", COMUNE)
    rispondi(monkeypatch, 200, {})
    caro = {"email": "", "modello": "caro/modello"}
    ammesso = caro | {"modello": modello_ai.MODELLI[-1]}
    entra(cliente, "guest")
    assert cliente.put("/scout/api/personali", json=caro).status_code == 422
    assert cliente.put("/scout/api/personali", json=ammesso).json()["modello"] == ammesso["modello"]
    assert personali.mazzo_di(deposito, "guest", Impostazioni()).modello == ammesso["modello"]


def test_il_guest_condiviso_non_salva_e_non_mostra_chiavi_ne_email(
    cliente: TestClient, deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    rispondi(monkeypatch, 200, {})
    # Dati lasciati da un ospite prima della regola: restano cifrati e nessuno li vede più.
    personali.salva_chiave(deposito, "guest", "google", MIA)
    personali.salva_profilo(deposito, "admin", personali.Profilo(email="io@esempio.it"))
    aggiorna(deposito, "personale-guest.json", lambda d: d.update(email="a@b.it"))
    entra(cliente, "guest")
    assert salva(cliente).status_code == 403
    r = cliente.request("DELETE", "/scout/api/personali/chiavi/google", json={})
    assert r.status_code == 403
    cliente.put("/scout/api/personali", json={"email": "altro@esempio.it", "modello": ""})
    scheda = cliente.get("/scout/api/personali").json()
    assert scheda["condiviso"] is True and scheda["email"] == ""
    assert all(not c["finale"] and not c["illeggibile"] for c in scheda["chiavi"])
    assert personali.mazzo_di(deposito, "guest", Impostazioni()).personali == {}
    assert deposito.leggi("personale-guest.json")[0].get("email") == "a@b.it"


def test_senza_mazzo_nessuna_chiave_nemmeno_nei_fili(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", COMUNE)
    assert mazzo.chiave("google") == ""
    with mazzo.usa(Mazzo("admin", personali={"google": MIA})), ThreadPoolExecutor(2) as gruppo:
        assert list(gruppo.map(mazzo.nel_filo(mazzo.chiave), ["google"] * 4)) == [MIA] * 4
        assert gruppo.submit(mazzo.chiave, "google").result() == ""


def test_chat_usa_chiave_modello_ed_email_di_chi_scrive(
    cliente: TestClient, deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    visti: list[tuple[str, str, str]] = []

    def finta(r: Ricerca, *_a: object) -> ricerca.Risultato:
        visti.append((mazzo.chiave("google"), r.imp.modello, rete.firma_agente()))
        return ricerca.Risultato([impresa()], [], [])

    monkeypatch.setattr(web.ricerca, "cerca", finta)
    personali.salva_chiave(deposito, "admin", "google", MIA)
    personali.salva_profilo(
        deposito, "admin", personali.Profilo(email="ufficio@example.com", modello="un/modello")
    )
    entra(cliente, "admin")
    assert cerca(cliente) == 200
    entra(cliente, "guest")
    assert cerca(cliente) == 200
    # Due ricerche uguali: quella fatta con la chiave dell'amministratore non passa al guest.
    assert len(visti) == 2
    assert visti[0][:2] == (MIA, "un/modello") and "ufficio@example.com" in visti[0][2]
    assert visti[1] == ("", Impostazioni().modello, rete.AGENTE)


def test_google_personale_non_consuma_la_quota_comune(
    deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    rispondi(monkeypatch, 200, {"places": []})
    r = Ricerca(Criteri(paese="AT", prodotto="gelaterie"), Impostazioni())
    with mazzo.usa(Mazzo("guest", personali={"google": MIA})):
        territorio.cerca_google(r, deposito)
        assert territorio.uso_google(deposito) == 1
    assert territorio.uso_google(deposito) == 0


@pytest.mark.parametrize(
    ("stato", "corpo", "esito", "parola"),
    [
        (
            403,
            {"error": {"details": [{"reason": "BILLING_DISABLED"}]}},
            "da_sistemare",
            "fatturazione",
        ),
        (403, {"error": {"details": [{"reason": "SERVICE_DISABLED"}]}}, "da_sistemare", "attivata"),
        (401, {}, "rifiutata", "401"),
        (
            400,
            {"error": {"details": [{"reason": "API_KEY_INVALID"}]}},
            "rifiutata",
            "non riconosce",
        ),
        (503, {}, "non_provata", "confermata"),
        (302, {}, "non_provata", "confermata"),
    ],
)
def test_prova_spiega_il_rifiuto(
    monkeypatch: pytest.MonkeyPatch, stato: int, corpo: object, esito: str, parola: str
) -> None:
    rispondi(monkeypatch, stato, corpo)
    trovato, frase = personali.prova_chiave("google", MIA)
    assert trovato == esito and parola in frase and MIA not in frase


def test_exa_e_infocamere_non_si_provano() -> None:
    for servizio in ("exa", "infocamere"):
        assert personali.prova_chiave(servizio, MIA)[0] == "non_provata"


def test_memoria_di_rete_distinta_per_chiave(monkeypatch: pytest.MonkeyPatch) -> None:
    viste = rispondi(monkeypatch, 200, {})
    for valore in ("a", "b", "a"):
        rete.chiedi_json(rete.Richiesta("https://x.example/", intestazioni={"k": valore}), 1)
    assert [v["k"] for v in viste] == ["a", "b"]


def test_account_cambiato_in_un_altra_scheda(
    cliente: TestClient, deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    rispondi(monkeypatch, 200, {})
    entra(cliente, "guest")
    r = cliente.put(
        "/scout/api/personali/chiavi/google",
        json={"valore": MIA},
        headers={"X-Scout-Utente": "admin"},
    )
    assert r.status_code == 401
    assert personali.mazzo_di(deposito, "guest", Impostazioni()).personali == {}


def test_un_refuso_non_cancella_la_chiave_buona(
    cliente: TestClient, deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    rispondi(monkeypatch, 200, {})
    entra(cliente, "admin")
    salva(cliente)
    rispondi(monkeypatch, 401, {})
    r = salva(cliente, valore="chiave-con-un-refuso-0000")
    assert r.json()["esito"] == "rifiutata" and "non l'ho salvata" in r.json()["messaggio"]
    assert personali.mazzo_di(deposito, "admin", Impostazioni()).personali == {"google": MIA}


def test_pagina_vecchia_non_riattiva_le_chiavi_comuni(cliente: TestClient) -> None:
    entra(cliente, "admin")
    valori = Impostazioni(guest_chiavi_comuni=False).model_dump()
    cliente.put("/scout/api/impostazioni", json=valori)
    del valori["guest_chiavi_comuni"]
    r = cliente.put("/scout/api/impostazioni", json=valori | {"cache_ore": 5})
    assert (r.json()["valori"]["guest_chiavi_comuni"], r.json()["valori"]["cache_ore"]) == (
        False,
        5,
    )


def test_conteggio_google_per_chiave(
    cliente: TestClient, deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La stessa chiave, comune o personale, consuma un solo tetto. Senza chiave nessun conteggio."""
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", COMUNE)
    rispondi(monkeypatch, 200, {"places": []})
    r = Ricerca(Criteri(paese="AT", prodotto="gelaterie"), Impostazioni())
    with mazzo.usa(Mazzo("admin", personali={"google": COMUNE})):
        territorio.cerca_google(r, deposito)
    assert territorio.uso_google(deposito) == 1
    entra(cliente, "guest")
    assert cliente.get("/scout/api/personali").json()["google_usate"] == 1
    web.aggiorna(deposito, "impostazioni.json", lambda d: d.update(guest_chiavi_comuni=False))
    assert cliente.get("/scout/api/personali").json()["google_usate"] is None
