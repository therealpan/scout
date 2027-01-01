# pyright: strict
"""Conversazione: da un messaggio ai criteri e all'azione da eseguire."""

import re
from typing import Annotated, Literal, cast

from pydantic import BaseModel, Field, StringConstraints

from . import modello_ai
from .interprete import (
    CITTA,
    CON_DOGANE,
    FILTRI,
    RICERCA,
    applica,
    completa_da_prodotto,
    filtri_da_togliere,
    leggi,
    senza_mercato,
)
from .liberi import parola_utile, prodotto_libero
from .lingua import corrente, da_tradurre, t
from .modelli import Criteri, Formato, Impostazioni
from .prodotti import (
    codice_valido,
    in_elenco,
    nome_paese,
    nome_prodotto,
    piano,
    senza_parola,
    trova_paesi,
)
from .registri import REGISTRI
from .zone_it import zona

NUCLEO = ("paese", "ruolo", "prodotto", "luogo")
Azione = Literal[
    "nessuna",
    "cerca",
    "filtra",
    "esporta",
    "scegli_formato",
    "scheda",
    "annulla",
    "verifica",
    "perche",
]
# «Ma la coop??», «perché c'è Medi-Market?»: domanda su un'impresa della lista.
DOMANDA = re.compile(
    r"^(ma |e |perche |come mai |cosa ci fa |che ci fa |che c'entra )*(?:c'e |ci sono )?(?:anche )?"
    r"(?:la |il |lo |le |i |gli |l')?([a-z0-9][a-z0-9' &.-]{2,40}?)\s*(?:in lista|qui)?\s*\?+$"
)
# «Why is Acme here?», «what about Acme?»: la stessa domanda in inglese.
DOMANDA_EN = re.compile(
    r"^((?:why (?:is |are )(?:there )?|what about |how come |and )*)(?:the |a |an )?"
    r"([a-z0-9][a-z0-9' &.-]{2,40}?)\s*(?:in (?:the |this )?list|on (?:the |this )?list|here)?\s*\?+$"
)
NON_NOMI = re.compile(
    r"^(?:perche|come|cosa|quant[ei]|quali|dove|quando|davvero|sicur[oa]|proprio|quest[ie]|quell[ei]|"
    r"tutt[ei]|cosi|solo|altr[ei]|why|how|what|which|where|when|really|sure|this|these|those|all|"
    r"only|others?)\b"
)
ESEMPI = [
    da_tradurre("Importatori di caffè nel Regno Unito"),
    da_tradurre("Distributori di vino in Francia"),
    da_tradurre("Gelaterie a Vienna"),
    da_tradurre("Produttori di cioccolato in Repubblica Ceca"),
]


def esempi() -> list[str]:
    return [t(e) for e in ESEMPI]


class Risposta(BaseModel):
    testo: str
    criteri: Criteri
    azione: Azione = "nessuna"
    formato: Formato | None = None
    nome: str = ""
    suggerimenti: list[str] = Field(default_factory=list[str])
    motore: str = "regole"
    # I criteri raccolti finora aspettano una risposta: il messaggio seguente li completa.
    in_sospeso: bool = False


class Battuta(BaseModel):
    da: Literal["utente", "scout"]
    testo: Annotated[str, StringConstraints(max_length=1500)]


class Messaggio(BaseModel):
    testo: Annotated[str, StringConstraints(min_length=1, max_length=1500, strip_whitespace=True)]
    criteri: Criteri = Field(default_factory=Criteri)
    sospeso: Criteri | None = None
    storia: Annotated[list[Battuta], Field(max_length=8)] = Field(default_factory=list[Battuta])
    imprese: Annotated[int, Field(ge=0)] = 0

    @property
    def base(self) -> Criteri:
        """Criteri da cui ripartire: quelli in attesa di risposta, altrimenti quelli della lista."""
        return self.sospeso or self.criteri


def _formato(s: str) -> Formato | None:
    nomi: dict[Formato, str] = {"xlsx": r"excel|xlsx?", "csv": "csv", "pdf": "pdf", "json": "json"}
    return next((f for f, m in nomi.items() if re.search(rf"\b(?:{m})\b", s)), None)


def _generale(m: Messaggio, s: str, imp: Impostazioni) -> Risposta | None:
    """Saluti, ritorno indietro, filtri da togliere ed esportazione."""
    if re.search(
        r"^(?:ciao|salve|buongiorno|hi|hello|hey)[!. ]*$|^(?:aiuto|help)|cosa (?:puoi|sai) fare|"
        r"come funzion|what can you do|how does (?:it|this|scout) work",
        s,
    ):
        return Risposta(
            testo=t(
                "Indica chi cerchi, per quale prodotto e in quale paese o città. Trovo le imprese, "
                "le verifico nei registri, leggo i loro siti e preparo il file nel formato che scegli."
            ),
            criteri=m.criteri,
            suggerimenti=esempi(),
        )
    if re.search(r"\b(annulla|passo indietro|torna indietro|undo|go back|step back)\b", s):
        return Risposta(
            testo=t("Torno alla lista precedente."), criteri=m.criteri, azione="annulla"
        )
    campi = filtri_da_togliere(s)
    negata = re.search(
        r"\b(?:do not|don't|non) (?:exclude|escludere) (?:the |le |i |gli |la |il )?(.+)", s
    )
    if campi == {"escludi"} and negata and m.criteri.escludi:
        # «Do not exclude pharmacies» toglie quella voce, le altre esclusioni restano.
        resta = [v for v in m.criteri.escludi.split(", ") if piano(v) not in negata[1]]
        criteri = m.criteri.model_copy(update={"escludi": ", ".join(resta)})
        return Risposta(testo=t("Ho tolto il filtro."), criteri=criteri, azione="filtra")
    if campi:
        senza = m.criteri.model_copy(update=Criteri().model_dump(include=campi))
        testo = t("Ho tolto il filtro.") if len(campi) == 1 else t("Ho tolto i filtri.")
        return Risposta(testo=testo, criteri=senza, azione="filtra")
    formato = _formato(s)
    solo_formato = formato is not None and not leggi(m.testo).campi
    # «Coffee exporters» chiede imprese, non un file.
    if solo_formato or re.search(r"\b(esporta\w*|scarica\w*|export(?!ers?\b)\w*|download\w*)\b", s):
        return _esporta(m, formato, imp)
    return None


def _sulla_lista(m: Messaggio, s: str) -> Risposta | None:
    lettura = leggi(m.testo)
    stesso = lettura.campi.get("prodotto", m.criteri.prodotto) == m.criteri.prodotto
    altrove = "paese" in lettura.campi or "luogo" in lettura.campi
    if lettura.campi.get("escludi") and stesso and not altrove:
        # Solo un'esclusione sulla lista che c'è: con un'altra ricerca, l'esclusione la accompagna.
        return _escludi(m, str(lettura.campi["escludi"]))
    if re.search(r"^(?:verifica|controlla|arricchisci|completa|verify|check|enrich)\w*\b", s):
        return Risposta(
            testo=t("Verifico le imprese rimaste."), criteri=m.criteri, azione="verifica"
        )
    scheda = re.search(
        r"(?:spiega\w*|parlami di|dettagli (?:di|su)|apri(?: la scheda di)?|chi e|explain|"
        r"tell me about|details (?:of|on|about)|open(?: the card (?:of|for))?|who is) (.{2,80})",
        s,
    )
    if re.search(
        r"\b(?:(?:ripeti|rifai|ripetere|rifare)\w* (?:la |questa )?ricerca|"
        r"(?:repeat|redo|rerun|run again) (?:the |this )?search)\b",
        s,
    ):
        return Risposta(testo=t("Ripeto la ricerca."), criteri=m.criteri, azione="cerca")
    # La forma della lingua in uso prima: «why is Acme here?» non è il nome «why is acme here».
    forme = (DOMANDA_EN, DOMANDA) if corrente() == "en" else (DOMANDA, DOMANDA_EN)
    domanda = forme[0].search(s) or forme[1].search(s)
    # «e in Spagna?» chiede un'altra ricerca; «ma la coop?» e «perché c'è…» chiedono della lista.
    forte = domanda is not None and (domanda[1] or "").strip() not in ("", "e", "and")
    if (
        domanda
        and not NON_NOMI.match(domanda[2])
        and not scheda
        and lettura.campi.get("luogo", m.criteri.luogo) == m.criteri.luogo
        and (
            not lettura.campi
            or (forte and lettura.campi.get("paese", m.criteri.paese) == m.criteri.paese)
        )
    ):
        # La risposta la compone la pagina, che ha la lista: fonte, attività e giudizio.
        return Risposta(testo="", criteri=m.criteri, azione="perche", nome=domanda[2])
    if scheda:
        return Risposta(
            testo=t("Apro la scheda con fonti e date."),
            criteri=m.criteri,
            azione="scheda",
            nome=scheda[1].strip(" ?."),
        )
    return None


def _esporta(m: Messaggio, formato: Formato | None, imp: Impostazioni) -> Risposta:
    if not m.imprese:
        return Risposta(
            testo=t("Prima serve una lista. Quali imprese cerchi?"),
            criteri=m.criteri,
            suggerimenti=esempi(),
        )
    if formato and formato in imp.formati:
        return Risposta(
            testo=t("Preparo il file {formato}.", formato=formato.upper()),
            criteri=m.criteri,
            azione="esporta",
            formato=formato,
        )
    testo = t("Il formato {formato} non è attivo. ", formato=formato.upper()) if formato else ""
    return Risposta(
        testo=testo + t("In quale formato vuoi la lista?"),
        criteri=m.criteri,
        azione="scegli_formato",
    )


def _manca(c: Criteri) -> tuple[str, list[str]] | None:
    """Prima informazione indispensabile che manca, con le risposte più probabili."""
    if not (c.prodotto or c.termine or c.hs or c.nace or c.osm or c.cf):
        prodotti = ["caffè", "vino", "pasta", "cioccolato"]
        return t("Per quale prodotto o settore?"), [nome_prodotto(p).capitalize() for p in prodotti]
    if not c.paese:
        return t("In quale paese le cerchi?"), [nome_paese(p) for p in ("GB", "FR", "DE", "SG")]
    if not c.ruolo:
        return t("Cerchi clienti o fornitori?"), [t("Importatori e distributori"), t("Produttori")]
    if c.prodotto and not in_elenco(c.prodotto) and not _cercabile(c):
        testo = t(
            "Cerco «{prodotto}» in {paese}. "
            "Quale parola, nella lingua del paese, compare nei nomi di queste imprese?",
            prodotto=c.prodotto,
            paese=nome_paese(c.paese),
        )
        if _per_settore(c.paese):
            testo += t(" In alternativa indica il codice NACE del settore.")
        return testo, [c.prodotto.split()[0]]
    return None


def _per_settore(paese: str) -> bool:
    """Paesi il cui registro si interroga per codice NACE."""
    registro = REGISTRI.get(paese)
    return paese == "GB" or (registro is not None and registro.per_nace)


def _cercabile(c: Criteri) -> bool:
    """Vero se almeno una fonte del paese sa usare questi criteri: un codice HS in Austria non basta."""
    dogane = bool(c.hs) and c.ruolo == "buyer" and c.paese in CON_DOGANE
    return bool(c.termine or (c.osm and c.luogo) or dogane or (c.nace and _per_settore(c.paese)))


def _interroga_modello(
    m: Messaggio, imp: Impostazioni, campi: dict[str, object]
) -> dict[str, object]:
    """Lettura del modello su tutta la conversazione. Vuota se è spento, manca o non risponde."""
    if not imp.modello_attivo:
        return {}
    if campi.keys() & {"hs", "nace", "cf", "termine"} and _manca(applica(m.base, campi)) is None:
        return {}  # Codici espliciti e criteri completi: non c'è nulla da interpretare.
    proposti = modello_ai.interpreta(
        m.testo, m.base, imp.modello, [(b.da, b.testo) for b in m.storia]
    )
    if not parola_utile(str(proposti.get("termine", ""))):
        proposti.pop("termine", None)
    return proposti


def _unisci(
    m: Messaggio, letti: dict[str, object], proposti: dict[str, object]
) -> dict[str, object]:
    """Il modello decide chi, cosa e dove; codici, filtri e periodi scritti dall'utente valgono sempre."""
    base = m.base
    campi = {k: v for k, v in letti.items() if k not in NUCLEO}
    campi |= {k: v for k in NUCLEO if (v := proposti.get(k) or letti.get(k))}
    if "luogo" in proposti:
        luogo = piano(str(proposti["luogo"]))
        paese = campi.get("paese") or base.paese
        # «Siamo di Parigi»: le regole vedono una città, il modello capisce che non è lì che si cerca.
        # «Tutta l'Inghilterra» è il paese, non una zona.
        if not luogo or (luogo not in CITTA and paese in trova_paesi(luogo)):
            campi["luogo"] = ""
    if letti.get("ruolo") in ("buyer", "supplier"):
        # «Farmaceutiche», «industrie»: chi produce, non il negozio del settore.
        if campi.get("ruolo") == "tutti":
            campi["ruolo"] = letti["ruolo"]
        proposto = in_elenco(str(campi.get("prodotto", "")))
        if letti.get("prodotto") and proposto and proposto.di_servizio and proposto.osm:
            campi["prodotto"] = letti["prodotto"]
    _conserva(m, letti, campi)
    prova = applica(base, campi)
    noto = in_elenco(prova.prodotto)
    utili = ("termine", "hs", "nace", "osm")
    if not prova.ruolo:
        # Il settore dipende dal ruolo: prima si chiede se servono clienti o fornitori.
        utili = () if noto else ("termine", "hs", "osm")
    elif noto:
        # I prodotti in elenco hanno codici verificati: serve al più la parola in un'altra lingua.
        if prova.termine or "termine" not in proposti or not senza_parola(noto, prova.paese):
            return campi
        prova = completa_da_prodotto(prova)
        return campi | {k: getattr(prova, k) for k in utili} | {"termine": proposti["termine"]}
    return campi | {k: proposti[k] for k in utili if k in proposti and not getattr(prova, k)}


def _conserva(m: Messaggio, letti: dict[str, object], campi: dict[str, object]) -> None:
    """Se il messaggio non nomina un prodotto, restano quello di prima e i suoi codici."""
    noto = in_elenco(str(campi.get("prodotto", "")))
    if noto:
        campi["prodotto"] = noto.nome
    if "prodotto" in letti or prodotto_libero(m.testo, frase_intera=True):
        return
    base = m.base
    if base.prodotto:
        campi["prodotto"] = base.prodotto
    if campi.get("ruolo", base.ruolo) == base.ruolo:
        for k in ("hs", "nace"):
            if getattr(base, k):
                campi.setdefault(k, getattr(base, k))


def _annuncia(c: Criteri) -> str:
    chi = {
        "buyer": t("potenziali clienti"),
        "supplier": t("potenziali fornitori"),
    }.get(c.ruolo, t("imprese"))
    prodotto = nome_prodotto(c.prodotto) if c.prodotto else c.termine
    cosa = t(" per {prodotto}", prodotto=prodotto) if prodotto else ""
    z = zona(c.luogo) if c.paese == "IT" else None
    dove = ""
    if c.luogo:
        regione = z is not None and bool(z.regione)
        dove = t(" in {luogo}", luogo=c.luogo) if regione else t(" a {luogo}", luogo=c.luogo)
    codici = [f"HS {c.hs}" if c.hs else "", f"NACE {c.nace}" if c.nace else ""]
    nota = ", ".join(x for x in codici if x)
    testo = t(
        "Cerco {chi}{cosa}{dove}, {paese}", chi=chi, cosa=cosa, dove=dove, paese=nome_paese(c.paese)
    )
    return testo + (f" ({nota})." if nota else ".")


def _aggiungi_libero(m: Messaggio, campi: dict[str, object]) -> None:
    """Un prodotto che le regole non conoscono resta scritto: non va chiesto di nuovo."""
    base = m.base
    senza_codice = base.prodotto and base.paese and base.ruolo and not in_elenco(base.prodotto)
    if m.sospeso and senza_codice and not campi:
        _leggi_risposta_codice(m.testo, campi)
        return
    if campi.keys() & {"prodotto", "termine", "cf"}:
        return
    if base.prodotto or base.termine or base.nace or base.hs:
        # C'è già un prodotto: lo sostituisce solo una richiesta nuova, non «cominciamo dalla Francia».
        attende_paese = m.sospeso is not None and not base.paese
        if not campi.keys() & {"paese", "ruolo"} or (attende_paese and "ruolo" not in campi):
            return
    libero = prodotto_libero(m.testo, frase_intera="ruolo" in campi)
    if libero:
        campi["prodotto"] = libero


def _codice_nudo(testo: str) -> dict[str, object]:
    for campo, modello in (("nace", r"\b(\d{2}\.\d{2})\b"), ("hs", r"\b(\d{6})\b")):
        codice = re.search(modello, testo)
        if codice and codice_valido(campo, codice[1]):
            return {campo: codice[1]}
    return {}


def _leggi_risposta_codice(testo: str, campi: dict[str, object]) -> None:
    """Risposta a «quale parola o quale codice?»: un codice anche senza sigla, oppure la parola."""
    campi |= _codice_nudo(testo)
    parole = prodotto_libero(testo).split()
    if not campi and parole:
        campi["termine"] = parole[-1][:48]


def _attende_codice(m: Messaggio) -> bool:
    b = m.sospeso
    return bool(b and b.prodotto and b.paese and b.ruolo and _manca(b))


def _non_capito(m: Messaggio, motore: str = "regole") -> Risposta:
    return Risposta(
        testo=t(
            "Non ho riconosciuto un criterio. Indica prodotto, paese o il filtro che ti serve."
        ),
        criteri=m.base,
        suggerimenti=esempi(),
        motore=motore,
        in_sospeso=m.sospeso is not None,
    )


def _quale_paese(m: Messaggio, campi: dict[str, object], paesi: list[str], motore: str) -> Risposta:
    return Risposta(
        testo=t("Lavoro su un paese alla volta. Da quale cominciamo?"),
        criteri=applica(
            senza_mercato(m.base), {k: v for k, v in campi.items() if k not in ("paese", "luogo")}
        ),
        suggerimenti=[nome_paese(p) for p in paesi[:4]],
        motore=motore,
        in_sospeso=True,
    )


def componi(m: Messaggio, campi: dict[str, object], motore: str) -> Risposta:
    """Criteri completi e ricerca, oppure la domanda su ciò che manca."""
    nuovi = applica(m.base, campi)
    noto = in_elenco(nuovi.prodotto)
    # Servizi ed esercizi non hanno importatori: la domanda su clienti o fornitori non serve.
    if not nuovi.ruolo and (nuovi.osm or (noto and noto.di_servizio)):
        nuovi.ruolo = "tutti"
    manca = _manca(nuovi)
    if manca:
        return Risposta(
            testo=manca[0], criteri=nuovi, suggerimenti=manca[1], motore=motore, in_sospeso=True
        )
    nuovi = completa_da_prodotto(nuovi)
    uguale = all(getattr(nuovi, k) == getattr(m.criteri, k) for k in RICERCA)
    if (
        uguale
        and m.imprese
        and not re.search(r"aggiorna|ripeti|di nuovo|refresh|update|again", piano(m.testo))
    ):
        testo = t("La ricerca non cambia: tengo la lista che hai.")
        return Risposta(testo=testo, criteri=nuovi, azione="filtra")
    return Risposta(testo=_annuncia(nuovi), criteri=nuovi, azione="cerca", motore=motore)


def _cambiati(c: Criteri, campi: dict[str, object]) -> dict[str, object]:
    return {k: v for k, v in campi.items() if getattr(c, k) != v}


def _col_modello(m: Messaggio, imp: Impostazioni, letti: dict[str, object]) -> Risposta | None:
    motore = modello_ai.percorso(imp.modello)[1]
    proposti = _interroga_modello(m, imp, letti)
    if proposti.get("intento") == "altro" and not letti:
        return _non_capito(m, motore)
    if not any(v for k, v in proposti.items() if k != "intento"):
        return None
    campi = _unisci(m, letti, proposti)
    varianti = [p for p in str(proposti.get("varianti", "")).split() if parola_utile(p)]
    if varianti:
        campi["varianti"] = " ".join(varianti)
    altri = proposti.get("altri_paesi")
    if isinstance(altri, list) and "paese" not in letti:
        paesi = [str(campi["paese"]), *(str(p) for p in cast("list[object]", altri))]
        scritti = {k: v for k, v in campi.items() if k in letti or k in ("ruolo", "prodotto")}
        return _quale_paese(m, scritti, paesi, motore)
    return componi(m, campi, motore)


def _escludi(m: Messaggio, nuove: str) -> Risposta:
    """Nasconde dalla lista attuale, senza rifare la ricerca. Il filtro resta per i seguiti."""
    voci = list(dict.fromkeys(v.strip() for v in f"{m.criteri.escludi},{nuove}".split(",")))
    unite = ", ".join(v for v in voci if v)[:120]
    voci_nuove = ", ".join(f"«{v}»" for v in nuove.split(", "))
    testo = t("Tolgo dalla lista: {voci}.", voci=voci_nuove)
    return Risposta(
        testo=testo, criteri=m.criteri.model_copy(update={"escludi": unite}), azione="filtra"
    )


def rispondi(m: Messaggio, imp: Impostazioni) -> Risposta:
    s = piano(m.testo).replace("\u2019", "'")
    if re.search(
        r"\b(?:nuova ricerca|ricominci\w+|da capo|new search|start over|from scratch)\b", s
    ):
        m = m.model_copy(update={"criteri": Criteri(), "sospeso": None, "storia": [], "imprese": 0})
    comando = _generale(m, s, imp) or (_sulla_lista(m, s) if m.imprese else None)
    if comando:
        return comando
    lettura = leggi(m.testo)
    # Con una domanda aperta, «Germania con contatti» risponde a quella e non filtra la lista.
    contano = lettura.campi if m.sospeso else _cambiati(m.criteri, lettura.campi)
    solo_filtri = bool(lettura.campi) and lettura.campi.keys() <= set(FILTRI) and not m.sospeso
    if m.imprese and ((contano and contano.keys() <= set(FILTRI)) or solo_filtri):
        filtrati = applica(m.criteri, lettura.campi)
        return Risposta(testo=t("Ho aggiornato la lista."), criteri=filtrati, azione="filtra")
    if _attende_codice(m) and not lettura.campi:
        lettura.campi |= _codice_nudo(m.testo)
        if re.fullmatch(r"[^\W\d_]{3,48}", m.testo) and parola_utile(m.testo):
            lettura.campi["termine"] = m.testo.lower()
    risposta = _col_modello(m, imp, lettura.campi)
    if risposta:
        return risposta
    _aggiungi_libero(m, lettura.campi)
    if lettura.domanda:
        return Risposta(
            testo=lettura.domanda,
            criteri=applica(senza_mercato(m.base), lettura.campi),
            suggerimenti=lettura.scelte[:4],
            in_sospeso=True,
        )
    if not lettura.campi:
        return _non_capito(m)
    return componi(m, lettura.campi, "regole")
