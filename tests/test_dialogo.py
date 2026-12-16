# pyright: strict
"""Dalla frase ai criteri, con regole e con modello."""

from datetime import date

import pytest

from app import dialogo, modello_ai
from app.dialogo import Messaggio, rispondi
from app.interprete import leggi
from app.modelli import Criteri, Impostazioni
from app.prodotti import PRODOTTI, codice_valido

IMP = Impostazioni()


@pytest.mark.parametrize(
    ("frase", "attesi"),
    [
        ("Importatori di pasta italiana nel Regno Unito", {"paese": "GB", "ruolo": "buyer", "hs": "190219"}),
        ("Produttori di cioccolato in Repubblica Ceca", {"paese": "CZ", "ruolo": "supplier", "nace": "10.82"}),
        ("Gelaterie a Vienna", {"paese": "AT", "ruolo": "tutti", "luogo": "Vienna", "osm": "amenity=ice_cream"}),
        ("Distributori di olio a Parigi", {"paese": "FR", "luogo": "Parigi", "nace": "46.33"}),
        ("Importatori HS 220421 in Canada", {"paese": "CA", "hs": "220421"}),
    ],
)  # fmt: skip
def test_ricerca_completa(frase: str, attesi: dict[str, str]) -> None:
    r = rispondi(Messaggio(testo=frase), IMP)
    assert r.azione == "cerca"
    assert attesi.items() <= r.criteri.model_dump().items()


def test_chiede_cio_che_manca_e_prosegue() -> None:
    prima = rispondi(Messaggio(testo="caffè in Francia"), IMP)
    assert (prima.azione, prima.testo) == ("nessuna", "Cerchi clienti o fornitori?")
    poi = rispondi(Messaggio(testo="Importatori e distributori", criteri=prima.criteri), IMP)
    assert (poi.azione, poi.criteri.paese, poi.criteri.prodotto) == ("cerca", "FR", "caffè")


def test_chi_vende_cerca_clienti_non_se_stesso() -> None:
    r = rispondi(Messaggio(testo="Seguo un pastificio, cerco in Francia"), IMP)
    assert r.azione == "nessuna"
    assert r.criteri.ruolo == ""


def test_due_paesi_uno_alla_volta() -> None:
    assert (
        "un paese alla volta" in rispondi(Messaggio(testo="vino in Francia e Germania"), IMP).testo
    )


def test_cambiare_paese_azzera_filtri_e_luogo() -> None:
    c = Criteri(
        paese="FR", ruolo="buyer", prodotto="vino", luogo="Parigi", nace="46.34", con_sito=True
    )
    r = rispondi(Messaggio(testo="e in Norvegia?", criteri=c, imprese=10), IMP)
    assert (r.azione, r.criteri.paese, r.criteri.luogo) == ("cerca", "NO", "")
    assert r.criteri.con_sito is False


@pytest.mark.parametrize(
    ("frase", "campo", "valore"),
    [
        ("solo quelle verificate", "solo_verificate", True),
        ("solo quelle con contatti", "con_contatti", True),
        ("solo le prime 20", "limite", 20),
        ("solo chi importa ogni mese", "ricorrenti", True),
    ],
)
def test_filtri_sulla_lista(frase: str, campo: str, valore: object) -> None:
    c = Criteri(paese="GB", ruolo="buyer", prodotto="caffè")
    r = rispondi(Messaggio(testo=frase, criteri=c, imprese=100), IMP)
    assert r.azione == "filtra"
    assert getattr(r.criteri, campo) == valore


@pytest.mark.parametrize(
    ("frase", "azione", "formato"),
    [
        ("esporta in pdf", "esporta", "pdf"),
        ("excel", "esporta", "xlsx"),
        ("esporta", "scegli_formato", None),
        ("annulla", "annulla", None),
        ("verifica le altre", "verifica", None),
        ("apri la scheda di Rossi", "scheda", None),
    ],
)
def test_comandi(frase: str, azione: str, formato: str | None) -> None:
    r = rispondi(Messaggio(testo=frase, imprese=5), IMP)
    assert (r.azione, r.formato) == (azione, formato)


def test_esportare_senza_lista() -> None:
    assert rispondi(Messaggio(testo="esporta in csv"), IMP).azione == "nessuna"


def test_periodi() -> None:
    oggi = date(2026, 12, 14)
    assert leggi("ultimi 6 mesi", oggi).campi == {"da_mese": 202605, "a_mese": 202610}
    assert leggi("da gennaio a marzo 2026", oggi).campi == {"da_mese": 202601, "a_mese": 202603}
    assert leggi("secondo trimestre 2025", oggi).campi == {"da_mese": 202504, "a_mese": 202506}


def test_il_modello_corregge_le_regole_ma_non_i_filtri(monkeypatch: pytest.MonkeyPatch) -> None:
    proposta = {"paese": "DE", "ruolo": "buyer", "prodotto": "mongolfiere", "termine": "ballon", "nace": "30.30", "luogo": ""}  # fmt: skip

    def finto(_t: str, _c: Criteri, _m: str, _s: object) -> dict[str, object]:
        return dict(proposta)

    monkeypatch.setattr(dialogo.modello_ai, "interpreta", finto)
    r = rispondi(Messaggio(testo="siamo di Vienna, chi compra mongolfiere? prime 20"), IMP)
    assert r.azione == "cerca"
    assert (r.criteri.paese, r.criteri.luogo, r.criteri.limite) == ("DE", "", 20)
    assert r.motore == IMP.modello


def test_modello_non_esce_dagli_elenchi_chiusi() -> None:
    dato = {
        "paese": "ZZ", "ruolo": "capo", "prodotto": "<script>", "termine": "a b", "luogo": "x'];out",
        "hs6": "12", "nace": "4644", "osm": "highway=primary", "con_sito": True, "stato": "verificata",
    }  # fmt: skip
    assert modello_ai._valida(dato) == {}  # pyright: ignore[reportPrivateUsage]


def test_senza_chiave_il_modello_non_parte() -> None:
    assert modello_ai.interpreta("caffè", Criteri(), "openai/gpt-oss-20b") == {}


VINO_GB = Criteri(
    paese="GB",
    ruolo="buyer",
    prodotto="vino",
    hs="220421",
    nace="46.34",
    termine="wine",
    con_sito=True,
)


def _conversa(*frasi: str, lista: Criteri | None = None) -> dialogo.Risposta:
    """Più messaggi di fila, come li manda l'interfaccia: i criteri in sospeso tornano indietro."""
    criteri, sospeso = lista or Criteri(), None
    r = dialogo.Risposta(testo="", criteri=criteri)
    for f in frasi:
        m = Messaggio(testo=f, criteri=criteri, sospeso=sospeso, imprese=10 if lista else 0)
        r = rispondi(m, IMP)
        sospeso = r.criteri if r.in_sospeso else None
    return r


@pytest.mark.parametrize(
    ("frasi", "attesi"),
    [
        (("Importatori di vino in Francia e Germania", "Francia"), ("FR", "buyer", "vino")),
        (("Distributori di mongolfiere in Francia e Spagna", "Spagna", "globo"), ("ES", "buyer", "mongolfiere")),
        (("aziende in Francia", "mongolfiere", "produttori", "ballon"), ("FR", "supplier", "mongolfiere")),
        (("buyer di caffè", "Regno Unito"), ("GB", "buyer", "caffè")),
        (("Seguo un produttore di olio, trova a chi venderlo in Germania",), ("DE", "buyer", "olio di oliva")),
        (("cerco clienti in Francia per un produttore di cosmetici",), ("FR", "buyer", "cosmetici")),
        (("studi di architettura a Milano",), ("IT", "tutti", "studi di architettura")),
        (("aziende che producono macchine per il packaging in Finlandia",), ("FI", "supplier", "macchine per imballaggio")),
    ],
)  # fmt: skip
def test_non_richiede_cio_che_sa_gia(frasi: tuple[str, ...], attesi: tuple[str, str, str]) -> None:
    r = _conversa(*frasi)
    assert r.azione == "cerca", r.testo
    assert (r.criteri.paese, r.criteri.ruolo, r.criteri.prodotto) == attesi


def test_la_domanda_resta_aperta_anche_con_una_lista_gia_trovata() -> None:
    lista = Criteri(paese="GB", ruolo="buyer", prodotto="caffè", hs="090121", nace="46.37")
    r = _conversa("distributori di olio in Francia e Germania", "Germania", lista=lista)
    assert (r.azione, r.criteri.paese, r.criteri.prodotto) == ("cerca", "DE", "olio di oliva")
    assert (r.criteri.hs, r.criteri.nace) == ("", "46.33")


def test_prodotto_sconosciuto_dichiara_cosa_manca() -> None:
    r = _conversa("grossisti di mongolfiere in Francia")
    assert (r.azione, r.criteri.prodotto) == ("nessuna", "mongolfiere")
    assert "mongolfiere" in r.testo and "NACE" in r.testo


def test_il_modello_riceve_la_conversazione(monkeypatch: pytest.MonkeyPatch) -> None:
    visti: list[object] = []

    def finto(_t: str, c: Criteri, _m: str, storia: object) -> dict[str, object]:
        visti.extend((c.paese, storia))
        return {"prodotto": "mongolfiere", "nace": "30.30", "termine": "ballon"}

    monkeypatch.setattr(dialogo.modello_ai, "interpreta", finto)
    prima = dialogo.Battuta(da="utente", testo="vendo palloni aerostatici")
    m = Messaggio(testo="cerco chi li importa", sospeso=Criteri(paese="FR"), storia=[prima])
    r = rispondi(m, IMP)
    assert visti == ["FR", [("utente", "vendo palloni aerostatici")]]
    assert (r.azione, r.criteri.paese, r.criteri.ruolo, r.criteri.nace) == (
        "cerca",
        "FR",
        "buyer",
        "30.30",
    )


@pytest.mark.parametrize(
    ("frasi", "attesi"),
    [
        (("buyer di mongolfiere in Francia", "ballon"), {"paese": "FR", "prodotto": "mongolfiere", "termine": "ballon", "con_sito": False}),
        (("produttori di olio in Francia e Regno Unito", "Regno Unito con contatti"), {"paese": "GB", "prodotto": "olio di oliva", "ruolo": "supplier", "con_contatti": True}),
        (("e in Francia o Germania?", "Cominciamo dalla Germania"), {"paese": "DE", "prodotto": "vino", "termine": "wein", "hs": "", "con_sito": False}),
        (("nuova ricerca: produttori di caffè in tutta la Francia",), {"paese": "FR", "prodotto": "caffè", "luogo": ""}),
    ],
)  # fmt: skip
def test_una_richiesta_nuova_non_eredita_la_lista(
    frasi: tuple[str, ...], attesi: dict[str, object]
) -> None:
    r = _conversa(*frasi, lista=VINO_GB)
    assert r.azione == "cerca", r.testo
    assert attesi.items() <= r.criteri.model_dump().items()


@pytest.mark.parametrize(
    ("frasi", "attesi"),
    [
        (("importatori di droni in Francia", "La parola è drone"), {"termine": "drone", "prodotto": "droni"}),
        (("importatori di droni in Francia", "46.69"), {"nace": "46.69", "prodotto": "droni"}),
        (("produttori di droni in Francia NACE 30.30",), {"nace": "30.30", "prodotto": "droni"}),
        (("fornitori di tè in Germania", "tee"), {"prodotto": "tè", "termine": "tee"}),
        (("produttori di mongolfiere a Parigi", "produttori di caffè in tutta la Francia"), {"prodotto": "caffè", "luogo": ""}),
        (("Produco caffè e voglio venderlo in Francia",), {"ruolo": "buyer", "nace": "46.37"}),
        (("Importatori di imballaggi di cartone in Canada",), {"hs": "481910"}),
        (("Importatori di whisky in Canada",), {"hs": "220830"}),
        (("Importatori di acciughe sott'olio in Canada",), {"hs": "160416"}),
        (("Produttori di app mobili in Francia",), {"nace": "62.01"}),
        (("Software house in Irlanda",), {"ruolo": "tutti", "nace": "62.01"}),
        (("Grossisti di software in Francia",), {"nace": "46.51"}),
        (("Importatori di vino di Porto nel Regno Unito",), {"luogo": "", "hs": "220421"}),
    ],
)  # fmt: skip
def test_casi_della_revisione(frasi: tuple[str, ...], attesi: dict[str, object]) -> None:
    r = _conversa(*frasi)
    assert r.azione == "cerca", r.testo
    assert attesi.items() <= r.criteri.model_dump().items()


@pytest.mark.parametrize("frase", ["fibra ottica in Francia", "ricambi per aerei in Francia"])
def test_parole_simili_non_prendono_il_codice_sbagliato(frase: str) -> None:
    assert _conversa(f"importatori di {frase}").azione == "nessuna"


def test_filtro_ripetuto_non_diventa_un_prodotto() -> None:
    lista = VINO_GB.model_copy(update={"limite": 20})
    r = rispondi(Messaggio(testo="prime 20", criteri=lista, imprese=10), IMP)
    assert r.criteri.prodotto == "vino"


def test_modello_su_lista_aperta(monkeypatch: pytest.MonkeyPatch) -> None:
    proposta: dict[str, object] = {}

    def finto(_t: str, _c: Criteri, _m: str, _s: object) -> dict[str, object]:
        return dict(proposta)

    monkeypatch.setattr(dialogo.modello_ai, "interpreta", finto)
    proposta |= {"prodotto": "mongolfiere", "termine": "ballon", "nace": "30.30"}
    r = _conversa("buyer di mongolfiere in Francia", lista=VINO_GB)
    assert (r.criteri.prodotto, r.criteri.nace, r.criteri.hs) == ("mongolfiere", "30.30", "")
    proposta.clear()
    proposta |= {"ruolo": "buyer", "nace": "10.83"}
    caffe = Criteri(paese="FR", prodotto="caffè")
    r = rispondi(Messaggio(testo="quelli che lo commercializzano", sospeso=caffe), IMP)
    assert (r.azione, r.criteri.nace) == ("cerca", "46.37")


def test_codici_esistenti() -> None:
    assert modello_ai._valida({"hs6": "000000", "nace": "99.99"}) == {}  # pyright: ignore[reportPrivateUsage]
    assert modello_ai._valida({"hs6": "090121"}) == {"hs": "090121"}  # pyright: ignore[reportPrivateUsage]
    for p in PRODOTTI:
        assert not p.hs or codice_valido("hs", p.hs), p.nome
        for n in (p.nace_produzione, p.nace_ingrosso):
            assert not n or codice_valido("nace", n), p.nome


def test_criteri_che_nessuna_fonte_del_paese_sa_usare() -> None:
    c = Criteri(paese="AT", ruolo="buyer", prodotto="mongolfiere", hs="880100", nace="30.30")
    r = rispondi(Messaggio(testo="importatori", sospeso=c), IMP)
    assert r.azione == "nessuna"
    assert "parola" in r.testo and "NACE" not in r.testo
    in_francia = c.model_copy(update={"paese": "FR"})
    assert rispondi(Messaggio(testo="importatori", sospeso=in_francia), IMP).azione == "cerca"
