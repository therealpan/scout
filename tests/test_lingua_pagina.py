"""Catalogo inglese dell'interfaccia: ogni testo fisso della pagina ha la sua traduzione."""

import html
import json
import re
import shutil
from pathlib import Path

import pytest

from app.modelli import _FONTI_EN, FONTI

PAGINA = Path(__file__).parent.parent / "scout"
JS = PAGINA / "js"
VOCE = re.compile(r'^\s*("(?:[^"\\]|\\.)*"): ("(?:[^"\\]|\\.)*"),$', re.M)
CHIAMATA = re.compile(r'(?<![\w.])t\(\s*"((?:[^"\\]|\\.)*)"')
SEGNAPOSTI = re.compile(r"\{(\w+)\}")


def catalogo() -> dict[str, str]:
    testo = (JS / "en.js").read_text(encoding="utf-8")
    return {json.loads(k): json.loads(v) for k, v in VOCE.findall(testo)}


def chiavi_nel_codice() -> set[str]:
    """I testi letterali passati a t() e le voci delle fonti mostrate con t()."""
    trovate: set[str] = set()
    for file in JS.glob("*.js"):
        if file.name != "en.js":
            trovate |= {
                json.loads(f'"{k}"') for k in CHIAMATA.findall(file.read_text(encoding="utf-8"))
            }
    fonti = (JS / "fonti.js").read_text(encoding="utf-8")
    for nome, testo in re.findall(r'\["([^"]+)", "([^"]+)", "https', fonti):
        trovate |= {nome, testo}
    return trovate


def chiavi_della_pagina() -> set[str]:
    """Elementi con data-t e attributi elencati in data-t-attr di index.html."""
    pagina = (PAGINA / "index.html").read_text(encoding="utf-8")
    trovate = {
        html.unescape(m.group(1).strip()) for m in re.finditer(r"<[^>]*\sdata-t>([^<]+)<", pagina)
    }
    for tag in re.findall(r"<[^>]*data-t-attr=\"[^\"]+\"[^>]*>", pagina):
        for nome in re.search(r'data-t-attr="([^"]+)"', tag).group(1).split():
            trovate.add(html.unescape(re.search(rf'\s{nome}="([^"]*)"', tag).group(1)))
    return trovate


def test_ogni_testo_della_pagina_ha_la_traduzione() -> None:
    mancanti = sorted((chiavi_nel_codice() | chiavi_della_pagina()) - catalogo().keys())
    assert not mancanti, mancanti


def test_segnaposti_uguali() -> None:
    diversi = [
        k for k, v in catalogo().items() if set(SEGNAPOSTI.findall(k)) != set(SEGNAPOSTI.findall(v))
    ]
    assert not diversi, diversi


def test_nomi_delle_fonti_come_sul_server() -> None:
    """La pagina confronta i nomi tradotti con quelli che il server manda nella stessa lingua."""
    en = catalogo()
    for codice, nome in FONTI.items():
        assert en.get(nome, nome) == _FONTI_EN.get(codice, nome), nome


def test_nomi_dei_prodotti() -> None:
    prodotti = json.loads(
        (Path(__file__).parent.parent / "app" / "dati" / "prodotti_en.json").read_text(
            encoding="utf-8"
        )
    )
    en = catalogo()
    assert {k: en.get(k) for k in prodotti} == prodotti


@pytest.mark.skipif(shutil.which("node") is None, reason="node non installato")
def test_traduzione_nella_pagina() -> None:
    """Voci proprie del catalogo soltanto, valore salvato non valido ignorato."""
    from tests.test_settore import node

    codice = (
        "const voci = {}; globalThis.localStorage = {getItem: (k) => voci[k] ?? null, setItem: (k, v) => { voci[k] = v; }};"
        "voci['scout-lingua'] = 'en';"
        "const l = await import('./scout/js/lingua.js');"
        "const prima = [l.t('constructor'), l.t('Esporta'), l.t('Lista ({n})', {n: 3}), l.scelta()];"
        "voci['scout-lingua'] = 'klingon';"
        "console.log(JSON.stringify([...prima, l.scelta(), l.lingua()]));"
    )
    assert node(codice) == ["constructor", "Export", "List (3)", "en", "", "it"]


def test_virgolette_inglesi() -> None:
    """In inglese le citazioni usano “ ”, non le caporali italiane."""
    server = json.loads(
        (Path(__file__).parent.parent / "app" / "dati" / "en.json").read_text(encoding="utf-8")
    )
    caporali = [v for v in [*catalogo().values(), *server.values()] if "«" in v or "»" in v]
    assert not caporali, caporali


@pytest.mark.skipif(shutil.which("node") is None, reason="node non installato")
def test_domini_leggibili() -> None:
    """xn-- diventa leggibile; alfabeti mescolati, cirillico ed etichette non valide restano come sono."""
    from tests.test_settore import node

    codice = (
        "const d = await import('./scout/js/dominio.js');"
        "console.log(JSON.stringify([d.nomeDominio('xn--grden-mra.fi'), d.nomeDominio('www.xn--mnchen-3ya.de'),"
        "d.nomeDominio('xn--80ak6aa92e.com'), d.nomeDominio('xn--pple-43d.com'), d.nomeDominio('xn--zz!.it'),"
        "d.indirizzoLeggibile('https://xn--grden-mra.fi/kontakt?x=1'), d.indirizzoLeggibile('mailto:a@b.it'),"
        "d.nomeDominio('example.com')]));"
    )
    assert node(codice) == [
        "gården.fi",
        "www.münchen.de",
        "xn--80ak6aa92e.com",
        "xn--pple-43d.com",
        "xn--zz!.it",
        "https://gården.fi/kontakt?x=1",
        "mailto:a@b.it",
        "example.com",
    ]
