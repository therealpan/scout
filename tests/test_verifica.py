# pyright: strict
"""Accesso educato ai siti, riscontri, stati di verifica, esportazione."""

import csv
import io
import json
from urllib.parse import urlsplit

import httpx
import pytest
from openpyxl import load_workbook

from app import esporta, hvd, rete, verifica
from app.archivio import ArchivioFile
from app.modelli import Criteri, Evidenza, Impostazioni, Impresa
from app.rete import Lettore, NonRaggiungibile, Richiesta, chiedi, indirizzo_pubblico
from app.sito import trova_iva

IMP = Impostazioni(pausa_dominio=0.5)
PAGINA = """<html><head><meta name="description" content="Torrefazione dal 1950"></head><body>
Alfa Caffè Srl, 20121 Milano. P.IVA 07643520567 <a href="/contatti">Contatti</a>
<a href="mailto:info@alfa.example">scrivi</a> <a href="mailto:mario.rossi@alfa.example">Mario</a>
<a href="tel:+39 02 1234567">chiama</a></body></html>"""


def siti(monkeypatch: pytest.MonkeyPatch, pagine: dict[str, tuple[int, str]]) -> list[str]:
    viste: list[str] = []

    def finto(url: str, _attesa: float) -> tuple[int, httpx.Headers, bytes]:
        viste.append(url)
        stato, corpo = pagine.get(url, (404, ""))
        dove = {"location": corpo} if 300 <= stato < 400 else {}
        return stato, httpx.Headers(dove), corpo.encode()

    monkeypatch.setattr(rete, "_scarica", finto)
    return viste


def test_indirizzi_privati_rifiutati(monkeypatch: pytest.MonkeyPatch) -> None:
    for ip in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "100.64.0.1"):

        def risolvi(*_a: object, _ip: str = ip, **_k: object) -> list[object]:
            return [(0, 0, 0, "", ("93.184.216.34", 443)), (0, 0, 0, "", (_ip, 443))]

        monkeypatch.setattr(rete.socket, "getaddrinfo", risolvi)
        with pytest.raises(NonRaggiungibile):
            indirizzo_pubblico("prova.example")


def test_riprova_poi_rinuncia(monkeypatch: pytest.MonkeyPatch) -> None:
    esiti = [429, 503, 200]

    def finto(*_a: object, **_k: object) -> httpx.Response:
        return httpx.Response(esiti.pop(0), json={})

    monkeypatch.setattr(rete.httpx, "request", finto)
    assert chiedi(Richiesta("https://api.example/")).status_code == 200
    esiti[:] = [500, 500, 500]
    with pytest.raises(NonRaggiungibile):
        chiedi(Richiesta("https://api.example/"))


def test_robots_rispettato(monkeypatch: pytest.MonkeyPatch) -> None:
    viste = siti(
        monkeypatch, {"https://a.example/robots.txt": (200, "User-agent: *\nDisallow: /privato")}
    )
    with pytest.raises(NonRaggiungibile, match="robots"):
        Lettore(0.5, 4).pagina("https://a.example/privato/x")
    assert viste == ["https://a.example/robots.txt"]


def test_robots_vale_anche_dopo_un_reindirizzamento(monkeypatch: pytest.MonkeyPatch) -> None:
    pagine = {
        "https://a.example/": (302, "https://b.example/privato"),
        "https://b.example/robots.txt": (200, "User-agent: *\nDisallow: /privato"),
        "https://b.example/privato": (200, "riservato"),
    }
    viste = siti(monkeypatch, pagine)
    with pytest.raises(NonRaggiungibile, match="robots"):
        Lettore(0.5, 4).pagina("https://a.example/")
    assert "https://b.example/privato" not in viste


def test_oltre_il_tempo_non_si_chiama() -> None:
    with rete.entro(0), pytest.raises(NonRaggiungibile, match="tempo esaurito"):
        chiedi(Richiesta("https://api.example/"))
    assert rete.tempo_rimasto() == float("inf")


def test_numero_massimo_di_pagine(monkeypatch: pytest.MonkeyPatch) -> None:
    siti(monkeypatch, {"https://a.example/": (200, "ciao")})
    lettore = Lettore(0.5, 1)
    lettore.pagina("https://a.example/")
    with pytest.raises(NonRaggiungibile, match="massimo"):
        lettore.pagina("https://a.example/")


def test_partita_iva_con_cifra_di_controllo() -> None:
    assert trova_iva("P.IVA 07643520567", "IT") == ["IT07643520567"]
    assert trova_iva("P.IVA 07643520568", "IT") == []


def vies(monkeypatch: pytest.MonkeyPatch, esito: tuple[bool, str, str]) -> None:
    def finto(_piva: str, _ore: int) -> tuple[bool, str, str]:
        return esito

    def nessuno(*_a: object) -> None:
        return None

    monkeypatch.setattr(verifica, "controlla_iva", finto)
    monkeypatch.setattr(verifica, "lei_per_nome", nessuno)


def alfa() -> Impresa:
    return Impresa(nome="Alfa Caffè Srl", paese="IT", cap="20121", sito="https://alfa.example/")


def completa(deposito: ArchivioFile, i: Impresa) -> Impresa:
    return verifica.completa(i, IMP, deposito)


def test_verificata_solo_con_nome_coincidente(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    siti(monkeypatch, {"https://alfa.example/": (200, PAGINA)})
    vies(monkeypatch, (True, "ALFA CAFFE' S.R.L.", "VIA ROMA 1"))
    i = completa(deposito, alfa())
    assert (i.stato, i.piva, i.sito_confermato) == ("verificata", "IT07643520567", True)
    assert (i.email, i.telefono) == ("info@alfa.example", "+39 02 1234567")
    assert i.descrizione == "Torrefazione dal 1950"


@pytest.mark.parametrize("nome", ["BETA SPA", ""])
def test_iva_valida_ma_nome_diverso_resta_parziale(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile, nome: str
) -> None:
    siti(monkeypatch, {"https://alfa.example/": (200, PAGINA)})
    vies(monkeypatch, (True, nome, ""))
    assert completa(deposito, alfa()).stato == "parziale"


def test_sito_muto_resta_non_verificata(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    siti(monkeypatch, {})
    vies(monkeypatch, (False, "", ""))
    i = completa(deposito, alfa())
    assert i.stato == "non_verificata" and i.controllata
    assert "non leggibile" in i.evidenze[-1].nota


def test_sito_ipotizzato_solo_se_provato(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    vies(monkeypatch, (False, "", ""))
    i = alfa().model_copy(update={"sito": ""})
    siti(monkeypatch, {"https://www.alfacaffe.it/": (200, "Dominio in vendita")})
    assert completa(deposito, i.model_copy(deep=True)).sito == ""
    siti(monkeypatch, {"https://www.alfacaffe.it/": (200, PAGINA)})
    assert urlsplit(completa(deposito, i).sito).hostname == "www.alfacaffe.it"


def test_scheda_google_senza_altri_riscontri_resta_google(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    vies(monkeypatch, (False, "", ""))
    siti(monkeypatch, {})
    i = Impresa(nome="Alfa", paese="IT", telefono="+39 1", solo_google=True, google_id="g")
    esito = completa(deposito, i)
    assert (esito.solo_google, esito.telefono) == (True, "+39 1")


def scheda_google() -> Impresa:
    return Impresa(
        nome="Alfa Caffè", paese="IT", citta="Segrate", cap="20121", attivita="Torrefazione",
        telefono="+39 1", sito="https://alfa.example/", sito_da_google=True, solo_google=True, google_id="g",
    )  # fmt: skip


def test_dominio_in_vendita_non_libera_i_dati_google(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    vies(monkeypatch, (False, "", ""))
    siti(monkeypatch, {"https://alfa.example/": (200, "Dominio in vendita info@vendita.example")})
    i = completa(deposito, scheda_google())
    assert (i.solo_google, i.stato, i.email) == (True, "non_verificata", "")
    assert "Segrate" not in esporta.crea("csv", [i], Criteri()).decode()


def test_sito_che_conferma_libera_solo_i_dati_riscontrati(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    vies(monkeypatch, (False, "", ""))
    siti(monkeypatch, {"https://alfa.example/": (200, PAGINA)})
    i = completa(deposito, scheda_google())
    assert (i.solo_google, i.stato, i.cap) == (False, "parziale", "20121")
    assert (i.telefono, i.citta, i.attivita) == ("+39 02 1234567", "", "")


def test_file_caricato_verificato_solo_da_vies(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    (i,) = hvd.leggi_file(b"Ragione Sociale;Codice Fiscale\nAlfa srl;07643520567\n")
    assert i.stato == "parziale"
    siti(monkeypatch, {})
    vies(monkeypatch, (True, "BETA SRL", ""))
    assert completa(deposito, i.model_copy(deep=True)).stato == "parziale"
    vies(monkeypatch, (True, "ALFA SRL", ""))
    assert completa(deposito, i).stato == "verificata"


def righe() -> list[Impresa]:
    prova = Evidenza(titolo="Registro", url="https://registro.example/1", nota="Numero 1.")
    return [
        Impresa(nome='=HYPERLINK("http://x")', paese="FR", telefono="+33 1", evidenze=[prova]),
        Impresa(nome="Gelateria Ω Żółć", paese="AT", stato="verificata", mesi=[202608], evidenze=[prova]),
        Impresa(nome="Segreta", telefono="+43", indirizzo="Via", paese="AT", google_id="g", solo_google=True,
                evidenze=[Evidenza(titolo="Google Maps", url="https://maps.google.com/?cid=1")]),
    ]  # fmt: skip


def test_csv_innocuo_con_fonti_e_stato() -> None:
    testo = esporta.crea("csv", righe(), Criteri()).decode("utf-8-sig")
    lette = list(csv.DictReader(io.StringIO(testo), delimiter=";"))
    assert lette[0]["Impresa"].startswith("'=") and lette[0]["Telefono"] == "'+33 1"
    assert "https://registro.example/1" in lette[0]["Fonti"]
    assert lette[1]["Stato di verifica"] == "Verificata"


@pytest.mark.parametrize("formato", ["csv", "json"])
def test_dati_google_non_copiati_nei_file(formato: str) -> None:
    contenuto = esporta.crea("csv" if formato == "csv" else "json", righe(), Criteri()).decode()
    assert "Segreta" not in contenuto and "+43" not in contenuto
    assert "maps.google.com" in contenuto


def test_xlsx_e_pdf_leggibili() -> None:
    foglio = load_workbook(io.BytesIO(esporta.crea("xlsx", righe(), Criteri())))["Imprese"]
    assert foglio.max_row == 4 and foglio["A2"].data_type == "s"
    assert esporta.crea("pdf", righe(), Criteri(paese="AT")).startswith(b"%PDF")


def test_json_completo() -> None:
    dato = json.loads(esporta.crea("json", righe(), Criteri(paese="AT")))
    assert dato["criteri"] == {"paese": "AT"} and len(dato["imprese"]) == 3
    assert "firma" not in dato["imprese"][0]


def test_sito_google_non_confermato_resta_fuori_in_ogni_lingua(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    """Verifica in inglese, file in italiano: il sito non confermato non entra nelle fonti."""
    from app import lingua

    i = scheda_google().model_copy(update={"solo_google": False})
    i.evidenze.append(Evidenza(titolo="Official website", url="https://alfa.example/", nota=""))
    assert "alfa.example" not in esporta.crea("json", [i], Criteri()).decode()
    with lingua.usa("en"):
        assert "alfa.example" not in esporta.crea("csv", [i], Criteri()).decode()
