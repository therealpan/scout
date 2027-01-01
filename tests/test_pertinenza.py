# pyright: strict
"""Controllo di pertinenza e domande sulla lista («ma la coop??»)."""

import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest

from app import accesso, dialogo, pertinenza, web
from app.archivio import ArchivioFile
from app.mazzo import Mazzo, chiave, usa
from app.modelli import Criteri, Impostazioni, Impresa, nome_fonte

FARMACI = Criteri(paese="IT", ruolo="supplier", prodotto="farmaci", nace="21.20", luogo="Sanremo")
NODE = shutil.which("node")


def _righe() -> list[Impresa]:
    return [Impresa(nome=n, attivita=a) for n, a in (("Laboratorio C.T.", "Azienda farmaceutica"), ("Coop", "Alimentari"), ("Rossi Srl", ""))]  # fmt: skip


def test_il_giudizio_si_applica_a_ogni_impresa(monkeypatch: pytest.MonkeyPatch) -> None:
    visti: list[object] = []

    def finto(_i: str, dati: dict[str, object], *_: object, **__: object) -> dict[str, object]:
        visti.append((dati, chiave("openrouter")))
        return {"giudizi": [{"n": 0, "esito": "pertinente", "motivo": "produce farmaci"}, {"n": 1, "esito": "non_pertinente", "motivo": "negozio di alimentari"}, {"n": 7, "esito": "pertinente", "motivo": "fuori elenco"}, {"n": 2, "esito": "inventato", "motivo": ""}]}  # fmt: skip

    monkeypatch.setattr(pertinenza, "chiedi", finto)
    with usa(Mazzo("admin", comuni={"openrouter": "chiave-di-prova"})):
        righe = pertinenza.giudica(FARMACI, _righe(), "m")
    assert [(i.pertinenza, i.perche) for i in righe] == [("pertinente", "produce farmaci"), ("non_pertinente", "negozio di alimentari"), ("incerta", pertinenza.MANCA)]  # fmt: skip
    # I lotti girano in fili separati: la chiave deve arrivare anche lì.
    assert visti[0][1] == "chiave-di-prova"
    assert "produttori di farmaci (imprese che fabbricano" in str(visti[0][0])
    assert "Coop (negozio di alimentari)" in pertinenza.scartate(righe)


def test_senza_modello_le_imprese_restano_come_sono(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pertinenza, "configurato", lambda: False)
    assert pertinenza.giudica(FARMACI, _righe(), "m") == _righe()
    assert pertinenza.scartate(_righe()) == ""


def _chiedi(frase: str) -> dialogo.Risposta:
    m = dialogo.Messaggio(testo=frase, criteri=FARMACI, imprese=5)
    return dialogo.rispondi(m, Impostazioni(modello_attivo=False))


@pytest.mark.parametrize(
    ("frase", "nome"),
    [
        ("ma la coop??", "coop"),
        ("perché c'è Medi-Market?", "medi-market"),
        ("cosa ci fa l'ospedale di sanremo in lista?", "ospedale di sanremo"),
    ],
)
def test_domanda_su_un_impresa_della_lista(frase: str, nome: str) -> None:
    r = _chiedi(frase)
    assert (r.azione, r.nome) == ("perche", nome)


@pytest.mark.parametrize(
    "frase",
    ["e in Spagna?", "ma perché??", "perché proprio questi?", "ma a Milano?", "chi è Coop?"],
)
def test_non_e_una_domanda_su_un_impresa(frase: str) -> None:
    assert _chiedi(frase).azione != "perche"


def test_la_frase_dell_utente_esclude_solo_le_farmacie() -> None:
    r = _chiedi("escludi le farmacie, lascia solo le farmaceutiche")
    assert (r.azione, r.criteri.escludi) == ("filtra", "farmacie")


def test_ripeti_la_ricerca_e_scartate() -> None:
    assert _chiedi("ripeti la ricerca").azione == "cerca"
    assert _chiedi("mostra le scartate").criteri.scartate
    togli = _chiedi("togli le scartate")
    assert (togli.azione, togli.criteri.scartate, togli.criteri.escludi) == ("filtra", False, "")


@pytest.mark.skipif(NODE is None, reason="node non installato")
def test_pagina_spiega_e_nasconde_le_scartate() -> None:
    righe = [
        {
            "nome": "Coop",
            "attivita": "Alimentari",
            "pertinenza": "incerta",
            "perche": "nome generico",
            "evidenze": [{"titolo": "Google Places"}],
            "mesi": [],
            "cap": "",
        },
        {
            "nome": "Medi-Market",
            "attivita": "Negozio",
            "pertinenza": "non_pertinente",
            "perche": "negozio",
            "mesi": [],
            "cap": "",
        },
        {
            "nome": "Laboratorio C.T.",
            "attivita": "Farmaceutica",
            "pertinenza": "pertinente",
            "perche": "produce",
            "mesi": [],
            "cap": "",
        },
    ]
    codice = (
        "import {spiega, visibili, senzaControllo} from './scout/js/filtri.js';"
        f"const righe = {json.dumps(righe)};"
        "const v = (c) => visibili({righe, criteri: c}).map((x) => x.nome);"
        "console.log(JSON.stringify([v({}), v({scartate: true}), spiega({righe, criteri: {}}, 'coop'),"
        " spiega({righe, criteri: {}}, 'laboratorio'), spiega({righe, criteri: {}}, 'altro'), senzaControllo(righe), v({escludi: 'medi market', scartate: true})]));"
    )
    radice = Path(__file__).parent.parent
    uscita = subprocess.run([str(NODE), "--input-type=module", "-e", codice], cwd=radice, capture_output=True, text=True, check=True)  # fmt: skip
    nascoste, tutte, coop, lab, altro, vecchia, senza = json.loads(uscita.stdout)
    assert nascoste == ["Coop", "Laboratorio C.T."]
    assert tutte == ["Coop", "Medi-Market", "Laboratorio C.T."]
    assert coop["escludi"] == "coop" and "Google Places" in coop["testo"]
    assert "escludi" not in lab and "adatta" in lab["testo"]
    assert altro["testo"].startswith("Nella lista non trovo")
    assert vecchia is False and senza == ["Coop", "Laboratorio C.T."]


def test_dopo_la_verifica_le_incerte_si_rigiudicano(monkeypatch: pytest.MonkeyPatch) -> None:

    dubbia = Impresa(
        nome="Rossi Arredamenti", pertinenza="incerta", descrizione="Produciamo divani dal 1960"
    )
    senza_sito = Impresa(nome="Bianchi Mobili", pertinenza="incerta")
    certa = Impresa(nome="Mobilificio Verdi", pertinenza="pertinente")
    giudicate: list[str] = []

    def finto(_c: Criteri, righe: list[Impresa], _m: str, _f: float = 0) -> list[Impresa]:
        giudicate.extend(i.nome for i in righe)
        return [i.model_copy(update={"pertinenza": "pertinente"}) for i in righe]

    monkeypatch.setattr(web.pertinenza, "giudica", finto)
    fatte = web._rigiudica([dubbia, senza_sito, certa], FARMACI, Impostazioni())  # pyright: ignore[reportPrivateUsage]
    assert giudicate == ["Rossi Arredamenti"]
    assert [i.pertinenza for i in fatte] == ["pertinente", "incerta", "pertinente"]
    assert web._rigiudica([dubbia], None, Impostazioni()) == [dubbia]  # pyright: ignore[reportPrivateUsage]


def test_le_incerte_si_decidono_con_il_sito(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    siti = {"Rossi Arredamenti": "Fabbrica di divani dal 1960", "Bianchi Mobili": "", "Neri produzione letti": "Fabbrica di divani dal 1960"}  # fmt: skip
    monkeypatch.setattr(
        pertinenza,
        "_testo_sito",
        lambda _k, i, _s: (
            siti.get(i.nome, ""),
            "dal sito www.rossi.it" if siti.get(i.nome) else "",
        ),
    )  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType, reportUnknownMemberType]

    def finto(_c: Criteri, righe: list[Impresa], _m: str, _f: float) -> list[Impresa]:
        assert {i.descrizione for i in righe} == {"Fabbrica di divani dal 1960"}
        return [
            i.model_copy(update={"pertinenza": "pertinente", "perche": "fabbrica divani"})
            for i in righe
        ]

    monkeypatch.setattr(pertinenza, "giudica", finto)
    righe = [
        Impresa(nome="Rossi Arredamenti", pertinenza="incerta", perche="nome ambiguo"),
        Impresa(nome="Bianchi Mobili", pertinenza="incerta", perche="nome ambiguo"),
        Impresa(nome="Mobilificio Verdi", pertinenza="pertinente", perche="mobilificio"),
        Impresa(nome="Neri produzione letti", pertinenza="incerta", attivita="Negozio di mobili"),
    ]
    fatte = pertinenza.approfondisci(
        FARMACI, righe, Impostazioni(), ArchivioFile(tmp_path), time.monotonic() + 200
    )
    assert [(i.pertinenza, i.perche) for i in fatte] == [
        ("pertinente", "fabbrica divani (dal sito www.rossi.it)"),
        ("incerta", "sito non disponibile; nome ambiguo"),
        ("pertinente", "mobilificio"),
        ("pertinente", "fabbrica divani (dal sito www.rossi.it)"),
    ]
    # Confermata dal sito, la fabbrica che Google chiama negozio resta produttore (#20).
    assert fatte[3].attivita == "Produttore"
    assert fatte[0].descrizione == ""  # Il testo del sito serve al giudizio, non va in scheda.


def test_se_il_modello_tace_resta_il_giudizio_di_prima(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pertinenza, "configurato", lambda: True)
    monkeypatch.setattr(pertinenza, "chiedi", lambda *_a, **_k: {})  # pyright: ignore[reportUnknownLambdaType]
    righe = [Impresa(nome="A", pertinenza="incerta", perche="nome ambiguo"), Impresa(nome="B")]
    fatte = pertinenza.giudica(FARMACI, righe, "m")
    assert [(i.pertinenza, i.perche) for i in fatte] == [
        ("incerta", "nome ambiguo"),
        ("incerta", pertinenza.MANCA),
    ]


def test_le_liste_firmate_prima_del_controllo_restano_valide(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SCOUT_SEGRETO", "prova-prova-prova-prova-prova-prova")
    vecchia = Impresa(nome="Coop")
    campi = vecchia.model_dump(exclude={"firma", *accesso.AGGIUNTI})
    vecchia.firma = accesso._firma(
        "impresa", json.dumps(campi, ensure_ascii=False, sort_keys=True).encode()
    )  # pyright: ignore[reportPrivateUsage]
    assert accesso.impresa_autentica(Impresa.model_validate(vecchia.model_dump()))
    giudicata = accesso.firma_impresa(Impresa(nome="Coop", pertinenza="incerta", perche="x"))
    assert not accesso.impresa_autentica(giudicata.model_copy(update={"pertinenza": "pertinente"}))


def test_il_sito_di_google_vale_se_porta_il_nome() -> None:
    assert pertinenza._sua("alois dallmayr kaffee ohg", " shop ", "https://www.dallmayr.com/")  # pyright: ignore[reportPrivateUsage]
    assert not pertinenza._sua("rossi arredamenti srl", " mobili ", "https://www.bianchi.it/")  # pyright: ignore[reportPrivateUsage]
    assert pertinenza._indirizzi("https://www.dallmayr.com/de/x/", Impresa(nome="x")) == [  # pyright: ignore[reportPrivateUsage]
        "https://www.dallmayr.com/de/x/",
        "https://www.dallmayr.com/",
    ]


@pytest.mark.skipif(NODE is None, reason="node non installato")
def test_escludere_un_nome_breve_non_toglie_il_simile() -> None:
    """In italiano «escludi Avis» o «Metis» non tocca «AVI» o «Meti»; in inglese «pharmacies» è un plurale."""
    from tests.test_settore import node

    righe = "[{nome: 'AVI Srl', mesi: []}, {nome: 'Avis Italia', mesi: []}, {nome: 'Pharmacy Ltd', mesi: []}]"
    codice = (
        "const voci = {}; globalThis.localStorage = {getItem: (k) => voci[k] ?? null, setItem() {}};"
        "const { visibili } = await import('./scout/js/filtri.js');"
        f"const righe = {righe}; const nomi = (e) => visibili({{righe, criteri: {{escludi: e}}}}).map((r) => r.nome);"
        "const it = [nomi('avis'), nomi('pharmacies')]; voci['scout-lingua'] = 'en';"
        "console.log(JSON.stringify([...it, nomi('pharmacies')]));"
    )
    assert node(codice) == [
        ["AVI Srl", "Pharmacy Ltd"],
        ["AVI Srl", "Avis Italia", "Pharmacy Ltd"],
        ["AVI Srl", "Avis Italia"],
    ]


def test_fabbrica_classificata_come_negozio_resta_produttore(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    righe = [
        Impresa(nome="Rossi - Fabbrica divani", paese="IT", attivita="Negozio di mobili"),
        Impresa(nome="Bianchi Arredamenti", paese="IT", attivita="Negozio di mobili"),
        Impresa(nome="Verdi produzione letti", paese="IT", attivita="Negozio di mobili"),
    ]
    giudizi = [{"n": 0, "esito": "pertinente", "motivo": "fabbrica"}, {"n": 1, "esito": "pertinente", "motivo": "?"}, {"n": 2, "esito": "incerta", "motivo": "?"}]  # fmt: skip
    monkeypatch.setattr(pertinenza, "chiedi", lambda *_, **__: {"giudizi": giudizi})
    mobili = Criteri(ruolo="supplier", prodotto="mobili")
    with usa(Mazzo("admin", comuni={"openrouter": "chiave-di-prova"})):
        fatte = pertinenza.giudica(mobili, righe, "m")
        clienti = pertinenza.giudica(mobili.model_copy(update={"ruolo": "buyer"}), righe, "m")
    # Solo il nome che dichiara la produzione, con il giudizio che la conferma, cambia l'etichetta.
    assert [i.attivita for i in fatte] == ["Produttore", "Negozio di mobili", "Negozio di mobili"]
    assert all(i.attivita == "Negozio di mobili" for i in clienti)


@pytest.mark.parametrize(("pertinenti", "atteso"), [(3, "non_pertinente"), (2, "incerta")])
def test_chi_e_noto_solo_per_il_nome_esce_dalla_lista(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, pertinenti: int, atteso: str
) -> None:
    """Solo se Google non conosce né sito né categoria, e se restano altre imprese pertinenti."""
    gleif = nome_fonte("gleif")
    noti = {"Cafe Grup": ("", "", ""), "Cafe Uno": ("", "", "Magazzino"), "Cafe Due": ("", "", "")}
    monkeypatch.setattr(pertinenza, "luogo_google", lambda _a, _t, i: noti[i.nome])  # pyright: ignore[reportUnknownLambdaType, reportUnknownMemberType, reportUnknownArgumentType]
    monkeypatch.setattr(pertinenza, "domini_probabili", lambda _i: [])  # pyright: ignore[reportUnknownLambdaType]
    righe = [Impresa(nome=f"P{k}", pertinenza="pertinente") for k in range(pertinenti)] + [
        Impresa(nome="Cafe Grup", pertinenza="incerta", registro=gleif),
        Impresa(nome="Cafe Uno", pertinenza="incerta", registro=gleif),
        Impresa(nome="Cafe Due", pertinenza="incerta", registro=gleif, nace="46.37"),
    ]
    with usa(Mazzo("admin", comuni={"google": "chiave-di-prova"})):
        fatte = pertinenza.approfondisci(
            FARMACI, righe, Impostazioni(), ArchivioFile(tmp_path), time.monotonic() + 200
        )
    assert [i.pertinenza for i in fatte[pertinenti:]] == [atteso, "incerta", "incerta"]


def test_chi_trasforma_il_prodotto_e_un_cliente() -> None:
    assert "torrefazioni" in pertinenza.richiesta(Criteri(ruolo="buyer", prodotto="caffè"))
    assert "torrefazioni" not in pertinenza.richiesta(Criteri(ruolo="supplier", prodotto="caffè"))
    # Chi cerca proprio i ristoranti come clienti non deve vederseli esclusi.
    ristoranti = pertinenza.richiesta(Criteri(ruolo="buyer", prodotto="ristoranti italiani"))
    assert "alberghi" not in ristoranti
