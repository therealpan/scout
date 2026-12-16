# pyright: strict
"""Account, sessioni, limiti del guest, protezione delle richieste."""

from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
from conftest import PASSWORD
from fastapi.testclient import TestClient

from app import accesso, dipendenze, modello_ai, ricerca, web
from app.accesso import Rifiutato
from app.archivio import ArchivioFile
from app.fonti_base import Ricerca
from app.modelli import Evidenza, Impostazioni, Impresa

BASE = "https://lab.pallanca.net"
STESSA = {"origin": BASE}


def impresa(nome: str = "Prova Ltd", **altro: object) -> Impresa:
    evidenza = Evidenza(titolo="HMRC UK Trade Info", url="https://www.uktradeinfo.com/", nota="")
    return Impresa.model_validate({"nome": nome, "paese": "GB", "evidenze": [evidenza]} | altro)


@pytest.fixture
def cliente(deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    web.app.dependency_overrides[dipendenze.archivio] = lambda: deposito

    def finta(_r: Ricerca, *_a: object) -> ricerca.Risultato:
        return ricerca.Risultato([impresa()], [("HMRC UK Trade Info", "1 società.")], [])

    monkeypatch.setattr(web.ricerca, "cerca", finta)
    return TestClient(web.app, base_url=BASE, headers=STESSA)


def entra(c: TestClient, utente: str) -> None:
    r = c.post("/scout/api/accesso", json={"utente": utente, "password": PASSWORD[utente]})
    assert r.status_code == 200, r.text


def cerca(c: TestClient, prodotto: str = "caffè") -> int:
    r = c.post("/scout/api/chat", json={"testo": f"Importatori di {prodotto} nel Regno Unito"})
    return r.status_code


def test_senza_accesso_nessuna_funzione(cliente: TestClient) -> None:
    assert cliente.get("/scout/api/stato").status_code == 401
    assert cerca(cliente) == 401
    assert cliente.get("/scout/api/impostazioni").status_code == 401


def test_biscotto_protetto(cliente: TestClient) -> None:
    r = cliente.post("/scout/api/accesso", json={"utente": "admin", "password": PASSWORD["admin"]})
    biscotto = r.headers["set-cookie"].lower()
    assert all(x in biscotto for x in ("httponly", "secure", "samesite=strict", "path=/scout"))
    assert r.headers["cache-control"] == "no-store"


def test_guest_tre_ricerche_poi_stop(cliente: TestClient) -> None:
    entra(cliente, "guest")
    assert [cerca(cliente) for _ in range(4)] == [200, 200, 200, 429]
    assert cliente.get("/scout/api/stato").json()["rimaste"] == 0


def test_uscire_e_rientrare_non_azzera_il_limite(cliente: TestClient) -> None:
    entra(cliente, "guest")
    for _ in range(3):
        cerca(cliente)
    cliente.post("/scout/api/uscita")
    entra(cliente, "guest")
    assert cerca(cliente) == 429


def test_admin_senza_limite(cliente: TestClient) -> None:
    entra(cliente, "admin")
    assert {cerca(cliente) for _ in range(6)} == {200}


def test_limite_guest_regge_richieste_parallele(deposito: ArchivioFile) -> None:
    imp = Impostazioni()

    def prova(_n: int) -> bool:
        try:
            accesso.consuma_guest(deposito, imp, "ricerche")
        except Rifiutato:
            return False
        return True

    with ThreadPoolExecutor(8) as gruppo:
        assert sum(gruppo.map(prova, range(8))) == 3


def test_admin_cambia_limite_e_azzera(cliente: TestClient) -> None:
    entra(cliente, "admin")
    valori = cliente.get("/scout/api/impostazioni").json()["valori"] | {"guest_limite": 1}
    assert cliente.put("/scout/api/impostazioni", json=valori).status_code == 200
    entra(cliente, "guest")
    assert [cerca(cliente), cerca(cliente)] == [200, 429]
    entra(cliente, "admin")
    assert cliente.post("/scout/api/guest/azzera", json={}).status_code == 200
    entra(cliente, "guest")
    assert cerca(cliente) == 200


def test_guest_non_vede_ne_cambia_le_impostazioni(cliente: TestClient) -> None:
    entra(cliente, "guest")
    assert cliente.get("/scout/api/impostazioni").status_code == 403
    nuove = Impostazioni(guest_limite=999).model_dump()
    assert cliente.put("/scout/api/impostazioni", json=nuove).status_code == 403
    assert cliente.post("/scout/api/guest/azzera", json={}).status_code == 403


def test_impostazioni_non_mostrano_le_chiavi(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "segretissima")
    entra(cliente, "admin")
    r = cliente.get("/scout/api/impostazioni")
    assert "segretissima" not in r.text
    assert r.json()["chiavi"]["OpenRouter"] is True


def test_impostazioni_fuori_limite_rifiutate(cliente: TestClient) -> None:
    entra(cliente, "admin")
    valori = Impostazioni().model_dump() | {"pausa_dominio": 0}
    assert cliente.put("/scout/api/impostazioni", json=valori).status_code == 422


def test_account_guest_disattivato(cliente: TestClient, deposito: ArchivioFile) -> None:
    deposito.scrivi("impostazioni.json", Impostazioni(guest_attivo=False).model_dump(), "")
    r = cliente.post("/scout/api/accesso", json={"utente": "guest", "password": PASSWORD["guest"]})
    assert r.status_code == 403


def test_tentativi_di_accesso_limitati(cliente: TestClient) -> None:
    sbagliata = {"utente": "admin", "password": "no"}
    esiti = [cliente.post("/scout/api/accesso", json=sbagliata).status_code for _ in range(6)]
    assert esiti == [401] * 5 + [429]
    giusta = {"utente": "admin", "password": PASSWORD["admin"]}
    assert cliente.post("/scout/api/accesso", json=giusta).status_code == 429


@pytest.mark.parametrize(
    "intestazioni",
    [
        {"origin": "https://altro.example"},
        {"origin": ""},
        STESSA | {"sec-fetch-site": "cross-site"},
    ],
)
def test_origine_estranea_rifiutata(cliente: TestClient, intestazioni: dict[str, str]) -> None:
    entra(cliente, "admin")
    r = cliente.post("/scout/api/chat", json={"testo": "ciao"}, headers=intestazioni)
    assert r.status_code == 403


def test_host_estraneo_rifiutato(cliente: TestClient) -> None:
    assert cliente.get("/scout/api/stato", headers={"host": "altro.example"}).status_code == 421


def test_sessione_manomessa_o_scaduta(monkeypatch: pytest.MonkeyPatch) -> None:
    gettone = accesso.crea_sessione("guest", 1)
    assert accesso.leggi_sessione(gettone) == "guest"
    assert accesso.leggi_sessione("x" + gettone) is None
    assert accesso.leggi_sessione(accesso.crea_sessione("admin", -1)) is None
    monkeypatch.setenv("SCOUT_GUEST_HASH", accesso.cifra("nuova"))
    assert accesso.leggi_sessione(gettone) is None


def test_senza_configurazione_resta_chiuso(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SCOUT_SEGRETO")
    r = cliente.post("/scout/api/accesso", json={"utente": "admin", "password": PASSWORD["admin"]})
    assert r.status_code == 503
    assert "configurato" in r.json()["errore"]


def test_sito_scritto_dal_client_non_viene_aperto(cliente: TestClient) -> None:
    entra(cliente, "admin")
    finta = impresa(sito="http://169.254.169.254/", firma="falsa").model_dump()
    assert cliente.post("/scout/api/verifica", json={"imprese": [finta]}).status_code == 409
    vera = accesso.firma_impresa(impresa(sito="https://prova.example/")).model_dump()
    cambiata = vera | {"sito": "http://127.0.0.1/"}
    assert cliente.post("/scout/api/verifica", json={"imprese": [cambiata]}).status_code == 409


def test_esportazione_solo_nei_formati_attivi(cliente: TestClient, deposito: ArchivioFile) -> None:
    deposito.scrivi("impostazioni.json", Impostazioni(formati=["csv"]).model_dump(), "")
    entra(cliente, "admin")
    riga = accesso.firma_impresa(impresa()).model_dump()
    corpo = {"criteri": {}, "imprese": [riga]}
    assert cliente.post("/scout/api/esporta", json=corpo | {"formato": "pdf"}).status_code == 403
    r = cliente.post("/scout/api/esporta", json=corpo | {"formato": "csv"})
    assert r.status_code == 200
    assert "attachment" in r.headers["content-disposition"]


def test_salute_scrive_una_volta_all_ora(cliente: TestClient, deposito: ArchivioFile) -> None:
    assert cliente.get("/scout/api/salute").json() == {
        "archivio": True,
        "account": True,
        "modello": False,
    }
    _, prima = deposito.leggi("salute.json")
    cliente.get("/scout/api/salute")
    assert prima and deposito.leggi("salute.json")[1] == prima


def test_accesso_guest_non_azzera_i_tentativi_su_admin(cliente: TestClient) -> None:
    sbagliata = {"utente": "admin", "password": "no"}
    for _ in range(4):
        cliente.post("/scout/api/accesso", json=sbagliata)
    entra(cliente, "guest")
    esiti = [cliente.post("/scout/api/accesso", json=sbagliata).status_code for _ in range(2)]
    assert esiti == [401, 429]


@pytest.mark.parametrize(
    "modifica", [{"stato": "verificata"}, {"motivo": "x"}, {"evidenze": []}, {"solo_google": True}]
)
def test_riga_alterata_non_si_esporta(cliente: TestClient, modifica: dict[str, object]) -> None:
    entra(cliente, "admin")
    riga = accesso.firma_impresa(impresa()).model_dump() | modifica
    corpo = {"criteri": {}, "imprese": [riga], "formato": "csv"}
    assert cliente.post("/scout/api/esporta", json=corpo).status_code == 409


def test_disattivare_il_guest_chiude_le_sessioni_aperte(
    cliente: TestClient, deposito: ArchivioFile
) -> None:
    entra(cliente, "guest")
    deposito.scrivi("impostazioni.json", Impostazioni(guest_attivo=False).model_dump(), "")
    assert cliente.get("/scout/api/stato").status_code == 401


def test_file_oltre_il_limite_spiegato(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def enorme(*_a: object) -> bytes:
        return b"x" * (web.PESO_RICHIESTA + 1)

    monkeypatch.setattr(web.esporta, "crea", enorme)
    entra(cliente, "admin")
    riga = accesso.firma_impresa(impresa()).model_dump()
    corpo = {"criteri": {}, "imprese": [riga], "formato": "csv"}
    r = cliente.post("/scout/api/esporta", json=corpo)
    assert r.status_code == 413 and "filtro" in r.json()["errore"]


def test_salute_non_chiama_mai_il_modello(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    indirizzi: list[str] = []

    def finto_get(url: str, **_: object) -> httpx.Response:
        indirizzi.append(url)
        dato = {"data": {"endpoints": [{"name": "uno"}]}} if url.endswith("/endpoints") else {}
        return httpx.Response(200, json=dato, request=httpx.Request("GET", url))

    def a_pagamento(*_: object, **__: object) -> object:
        raise AssertionError("il controllo di salute non deve chiamare il modello")

    monkeypatch.setenv("OPENROUTER_API_KEY", "prova")
    monkeypatch.setattr(modello_ai.httpx, "get", finto_get)
    monkeypatch.setattr(modello_ai.httpx, "post", a_pagamento)
    with ThreadPoolExecutor(8) as gruppo:
        list(gruppo.map(lambda _: cliente.get("/scout/api/salute"), range(8)))
    assert cliente.get("/scout/api/salute").json()["modello"] is True
    assert len(indirizzi) == 2 and indirizzi[0].endswith("/key")


@pytest.mark.parametrize(
    ("ospite", "atteso"), [("scout.pallanca.net", 200), ("altro.pallanca.net", 421)]
)
def test_ospiti_ammessi(cliente: TestClient, ospite: str, atteso: int) -> None:
    r = cliente.get(f"https://{ospite}/scout/api/salute", headers={"host": ospite})
    assert r.status_code == atteso


def test_esportazioni_con_tetto_giornaliero(cliente: TestClient, deposito: ArchivioFile) -> None:
    deposito.scrivi("impostazioni.json", Impostazioni(guest_esporta_giorno=2).model_dump(), "")
    entra(cliente, "guest")
    riga = accesso.firma_impresa(impresa()).model_dump()
    corpo = {"criteri": {}, "imprese": [riga], "formato": "csv"}
    esiti = [cliente.post("/scout/api/esporta", json=corpo).status_code for _ in range(3)]
    assert esiti == [200, 200, 429]


def test_esportazione_troppo_grande_non_consuma_il_tetto(
    cliente: TestClient, deposito: ArchivioFile, monkeypatch: pytest.MonkeyPatch
) -> None:
    deposito.scrivi("impostazioni.json", Impostazioni(guest_esporta_giorno=1).model_dump(), "")
    entra(cliente, "guest")
    corpo = {
        "criteri": {},
        "imprese": [accesso.firma_impresa(impresa()).model_dump()],
        "formato": "csv",
    }
    crea = web.esporta.crea
    monkeypatch.setattr(web.esporta, "crea", lambda *_: b"x" * (web.PESO_RICHIESTA + 1))
    assert cliente.post("/scout/api/esporta", json=corpo).status_code == 413
    monkeypatch.setattr(web.esporta, "crea", crea)
    assert cliente.post("/scout/api/esporta", json=corpo).status_code == 200


def test_errori_nella_lingua_della_pagina(cliente: TestClient) -> None:
    dati = {"utente": "admin", "password": "sbagliata"}
    r = cliente.post("/scout/api/accesso", json=dati, headers={"X-Lingua": "en"})
    assert r.json()["errore"] == "Wrong username or password."
    r = cliente.post("/scout/api/accesso", json=dati)
    assert r.json()["errore"] == "Utente o password non corretti."


def test_chat_in_inglese_fino_alla_ricerca(cliente: TestClient) -> None:
    entra(cliente, "admin")
    testo = {"testo": "Coffee importers in the United Kingdom"}
    r = cliente.post("/scout/api/chat", json=testo, headers={"X-Lingua": "en"})
    assert r.status_code == 200, r.text
    assert r.json()["risposta"]["testo"].startswith("Searching for potential customers for coffee")
