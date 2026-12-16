"""Lettori del cricchetto: dall'uscita di uno strumento ai conteggi per file e per regola.

Sta in un modulo a parte perché cricchetto.py resti sotto le 500 righe che lui stesso impone.
Va copiato accanto a cricchetto.py. I percorsi restano come li scrive lo strumento: a renderli
relativi alla radice del repo pensa chi chiama.

Per le regole a soglia (complessità, istruzioni, argomenti, rami, profondità) accanto al
conteggio si registra la misura di ogni funzione, con una voce "REGOLA @funzione".
"""

from __future__ import annotations

import functools
import json
import re

ERRORE_ESLINT = 2  # severità "error" nell'uscita JSON di eslint
Conteggi = dict  # {file: {regola: numero}}
MISURA = " @"  # "C901 @calcola": 15 è la misura della funzione, accanto al conteggio "C901": 1
SENZA_NOME = "(senza nome)"
MISURATE_RUFF = ("C901", "PLR0911", "PLR0912", "PLR0913", "PLR0915", "PLR0916", "PLR0917")
MISURATE_ESLINT = (
    "complexity",
    "max-statements",
    "max-params",
    "max-depth",
    "max-lines-per-function",
    "max-nested-callbacks",
)
RE_MISURA_RUFF = re.compile(r"\((\d+) > \d+\)\s*$")
RE_MISURA_ESLINT = re.compile(r"(?:of |\()(\d+)\)?\. Maximum allowed is \d+")
RE_ASSEGNATA = re.compile(r"(\w+)\s*(?::[^=]*)?=\s*(?:async\s+)?(?:[\w.]+\(\s*)*(?:async\s+)?$")


def aggiungi(conteggi: Conteggi, file: str, regola: str, quanti: int = 1) -> None:
    voce = conteggi.setdefault(file, {})
    voce[regola] = voce.get(regola, 0) + quanti


def json_da(testo: str):
    """Il primo valore JSON nel testo: alcuni strumenti scrivono avvisi prima."""
    for inizio, carattere in enumerate(testo):
        if carattere in "[{":
            try:
                return json.loads(testo[inizio:])
            except json.JSONDecodeError:
                continue
    raise ValueError("nessun JSON nell'uscita dello strumento")


# --- lettori: dall'uscita di uno strumento ai conteggi ------------------------


@functools.lru_cache(maxsize=512)
def righe_di(file: str) -> tuple:
    try:
        with open(file, encoding="utf-8", errors="replace") as f:
            return tuple(f)
    except OSError:
        return ()


def riga_di(file: str, numero: int) -> str:
    righe = righe_di(file)
    return righe[numero - 1] if 0 < numero <= len(righe) else ""


def nome_ruff(voce: dict) -> str:
    """La funzione a cui si riferisce la voce: ruff la indica con la posizione del nome."""
    inizio, fine = voce.get("location") or {}, voce.get("end_location") or {}
    if inizio.get("row") and inizio.get("row") == fine.get("row"):
        riga = riga_di(voce["filename"], inizio["row"])
        nome = riga[inizio.get("column", 1) - 1 : fine.get("column", 1) - 1]
        if nome.isidentifier():
            return nome
    citato = re.search(r"`(\w+)`", voce.get("message") or "")
    return citato.group(1) if citato else SENZA_NOME


def leggi_ruff(uscita: str, conf: dict) -> Conteggi:
    conteggi: Conteggi = {}
    misurate = conf.get("misurate", MISURATE_RUFF)
    for voce in json_da(uscita) if uscita.strip() else []:
        codice = voce.get("code") or "sintassi"
        aggiungi(conteggi, voce["filename"], codice)
        misura_ = RE_MISURA_RUFF.search(voce.get("message") or "") if codice in misurate else None
        if misura_:
            chiave = f"{codice}{MISURA}{nome_ruff(voce)}"
            aggiungi(conteggi, voce["filename"], chiave, int(misura_.group(1)))
    return conteggi


def leggi_formato(uscita: str, _conf: dict) -> Conteggi:
    """ruff format --check: JSON da ruff 0.16, righe "Would reformat:" nelle versioni precedenti."""
    file: set = set()
    try:
        file = {voce["filename"] for voce in json_da(uscita)} if uscita.strip() else set()
    except ValueError:
        for riga in uscita.splitlines():
            trovato = re.match(r"^Would reformat: (.+)$", riga.strip())
            if trovato:
                file.add(trovato.group(1))
    conteggi: Conteggi = {}
    for nome in file:
        aggiungi(conteggi, nome, "formato")
    return conteggi


def leggi_pyright(uscita: str, _conf: dict) -> Conteggi:
    conteggi: Conteggi = {}
    for voce in json_da(uscita).get("generalDiagnostics", []):
        if voce.get("severity") == "error":
            aggiungi(conteggi, voce["file"], voce.get("rule") or "errore")
    return conteggi


def nome_eslint(file: str, messaggio: dict) -> str:
    """Il nome fra apici nel messaggio, oppure la costante a cui è assegnata una funzione freccia."""
    citato = re.search(r"'([^']+)'", messaggio.get("message") or "")
    if citato:
        return citato.group(1)
    prima = riga_di(file, messaggio.get("line", 0))[: max(messaggio.get("column", 1) - 1, 0)]
    assegnata = RE_ASSEGNATA.search(prima)
    return assegnata.group(1) if assegnata else SENZA_NOME


def leggi_eslint(uscita: str, conf: dict) -> Conteggi:
    conteggi: Conteggi = {}
    misurate = conf.get("misurate", MISURATE_ESLINT)
    for file in json_da(uscita):
        for messaggio in file.get("messages", []):
            if messaggio.get("severity") != ERRORE_ESLINT:
                continue
            regola = messaggio.get("ruleId") or "sintassi"
            aggiungi(conteggi, file["filePath"], regola)
            testo = messaggio.get("message") or ""
            misura_ = RE_MISURA_ESLINT.search(testo) if regola in misurate else None
            if misura_:
                chiave = f"{regola}{MISURA}{nome_eslint(file['filePath'], messaggio)}"
                aggiungi(conteggi, file["filePath"], chiave, int(misura_.group(1)))
    return conteggi


def leggi_vulture(uscita: str, _conf: dict) -> Conteggi:
    conteggi: Conteggi = {}
    for riga in uscita.splitlines():
        trovato = re.match(r"^(.+?):\d+: unused ", riga)
        if trovato:
            aggiungi(conteggi, trovato.group(1), "inutilizzato")
    return conteggi


def leggi_knip(uscita: str, _conf: dict) -> Conteggi:
    conteggi: Conteggi = {}
    dati = json_da(uscita)
    for file in dati.get("files", []):
        aggiungi(conteggi, file, "file-inutilizzato")
    for voce in dati.get("issues", []):
        for tipo in ("exports", "types", "duplicates", "enumMembers", "classMembers"):
            quanti = len(voce.get(tipo) or [])
            if quanti:
                aggiungi(conteggi, voce["file"], tipo, quanti)
    return conteggi


LETTORI = {
    "ruff": leggi_ruff,
    "formato": leggi_formato,
    "pyright": leggi_pyright,
    "eslint": leggi_eslint,
    "vulture": leggi_vulture,
    "knip": leggi_knip,
}
