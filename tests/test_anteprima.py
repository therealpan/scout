# pyright: strict
"""Anteprima del sito nella scheda: dati dalla prima pagina, solo immagini https, firma compatibile."""

from bs4 import BeautifulSoup

from app import accesso, sito
from app.esporta import _json  # pyright: ignore[reportPrivateUsage]
from app.modelli import Criteri, Impresa

PAGINA = """<html><head><title>Mobilificio Rossi</title>
<meta property="og:image" content="/img/vetrina.jpg">
<link rel="icon" href="http://rossi.it/favicon.png"></head><body>Divani</body></html>"""


def test_anteprima_dalla_prima_pagina() -> None:
    lettura = sito.Lettura()
    sito._anteprima(lettura, BeautifulSoup(PAGINA, "html.parser"), "https://www.rossi.it/chi-siamo")  # pyright: ignore[reportPrivateUsage]
    assert lettura.titolo == "Mobilificio Rossi"
    assert lettura.immagine == "https://www.rossi.it/img/vetrina.jpg"
    assert lettura.icona == ""  # Un'icona su http non si mostra in una pagina https.


def test_liste_firmate_prima_e_esportazione(monkeypatch: object) -> None:
    import pytest

    assert isinstance(monkeypatch, pytest.MonkeyPatch)
    monkeypatch.setenv("SCOUT_SEGRETO", "prova-prova-prova-prova-prova-prova")
    firmata = accesso.firma_impresa(Impresa(nome="Rossi", sito_titolo="Rossi"))
    assert accesso.impresa_autentica(firmata)
    assert not accesso.impresa_autentica(
        firmata.model_copy(update={"sito_immagine": "https://x.it/a.jpg"})
    )
    assert b"sito_titolo" not in _json([firmata], Criteri(), "prova")


def test_profili_social_dal_sito() -> None:
    from app.rete import Pagina

    html = """<a href="https://www.linkedin.com/company/rossi-mobili/">in</a>
    <a href="https://www.facebook.com/sharer/sharer.php?u=x">condividi</a>
    <a href="https://it.linkedin.com/company/rossi-mobili">in</a><a href="https://instagram.com/rossimobili">ig</a><a href="https://www.facebook.com/">fb</a>"""
    lettura = sito.Lettura()
    sito._assorbi(lettura, Pagina("https://www.rossi.it/", html, 200), "IT")  # pyright: ignore[reportPrivateUsage]
    assert lettura.social == [
        "https://www.linkedin.com/company/rossi-mobili",
        "https://instagram.com/rossimobili",
    ]


def test_coordinate_dalle_fonti() -> None:
    from app import territorio

    g = territorio._impresa_google(
        {"displayName": {"text": "A"}, "location": {"latitude": 43.8, "longitude": 7.7}}
    )  # pyright: ignore[reportPrivateUsage]
    o = territorio._impresa_osm(
        {"type": "way", "id": 1, "center": {"lat": 45.1, "lon": 9.2}, "tags": {"name": "B"}}, "IT"
    )  # pyright: ignore[reportPrivateUsage]
    # Le posizioni di Google non si conservano: solo OpenStreetMap dà coordinate alla lista.
    assert (g.lat, g.lon, o.lat, o.lon) == (0, 0, 45.1, 9.2)


def test_scheda_google_contata_contro_il_tetto(tmp_path: object) -> None:
    from pathlib import Path

    from app import google_scheda
    from app.archivio import ArchivioFile
    from app.modelli import Impostazioni

    assert isinstance(tmp_path, Path)
    archivio, imp = ArchivioFile(tmp_path), Impostazioni(google_scheda_mese=1)
    assert google_scheda.apertura(archivio, imp, "abcdefghij12") == {"ok": True, "avviso": ""}
    oltre = google_scheda.apertura(archivio, imp, "abcdefghij12")
    assert oltre["ok"] is False and "tetto" in str(oltre["avviso"])
    assert google_scheda.apertura(archivio, imp, "../x") == {"ok": False, "avviso": ""}
    assert Impostazioni().google_scheda_mese == 9000


def test_firma_della_coppia_pertinenza_motivo_resta_quella_di_prima() -> None:
    import json as j

    from app import accesso
    from app.modelli import Impresa

    i = Impresa(nome="Rossi", paese="IT", pertinenza="pertinente", perche="")
    campi = i.model_dump(
        exclude={"firma", *(k for k in accesso.AGGIUNTI if k not in ("pertinenza", "perche"))}
    )
    vecchia = accesso._firma("impresa", j.dumps(campi, ensure_ascii=False, sort_keys=True).encode())  # pyright: ignore[reportPrivateUsage]
    assert accesso.impresa_autentica(i.model_copy(update={"firma": vecchia}))


def test_profilo_social_con_dominio_finto_scartato() -> None:
    assert not sito.SOCIAL.match("https://instagram.com.truffa.it/rossi")
    assert not sito.SOCIAL.match("https://www.facebook.com@truffa.it/rossi")
    assert sito.SOCIAL.match("https://www.facebook.com/profile.php?id=123")
    assert sito.SOCIAL.match("https://www.youtube.com/@rossimobili")


def test_il_json_non_porta_il_motivo_del_giudizio() -> None:
    import json as j

    from app import esporta
    from app.modelli import Criteri, Impresa

    i = Impresa(
        nome="Rossi", paese="IT", pertinenza="pertinente", perche="Ristorante (da Google Maps)"
    )
    riga = j.loads(esporta._json([i], Criteri(), "Prova"))["imprese"][0]  # pyright: ignore[reportPrivateUsage]
    assert "perche" not in riga and riga["pertinenza"] == "pertinente"
