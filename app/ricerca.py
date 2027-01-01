# pyright: strict
"""Scelta delle fonti, esecuzione in parallelo, unione dei doppioni."""

import contextlib
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from functools import partial
from itertools import repeat

from . import catalogo, dogane, hvd, osm_nomi, registri, registri_uk_lei, territorio
from .archivio import Archivio, ArchivioNonDisponibile
from .fonti_base import INDIZIO, Esito, Ricerca
from .interprete import CON_DOGANE
from .lingua import t
from .mazzo import chiave, nel_filo
from .modelli import FONTI, Criteri, Impresa, nome_fonte
from .prodotti import classi_produzione, nome_breve, nome_normale, nome_paese, piano
from .rete import NonRaggiungibile, entro, tempo_rimasto
from .zone_it import provincia_intorno, zona

ORDINE = {"verificata": 0, "parziale": 1, "non_verificata": 2}

# Sotto i 300 secondi della funzione, con margine per unire le righe e rispondere.
SECONDI = 200
# In Italia sotto questo numero di imprese, negozi esclusi, si ricorre anche a GLEIF, e lo si dice.
POCHE = 25
SECONDI_PHOTON = 60
SECONDI_OVERPASS = 25


@dataclass
class Risultato:
    righe: list[Impresa] = field(default_factory=list[Impresa])
    passi: list[tuple[str, str]] = field(default_factory=list[tuple[str, str]])
    avvisi: list[str] = field(default_factory=list[str])


def _entro(secondi: float) -> contextlib.AbstractContextManager[None]:
    return entro(time.monotonic() + min(secondi, tempo_rimasto()))


def _osm_italia(r: Ricerca) -> Esito:
    """Per nome e, per chi chiede un tipo di esercizio, anche per categoria."""
    with _entro(SECONDI_PHOTON):
        esito = osm_nomi.cerca(r)
    c = r.criteri
    # Le categorie descrivono esercizi: servono a chi chiede proprio quelli, non a chi cerca produttori.
    if not (c.ruolo == "tutti" and c.luogo and territorio.etichetta_osm_valida(c.osm)):
        return esito
    z = zona(c.luogo)
    if z:
        r = replace(r, criteri=c.model_copy(update={"luogo": z.nome}))
    try:
        # Il servizio per categorie è spesso saturo: l'elenco per nome non lo aspetta a lungo.
        with _entro(SECONDI_OVERPASS):
            altre = territorio.cerca_osm(r)
    except NonRaggiungibile:
        esito.avviso = esito.avviso or (
            t(
                "OpenStreetMap non ha risposto alla ricerca per categoria: la lista può essere incompleta."
            )
        )
        return esito
    esito.righe = (esito.righe + altre.righe)[: r.massimo]
    esito.passo += f" {altre.passo}"
    return esito


def fonti_adatte(
    r: Ricerca, archivio: Archivio, aggiunte: list[catalogo.Fonte]
) -> dict[str, Callable[[], Esito]]:
    """Fonti che sanno rispondere a questi criteri, sono attive e hanno la chiave che serve."""
    c = r.criteri
    doganale = bool(c.hs) and c.ruolo == "buyer" and c.paese in CON_DOGANE
    per_registro = bool(c.nace or c.termine)
    per_nome_it = c.paese == "IT" and bool(c.termine)
    reg = registri.REGISTRI.get(c.paese)
    candidate: list[tuple[str, bool, Callable[[], Esito]]] = [
        ("infocamere", bool(c.cf and chiave("infocamere")), lambda: hvd.cerca_cf(r)),
        ("hmrc", c.paese == "GB" and doganale, lambda: dogane.cerca_hmrc(r)),
        ("cid", c.paese == "CA" and doganale, lambda: dogane.cerca_cid(r)),
        (
            "companies_house",
            # Con le dogane il registro serve a verificare, non ad allungare la lista.
            c.paese == "GB" and per_registro and not doganale and bool(registri_uk_lei.chiave_uk()),
            lambda: registri_uk_lei.cerca_uk(r),
        ),
        ("gleif", bool(c.termine) and not doganale, lambda: registri_uk_lei.cerca_lei(r)),
        (
            "osm",
            per_nome_it
            or (
                territorio.etichetta_osm_valida(c.osm)
                and bool(c.luogo or c.paese in territorio.PICCOLI)
            ),
            lambda: _osm_italia(r) if per_nome_it else territorio.cerca_osm(r),
        ),
        (
            "google",
            bool(chiave("google") and (c.prodotto or c.termine))
            and (bool(c.luogo) or not doganale),
            lambda: territorio.cerca_google(r, archivio),
        ),
    ]
    if reg is not None:
        utile = bool(c.termine or (reg.per_nace and c.nace))
        candidate.append((reg.fonte, utile, lambda: registri.cerca(r)))
    if c.termine and not doganale:
        for f in aggiunte:
            candidate.append((f.chiave, True, partial(catalogo.cerca, r, f)))
    return {nome: cerca for nome, adatta, cerca in candidate if adatta and r.imp.attiva(nome)}


def _prova(nome: str, cerca: Callable[[], Esito], fine: float, nomi: dict[str, str]) -> Esito:
    try:
        with entro(fine):
            return cerca()
    except (NonRaggiungibile, ArchivioNonDisponibile) as e:
        return Esito(
            nome,
            avviso=t(
                "{valore} non ha risposto ({e}). La lista può essere parziale.",
                valore=nomi.get(nome, nome),
                e=e,
            ),
        )


def _unisci(a: Impresa, b: Impresa) -> Impresa:
    """Tiene la scheda più verificata e vi aggiunge ciò che manca dall'altra."""
    base, altra = (a, b) if ORDINE[a.stato] <= ORDINE[b.stato] else (b, a)
    for campo in (
        "indirizzo",
        "citta",
        "cap",
        "sito",
        "telefono",
        "email",
        "piva",
        "cf",
        "nace",
        "google_id",
        "lat",
        "lon",
    ):
        # Da una scheda Google passano solo sito, da confermare leggendolo, e identificativo.
        copiabile = not altra.solo_google or campo in ("sito", "google_id")
        if copiabile and not getattr(base, campo):
            setattr(base, campo, getattr(altra, campo))
            if campo == "sito":
                base.sito_da_google = altra.sito_da_google
    # La categoria di Google non va nei file: con l'altra fonte vale la sua attività.
    google = base if base.solo_google else altra
    if google.solo_google and not (base.solo_google and altra.solo_google):
        base.attivita = (altra if google is base else base).attivita
    elif base.attivita == t(INDIZIO) and altra.attivita:
        base.attivita = altra.attivita
    base.mesi = base.mesi or altra.mesi
    base.evidenze.extend(altra.evidenze)
    base.solo_google = a.solo_google and b.solo_google
    return base


def _stessa(a: Impresa, b: Impresa) -> bool:
    """Stesso nome e nessun identificativo che lo smentisca."""
    if a.numero and b.numero and a.registro == b.registro:
        return a.numero == b.numero
    # Sedi diverse possono essere imprese diverse: meglio due righe che una scheda sbagliata.
    if a.cap and b.cap and a.cap != b.cap:
        return (
            bool(a.citta) and piano(a.citta) == piano(b.citta) and bool(a.numero) != bool(b.numero)
        )
    return True


def unisci_doppioni(righe: list[Impresa]) -> list[Impresa]:
    per_nome: dict[tuple[str, str], list[Impresa]] = {}
    for i in sorted(righe, key=lambda i: not i.numero):
        gruppo = per_nome.setdefault((i.paese, nome_normale(i.nome)), [])
        possibili = [k for k, e in enumerate(gruppo) if _stessa(e, i)]
        vicine = [k for k in possibili if gruppo[k].cap == i.cap]
        # Con più omonimi e nessuno allo stesso CAP non si sceglie a caso.
        scelta = vicine[:1] or (possibili if len(possibili) == 1 else [])
        if scelta:
            gruppo[scelta[0]] = _unisci(gruppo[scelta[0]], i)
        else:
            gruppo.append(i)
    return _insegne([i for gruppo in per_nome.values() for i in gruppo])


def _insegne(righe: list[Impresa]) -> list[Impresa]:
    """«Pastificio Alfa» senza numero e «PASTIFICIO ALFA S.P.A.» iscritta nello stesso comune.

    Si uniscono solo se l'insegna non dichiara una forma giuridica e l'iscritta è una sola.
    """
    iscritte: dict[tuple[str, str, str], list[Impresa]] = {}
    for i in righe:
        if i.numero and i.citta:
            chiave_i = (i.paese, piano(i.citta), nome_breve(i.nome))
            iscritte.setdefault(chiave_i, []).append(i)
    fuori: list[Impresa] = []
    for i in righe:
        breve = nome_breve(i.nome)
        uguali = iscritte.get((i.paese, piano(i.citta), breve), [])
        generica = breve.replace(" ", "") == nome_normale(i.nome)
        if i.numero or i.solo_google or not generica or len(uguali) != 1:
            fuori.append(i)
        else:
            _unisci(uguali[0], i)
    return fuori


def _consulta(
    scelte: dict[str, Callable[[], Esito]], fine: float, nomi: dict[str, str]
) -> list[Esito]:
    with ThreadPoolExecutor(max_workers=5) as gruppo:
        return list(
            gruppo.map(nel_filo(_prova), scelte.keys(), scelte.values(), repeat(fine), repeat(nomi))
        )


def _quante(esiti: list[Esito]) -> int:
    """Imprese distinte, senza contare negozi e locali."""
    locali = (t("Negozio"), t("Categoria {osm}", osm="shop"), t("Categoria {osm}", osm="amenity"))
    righe = [i for e in esiti for i in e.righe if not i.attivita.startswith(locali)]
    return len({(nome_normale(i.nome), i.cap) for i in righe})


def _lei_in_coda(c: Criteri, scelte: dict[str, Callable[[], Esito]]) -> bool:
    return c.paese == "IT" and "gleif" in scelte and len(scelte) > 1


def _in_frase(voci: list[str]) -> str:
    return t(" e ").join(x for x in (", ".join(voci[:-1]), voci[-1]) if x) if voci else ""


def _come_ampliare(c: Criteri) -> str:
    """Che cosa serve per avere più imprese italiane, con i filtri già pronti per il portale."""
    z = zona(c.luogo)
    classi = classi_produzione(c.nace, c.prodotto)
    filtri = (
        [t("codice NACE {valore}", valore=t(" e ").join(classi))]
        if classi
        else [t("il codice NACE del settore")]
    )
    if z and not z.regione:
        filtri.append(t("CAP {valore}", valore=t(" e ").join(sorted(z.prefissi))))
    else:
        filtri.append(t("il CAP della zona, anche solo le prime tre cifre"))
    testo = t(
        "Per partire dal registro imprese scarica gratis il file da hvdataset.infocamere.it, con {valore}, nei giorni feriali dalle 8 alle 18, e caricalo con il pulsante «InfoCamere».",
        valore=_in_frase(filtri),
    )
    intorno = provincia_intorno(c.luogo)
    if intorno:
        testo = t(
            "Ho cercato nel solo comune: scrivi «{descrizione}» per allargare. {testo}",
            descrizione=intorno.descrizione,
            testo=testo,
        )
    if not chiave("google"):
        testo += t(
            " Con una chiave Google Places in Impostazioni cerco anche tra le schede di Google Maps."
        )
    return testo


def note(c: Criteri, r: Risultato) -> list[str]:
    """Una lista vuota o corta dice sempre che cosa è stato consultato e che cosa manca."""
    consultate = list(dict.fromkeys(nome for nome, _ in r.passi))
    testi: list[str] = []
    if not r.righe and consultate:
        testi.append(
            " ".join(
                [
                    t("Fonti consultate."),
                    *(t("{nome}: {passo}", nome=nome, passo=passo) for nome, passo in r.passi),
                ]
            )
        )
    if c.paese != "IT" or c.cf:
        return testi
    if any(i.registro == nome_fonte("gleif") for i in r.righe):
        motivo = (
            t("Le altre fonti hanno dato poche imprese, quindi ho aggiunto quelle di GLEIF")
            if len(consultate) > 1
            else t("Per questa ricerca ha risposto solo GLEIF")
        )
        testi.append(t("{motivo}, che comprende solo le imprese con codice LEI.", motivo=motivo))
    if len(r.righe) < POCHE:
        testi.append(_come_ampliare(c))
    return testi


def cerca(
    r: Ricerca, archivio: Archivio, aggiunte: list[catalogo.Fonte] | None = None
) -> Risultato:
    if aggiunte is None:
        aggiunte = catalogo.attive(archivio, r.criteri.paese)
    nomi = {k: nome_fonte(k) for k in FONTI} | {f.chiave: f.nome for f in aggiunte}
    scelte = fonti_adatte(r, archivio, aggiunte)
    risultato = Risultato()
    if not scelte:
        risultato.avvisi.append(
            t(
                "Nessuna fonte attiva copre questa ricerca per {valore}. Indica una città, oppure una parola contenuta nella ragione sociale.",
                valore=nome_paese(r.criteri.paese),
            )
        )
    limite = time.monotonic() + tempo_rimasto()
    fine = min(time.monotonic() + SECONDI, limite)
    ripiego = {"gleif": scelte.pop("gleif")} if _lei_in_coda(r.criteri, scelte) else {}
    esiti = _consulta(scelte, fine, nomi)
    if ripiego and _quante(esiti) < POCHE:
        esiti += _consulta(ripiego, fine, nomi)
    if not any(e.righe for e in esiti) and r.imp.attiva("exa") and chiave("exa"):
        esiti.append(_prova("exa", lambda: territorio.cerca_exa(r), min(fine + 30, limite), nomi))
    for e in esiti:
        if e.passo:
            risultato.passi.append((nomi.get(e.fonte, e.fonte), e.passo))
        if e.avviso:
            risultato.avvisi.append(e.avviso)
    righe = unisci_doppioni([i for e in esiti for i in e.righe])
    righe.sort(key=lambda i: (-len(i.mesi), -len(i.evidenze), ORDINE[i.stato], i.nome))
    risultato.righe = righe[: r.massimo]
    return risultato
