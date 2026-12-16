#!/usr/bin/env python3
"""cricchetto: il debito di qualità può solo scendere.

Ogni strumento (lint, formato, tipi, righe per file, codice morto) produce un
conteggio per file e per regola. La base registrata sta in qualita/debito.json.
La verifica fallisce quando un conteggio supera la base: un file nuovo parte da
zero, un file vecchio non può peggiorare. Le eccezioni si registrano con il
motivo scritto accanto, e la base si abbassa con un comando quando il debito
scende.

Per le regole a soglia (complessità, istruzioni, argomenti, rami, profondità) il
conteggio non basta: una funzione che passa da 15 a 30 resta una violazione
sola. Di quelle si registra anche la misura, funzione per funzione, con una
voce "REGOLA @funzione" accanto al conteggio: la misura non può salire e una
funzione nuova oltre soglia non entra al posto di una sistemata.

    python3 qualita/cricchetto.py verifica [strumento ...]
    python3 qualita/cricchetto.py verifica --file src/a.py src/b.py
    python3 qualita/cricchetto.py inizia [strumento ...] [--forza --motivo "perché"]
    python3 qualita/cricchetto.py base [origin/beta]   (il debito non sale senza deroga)
    python3 qualita/cricchetto.py aggiorna [strumento ...]
    python3 qualita/cricchetto.py pesa [strumento ...]
    python3 qualita/cricchetto.py deroga STRUMENTO FILE REGOLA --motivo "perché"
    python3 qualita/cricchetto.py rinomina VECCHIO NUOVO
    python3 qualita/cricchetto.py stato

Solo libreria standard, Python 3.9 o superiore. Gli strumenti e i loro comandi
stanno in qualita/cricchetto.json, i lettori delle loro uscite in qualita/lettori.py. Fonte: kit qualità PiirZ
"""

from __future__ import annotations

import argparse
import contextlib
import datetime
import fnmatch
import json
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # niente __pycache__ nei repo che ospitano lo strumento

from debito_base import controlla as controlla_base  # noqa: E402
from lettori import LETTORI, MISURA, Conteggi  # noqa: E402

VERSIONE = "1.3.0"
MOTIVO_MINIMO = 10  # caratteri: una deroga senza spiegazione non è una deroga


def radice() -> Path:
    # La radice del progetto è la cartella che contiene qualita/: coincide con la radice git
    # in un repo singolo ed è il sottoprogetto in un monorepo (services/api, apps/web).
    accanto = Path(__file__).resolve().parent.parent
    if (accanto / "qualita" / "cricchetto.json").is_file():
        return accanto
    try:
        fuori = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True, check=True
        )
        return Path(fuori.stdout.strip())
    except (subprocess.CalledProcessError, FileNotFoundError):
        return Path.cwd()


RADICE = radice()
CONFIG = RADICE / "qualita" / "cricchetto.json"
DEBITO = RADICE / "qualita" / "debito.json"


def relativo(percorso: str) -> str:
    p = Path(percorso)
    if p.is_absolute():
        with contextlib.suppress(ValueError):
            p = p.resolve().relative_to(RADICE.resolve())
    return p.as_posix()


def file_del_repo(conf: dict, bersagli: list | None) -> list:
    """File tracciati da git che lo strumento guarda: estensioni, percorsi, esclusioni."""
    estensioni = tuple(conf.get("estensioni", [".py", ".ts", ".tsx", ".js", ".jsx", ".mjs"]))
    includi, escludi = conf.get("includi", []), conf.get("escludi", [])
    if bersagli:
        elenco = bersagli
    else:
        fuori = subprocess.run(
            ["git", "ls-files", "-z"], cwd=RADICE, capture_output=True, text=True, check=True
        )
        elenco = [f for f in fuori.stdout.split("\0") if f]
    scelti = []
    for file in elenco:
        if not file.endswith(estensioni) or not (RADICE / file).is_file():
            continue
        if includi and not any(fnmatch.fnmatch(file, g) for g in includi):
            continue
        if any(fnmatch.fnmatch(file, g) for g in escludi):
            continue
        scelti.append(file)
    return scelti


def conta_righe(conf: dict, bersagli: list | None) -> Conteggi:
    """File oltre la soglia di righe: il valore registrato è la lunghezza."""
    soglia = int(conf.get("soglia", 500))
    conteggi: Conteggi = {}
    for file in file_del_repo(conf, bersagli):
        with open(RADICE / file, "rb") as f:
            righe = sum(1 for _ in f)
        if righe > soglia:
            conteggi[file] = {"righe": righe}
    return conteggi


def cerca_marcatore(conf: dict, bersagli: list | None) -> Conteggi:
    """File che non portano il marcatore richiesto nelle prime righe (es. '# pyright: strict')."""
    marcatore, entro = conf["marcatore"], int(conf.get("entro_righe", 5))
    conteggi: Conteggi = {}
    for file in file_del_repo(conf, bersagli):
        with open(RADICE / file, encoding="utf-8", errors="replace") as f:
            testa = [next(f, "") for _ in range(entro)]
        if not any(marcatore in riga for riga in testa) and any(r.strip() for r in testa):
            conteggi[file] = {conf.get("regola", "senza-marcatore"): 1}
    return conteggi


INTERNI = {"righe": conta_righe, "marcatore": cerca_marcatore}


# --- esecuzione ---------------------------------------------------------------


class ErroreStrumento(Exception):
    pass


def normalizza(conteggi: Conteggi) -> Conteggi:
    """Percorsi relativi alla radice del repo, come quelli registrati nella base."""
    puliti: Conteggi = {}
    for file, regole in conteggi.items():
        voce = puliti.setdefault(relativo(file), {})
        for regola, quanti in regole.items():
            voce[regola] = voce.get(regola, 0) + quanti
    return puliti


def misura(nome: str, conf: dict, bersagli: list | None) -> Conteggi:
    tipo = conf.get("analizza", nome)
    if tipo in INTERNI:
        return INTERNI[tipo](conf, bersagli)
    lettore = LETTORI.get(tipo)
    if lettore is None:
        raise ErroreStrumento(f"{nome}: lettore sconosciuto '{tipo}'")
    comando: list = []
    for pezzo in conf["comando"]:
        if pezzo == "{bersaglio}":
            comando.extend(bersagli or conf.get("tutto", ["."]))
        else:
            comando.append(pezzo)
    try:
        esito = subprocess.run(comando, cwd=RADICE, capture_output=True, text=True)
    except FileNotFoundError as errore:
        raise ErroreStrumento(f"{nome}: comando non trovato ({comando[0]})") from errore
    ammessi = conf.get("uscite_ammesse", [0, 1])
    if esito.returncode not in ammessi:
        coda = (esito.stderr or esito.stdout).strip()[-600:]
        raise ErroreStrumento(f"{nome}: uscita {esito.returncode}\n{coda}")
    try:
        return normalizza(lettore(esito.stdout, conf))
    except (ValueError, KeyError, TypeError) as errore:
        coda = (esito.stderr or esito.stdout).strip()[-600:]
        raise ErroreStrumento(f"{nome}: uscita non leggibile ({errore})\n{coda}") from errore


def carica_config() -> dict:
    if not CONFIG.exists():
        sys.exit(f"cricchetto: manca {CONFIG.relative_to(RADICE)}")
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def carica_debito() -> dict:
    if DEBITO.exists():
        return json.loads(DEBITO.read_text(encoding="utf-8"))
    return {"voci": {}, "deroghe": []}


def salva_debito(debito: dict) -> None:
    debito["voci"] = {
        strumento: {
            file: dict(sorted(regole.items())) for file, regole in sorted(voci.items()) if regole
        }
        for strumento, voci in sorted(debito.get("voci", {}).items())
    }
    DEBITO.write_text(json.dumps(debito, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def scelti(config: dict, richiesti: list) -> list:
    tutti = config["strumenti"]
    nomi = richiesti or list(tutti)
    ignoti = [n for n in nomi if n not in tutti]
    if ignoti:
        sys.exit(f"cricchetto: strumenti sconosciuti: {', '.join(ignoti)}")
    return nomi


def bersagli_per(conf: dict, bersagli: list | None):
    """I file richiesti che questo strumento guarda. None = tutto il repo; [] = niente da fare."""
    if bersagli is None:
        return None
    if not conf.get("per_file", True):
        return []
    estensioni = tuple(conf.get("estensioni", [])) or None
    return [
        f
        for f in bersagli
        if (RADICE / f).is_file()
        and (estensioni is None or f.endswith(estensioni))
        and not any(fnmatch.fnmatch(f, g) for g in conf.get("escludi", []))
        and (not conf.get("includi") or any(fnmatch.fnmatch(f, g) for g in conf["includi"]))
    ]


def totale(voci: Conteggi) -> int:
    """Le voci contate: le misure delle regole a soglia non sono voci in più."""
    return sum(
        n for regole in voci.values() for regola, n in regole.items() if MISURA not in regola
    )


def misure_di(regole: dict, codice: str) -> dict:
    prefisso = codice + MISURA
    return {regola: n for regola, n in regole.items() if regola.startswith(prefisso)}


def stato_misura(regola: str, prima_file: dict, ora_file: dict) -> str:
    """Come trattare una misura: 'confronta', 'contata' (la segnala già il conteggio), 'senza base'."""
    codice = regola.split(MISURA)[0]
    if ora_file.get(codice, 0) > prima_file.get(codice, 0):
        return "contata"
    if prima_file.get(codice) and not misure_di(prima_file, codice):
        return "senza base"
    return "confronta"


def confronta(base: Conteggi, ora: Conteggi, solo: list | None):
    """Peggioramenti, miglioramenti e voci a soglia la cui base non ha ancora la misura."""
    peggio, meglio, senza_misura = [], [], set()
    for file in sorted(set(base) | set(ora)):
        if solo is not None and file not in solo:
            continue
        prima_file, ora_file = base.get(file, {}), ora.get(file, {})
        for regola in sorted(set(prima_file) | set(ora_file)):
            if MISURA in regola:
                stato = stato_misura(regola, prima_file, ora_file)
                if stato == "senza base":
                    senza_misura.add((file, regola.split(MISURA)[0]))
                if stato != "confronta":
                    continue
            prima, adesso = prima_file.get(regola, 0), ora_file.get(regola, 0)
            if adesso > prima:
                peggio.append((file, regola, prima, adesso))
            elif adesso < prima:
                meglio.append((file, regola, prima, adesso))
    return peggio, meglio, senza_misura


def descrivi(regola: str) -> str:
    if MISURA not in regola:
        return regola
    codice, nome = regola.split(MISURA, 1)
    return f"{codice} in {nome}:"


def stampa_esito(nome: str, confronto: tuple, args, tutto: bool) -> None:
    peggio, meglio, senza_misura = confronto
    if peggio:
        print(f"✗ {nome}: {len(peggio)} peggioramenti")
        for file, regola, prima, adesso in peggio[: args.massimo]:
            print(f"    {file}: {descrivi(regola)} {adesso} (base {prima})")
        if len(peggio) > args.massimo:
            print(f"    ... e altri {len(peggio) - args.massimo}")
    elif not args.silenzioso:
        nota = f", {len(meglio)} voci scese: lanciare 'aggiorna'" if meglio and tutto else ""
        print(f"✓ {nome}{nota}")
    if senza_misura and tutto and not args.silenzioso:
        print(
            f"  {nome}: {len(senza_misura)} voci a soglia senza misura nella base: lanciare 'pesa'"
        )


def cmd_verifica(args) -> int:
    config, debito = carica_config(), carica_debito()
    richiesti = [relativo(f) for f in args.file] if args.file else None
    esito = 0
    for nome in scelti(config, args.strumenti):
        conf = config["strumenti"][nome]
        bersagli = bersagli_per(conf, richiesti)
        if bersagli == []:
            continue
        if nome not in debito["voci"]:
            print(f"✗ {nome}: nessuna base registrata, lanciare 'inizia {nome}'")
            esito = 1
            continue
        try:
            ora = misura(nome, conf, bersagli)
        except ErroreStrumento as errore:
            print(f"✗ {errore}")
            esito = 1
            continue
        confronto = confronta(debito["voci"][nome], ora, bersagli)
        esito = 1 if confronto[0] else esito
        stampa_esito(nome, confronto, args, bersagli is None)
    if esito:
        print("Correggere, oppure registrare l'eccezione con il motivo:")
        print('  python3 qualita/cricchetto.py deroga STRUMENTO FILE REGOLA --motivo "perché"')
    return esito


def cmd_inizia(args) -> int:
    config, debito = carica_config(), carica_debito()
    if args.forza and len((args.motivo or "").strip()) < MOTIVO_MINIMO:
        sys.exit("cricchetto: rifare la base richiede --motivo scritto per esteso")
    for nome in scelti(config, args.strumenti):
        if nome in debito["voci"] and not args.forza:
            print(f"- {nome}: base già presente (usare --forza per rifarla)")
            continue
        ora = misura(nome, config["strumenti"][nome], None)
        debito["voci"][nome] = ora
        if args.forza:
            oggi = datetime.date.today().isoformat()
            voce = {"data": oggi, "strumento": nome, "file": "*", "regola": "base"}
            debito.setdefault("deroghe", []).append({**voce, "motivo": args.motivo.strip()})
        print(f"✓ {nome}: base registrata, {totale(ora)} voci in {len(ora)} file")
    debito.setdefault("adozione", datetime.date.today().isoformat())
    debito.setdefault("deroghe", [])
    salva_debito(debito)
    return 0


def cmd_aggiorna(args) -> int:
    config, debito = carica_config(), carica_debito()
    for nome in scelti(config, args.strumenti):
        if nome not in debito["voci"]:
            continue
        ora = misura(nome, config["strumenti"][nome], None)
        prima = totale(debito["voci"][nome])
        nuova: Conteggi = {}
        for file, regole in debito["voci"][nome].items():
            for regola, quanti in regole.items():
                tenuti = min(quanti, ora.get(file, {}).get(regola, 0))
                if tenuti:
                    nuova.setdefault(file, {})[regola] = tenuti
        debito["voci"][nome] = nuova
        print(f"✓ {nome}: {prima} → {totale(nuova)}")
    salva_debito(debito)
    return 0


def cmd_pesa(args) -> int:
    """Aggiunge alla base le misure che mancano, senza toccare ciò che c'è già.

    Serve una volta sola alle basi registrate prima che le misure esistessero.
    """
    config, debito = carica_config(), carica_debito()
    for nome in scelti(config, args.strumenti):
        conf = config["strumenti"][nome]
        if nome not in debito["voci"] or conf.get("analizza", nome) not in LETTORI:
            continue
        ora = misura(nome, conf, None)
        aggiunte = 0
        for file, regole in debito["voci"][nome].items():
            ora_file = ora.get(file, {})
            for codice in [r for r in regole if MISURA not in r and not misure_di(regole, r)]:
                nuove = misure_di(ora_file, codice)
                if not nuove:
                    continue
                if ora_file.get(codice, 0) > regole[codice]:
                    print(f"  ! {file}: {codice} è già oltre la base, misura non registrata")
                    continue
                regole.update(nuove)
                aggiunte += len(nuove)
        print(f"✓ {nome}: {aggiunte} misure registrate")
    salva_debito(debito)
    return 0


def cmd_deroga(args) -> int:
    config, debito = carica_config(), carica_debito()
    if args.strumento not in config["strumenti"]:
        sys.exit(f"cricchetto: strumento sconosciuto: {args.strumento}")
    if len(args.motivo.strip()) < MOTIVO_MINIMO:
        sys.exit("cricchetto: il motivo va scritto per esteso")
    file = relativo(args.file)
    ora = misura(args.strumento, config["strumenti"][args.strumento], None)
    quanti = ora.get(file, {}).get(args.regola, 0)
    if not quanti:
        sys.exit(f"cricchetto: {file} non ha voci '{args.regola}' per {args.strumento}")
    voce = debito["voci"].setdefault(args.strumento, {}).setdefault(file, {})
    for vecchia in misure_di(voce, args.regola):
        del voce[vecchia]
    misure = misure_di(ora.get(file, {}), args.regola)
    voce.update({args.regola: quanti, **misure})
    deroga = {
        "data": datetime.date.today().isoformat(),
        "strumento": args.strumento,
        "file": file,
        "regola": args.regola,
        "valore": quanti,
        "motivo": args.motivo.strip(),
    }
    if misure:
        deroga["misure"] = {regola.split(MISURA, 1)[1]: n for regola, n in misure.items()}
    debito.setdefault("deroghe", []).append(deroga)
    salva_debito(debito)
    print(f"✓ deroga registrata: {file} {args.regola} = {quanti}")
    return 0


def cmd_base(args) -> int:
    return controlla_base(carica_debito(), args.rif)


def cmd_rinomina(args) -> int:
    debito = carica_debito()
    vecchio, nuovo = relativo(args.vecchio), relativo(args.nuovo)
    spostati = 0
    for voci in debito["voci"].values():
        if vecchio in voci:
            voci[nuovo] = voci.pop(vecchio)
            spostati += 1
    salva_debito(debito)
    print(f"✓ {vecchio} → {nuovo} in {spostati} strumenti")
    return 0


def cmd_stato(_args) -> int:
    debito = carica_debito()
    print(f"Debito registrato (adozione {debito.get('adozione', 'n.d.')}):")
    for nome, voci in debito["voci"].items():
        if voci and all(set(regole) == {"righe"} for regole in voci.values()):
            print(f"  {nome:<10} {len(voci):>6} file oltre la soglia di righe")
        else:
            print(f"  {nome:<10} {totale(voci):>6} voci in {len(voci)} file")
    print(f"  deroghe motivate: {len(debito.get('deroghe', []))}")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(
        prog="cricchetto", description="Il debito di qualità può solo scendere."
    )
    p.add_argument("--versione", action="version", version=VERSIONE)
    sub = p.add_subparsers(dest="comando", required=True)
    v = sub.add_parser("verifica")
    v.add_argument("strumenti", nargs="*")
    v.add_argument("--file", nargs="+", help="solo questi file (ganci e sessioni di lavoro)")
    v.add_argument("--massimo", type=int, default=25)
    v.add_argument("--silenzioso", action="store_true")
    v.set_defaults(esegui=cmd_verifica)
    i = sub.add_parser("inizia")
    i.add_argument("strumenti", nargs="*")
    i.add_argument("--forza", action="store_true")
    i.add_argument("--motivo")
    i.set_defaults(esegui=cmd_inizia)
    a = sub.add_parser("aggiorna")
    a.add_argument("strumenti", nargs="*")
    a.set_defaults(esegui=cmd_aggiorna)
    w = sub.add_parser("pesa")
    w.add_argument("strumenti", nargs="*")
    w.set_defaults(esegui=cmd_pesa)
    d = sub.add_parser("deroga")
    d.add_argument("strumento")
    d.add_argument("file")
    d.add_argument("regola")
    d.add_argument("--motivo", required=True)
    d.set_defaults(esegui=cmd_deroga)
    r = sub.add_parser("rinomina")
    r.add_argument("vecchio")
    r.add_argument("nuovo")
    r.set_defaults(esegui=cmd_rinomina)
    s = sub.add_parser("stato")
    s.set_defaults(esegui=cmd_stato)
    b = sub.add_parser("base", help="il debito non sale rispetto a un ramo senza deroga")
    b.add_argument("rif", nargs="?", default="origin/beta")
    b.set_defaults(esegui=cmd_base)
    args = p.parse_args()
    os.chdir(RADICE)
    try:
        return args.esegui(args)
    except ErroreStrumento as errore:
        print(f"✗ {errore}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
