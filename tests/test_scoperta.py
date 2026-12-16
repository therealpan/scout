# pyright: strict
"""Fonti per paese: il modello propone, il codice prova, il catalogo conserva."""

import csv
import io
import json
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from test_accesso import cliente, entra

from app import catalogo, mazzo, modello_ai, pertinenza, rete, ricerca, scoperta, verifica
from app.archivio import ArchivioFile
from app.catalogo import Fonte
from app.fonti_base import Esito, Ricerca
from app.json_sicuro import Json
from app.mazzo import Mazzo
from app.modelli import Criteri, Impostazioni, Impresa
from app.rete import NonRaggiungibile

__all__ = ["cliente"]
IMP = Impostazioni()
CERCA = ricerca.cerca  # Quella vera: la prova degli accessi la sostituisce.
COLOMBIA = Criteri(paese="CO", termine="muebles", prodotto="mobili")
RIGHE: list[Json] = [
    {"razon": "MUEBLES ALFA SAS", "nit": "1", "est": "ACTIVA", "org": "SOCIEDAD", "web": "alfa.co"},
    {"razon": "MUEBLES BETA SAS", "nit": "2", "est": "CANCELADA", "org": "SOCIEDAD"},
    {"razon": "ROSSI MUEBLES", "nit": "3", "est": "ACTIVA", "org": "PERSONA NATURAL"},
    {"razon": "MUEBLES GAMMA ENLIQUIDACION", "nit": "4", "est": "ACTIVA", "org": "SOCIEDAD"},
    {"razon": "OTRA COSA SAS", "nit": "5", "est": "ACTIVA", "org": "SOCIEDAD"},
]
MAPPA: Json = dict.fromkeys(catalogo.CAMPI, "") | {
    "adatta": True, "nome": "razon", "numero": "nit", "stato": "est", "forma": "org",
    "sito": "web", "citta": "inventata", "valori_attivi": ["ACTIVA"],
    "valori_persone": ["PERSONA NATURAL"], "parola_prova": "muebles",
}  # fmt: skip
PROPOSTA: Json = {
    "portali": [{"tipo": "socrata", "base": "https://www.datos.example/"}],
    "parole": ["registro mercantil"],
    "api": [],
    "altre": [{"nome": "RUES", "pagina": "https://rues.example/", "motivo": "Serve una chiave."}],
}
SCELTA: Json = {
    "scelti": [
        {"numero": 1, "titolo": "Estintori", "un_solo_settore": True},
        {"numero": 0, "titolo": "Registro nazionale", "un_solo_settore": False},
        {"numero": 99, "titolo": "Inventato", "un_solo_settore": False},
    ]
}


def portale(url: str, _peso: int = 0) -> bytes:
    if "catalog/v1" in url:
        voci = [{"resource": {"id": f"aaaa-000{n}", "name": f"Archivio {n}"}} for n in range(2)]
        return json.dumps({"results": voci}).encode()
    if "/resource/" in url:
        return json.dumps(RIGHE).encode()
    return b"pagina"


def prepara(
    monkeypatch: pytest.MonkeyPatch,
    scarica: Callable[..., bytes] = portale,
    proposta: Json = PROPOSTA,
    mappa: Json = MAPPA,
) -> None:
    risposte = {
        scoperta.PORTALI: proposta,
        scoperta.SCELTA: SCELTA,
        scoperta.MAPPA: mappa,
    }

    def modello(istruzioni: str, *_a: object, **_k: object) -> Json:
        return risposte[istruzioni]

    monkeypatch.setattr(modello_ai, "chiedi", modello)
    monkeypatch.setattr(rete, "scarica_dati", scarica)
    monkeypatch.setattr(catalogo, "scarica_dati", scarica)


def test_scopre_prova_salva_e_riusa(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    prepara(monkeypatch)
    with mazzo.usa(Mazzo("admin", comuni={"openrouter": "x"})):
        assert scoperta.serve(deposito, COLOMBIA, IMP)
        (c,) = scoperta.candidati(deposito, "CO", IMP)
        assert c["nome"] == "Registro nazionale"
        # Scheda chiusa a metà: alla ricerca dopo si riprende da qui.
        assert scoperta.serve(deposito, COLOMBIA, IMP)
        assert scoperta.candidati(deposito, "CO", IMP) == [c]
        assert scoperta.prova(deposito, "CO", c["id"], IMP).esito == "aggiunta"
        assert scoperta.prova(deposito, "CO", c["id"], IMP).esito == "scartata"  # Una volta sola.
        assert not scoperta.serve(deposito, COLOMBIA, IMP)
    (fonte,) = catalogo.attive(deposito, "CO")
    assert "citta" not in fonte.campi  # Colonna inventata dal modello.
    assert fonte.provata and "1 imprese" in fonte.esito
    coda = [f for f in catalogo.tutte(deposito) if f.stato == "da_integrare"]
    assert [(f.nome, f.esito) for f in coda] == [("RUES", "Serve una chiave.")]
    r = ricerca.cerca(Ricerca(COLOMBIA, Impostazioni(fonti={"gleif": False})), deposito)
    (trovata,) = r.righe
    assert (trovata.nome, trovata.numero, trovata.stato) == ("MUEBLES ALFA SAS", "1", "parziale")
    assert trovata.sito == "https://alfa.co"
    assert r.passi[0][0] == "Registro nazionale"


def test_campione_che_non_convince_resta_fuori(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    for mappa in (
        MAPPA | {"adatta": False},
        MAPPA | {"nome": "inventata"},
        MAPPA | {"numero": ""},
        MAPPA | {"numero": "", "indirizzo": "web2"},
        MAPPA | {"parola_prova": "zapatos"},
        {},
    ):
        scoperta.dimentica(deposito, "CO")
        prepara(monkeypatch, mappa=mappa)
        (c,) = scoperta.candidati(deposito, "CO", IMP)
        esito = scoperta.prova(deposito, "CO", c["id"], IMP)
        assert esito.esito == "scartata" and esito.messaggio
    assert catalogo.attive(deposito, "CO") == []


def test_nessuna_fonte_non_si_ripete_per_trenta_giorni(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    def giu(url: str, _peso: int = 0) -> bytes:
        if "catalog/v1" in url:
            return b'{"results": []}'
        raise NonRaggiungibile("HTTP 500")

    prepara(monkeypatch, scarica=giu)
    with mazzo.usa(Mazzo("admin", comuni={"openrouter": "x"})):
        assert scoperta.candidati(deposito, "CO", IMP) == []
        assert not scoperta.serve(deposito, COLOMBIA, IMP)
        assert catalogo.tutte(deposito) == []  # Nemmeno in coda: la pagina non risponde.
        adesso = scoperta.time.time()
        monkeypatch.setattr(scoperta.time, "time", lambda: adesso + 31 * 86400)
        assert scoperta.serve(deposito, COLOMBIA, IMP)


def test_paesi_coperti_o_senza_modello_non_partono(deposito: ArchivioFile) -> None:
    with mazzo.usa(Mazzo("admin", comuni={"openrouter": "x"})):
        for paese in ("FR", "GB", "IT", "NO", ""):
            assert not scoperta.serve(deposito, COLOMBIA.model_copy(update={"paese": paese}), IMP)
        assert not scoperta.serve(deposito, COLOMBIA, Impostazioni(modello_attivo=False))
    assert not scoperta.serve(deposito, COLOMBIA, IMP)


@pytest.mark.parametrize(
    "url", ["http://a.example/", "https://u:p@a.example/", "https://a.example:8443/", "file:///etc"]
)
def test_indirizzi_non_ammessi(url: str) -> None:
    with pytest.raises(ValueError, match="https"):
        Fonte(codice="x", paese="CO", nome="X", pagina="https://a.example/", url=url)


def test_scarica_dati_rifiuta_reti_interne(monkeypatch: pytest.MonkeyPatch) -> None:
    def interno(*_a: object, **_k: object) -> list[object]:
        return [(0, 0, 0, "", ("169.254.169.254", 443))]

    monkeypatch.setattr(rete.socket, "getaddrinfo", interno)
    with pytest.raises(NonRaggiungibile, match="non pubblico"):
        rete.scarica_dati("https://interno.example/")
    with pytest.raises(NonRaggiungibile, match="https"):
        rete.scarica_dati("http://a.example/")


def test_csv_con_separatore_e_accenti(monkeypatch: pytest.MonkeyPatch) -> None:
    testo = io.StringIO()
    scrittore = csv.writer(testo, delimiter=";")
    scrittore.writerows([["nombre", "nit"], ["Panadería Güell", "7"], ["Otra", "8"]])
    monkeypatch.setattr(catalogo, "_csv", {})

    def file(_u: str, _p: int = 0) -> bytes:
        return testo.getvalue().encode("cp1252")

    monkeypatch.setattr(catalogo, "scarica_dati", file)
    f = Fonte(
        codice="x", paese="CO", nome="X", pagina="https://a.example/", accesso="CSV",
        url="https://a.example/f.csv", campi={"nome": "nombre", "numero": "nit"},
    )  # fmt: skip
    esito = catalogo.cerca(Ricerca(Criteri(paese="CO", termine="panaderia"), IMP), f)
    assert [(i.nome, i.numero) for i in esito.righe] == [("Panadería Güell", "7")]


def in_catalogo(deposito: ArchivioFile, **altro: object) -> Fonte:
    f = Fonte.model_validate(
        {
            "codice": "co-x", "paese": "CO", "nome": "Registro", "pagina": "https://a.example/",
            "accesso": "JSON", "url": "https://a.example/resource/x.json",
            "campi": {"nome": "razon", "numero": "nit", "sito": "web"},
        } | altro
    )  # fmt: skip
    assert catalogo.salva(deposito, f)
    return f


def test_arricchisce_chi_ha_lo_stesso_nome(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    prepara(monkeypatch)
    in_catalogo(deposito)
    spente = Impostazioni(fonti={"gleif": False, "siti": False, "vies": False})
    google = Impresa(nome="Muebles Alfa S.A.S.", paese="CO", telefono="+57 1", solo_google=True)
    i = verifica.completa(google, spente, deposito)
    assert (i.numero, i.sito, i.stato, i.telefono) == ("1", "https://alfa.co", "parziale", "")
    assert not i.solo_google
    altra = verifica.completa(Impresa(nome="Muebles", paese="CO"), spente, deposito)
    assert altra.numero == "" and altra.stato == "non_verificata"


def test_gestione_riservata_all_amministratore(cliente: TestClient, deposito: ArchivioFile) -> None:
    in_catalogo(deposito)
    in_catalogo(deposito, codice="co-y", url="", accesso="", stato="da_integrare", pagina="https://b.example/")  # fmt: skip
    entra(cliente, "guest")
    assert cliente.get("/scout/api/fonti").status_code == 403
    assert cliente.put("/scout/api/fonti/co-x", json={"stato": "disattivata"}).status_code == 403
    assert cliente.request("DELETE", "/scout/api/fonti/co-x", json={}).status_code == 403
    entra(cliente, "admin")
    assert len(cliente.get("/scout/api/fonti").json()["fonti"]) == 2
    assert cliente.put("/scout/api/fonti/co-x", json={"stato": "disattivata"}).status_code == 200
    assert catalogo.attive(deposito, "CO") == []
    # Senza adattatore non si attiva, si approva soltanto.
    assert cliente.put("/scout/api/fonti/co-y", json={"stato": "attiva"}).status_code == 409
    assert cliente.put("/scout/api/fonti/co-y", json={"stato": "approvata"}).status_code == 200
    r = cliente.request("DELETE", "/scout/api/fonti/co-x", json={})
    assert [f["codice"] for f in r.json()["fonti"]] == ["co-y"]


def test_chat_rimanda_alla_scoperta_e_poi_cerca(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    prepara(monkeypatch)

    def capito(*_a: object, **_k: object) -> dict[str, object]:
        return {"paese": "CO", "prodotto": "mobili", "termine": "muebles", "ruolo": "buyer"}

    monkeypatch.setattr(modello_ai, "interpreta", capito)
    # Il controllo di pertinenza chiederebbe al modello: qui non giudica, le imprese restano.
    monkeypatch.setattr(pertinenza, "chiedi", lambda *_a, **_k: {})
    monkeypatch.setattr(pertinenza, "approfondisci", lambda _c, righe, *_a: righe)  # pyright: ignore[reportUnknownLambdaType]
    entra(cliente, "guest")
    d = cliente.post("/scout/api/chat", json={"testo": "chi compra mobili in Colombia?"}).json()
    assert d["scoperta"] == {"paese": "CO", "nome": "Colombia"} and "righe" not in d
    assert cliente.get("/scout/api/stato").json()["rimaste"] == 3  # La scoperta non consuma.
    (c,) = cliente.post("/scout/api/fonti/scopri", json={"paese": "CO"}).json()["candidate"]
    assert c["nome"] == "Registro nazionale"
    p = cliente.post("/scout/api/fonti/prova", json={"paese": "CO", "candidata": c["id"]}).json()
    assert p["esito"] == "aggiunta"
    criteri = d["risposta"]["criteri"]
    assert cliente.post("/scout/api/ricerca", json={"criteri": criteri}).json()["righe"]
    assert cliente.get("/scout/api/stato").json()["rimaste"] == 2
    d = cliente.post("/scout/api/chat", json={"testo": "chi compra mobili in Colombia?"}).json()
    assert "scoperta" not in d and d["righe"]
    assert cliente.post("/scout/api/fonti/scopri", json={"paese": "FR"}).status_code == 422
    assert catalogo.attive(deposito, "CO")


def test_scoperta_chiusa_a_chi_non_ha_accesso(cliente: TestClient) -> None:
    for via, corpo in (
        ("fonti/scopri", {"paese": "CO"}),
        ("fonti/prova", {"paese": "CO", "candidata": "0" * 32}),
        ("ricerca", {"criteri": {}}),
    ):
        assert cliente.post(f"/scout/api/{via}", json=corpo).status_code == 401


def test_guest_non_esplora_senza_limite(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    prepara(monkeypatch)
    entra(cliente, "guest")
    stati = [
        cliente.post("/scout/api/fonti/scopri", json={"paese": p}).status_code
        for p in ("CO", "UY", "IL", "US")
    ]
    assert stati == [200, 200, 200, 429]


def test_modello_muto_non_blocca_il_paese_per_un_mese(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    prepara(monkeypatch, proposta={})
    with mazzo.usa(Mazzo("admin", comuni={"openrouter": "x"})):
        with pytest.raises(NonRaggiungibile):
            scoperta.candidati(deposito, "CO", IMP)
        assert not scoperta.serve(deposito, COLOMBIA, IMP)
        adesso = scoperta.time.time()
        monkeypatch.setattr(scoperta.time, "time", lambda: adesso + 601)
        assert scoperta.serve(deposito, COLOMBIA, IMP)


def test_fonte_troppo_grande_o_con_chiave_va_in_coda(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    def negata(url: str, peso: int = 0) -> bytes:
        if "/resource/" in url:
            raise rete.AccessoRiservato("HTTP 403")
        return portale(url, peso)

    prepara(monkeypatch, scarica=negata)
    (c,) = scoperta.candidati(deposito, "CO", IMP)
    assert scoperta.prova(deposito, "CO", c["id"], IMP).esito == "da_integrare"
    assert {f.stato for f in catalogo.tutte(deposito)} == {"da_integrare"}


def test_credenziali_mai_in_catalogo() -> None:
    base: Json = {"codice": "x", "paese": "CO", "nome": "X", "pagina": "https://a.example/"}
    for altro in (
        {"url": "https://a.example/?api_key=1"},
        {"url": "https://a.example/f.csv?X-Amz-Signature=1"},
        {"parametri": {"access_token": "1"}},
    ):
        with pytest.raises(ValueError, match=r"credenziali|Credenziali"):
            Fonte.model_validate(base | altro)


def test_due_archivi_dello_stesso_portale(deposito: ArchivioFile) -> None:
    in_catalogo(deposito, parametri={"resource_id": "a"})
    in_catalogo(deposito, codice="co-y", parametri={"resource_id": "b"})
    doppia = catalogo.attive(deposito, "CO")[0].model_copy(update={"codice": "co-z"})
    assert not catalogo.salva(deposito, doppia)


def test_omonimo_in_altra_citta_non_presta_i_suoi_dati(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    righe = json.dumps([{"razon": "ALFA SAS", "nit": "9", "ciudad": "CALI"}]).encode()

    def scarica(_u: str, _p: int = 0) -> bytes:
        return righe

    prepara(monkeypatch, scarica=scarica)
    in_catalogo(deposito, campi={"nome": "razon", "numero": "nit", "citta": "ciudad"})
    spente = Impostazioni(fonti={"gleif": False, "siti": False, "vies": False})
    for citta, numero in (("Bogota", ""), ("Cali", "9")):
        i = Impresa(nome="Alfa SAS", paese="CO", citta=citta, solo_google=True)
        assert verifica.completa(i, spente, deposito).numero == numero


def test_limite_di_righe_anche_se_il_portale_lo_ignora(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    prepara(monkeypatch)
    f = in_catalogo(deposito, parametro_limite="$limit")
    assert len(catalogo.leggi_righe(f, "", 2)) == 2


def test_dogane_senza_fonti_del_catalogo(deposito: ArchivioFile) -> None:
    aggiunte = [in_catalogo(deposito, paese="CA", codice="ca-x")]
    c = Criteri(paese="CA", termine="furniture", ruolo="buyer")
    assert "catalogo:ca-x" in ricerca.fonti_adatte(Ricerca(c, IMP), deposito, aggiunte)
    con_hs = c.model_copy(update={"hs": "9403"})
    assert "catalogo:ca-x" not in ricerca.fonti_adatte(Ricerca(con_hs, IMP), deposito, aggiunte)


@pytest.mark.parametrize(
    ("valore", "atteso"),
    [("httpservices.example", "https://httpservices.example"), ("1.2.3.999", ""), ("n/d", "")],
)
def test_sito_sempre_leggibile_dal_browser(valore: str, atteso: str) -> None:
    f = Fonte(
        codice="x", paese="CO", nome="X", pagina="https://a.example/",
        campi={"nome": "n", "sito": "w"},
    )  # fmt: skip
    i = catalogo.impresa_da(f, {"n": "ALFA", "w": valore})
    assert i is not None and i.sito == atteso


def test_portale_fermo_si_riprova_il_giorno_dopo(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    def giu(_url: str, _peso: int = 0) -> bytes:
        raise NonRaggiungibile("HTTP 503")

    prepara(monkeypatch, scarica=giu)
    with mazzo.usa(Mazzo("admin", comuni={"openrouter": "x"})):
        assert scoperta.candidati(deposito, "CO", IMP) == []
        assert not scoperta.serve(deposito, COLOMBIA, IMP)
        adesso = scoperta.time.time()
        monkeypatch.setattr(scoperta.time, "time", lambda: adesso + 86401)
        assert scoperta.serve(deposito, COLOMBIA, IMP)


def test_prova_fallita_per_un_guasto_si_ripete(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    prepara(monkeypatch, mappa={})
    with mazzo.usa(Mazzo("admin", comuni={"openrouter": "x"})):
        (c,) = scoperta.candidati(deposito, "CO", IMP)
        assert scoperta.prova(deposito, "CO", c["id"], IMP).temporaneo
        adesso = scoperta.time.time()
        monkeypatch.setattr(scoperta.time, "time", lambda: adesso + 86401)
        assert scoperta.serve(deposito, COLOMBIA, IMP)


def test_paese_azzerato_durante_la_prova(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    def azzera(url: str, peso: int = 0) -> bytes:
        if "/resource/" in url:
            scoperta.dimentica(deposito, "CO")
        return portale(url, peso)

    prepara(monkeypatch, scarica=azzera)
    (c,) = scoperta.candidati(deposito, "CO", IMP)
    assert "annullata" in scoperta.prova(deposito, "CO", c["id"], IMP).messaggio
    assert catalogo.attive(deposito, "CO") == []


def test_credenziali_mai_nemmeno_fra_le_candidate(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    api: Json = {
        "nome": "API", "pagina": "https://www.ente.it/", "parametro_testo": "q",
        "url": "https://api.ente.it/cerca?api_key=SEGRETA", "percorso_risultati": [],
    }  # fmt: skip
    rotta = api | {"nome": "Rotta", "url": "https://[rotta"}
    prepara(monkeypatch, proposta=PROPOSTA | {"api": [api, rotta]})
    assert [c["nome"] for c in scoperta.candidati(deposito, "CO", IMP)] == ["Registro nazionale"]
    assert "SEGRETA" not in json.dumps(deposito.leggi("scoperta-CO.json")[0])
    assert "API" in {f.nome for f in catalogo.tutte(deposito)}


def test_fonte_accesa_durante_la_ricerca_non_entra_in_cache(
    cliente: TestClient, monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    prepara(monkeypatch)
    in_catalogo(deposito, stato="disattivata")
    entra(cliente, "admin")

    def accendi(*dati: object) -> ricerca.Risultato:
        catalogo.cambia_stato(deposito, "co-x", "attiva")
        esito = CERCA(*dati)  # pyright: ignore[reportArgumentType]
        catalogo.cambia_stato(deposito, "co-x", "disattivata")
        return esito

    def niente(*_a: object) -> Esito:
        return Esito("gleif", passo="0")

    monkeypatch.setattr(ricerca.registri_uk_lei, "cerca_lei", niente)
    monkeypatch.setattr(ricerca, "cerca", accendi)
    corpo = {"criteri": COLOMBIA.model_dump()}
    assert cliente.post("/scout/api/ricerca", json=corpo).json()["righe"] == []


def test_sede_diversa_e_omonimi_oltre_la_pagina(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    riga: Json = {"razon": "ALFA SAS", "nit": "9", "c": "CALI", "v": "Calle Bogota 12", "p": "76"}
    righe = [riga]

    def scarica(_u: str, _p: int = 0) -> bytes:
        return json.dumps(righe).encode()

    prepara(monkeypatch, scarica=scarica)
    campi = {"nome": "razon", "numero": "nit", "citta": "c", "indirizzo": "v", "cap": "p"}
    f = in_catalogo(deposito, campi=campi)
    spente = Impostazioni(fonti={"gleif": False, "siti": False, "vies": False})
    for citta, cap, numero in (("Bogota", "", ""), ("Cali", "11", ""), ("Cali", "76", "9")):
        i = Impresa(nome="Alfa SAS", paese="CO", citta=citta, cap=cap, solo_google=True)
        assert verifica.completa(i, spente, deposito).numero == numero
    righe += [{"razon": f"ALFA {n}", "nit": str(n)} for n in range(100)]
    assert catalogo.per_nome(f, "Alfa SAS") is None


@pytest.mark.parametrize(
    ("nome", "ammessa"),
    [
        ("Alfa Ltda em liquidação", False),
        ("Alfa in liquidazione", False),
        ("Green Liquid Labs", True),
    ],
)
def test_imprese_in_liquidazione(nome: str, ammessa: bool) -> None:
    f = Fonte(codice="x", paese="BR", nome="X", pagina="https://a.example/", campi={"nome": "n"})
    assert (catalogo.impresa_da(f, {"n": nome}) is not None) == ammessa


def test_guest_non_paga_la_ripresa(cliente: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "x")
    prepara(monkeypatch)
    entra(cliente, "guest")
    stati = [
        cliente.post("/scout/api/fonti/scopri", json={"paese": "CO"}).status_code for _ in range(5)
    ]
    assert stati == [200] * 5
