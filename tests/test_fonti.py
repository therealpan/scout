# pyright: strict
"""Lettura delle fonti da risposte vere registrate, dogane, Google, unione dei doppioni."""

import json
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from app import dogane, hvd, registri, registri_uk_lei, rete, ricerca, territorio
from app.archivio import ArchivioFile
from app.fonti_base import Esito, Ricerca
from app.json_sicuro import Json, lista
from app.modelli import Criteri, Impostazioni, Impresa
from app.prodotti import classi_francesi
from app.rete import NonRaggiungibile, Richiesta

DATI: dict[str, object] = json.loads(
    (Path(__file__).parent / "dati" / "registri.json").read_text(encoding="utf-8")
)
IMP = Impostazioni()


def risposte(monkeypatch: pytest.MonkeyPatch, modulo: object, *dati: object) -> list[Richiesta]:
    fatte: list[Richiesta] = []
    coda = list(dati)

    def finta(r: Richiesta, _cache_ore: int = 0) -> object:
        fatte.append(r)
        return coda.pop(0)

    monkeypatch.setattr(modulo, "chiedi_json", finta)
    return fatte


@pytest.mark.parametrize("paese", list(registri.REGISTRI))
def test_ogni_registro_da_imprese_complete(paese: str) -> None:
    righe, totale = registri.REGISTRI[paese].leggi(DATI[paese])
    assert righe
    assert totale >= len(righe)
    for i in righe:
        assert i.nome and i.numero and i.paese == paese
        assert i.stato == "verificata" and i.evidenze[0].url.startswith("https://")


@pytest.mark.parametrize("paese", list(registri.REGISTRI))
def test_registro_con_risposta_inattesa(paese: str) -> None:
    assert registri.REGISTRI[paese].leggi({"errore": [1, None]}) == ([], 0)


def test_partita_iva_francese() -> None:
    righe, _ = registri.REGISTRI["FR"].leggi(DATI["FR"])
    assert righe[0].piva == "FR20056805757"


def voce(codice: str, nome: str, mese: int) -> Json:
    return {"TraderId": codice, "MonthId": mese, "Trader": {"CompanyName": nome, "PostCode": "N1"}}


def test_hmrc_segue_le_pagine_e_unisce_i_mesi(monkeypatch: pytest.MonkeyPatch) -> None:
    fatte = risposte(
        monkeypatch,
        dogane,
        {"value": [{"Hs6Description": "Pasta"}]},
        {"value": [voce("1", "ALFA LTD", 202608)], "@odata.nextLink": dogane.HMRC + "/Import?p=2"},
        {"value": [voce("1", "ALFA LTD", 202610), voce("2", "MARIO ROSSI", 202608)]},
    )
    c = Criteri(paese="GB", ruolo="buyer", hs="190219", da_mese=202608, a_mese=202610)
    esito = dogane.cerca_hmrc(Ricerca(c, IMP))
    assert [(i.nome, i.mesi) for i in esito.righe] == [("ALFA LTD", [202608, 202610])]
    assert esito.righe[0].stato == "non_verificata"
    assert "190219" in fatte[1].parametri["$filter"]
    assert fatte[2].url.endswith("p=2")


def test_hmrc_non_segue_pagine_di_altri_siti(monkeypatch: pytest.MonkeyPatch) -> None:
    risposte(
        monkeypatch,
        dogane,
        {"value": [{"Hs6Description": "Pasta"}]},
        {"value": [], "@odata.nextLink": "https://altro.example/"},
    )
    with pytest.raises(NonRaggiungibile):
        dogane.cerca_hmrc(Ricerca(Criteri(paese="GB", hs="190219"), IMP))


def test_hmrc_codice_inesistente(monkeypatch: pytest.MonkeyPatch) -> None:
    risposte(monkeypatch, dogane, {"value": []})
    esito = dogane.cerca_hmrc(Ricerca(Criteri(paese="GB", hs="999999"), IMP))
    assert not esito.righe and "non esiste" in esito.avviso


def test_gleif_scarta_inattive(monkeypatch: pytest.MonkeyPatch) -> None:
    risposte(monkeypatch, registri_uk_lei, DATI["LEI"])
    esito = registri_uk_lei.cerca_lei(Ricerca(Criteri(paese="IE", termine="coffee"), IMP))
    assert all(i.stato == "verificata" and len(i.numero) == 20 for i in esito.righe)


def test_companies_house_solo_nome_unico_e_attivo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COMPANIES_HOUSE_API_KEY", "x")
    societa = {"title": "ALFA FOODS LIMITED", "company_number": "01234567", "company_status": "active"}  # fmt: skip
    for elenco, trovata in (
        ([societa], True),
        ([societa, societa | {"company_number": "7654321"}], False),
        ([societa | {"company_status": "dissolved"}], False),
        ([societa | {"title": "ALFA FOODS GROUP LIMITED"}], False),
    ):
        risposte(monkeypatch, registri_uk_lei, {"items": elenco})
        esito = registri_uk_lei.uk_per_nome("Alfa Foods Ltd", 0)
        assert (esito is not None) is trovata


def luogo(nome: str) -> Json:
    return {
        "id": "abc", "displayName": {"text": nome}, "websiteUri": "https://alfa.example/?utm=1",
        "businessStatus": "OPERATIONAL", "googleMapsUri": "https://maps.google.com/?cid=1",
        "addressComponents": [{"types": ["country"], "shortText": "AT", "longText": "Austria"}],
    }  # fmt: skip


def test_google_si_ferma_al_tetto(monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile) -> None:
    """Conta ogni invio, anche le ripetizioni dopo un errore temporaneo."""
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "x")
    invii: list[int] = []

    def finto(*_a: object, **_k: object) -> httpx.Response:
        invii.append(1)
        stato = 503 if len(invii) == 1 else 200
        return httpx.Response(stato, json={"places": [luogo("Eis")], "nextPageToken": "t"})

    monkeypatch.setattr(rete.httpx, "request", finto)
    imp = Impostazioni(google_tetto_mese=2)
    c = Criteri(paese="AT", prodotto="gelaterie")
    esito = territorio.cerca_google(Ricerca(c, imp), deposito)
    assert len(invii) == 2 == territorio.uso_google(deposito)
    assert "Tetto mensile" in esito.avviso
    assert esito.righe[0].solo_google and esito.righe[0].sito == "https://alfa.example/"


def test_chiave_google_mai_nell_indirizzo(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "chiave-segreta")
    fatte = risposte(monkeypatch, territorio, {"places": []})
    territorio.cerca_google(Ricerca(Criteri(paese="AT", prodotto="hotel"), IMP), deposito)
    assert "chiave-segreta" not in fatte[0].url + str(fatte[0].parametri)


def test_osm_luogo_senza_comandi(monkeypatch: pytest.MonkeyPatch) -> None:
    fatte = risposte(monkeypatch, territorio, {"elements": []})
    c = Criteri(paese="AT", osm="amenity=ice_cream", luogo='Vienna"];out;')
    territorio.cerca_osm(Ricerca(c, IMP))
    assert fatte[0].modulo is not None
    assert 'Vienna"' not in fatte[0].modulo["data"]


def test_doppioni_uniti_e_google_non_copiato() -> None:
    registro = Impresa(nome="Alfa GmbH", paese="AT", numero="1", stato="verificata")
    google = Impresa(
        nome="ALFA GMBH", paese="AT", telefono="+43 1", sito="https://a.example/", google_id="g", solo_google=True
    )  # fmt: skip
    (unica,) = ricerca.unisci_doppioni([google, registro])
    assert (unica.numero, unica.sito, unica.telefono) == ("1", "https://a.example/", "")
    assert unica.solo_google is False


def test_fonte_ferma_non_blocca_le_altre(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    def ferma(_r: Ricerca) -> Esito:
        raise NonRaggiungibile("HTTP 503")

    def buona(_r: Ricerca) -> Esito:
        return Esito("francia", [Impresa(nome="Alfa", paese="FR")], "1")

    monkeypatch.setattr(ricerca.registri_uk_lei, "cerca_lei", ferma)
    monkeypatch.setattr(ricerca.registri, "cerca", buona)
    c = Criteri(paese="FR", ruolo="buyer", nace="46.37", termine="café")
    esito = ricerca.cerca(Ricerca(c, IMP), deposito)
    assert len(esito.righe) == 1 and "GLEIF" in esito.avvisi[0]


def test_paese_senza_fonti_lo_dice(deposito: ArchivioFile) -> None:
    esito = ricerca.cerca(Ricerca(Criteri(paese="JP", ruolo="buyer", nace="46.37"), IMP), deposito)
    assert not esito.righe and "Nessuna fonte" in esito.avvisi[0]


def test_fonte_spenta_non_si_usa(deposito: ArchivioFile) -> None:
    c = Criteri(paese="FR", nace="46.37", termine="vin")
    imp = Impostazioni(fonti={"francia": False})
    assert list(ricerca.fonti_adatte(Ricerca(c, imp), deposito, [])) == ["gleif"]


def test_hvd_csv_e_xml() -> None:
    testo = "Ragione Sociale;Codice Fiscale;CAP;Stato impresa\nAlfa srl;01234567890;00100;ATTIVA\nX;12;;\n"
    (uno,) = hvd.leggi_file(testo.encode("cp1252"))
    assert (uno.nome, uno.numero, uno.cap, uno.stato) == ("Alfa srl", "01234567890", "00100", "parziale")  # fmt: skip
    with pytest.raises(hvd.FileNonValido):
        hvd.leggi_file(b'<!DOCTYPE a [<!ENTITY x "y">]><imprese>&x;</imprese>')
    with pytest.raises(hvd.FileNonValido):
        hvd.leggi_file(b"")


def test_dati_registrati_presenti() -> None:
    assert lista(DATI, "HMRC", "value")


def test_omonime_con_numeri_diversi_restano_distinte() -> None:
    def alfa(numero: str, cap: str, registro: str = "R") -> Impresa:
        return Impresa(nome="Alfa SAS", paese="FR", registro=registro, numero=numero, cap=cap)

    righe = [alfa("1", "75001"), alfa("2", "69001"), alfa("1", "75001"), alfa("LEI9", "69001", "L")]
    uscite = ricerca.unisci_doppioni(righe)
    assert [(i.numero, i.cap) for i in uscite] == [("1", "75001"), ("2", "69001")]


def test_lei_non_rinnovato_non_vale(monkeypatch: pytest.MonkeyPatch) -> None:
    dati: object = json.loads(json.dumps(DATI["LEI"]).replace('"ISSUED"', '"LAPSED"'))
    risposte(monkeypatch, registri_uk_lei, dati)
    esito = registri_uk_lei.cerca_lei(Ricerca(Criteri(paese="IE", termine="coffee"), IMP))
    assert esito.righe == []


def test_ricerca_per_citta_esclude_le_altre_sedi(monkeypatch: pytest.MonkeyPatch) -> None:
    def francese(citta: str) -> Json:
        sede = {"libelle_commune": citta, "adresse": f"1 RUE X {citta}"}
        return {"siren": "005680575", "nom_complet": f"HUILE {citta}", "siege": sede}

    dato = {"results": [francese("PARIS"), francese("LYON")], "total_results": 2}
    fatte = risposte(monkeypatch, registri, dato)
    esito = registri.cerca(Ricerca(Criteri(paese="FR", nace="46.33", luogo="Parigi"), IMP))
    assert [i.citta for i in esito.righe] == ["PARIS"]
    assert fatte[0].parametri["q"] == "Paris"


def test_hmrc_conserva_le_pagine_gia_lette(monkeypatch: pytest.MonkeyPatch) -> None:
    prima: object = {
        "value": [voce("1", "ALFA LTD", 202608)],
        "@odata.nextLink": dogane.HMRC + "/2",
    }
    coda: list[object] = [{"value": [{"Hs6Description": "Pasta"}]}, prima]

    def finta(_r: Richiesta, _ore: int = 0) -> object:
        if not coda:
            raise NonRaggiungibile("tempo esaurito")
        return coda.pop(0)

    monkeypatch.setattr(dogane, "chiedi_json", finta)
    esito = dogane.cerca_hmrc(Ricerca(Criteri(paese="GB", hs="190219"), IMP))
    assert len(esito.righe) == 1 and "in parte" in esito.avviso


def test_francia_usa_le_sottoclassi_nazionali() -> None:
    assert classi_francesi("46.73") == "46.73A,46.73B"
    assert classi_francesi("46.34") == "46.34Z"


def test_nace_nuova_e_ripiego_sul_nome(monkeypatch: pytest.MonkeyPatch) -> None:
    chieste: list[object] = []

    def finto(richiesta: Richiesta, _ore: int) -> object:
        corpo = cast("dict[str, object]", richiesta.corpo)
        chieste.append(corpo.get("czNace") or corpo["obchodniJmeno"])
        if corpo.get("czNace") == ["46500"]:
            raise NonRaggiungibile("troppi risultati")
        trovata = {"obchodniJmeno": "Nábytek Praha s.r.o.", "ico": "1"}
        per_nome = "obchodniJmeno" in corpo
        return {"ekonomickeSubjekty": [trovata] if per_nome else [], "pocetCelkem": int(per_nome)}

    monkeypatch.setattr(registri, "chiedi_json", finto)
    for nace in ("46.65", "46.51"):
        c = Criteri(paese="CZ", ruolo="buyer", nace=nace, termine="nábytek")
        esito = registri.cerca(Ricerca(c, IMP))
        # Il rifiuto del registro si dichiara, e un esito con avviso non va in archivio.
        assert (len(esito.righe), bool(esito.avviso)) == (1, nace == "46.51")
    # 46.65 è diventata 46.47, 46.51 è diventata 46.50.
    assert chieste == [["46470"], "nábytek", ["46500"], "nábytek"]
    gruppo = registri.cerca(Ricerca(Criteri(paese="NO", ruolo="buyer", nace="46.7"), IMP))
    assert not gruppo.righe and "quattro cifre" in gruppo.avviso


def test_la_categoria_di_google_non_resta_dopo_l_unione_con_un_registro() -> None:
    from app import ricerca
    from app.modelli import Impresa

    google = Impresa(
        nome="Rossi", paese="IT", attivita="Ristorante", solo_google=True, telefono="+39 1"
    )
    registro = Impresa(nome="Rossi", paese="IT", attivita="Produzione di pasta", numero="RM1")
    for a, b in ((google, registro), (registro.model_copy(), google.model_copy())):
        unita = ricerca._unisci(a.model_copy(), b.model_copy())  # pyright: ignore[reportPrivateUsage]
        assert unita.attivita == "Produzione di pasta" and not unita.solo_google
    senza = ricerca._unisci(google.model_copy(), Impresa(nome="Rossi", paese="IT"))  # pyright: ignore[reportPrivateUsage]
    assert senza.attivita == ""


def test_hmrc_periodo_lungo_resta_nei_mesi_di_una_scheda(monkeypatch: pytest.MonkeyPatch) -> None:
    """48 mesi chiesti: la scheda ne tiene 24, quindi la ricerca parte dagli ultimi 24."""
    voci = [voce("1", "ALFA LTD", m) for m in range(202201, 202213)]
    fatte = risposte(monkeypatch, dogane, {"value": [{"Hs6Description": "Pasta"}]}, {"value": voci})
    c = Criteri(paese="GB", ruolo="buyer", hs="190219", da_mese=202201, a_mese=202512)
    dogane.cerca_hmrc(Ricerca(c, IMP))
    assert "202401" in fatte[1].parametri["$filter"]


@pytest.mark.parametrize(("quanti", "frasi"), [(1, 2), (12, 1)])
def test_google_con_pochi_luoghi_cerca_nella_lingua_del_paese(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile, quanti: int, frasi: int
) -> None:
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "x")
    posti = [luogo(f"Kaffee {k}") | {"id": str(k)} for k in range(quanti)]
    chieste: list[str] = []

    def finto(*_a: object, **k: Any) -> httpx.Response:
        chieste.append(k["json"]["textQuery"])
        return httpx.Response(200, json={"places": posti})

    monkeypatch.setattr(rete.httpx, "request", finto)
    c = Criteri(paese="AT", ruolo="buyer", prodotto="caffè", termine="kaffee")
    esito = territorio.cerca_google(Ricerca(c, IMP), deposito)
    assert chieste == ["distributori caffè Austria", "Großhandel kaffee Austria"][:frasi]
    assert len(esito.righe) == quanti  # Nessun doppione tra le due frasi.
