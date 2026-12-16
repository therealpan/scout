# pyright: strict
"""Ricerche in Italia: zone, OpenStreetMap per nome, ripiego su GLEIF, conferma InfoCamere, avvisi."""

import pytest

from app import hvd, osm_nomi, registri_uk_lei, ricerca, verifica
from app.archivio import ArchivioFile
from app.fonti_base import Esito, Ricerca
from app.interprete import leggi
from app.mazzo import Mazzo, usa
from app.modelli import FONTI, Criteri, Impostazioni, Impresa
from app.modello_ai import _valida  # pyright: ignore[reportPrivateUsage]
from app.rete import NonRaggiungibile, Richiesta
from app.zone_it import zona

IMP = Impostazioni()
TOKEN = Mazzo("admin", comuni={"infocamere": "token-di-prova"})
XML = (
    '<imprese><dati-impresa denominazione="ALFA PASTA S.R.L." c-fiscale="07643520567" '
    'c-statoimpresa="{stato}" c-nace="10.73"><indirizzo via="ROMA" cap="80054" comune="GRAGNANO"/>'
    "</dati-impresa></imprese>"
)


def pastifici(luogo: str = "Campania", ruolo: str = "supplier") -> Ricerca:
    c = {"paese": "IT", "ruolo": ruolo, "termine": "pastificio", "luogo": luogo, "nace": "10.73"}
    return Ricerca(Criteri.model_validate(c), IMP)


@pytest.mark.parametrize(
    ("luogo", "suddivisione", "cap", "dentro"),
    [
        ("Campania", "IT-NA", "", True),
        ("Campania", "IT-72", "", True),
        ("Campania", "", "80054", True),
        ("Campania", "IT-MI", "80054", False),
        ("provincia di Milano", "IT-25", "20099", True),
        ("provincia di Milano", "IT-25", "24100", False),
        ("Brianza", "", "20831", True),
        ("Valle d\u2019Aosta", "IT-AO", "", True),
        ("provincia di Reggio nell'Emilia", "IT-RE", "", True),
        ("provincia di Forlì", "", "47121", True),
    ],
)
def test_zona(luogo: str, suddivisione: str, cap: str, dentro: bool) -> None:
    z = zona(luogo)
    assert z and z.contiene(suddivisione, cap) is dentro


def test_comune_qualunque_non_e_una_zona() -> None:
    assert zona("Sassuolo") is None and zona("") is None and zona("Milano") is None
    assert (
        "provincia di Milano" in ricerca.note(pastifici("Milano").criteri, ricerca.Risultato())[0]
    )


def test_cap_condiviso_fra_province_non_decide() -> None:
    z = zona("provincia di Pordenone")
    assert z and not z.contiene("", "33100", "Udine") and z.contiene("IT-PN", "33170")


@pytest.mark.parametrize(
    ("frase", "luogo"),
    [
        ("produttori di pasta in Campania", "Campania"),
        ("produttori di pasta in Emilia-Romagna, Italia", "Emilia-Romagna"),
        ("mobilifici in Brianza", "Brianza"),
        ("produttori di pasta in provincia di Milano", "provincia di Milano"),
        ("produttori di pasta a Milano", "Milano"),
    ],
)
def test_luogo_capito_senza_modello(frase: str, luogo: str) -> None:
    campi = leggi(frase).campi
    assert (campi["paese"], campi["luogo"]) == ("IT", luogo)


def voce_lei(nome: str, provincia: str) -> object:
    sede = {"country": "IT", "region": provincia, "city": "X", "postalCode": ""}
    soggetto = {
        "legalName": {"name": nome}, "status": "ACTIVE", "category": "GENERAL",
        "legalAddress": sede, "registeredAs": "07643520567",
    }  # fmt: skip
    return {
        "id": f"{len(nome):020d}",
        "attributes": {"entity": soggetto, "registration": {"status": "ISSUED"}},
    }


def test_gleif_filtra_per_regione_e_conserva_il_codice_fiscale(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    voci = [
        voce_lei("PASTIFICIO ALFA SRL", "IT-NA"),
        voce_lei("PASTIFICIO BETA SRL", "IT-MI"),
        voce_lei("PASTIFICIO GAMMA SRL IN LIQUIDAZIONE", "IT-NA"),
    ]

    def finto(_r: Richiesta, _ore: int = 0) -> object:
        return {"data": voci, "meta": {"pagination": {"total": 3, "lastPage": 1}}}

    monkeypatch.setattr(registri_uk_lei, "chiedi_json", finto)
    esito = registri_uk_lei.cerca_lei(pastifici())
    assert [(i.nome, i.cf, i.piva) for i in esito.righe] == [
        ("PASTIFICIO ALFA SRL", "07643520567", "")
    ]
    assert "in Campania" in esito.passo


def luogo_osm(nome: str, chiave: str, valore: str, cap: str = "80054") -> object:
    p = {
        "name": nome, "osm_key": chiave, "osm_value": valore, "osm_id": 7, "osm_type": "W",
        "countrycode": "IT", "city": "Gragnano", "postcode": cap, "state": "Campania",
    }  # fmt: skip
    return {"properties": p}


def photon(monkeypatch: pytest.MonkeyPatch, *luoghi: object) -> None:
    def finto(r: Richiesta, _ore: int = 0) -> object:
        if "layer" in r.parametri:
            return {"features": [{"properties": {"extent": [13.7, 41.5, 15.8, 39.9]}}]}
        assert "bbox=13.7%2C39.9%2C15.8%2C41.5" in r.url
        return {"features": list(luoghi)}

    monkeypatch.setattr(osm_nomi, "chiedi_json", finto)


def test_osm_per_nome_tiene_solo_imprese_della_zona(monkeypatch: pytest.MonkeyPatch) -> None:
    photon(
        monkeypatch,
        luogo_osm("Pastificio Alfa", "building", "industrial"),
        luogo_osm("Pastificio", "shop", "pasta"),
        luogo_osm("Ex Pastificio Beta", "landuse", "industrial"),
        luogo_osm("Pastificio Gamma", "highway", "bus_stop"),
        luogo_osm("Pastificio Delta", "craft", "pasta", cap="20100"),
        luogo_osm("Via del Pastificio", "building", "residential"),
    )
    (i,) = osm_nomi.cerca(pastifici()).righe
    assert i.nome == "Pastificio Alfa" and i.attivita.startswith("Stabilimento")
    assert i.evidenze[0].url == "https://www.openstreetmap.org/way/7"


def test_negozi_solo_a_chi_chiede_esercizi(monkeypatch: pytest.MonkeyPatch) -> None:
    negozio = luogo_osm("Caffè Centrale", "shop", "coffee")
    torrefazione = luogo_osm("Torrefazione Caffè Alfa", "shop", "coffee")
    photon(monkeypatch, negozio, torrefazione)
    for ruolo, attesi in (("buyer", 1), ("tutti", 2)):
        c = Criteri.model_validate(
            {"paese": "IT", "ruolo": ruolo, "termine": "caffè", "luogo": "Campania"}
        )
        assert len(osm_nomi.cerca(Ricerca(c, IMP)).righe) == attesi


def alfa(n: int, attivita: str = "Stabilimento", registro: str = "") -> Impresa:
    return Impresa(nome=f"Pastificio {n}", paese="IT", attivita=attivita, registro=registro)


def fonti(monkeypatch: pytest.MonkeyPatch, osm: list[Impresa], lei: list[Impresa]) -> list[str]:
    viste: list[str] = []

    def cerca_osm(_r: Ricerca) -> Esito:
        viste.append("osm")
        return Esito("osm", osm, "passo")

    def cerca_lei(_r: Ricerca) -> Esito:
        viste.append("gleif")
        return Esito("gleif", lei, "passo")

    monkeypatch.setattr(ricerca.osm_nomi, "cerca", cerca_osm)
    monkeypatch.setattr(ricerca.registri_uk_lei, "cerca_lei", cerca_lei)
    return viste


def test_gleif_solo_se_le_altre_fonti_danno_poco(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    viste = fonti(monkeypatch, [alfa(n) for n in range(30)], [])
    r = ricerca.cerca(pastifici(), deposito, [])
    assert viste == ["osm"] and not ricerca.note(pastifici().criteri, r)

    viste = fonti(monkeypatch, [alfa(n, "Negozio") for n in range(30)], [])
    ricerca.cerca(pastifici(), deposito, [])
    assert viste == ["osm", "gleif"]


def test_ripiego_su_gleif_dichiarato(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    fonti(monkeypatch, [alfa(1)], [alfa(2, registro=FONTI["gleif"])])
    r = ricerca.cerca(pastifici("provincia di Napoli"), deposito, [])
    ripiego, ampliare = ricerca.note(pastifici("provincia di Napoli").criteri, r)
    assert len(r.righe) == 2 and "GLEIF" in ripiego
    assert "NACE 10.73 e CAP 800 e 801" in ampliare and "Google Places" in ampliare


def test_zero_risultati_mai_in_silenzio(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    fonti(monkeypatch, [], [])
    r = ricerca.cerca(pastifici(), deposito, [])
    prima = ricerca.note(pastifici().criteri, r)[0]
    assert "OpenStreetMap" in prima and "GLEIF" in prima and "passo" in prima
    estero = ricerca.Risultato(passi=[(FONTI["gleif"], "passo")])
    assert ricerca.note(Criteri(paese="DE", termine="pasta"), estero)


def verifica_hvd(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile, i: Impresa, stato: str = "Attiva"
) -> Impresa:
    def risponde(_r: Richiesta) -> object:
        return type("R", (), {"content": XML.format(stato=stato).encode()})()

    monkeypatch.setattr(hvd, "chiedi", risponde)
    spente = Impostazioni(fonti={"gleif": False, "siti": False, "vies": False})
    with usa(TOKEN):
        return verifica.completa(i, spente, deposito)


def test_infocamere_conferma_per_codice_fiscale_e_nome(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    i = Impresa(nome="Alfa Pasta srl", paese="IT", piva="IT07643520567")
    fatta = verifica_hvd(monkeypatch, deposito, i.model_copy())
    assert (fatta.stato, fatta.registro) == ("verificata", FONTI["infocamere"])
    assert fatta.numero == "07643520567" and fatta.citta == "GRAGNANO"

    cessata = verifica_hvd(monkeypatch, deposito, i.model_copy(), "Cessata")
    assert cessata.stato == "parziale"

    altra = i.model_copy(update={"nome": "Beta Pasta srl"})
    assert verifica_hvd(monkeypatch, deposito, altra).stato == "non_verificata"


def test_token_infocamere_scaduto_non_ferma_la_verifica(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    def scaduto(_r: Richiesta) -> object:
        raise NonRaggiungibile("api: HTTP 401")

    monkeypatch.setattr(hvd, "chiedi", scaduto)
    spente = Impostazioni(fonti={"gleif": False, "siti": False, "vies": False})
    i = Impresa(nome="Alfa Pasta srl", paese="IT", piva="IT07643520567")
    with usa(TOKEN):
        fatta = verifica.completa(i, spente, deposito)
    assert not fatta.controllata and "da ripetere" in fatta.evidenze[-1].nota


def test_varianti_solo_per_l_italia() -> None:
    proposta = {"paese": "IT", "varianti": "Mobili, mobilificio; arredo <b> x"}
    assert _valida(proposta)["varianti"] == "mobili mobilificio arredo"
    assert "varianti" not in _valida(proposta | {"paese": "FR"})


def test_sedi_diverse_non_si_fondono() -> None:
    osm = Impresa(nome="Pastificio Alfa", paese="IT", citta="Napoli", cap="80133")
    lei = Impresa(
        nome="PASTIFICIO ALFA SRL", paese="IT", citta="Gragnano", cap="80054",
        registro=FONTI["gleif"], numero="X",
    )  # fmt: skip
    assert len(ricerca.unisci_doppioni([osm, lei])) == 2
    vicina = osm.model_copy(update={"citta": "Gragnano", "cap": "80050"})
    assert len(ricerca.unisci_doppioni([vicina, lei])) == 1


def test_photon_guasto_in_parte_conserva_le_righe(monkeypatch: pytest.MonkeyPatch) -> None:
    volte = 0

    def finto(r: Richiesta, _ore: int = 0) -> object:
        nonlocal volte
        if "layer" in r.parametri:
            return {"features": [{"properties": {"extent": [13.7, 41.5, 15.8, 39.9]}}]}
        volte += 1
        if volte > 1:
            raise NonRaggiungibile("photon: HTTP 429")
        return {"features": [luogo_osm("Pastificio Alfa", "craft", "pasta")]}

    monkeypatch.setattr(osm_nomi, "chiedi_json", finto)
    esito = osm_nomi.cerca(pastifici())
    assert len(esito.righe) == 1 and "in parte" in esito.avviso


def test_osm_in_inglese_ordina_senza_errori(monkeypatch: pytest.MonkeyPatch) -> None:
    """L'attività è tradotta: l'ordine delle categorie non deve cercarla in italiano."""
    from app import lingua

    photon(
        monkeypatch,
        luogo_osm("Pastificio Alfa", "building", "industrial"),
        luogo_osm("Pastificio Beta", "craft", "pasta"),
    )
    with lingua.usa("en"):
        righe = osm_nomi.cerca(pastifici()).righe
    assert len(righe) == 2
