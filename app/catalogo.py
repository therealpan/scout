# pyright: strict
"""Fonti per paese descritte da dati, non da codice: un solo adattatore per API JSON e file CSV."""

import csv
import io
import json
import logging
import re
import time
from datetime import date
from typing import Annotated, Literal, cast
from urllib.parse import parse_qsl, urlencode, urlsplit

from pydantic import BaseModel, Field, StringConstraints, ValidationError, field_validator

from .archivio import Archivio, ArchivioNonDisponibile, aggiorna
from .fonti_base import Esito, Ricerca, nel_luogo
from .json_sicuro import Json, lista, nodo, testo
from .lingua import t
from .modelli import Evidenza, Impresa
from .prodotti import nome_normale, piano
from .rete import NonRaggiungibile, attendi_turno, scarica_dati

NOME = "catalogo.json"
PREFISSO = "catalogo:"
PAGINA = 100
PAGINE = 5
FILE_IN_MEMORIA = 5
SEGRETO = re.compile(r"key|token|secret|signature|^sig$|auth|passw|credential|appid", re.I)
CAMPI = (
    "nome", "numero", "indirizzo", "citta", "cap", "attivita", "stato", "sito", "telefono", "email", "forma",
)  # fmt: skip
Corto = Annotated[str, StringConstraints(max_length=200, strip_whitespace=True)]
Indirizzo = Annotated[str, StringConstraints(max_length=600, strip_whitespace=True)]
Parametro = Annotated[str, StringConstraints(pattern=r"^[\w$.\-\[\]]{0,60}$")]
StatoFonte = Literal["attiva", "disattivata", "da_integrare", "approvata"]


def solo_https(url: str) -> str:
    parti = urlsplit(url)
    if url and (parti.scheme != "https" or not parti.hostname or parti.username or parti.port):
        raise ValueError(t("Serve un indirizzo https pubblico"))
    if any(SEGRETO.search(nome) for nome, _ in parse_qsl(parti.query, keep_blank_values=True)):
        raise ValueError(t("Serve un indirizzo https senza credenziali"))
    return url


def _senza_segreti(parametri: dict[str, str]) -> dict[str, str]:
    if any(SEGRETO.search(nome) for nome in parametri):
        raise ValueError(t("Credenziali non ammesse fra i parametri"))
    return parametri


class Fonte(BaseModel):
    codice: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]{1,60}$")]
    paese: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
    nome: Corto
    pagina: Indirizzo
    accesso: Literal["JSON", "CSV", ""] = ""
    url: Indirizzo = ""
    parametri: dict[Parametro, Corto] = Field(default_factory=dict[str, str], max_length=12)
    parametro_testo: Parametro = ""
    parametro_limite: Parametro = ""
    parametro_salto: Parametro = ""
    percorso: list[Corto] = Field(default_factory=list[str], max_length=5)
    campi: dict[str, Corto] = Field(default_factory=dict[str, str], max_length=len(CAMPI))
    valori_attivi: list[Corto] = Field(default_factory=list[str], max_length=10)
    valori_persone: list[Corto] = Field(default_factory=list[str], max_length=10)
    limiti: Corto = ""
    provata: str = ""
    esito: Annotated[str, StringConstraints(max_length=400)] = ""
    stato: StatoFonte = "attiva"

    _https = field_validator("pagina", "url")(solo_https)
    _pubblici = field_validator("parametri")(_senza_segreti)

    @property
    def chiave(self) -> str:
        return PREFISSO + self.codice


def tutte(archivio: Archivio) -> list[Fonte]:
    dato, _ = archivio.leggi(NOME)
    lette: list[Fonte] = []
    for x in lista(dato, "fonti"):
        try:
            lette.append(Fonte.model_validate(x))
        except ValidationError:
            continue
    return lette


def attive(archivio: Archivio, paese: str, avvisi: list[str] | None = None) -> list[Fonte]:
    """Vuoto se l'archivio non risponde: le fonti aggiunte non fermano quelle integrate."""
    try:
        return [f for f in tutte(archivio) if f.paese == paese and f.stato == "attiva"]
    except ArchivioNonDisponibile:
        logging.warning("Catalogo delle fonti non leggibile")
        if avvisi is not None:
            avvisi.append(
                t("Le fonti aggiunte per paese non rispondono. La lista può essere parziale.")
            )
        return []


def identita(x: object) -> str:
    """Due archivi dello stesso portale condividono l'indirizzo e cambiano nei parametri."""
    parametri = json.dumps(nodo(x, "parametri") or {}, sort_keys=True)
    dove = f"{testo(x, 'url')}{parametri}" if testo(x, "url") else testo(x, "pagina")
    return f"{testo(x, 'paese')} {dove}"


def salva(archivio: Archivio, fonte: Fonte) -> bool:
    """Falso se la stessa fonte è già in catalogo: una disattivata non rientra da sola."""

    def aggiungi(d: Json) -> bool:
        presenti = lista(d, "fonti")
        nuova = fonte.model_dump()
        chiavi = {(testo(x, "codice"), identita(x)) for x in presenti}
        if any(fonte.codice == c or identita(nuova) == u for c, u in chiavi):
            return False
        d["fonti"] = [*presenti, nuova]
        return True

    return aggiorna(archivio, NOME, aggiungi)


def cambia_stato(archivio: Archivio, codice: str, stato: StatoFonte | None) -> bool:
    """Con `None` la fonte si cancella. Una fonte senza adattatore non si può attivare."""

    def modifica(d: Json) -> bool:
        presenti = lista(d, "fonti")
        for x in presenti:
            if testo(x, "codice") != codice:
                continue
            if stato in ("attiva", "disattivata") and not testo(x, "url"):
                return False
            if stato is None:
                presenti.remove(x)
            else:
                cast(Json, x)["stato"] = stato
            d["fonti"] = presenti
            return True
        return False

    return aggiorna(archivio, NOME, modifica)


_csv: dict[str, tuple[float, list[Json]]] = {}


def _righe_csv(url: str) -> list[Json]:
    """Il file si scarica una volta al giorno per istanza e si filtra in memoria."""
    trovato = _csv.get(url)
    if trovato and trovato[0] > time.time():
        return trovato[1]
    grezzo = scarica_dati(url)
    try:
        contenuto = grezzo.decode("utf-8-sig")
    except UnicodeDecodeError:
        contenuto = grezzo.decode("cp1252", "replace")
    prima = contenuto.split("\n", 1)[0]
    separatore = max(";,\t|", key=prima.count)
    try:
        lettore = csv.DictReader(io.StringIO(contenuto), delimiter=separatore)
        righe = [{k: v for k, v in r.items() if k and isinstance(v, str)} for r in lettore]
    except csv.Error as e:
        raise NonRaggiungibile(t("File CSV non leggibile")) from e
    if len(_csv) >= FILE_IN_MEMORIA:
        _csv.clear()
    _csv[url] = (time.time() + 24 * 3600, cast(list[Json], righe))
    return _csv[url][1]


def leggi_righe(f: Fonte, termine: str, limite: int = PAGINA, salto: int = 0) -> list[Json]:
    if f.accesso == "CSV":
        cercato = piano(termine)
        colonne = [f.campi.get(c, "") for c in ("nome", "attivita")]
        righe = _righe_csv(f.url)
        trovate = [r for r in righe if any(cercato in piano(testo(r, c)) for c in colonne if c)]
        return (trovate if cercato else righe)[salto : salto + limite]
    parametri = dict(f.parametri)
    if termine and f.parametro_testo:
        parametri[f.parametro_testo] = termine
    if f.parametro_limite:
        parametri[f.parametro_limite] = str(limite)
    if f.parametro_salto and salto:
        parametri[f.parametro_salto] = str(salto)
    attendi_turno(urlsplit(f.url).hostname or "", 1.0)
    unione = "&" if urlsplit(f.url).query else "?"
    grezzo = scarica_dati(f.url + (unione + urlencode(parametri) if parametri else ""))
    try:
        dato: object = json.loads(grezzo)
    except ValueError as e:
        raise NonRaggiungibile(t("Risposta non leggibile")) from e
    righe = [cast(Json, x) for x in lista(nodo(dato, *f.percorso)) if isinstance(x, dict)]
    # Il limite chiesto al portale può essere ignorato: si applica anche qui.
    return righe[: limite if f.parametro_limite else PAGINA * PAGINE]


def _sito(valore: str) -> str:
    if not re.fullmatch(r"(https?://)?([\w-]+\.)+([^\W\d_]{2,}|xn--[a-z0-9-]+)(/\S*)?", valore):
        return ""
    return valore if valore.startswith(("http://", "https://")) else f"https://{valore}"


def impresa_da(f: Fonte, riga: Json) -> Impresa | None:
    """Vuoto se manca il nome, se l'impresa è cessata o in liquidazione, o se è una persona fisica."""
    valori = {campo: testo(riga, colonna)[:300] for campo, colonna in f.campi.items()}
    if not valori.get("nome"):
        return None
    if f.valori_attivi and "stato" in f.campi:
        ammessi = {piano(v) for v in f.valori_attivi}
        if piano(valori.get("stato", "")) not in ammessi:
            return None
    if re.search(r"liquidaci|liquidacao|liquidazi|\b(in|en) liquidation\b", piano(valori["nome"])):
        return None
    if piano(valori.get("forma", "")) in {piano(v) for v in f.valori_persone}:
        return None
    numero = valori.get("numero", "")
    nota = (
        t("Numero {numero}.", numero=numero) if numero else t("Scheda senza numero di iscrizione.")
    )
    return Impresa(
        nome=valori["nome"].strip("~\"' "),
        paese=f.paese,
        indirizzo=valori.get("indirizzo", ""),
        citta=valori.get("citta", ""),
        cap=valori.get("cap", ""),
        attivita=valori.get("attivita", ""),
        sito=_sito(valori.get("sito", "")),
        telefono=valori.get("telefono", "")[:60],
        email=valori.get("email", "") if "@" in valori.get("email", "") else "",
        registro=f.nome if numero else "",
        numero=numero,
        stato="parziale",
        motivo=t("Presente in «{nome}», fonte aperta aggiunta in automatico.", nome=f.nome),
        evidenze=[Evidenza(titolo=f.nome, url=f.pagina, nota=nota)],
    )


def pertinente(i: Impresa, termine: str) -> bool:
    """La ricerca libera di un portale guarda ogni colonna: qui contano nome e attività."""
    dove = piano(f"{i.nome} {i.attivita}")
    return all(parola in dove for parola in piano(termine).split())


def cerca(r: Ricerca, f: Fonte) -> Esito:
    c = r.criteri
    righe: list[Impresa] = []
    lette = 0
    pagine = PAGINE if f.parametro_salto or f.accesso == "CSV" else 1
    for pagina in range(pagine):
        blocco = leggi_righe(f, c.termine, PAGINA, pagina * PAGINA)
        lette += len(blocco)
        trovate = (impresa_da(f, x) for x in blocco)
        righe += [i for i in trovate if i and pertinente(i, c.termine) and nel_luogo(i, c.luogo)]
        if len(blocco) < PAGINA or len(righe) >= r.massimo:
            break
    for i in righe:
        i.ruolo = r.ruolo()
    passo = t(
        "Nome o attività contenente «{termine}»: {lette} schede lette, {n_righe} in lista.",
        termine=c.termine,
        lette=lette,
        n_righe=len(righe),
    )
    return Esito(f.chiave, righe, passo)


def per_nome(f: Fonte, nome: str) -> Impresa | None:
    righe = leggi_righe(f, nome, PAGINA)
    if len(righe) >= PAGINA:
        return None  # Elenco troncato: un omonimo potrebbe essere rimasto fuori.
    trovate = (impresa_da(f, x) for x in righe)
    uguali = [i for i in trovate if i and nome_normale(i.nome) == nome_normale(nome)]
    return uguali[0] if len(uguali) == 1 else None


def oggi() -> str:
    return date.today().isoformat()
