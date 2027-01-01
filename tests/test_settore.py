# pyright: strict
"""Settore e ruolo rispettati: «farmaceutiche» non sono le farmacie. Esclusioni sulla lista."""

import json
import shutil
import subprocess
from pathlib import Path

import httpx
import pytest
from test_fonti import luogo

from app import dialogo, hvd, rete, ricerca, territorio
from app.archivio import ArchivioFile
from app.dialogo import Messaggio, rispondi
from app.fonti_base import Ricerca
from app.interprete import completa_da_prodotto
from app.mazzo import Mazzo, usa
from app.modelli import Criteri, Impostazioni, Impresa

IMP = Impostazioni(modello_attivo=False)
# Come nella lista ottenuta a Sanremo il 15/12/2026.
SANREMO = Criteri(
    paese="IT", ruolo="tutti", prodotto="farmaci", luogo="Sanremo", osm="amenity=pharmacy"
)


@pytest.mark.parametrize(
    ("frase", "ruolo", "prodotto", "osm"),
    [
        ("Imprese farmaceutiche a Sanremo", "supplier", "farmaci", ""),
        ("Industria farmaceutica in Lombardia", "supplier", "farmaci", ""),
        ("Farmacie a Sanremo", "tutti", "farmacie", "amenity=pharmacy"),
        ("Distributori farmaceutici in Liguria", "buyer", "farmaci", ""),
        ("Industrie alimentari in Emilia-Romagna", "supplier", "prodotti alimentari", ""),
        ("Supermercati a Milano", "tutti", "supermercati", "shop=supermarket"),
        ("Produttori farmaceutici a Sanremo, escludi le farmacie", "supplier", "farmaci", ""),
        ("Negozi di prodotti farmaceutici a Sanremo", "tutti", "farmaci", ""),
        ("Negozi di arredamento industriale a Milano", "tutti", "", "shop=furniture"),
    ],
)  # fmt: skip
def test_settore_e_ruolo(frase: str, ruolo: str, prodotto: str, osm: str) -> None:
    r = rispondi(Messaggio(testo=frase), IMP)
    assert (r.criteri.ruolo, r.criteri.osm) == (ruolo, osm)
    assert r.criteri.prodotto == prodotto or not prodotto


def test_farmaceutiche_codice_della_produzione() -> None:
    c = completa_da_prodotto(Criteri(paese="IT", ruolo="supplier", prodotto="farmaci"))
    assert (c.nace, c.osm) == ("21.20", "")


def test_il_tutti_del_modello_non_vince_su_industria(monkeypatch: pytest.MonkeyPatch) -> None:
    def finto(_t: str, _c: Criteri, _m: str, _s: object) -> dict[str, object]:
        return {"paese": "IT", "ruolo": "tutti", "prodotto": "farmacie", "luogo": "Sanremo", "osm": "amenity=pharmacy"}  # fmt: skip

    monkeypatch.setattr(dialogo.modello_ai, "interpreta", finto)
    with usa(Mazzo("admin", comuni={"openrouter": "x"})):
        r = rispondi(Messaggio(testo="Imprese farmaceutiche a Sanremo"), Impostazioni())
    assert (r.azione, r.criteri.ruolo, r.criteri.prodotto) == ("cerca", "supplier", "farmaci")
    assert (r.criteri.nace, r.criteri.osm) == ("21.20", "")


@pytest.mark.parametrize(
    ("frase", "esclusi"),
    [
        ("ho detto farmaceutiche, non farmacie, escludi le farmacie dalla lista", "farmacie"),
        ("togli supermercati e coop", "supermercati, coop"),
        ("Escludi anche gli alimentari.", "alimentari"),
        ("togli il supermercato", "supermercato"),
        ("escludi i laboratori", "laboratori"),
        ("togli l'ospedale", "ospedale"),
    ],
)
def test_escludere_filtra_senza_rifare(frase: str, esclusi: str) -> None:
    r = rispondi(Messaggio(testo=frase, criteri=SANREMO, imprese=24), IMP)
    assert (r.azione, r.criteri.escludi) == ("filtra", esclusi)
    assert r.criteri.model_copy(update={"escludi": ""}) == SANREMO
    assert "già" not in r.testo


def test_esclusioni_si_sommano_e_si_tolgono() -> None:
    prima = rispondi(Messaggio(testo="escludi le farmacie", criteri=SANREMO, imprese=24), IMP)
    poi = rispondi(Messaggio(testo="togli anche le coop", criteri=prima.criteri, imprese=15), IMP)
    assert poi.criteri.escludi == "farmacie, coop"
    via = rispondi(Messaggio(testo="togli i filtri", criteri=poi.criteri, imprese=12), IMP)
    assert via.criteri.escludi == ""


def test_togliere_un_filtro_non_e_un_esclusione() -> None:
    c = SANREMO.model_copy(update={"con_sito": True})
    r = rispondi(Messaggio(testo="togli il filtro sul sito", criteri=c, imprese=5), IMP)
    assert (r.criteri.con_sito, r.criteri.escludi) == (False, "")


def test_google_senza_negozi_se_si_cercano_produttori(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    posti = [
        luogo("Farmacia Bussana") | {"primaryType": "pharmacy"},
        luogo("Coop") | {"primaryType": "grocery_store"},
        luogo("Laboratori Riviera") | {"primaryType": "manufacturer"},
    ]
    monkeypatch.setattr(rete.httpx, "request", lambda *_a, **_k: httpx.Response(200, json={"places": posti}))  # fmt: skip
    with usa(Mazzo("admin", personali={"google": "chiave-di-prova-0000"})):
        for ruolo, attesi in (("supplier", 1), ("tutti", 3)):
            c = Criteri(paese="AT", ruolo=ruolo, prodotto="farmaci")
            assert len(territorio.cerca_google(Ricerca(c, IMP), deposito).righe) == attesi


NODE = shutil.which("node")


@pytest.mark.skipif(NODE is None, reason="serve node")
def test_lista_nasconde_le_escluse() -> None:
    righe = [
        {"nome": n, "attivita": a, "mesi": [], "cap": "18038"}
        for n, a in [("Farmacia Bussana", "Farmacia"), ("Farmaceutici Rossi Srl", ""), ("Deposito Farmaci", ""), ("Coop", "Alimentari"), ("Bianchi", "Farmacia"), ("Coop Liguria", ""), ("Verdi", "Forniture per farmacie")]
    ]  # fmt: skip
    lista = Path("scout/js/filtri.js").resolve().as_uri()
    codice = (
        f"const {{ visibili }} = await import({json.dumps(lista)});"
        f"const righe = {json.dumps(righe)};"
        "console.log(JSON.stringify(visibili({ righe, criteri: { escludi: 'farmacie, alimentari, coop liguria' } }).map((r) => r.nome)));"
    )
    assert node(codice) == ["Farmaceutici Rossi Srl", "Deposito Farmaci", "Verdi"]


@pytest.mark.parametrize(
    "frase", ["non escludere le farmacie", "elimina i duplicati", "niente male", "togli il limite"]
)
def test_non_e_un_esclusione(frase: str) -> None:
    r = rispondi(Messaggio(testo=frase, criteri=SANREMO, imprese=24), IMP)
    assert r.criteri.escludi == ""


def test_nuova_ricerca_con_esclusione_non_filtra_la_vecchia() -> None:
    frase = "cerca produttori di pasta a Parma, togli i supermercati"
    r = rispondi(Messaggio(testo=frase, criteri=SANREMO, imprese=24), IMP)
    assert (r.azione, r.criteri.prodotto, r.criteri.luogo) == ("cerca", "pasta", "Parma")
    assert r.criteri.escludi == "supermercati"


def test_esclusione_resta_nei_seguiti() -> None:
    c = SANREMO.model_copy(update={"ruolo": "supplier", "escludi": "farmacie", "osm": ""})
    r = rispondi(Messaggio(testo="e in Francia?", criteri=c, imprese=3), IMP)
    assert (r.criteri.paese, r.criteri.escludi) == ("FR", "farmacie")


def test_togliere_quelle_senza_sito_chiede_il_sito() -> None:
    r = rispondi(Messaggio(testo="togli le imprese senza sito", criteri=SANREMO, imprese=24), IMP)
    assert (r.criteri.con_sito, r.criteri.escludi) == (True, "")


def test_google_tiene_i_negozi_se_sono_cercati(
    monkeypatch: pytest.MonkeyPatch, deposito: ArchivioFile
) -> None:
    posti = [luogo("Esselunga") | {"primaryType": "supermarket"}]
    monkeypatch.setattr(rete.httpx, "request", lambda *_a, **_k: httpx.Response(200, json={"places": posti}))  # fmt: skip
    with usa(Mazzo("admin", personali={"google": "chiave-di-prova-0000"})):
        c = Criteri(paese="AT", ruolo="buyer", prodotto="supermercati")
        assert len(territorio.cerca_google(Ricerca(c, IMP), deposito).righe) == 1


def node(codice: str) -> object:
    uscita = subprocess.run([str(NODE), "--input-type=module", "-e", codice], capture_output=True, text=True, timeout=30)  # fmt: skip
    return json.loads(uscita.stdout or "null")


@pytest.mark.skipif(NODE is None, reason="serve node")
def test_conteggio_dice_cosa_e_cambiato() -> None:
    filtri = json.dumps(Path("scout/js/filtri.js").resolve().as_uri())
    codice = (
        f"const {{ differenza }} = await import({filtri});"
        "const [a, b, c] = [{}, {}, {}];"
        "console.log(JSON.stringify([differenza([a, b], [b, c]), differenza([a, b, c], [b]), differenza([a], [a])]));"
    )
    assert node(codice) == [
        "Ne ho tolte 1 e ne sono entrate 1: restano 2 imprese.",
        "Ne ho tolte 2: resta 1 impresa.",
        "Nessuna impresa è cambiata: resta 1 impresa.",
    ]


def test_farmaceutiche_comprendono_i_principi_attivi() -> None:
    c = Criteri(paese="IT", ruolo="supplier", prodotto="farmaci", nace="21.20", cap="18")
    imprese = [Impresa(nome=n, paese="IT", cap="18038", nace=k) for n, k in (("Attivi", "21.10.00"), ("Preparati", "21.20.09"), ("Farmacia", "47.73.10"))]  # fmt: skip
    assert [i.nome for i in hvd.filtra(imprese, c)] == ["Attivi", "Preparati"]
    assert "codice NACE 21.20 e 21.10" in ricerca._come_ampliare(c)  # pyright: ignore[reportPrivateUsage]
    altro = c.model_copy(update={"prodotto": "", "nace": "21.20"})
    assert [i.nome for i in hvd.filtra(imprese, altro)] == ["Preparati"]


@pytest.mark.parametrize(
    ("frase", "nace"),
    [
        ("Negozi di alimentari a Parma", "47.11"),
        ("grocery shops in Parma", "47.11"),
        ("grossisti di prodotti alimentari a Parma", "46.39"),
        ("produttori di alimentari a Parma", "10.89"),
    ],
)
def test_i_negozi_di_alimentari_hanno_il_codice_del_dettaglio(frase: str, nace: str) -> None:
    assert rispondi(Messaggio(testo=frase), IMP).criteri.nace == nace
