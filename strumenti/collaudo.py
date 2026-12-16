"""Batteria di collaudo: ricerche reali con l'esito atteso scritto prima, da giocare prima di ogni rilascio.

Uso: .venv/bin/python strumenti/collaudo.py [parte-del-nome-del-caso]
Le chiavi (Google Places, OpenRouter) si leggono da ~/.config/scout-collaudo.env e non si stampano.
Scrive collaudo/resoconto.md con caso, atteso, ottenuto ed esito, e l'impronta del codice provato.
"""

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))

from app import dialogo, web  # noqa: E402
from app.archivio import ArchivioFile  # noqa: E402
from app.mazzo import Mazzo, chiavi_comuni, usa  # noqa: E402
from app.modelli import Criteri, Impostazioni  # noqa: E402
from app.prodotti import piano  # noqa: E402

CHIAVI = Path.home() / ".config" / "scout-collaudo.env"
CASI = RADICE / "collaudo" / "casi.json"
RESOCONTO = RADICE / "collaudo" / "resoconto.md"
DETTAGLIO = RADICE / "collaudo" / "dettaglio.json"
NODE = shutil.which("node") or "node"
INCERTE_MIN, INCERTE_MAX = 5, 0.3
TEMPI: list[float] = []  # secondi di ogni ricerca, dalla domanda alla lista giudicata
CAMPI = ("ruolo", "paese", "prodotto", "luogo", "nace", "osm", "escludi", "con_sito", "scartate")


def carica_chiavi() -> None:
    for riga in CHIAVI.read_text().splitlines() if CHIAVI.exists() else []:
        nome, _, valore = riga.partition("=")
        if nome.strip() and not nome.startswith("#") and valore.strip():
            os.environ[nome.strip()] = valore.strip()
    # Solo per firmare le righe in locale, come fa il server: non è il segreto di produzione.
    os.environ.setdefault("SCOUT_SEGRETO", os.urandom(24).hex())


def impronta() -> str:
    """Il codice provato: commit e, se ci sono modifiche non salvate, il loro hash."""
    git = ["git", "-C", str(RADICE)]
    commit = subprocess.run(
        [*git, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False
    )
    sporco = subprocess.run(
        [*git, "status", "--porcelain"], capture_output=True, text=True, check=False
    )
    return commit.stdout.strip() + ("+modifiche" if sporco.stdout.strip() else "")


def lista(righe: list[dict[str, object]], criteri: Criteri, **altro: object) -> dict[str, object]:
    dati = {"righe": righe, "criteri": criteri.model_dump(), **altro}
    uscita = subprocess.run(
        [NODE, str(RADICE / "collaudo" / "lista.mjs")],
        input=json.dumps(dati),
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(uscita.stdout)


class Partita:
    """Una conversazione come la conduce la pagina: criteri, lista, storia."""

    def __init__(self, archivio: ArchivioFile, imp: Impostazioni) -> None:
        self.archivio, self.imp = archivio, imp
        self.criteri, self.sospeso = Criteri(), None
        self.righe: list[dict[str, object]] = []
        self.storia: list[dialogo.Battuta] = []

    def gioca(self, frase: str) -> dict[str, object]:
        m = dialogo.Messaggio(
            testo=frase,
            criteri=self.criteri,
            sospeso=self.sospeso,
            storia=self.storia[-8:],
            imprese=len(self.righe),
        )
        a = dialogo.rispondi(m, self.imp)
        self.sospeso = a.criteri if a.in_sospeso else None
        testo, prima = (
            a.testo,
            list(lista(self.righe, self.criteri)["visibili"]) if self.righe else [],
        )
        if a.azione == "cerca":
            inizio = time.monotonic()
            esito = web._esegui(a.criteri, "admin", self.archivio, self.imp)
            TEMPI.append(time.monotonic() - inizio)
            self.righe, self.criteri = list(esito["righe"]), a.criteri  # type: ignore[arg-type]
            testo = " ".join([testo, *esito["avvisi"]])  # type: ignore[misc]
        elif a.azione == "filtra":
            self.criteri = a.criteri
            testo += " " + str(lista(self.righe, self.criteri, prima=prima)["differenza"])
        elif a.azione == "perche":
            spiega = lista(self.righe, self.criteri, nome=a.nome)["spiega"]
            testo = spiega["testo"]
            if spiega.get("escludi"):
                voci = ", ".join(x for x in (self.criteri.escludi, spiega["escludi"]) if x)[:120]
                self.criteri = self.criteri.model_copy(update={"escludi": voci})
        self.storia += [
            dialogo.Battuta(da="utente", testo=frase),
            dialogo.Battuta(da="scout", testo=testo[:1500]),
        ]
        visibili = (
            [self.righe[k] for k in lista(self.righe, self.criteri)["visibili"]]
            if self.righe
            else []
        )
        return {
            "azione": a.azione,
            "scartate": [r for r in self.righe if r.get("pertinenza") == "non_pertinente"],
            "testo": testo,
            "visibili": visibili,
            "criteri": self.criteri,
            "tutte": len(self.righe),
        }


def controlla(ottenuto: dict[str, object], attesi: dict[str, object]) -> list[str]:
    """I difetti rispetto all'atteso; nessuno vuol dire turno pulito."""
    difetti: list[str] = []
    criteri: Criteri = ottenuto["criteri"]  # type: ignore[assignment]
    valori = {k: str(getattr(criteri, k)).lower() for k in CAMPI} | {"azione": ottenuto["azione"]}
    righe = [f"{piano(str(r['nome']))} | {piano(str(r['attivita']))}" for r in ottenuto["visibili"]]  # type: ignore[union-attr]
    testo = piano(str(ottenuto["testo"]))
    for chiave, atteso in attesi.items():
        if chiave in valori and not re.search(str(atteso), str(valori[chiave]), re.IGNORECASE):
            difetti.append(f"{chiave}={valori[chiave]!r}, atteso {atteso}")
    if "testo" in attesi and not re.search(str(attesi["testo"]), testo):
        difetti.append(f"risposta senza «{attesi['testo']}»")
    if "testo_no" in attesi and re.search(str(attesi["testo_no"]), testo):
        difetti.append(f"risposta con «{attesi['testo_no']}»")
    if len(righe) < int(attesi.get("min", 0)):  # type: ignore[arg-type]
        difetti.append(f"{len(righe)} imprese, attese almeno {attesi['min']}")
    intrusi = [r for r in righe if "vietati" in attesi and re.search(str(attesi["vietati"]), r)]
    if intrusi:
        difetti.append(f"{len(intrusi)} intrusi: " + "; ".join(intrusi[:4]))
    if (
        righe
        and "richiesti" in attesi
        and not any(re.search(str(attesi["richiesti"]), r) for r in righe)
    ):
        difetti.append(f"nessuna impresa con «{attesi['richiesti']}»")
    incerte = sum(r.get("pertinenza") == "incerta" for r in ottenuto["visibili"])  # type: ignore[union-attr]
    if (
        ottenuto["azione"] == "cerca"
        and len(righe) >= INCERTE_MIN
        and incerte > len(righe) * INCERTE_MAX
    ):
        # Una lista quasi tutta «da confermare» non è una risposta pulita.
        difetti.append(f"{incerte} imprese su {len(righe)} da confermare")
    senza = sum(not r.get("pertinenza") for r in ottenuto["visibili"])  # type: ignore[union-attr]
    if ottenuto["azione"] == "cerca" and senza:
        difetti.append(f"{senza} imprese senza giudizio")
    return difetti


def riassunto(o: dict[str, object]) -> str:
    c: Criteri = o["criteri"]  # type: ignore[assignment]
    nomi = ", ".join(str(r["nome"]) for r in o["visibili"][:4])  # type: ignore[index]
    campi = " ".join(f"{k}={getattr(c, k)}" for k in CAMPI if getattr(c, k))
    return f"{o['azione']} · {len(o['visibili'])}/{o['tutte']} visibili · {campi} · {nomi} · «{str(o['testo'])[:160]}»"  # type: ignore[arg-type]


class Costi(logging.Handler):
    """Somma il costo delle chiamate al modello che il codice registra nei log."""

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.dollari, self.chiamate = 0.0, 0

    def emit(self, record: logging.LogRecord) -> None:
        trovato = re.search(r"costo=([\d.e-]+)", record.getMessage())
        if trovato:
            self.dollari += float(trovato[1])
            self.chiamate += 1


def main() -> int:
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger().handlers[0].setLevel(logging.WARNING)
    costi = Costi()
    logging.getLogger().addHandler(costi)
    logging.getLogger().setLevel(logging.INFO)
    for rumoroso in ("httpx", "httpcore"):
        logging.getLogger(rumoroso).setLevel(logging.WARNING)
    carica_chiavi()
    filtro = sys.argv[1].lower() if len(sys.argv) > 1 else ""
    casi = [c for c in json.loads(CASI.read_text()) if filtro in c["caso"].lower()]
    archivio, imp = ArchivioFile(Path(tempfile.mkdtemp())), Impostazioni(cache_ore=0)
    mazzo = Mazzo("admin", comuni=chiavi_comuni())
    google, modello = "google" in mazzo.comuni, "openrouter" in mazzo.comuni
    righe_md, puliti, dettaglio = [], 0, []
    for caso in casi:
        partita, difetti, ottenuti, inizio = Partita(archivio, imp), [], [], time.monotonic()
        with usa(mazzo):
            for k, turno in enumerate(caso["turni"]):
                o = partita.gioca(turno["frase"])
                trovati = controlla(o, turno["attesi"])
                difetti += [f"«{turno['frase']}»: {d}" for d in trovati]
                if k == 0:
                    # La prima risposta deve già essere pulita: i seguiti restringono, non correggono.
                    prima = "sì" if not trovati else "no"
                ottenuti.append(f"«{turno['frase']}» → {riassunto(o)}")
                dettaglio.append(
                    {
                        "caso": caso["caso"],
                        "frase": turno["frase"],
                        "testo": o["testo"],
                        **{
                            k: [
                                {c: r.get(c) for c in ("nome", "attivita", "pertinenza", "perche")}
                                for r in o[k]
                            ]
                            for k in ("visibili", "scartate")
                        },
                    }
                )  # type: ignore[union-attr]
        puliti += not difetti
        esito = "pulito" if not difetti else "difetti: " + " / ".join(difetti)
        print(
            f"[{'OK' if not difetti else 'KO'}] {caso['caso']} ({time.monotonic() - inizio:.0f} s)",
            flush=True,
        )
        for d in difetti:
            print("     ", d, flush=True)
        giri = f"{len(caso['turni'])} ({'ricerca' if len(caso['turni']) == 1 else 'ricerca e seguiti'}), prima risposta pulita: {prima}"
        celle = [caso["caso"], caso["atteso"], "<br>".join(ottenuti), giri, esito]
        righe_md.append(
            "| " + " | ".join(x.replace("|", "/").replace("\n", " ") for x in celle) + " |"
        )
    totale = "pulita" if puliti == len(casi) and google and modello and not filtro else "non pulita"
    DETTAGLIO.write_text(json.dumps(dettaglio, ensure_ascii=False, indent=1))
    RESOCONTO.write_text(
        f"# Collaudo di Scout\n\nCodice: {impronta()} · {time.strftime('%d/%m/%Y %H:%M')} · "
        f"Google Places: {'sì' if google else 'no'} · modello online: {'sì' if modello else 'no'}\n\n"
        f"Batteria: {totale} ({puliti} casi puliti su {len(casi)}) · "
        f"modello: {costi.chiamate} chiamate, {costi.dollari:.4f} $ · "
        f"tempo medio per ricerca: {sum(TEMPI) / max(len(TEMPI), 1):.0f} s (massimo {max(TEMPI, default=0):.0f} s)\n\n"
        "| Caso | Atteso | Ottenuto | Giri | Esito |\n|---|---|---|---|---|\n"
        + "\n".join(righe_md)
        + "\n"
    )
    print(f"\nBatteria {totale}: {puliti}/{len(casi)} · resoconto in {RESOCONTO}")
    return 0 if totale == "pulita" else 1


if __name__ == "__main__":
    sys.exit(main())
