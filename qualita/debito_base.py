"""Il debito non sale senza motivo: confronto di qualita/debito.json con quello di un ramo di riferimento.

Ogni valore salito, o voce nuova, rispetto al riferimento (di solito origin/beta) deve avere una
deroga motivata aggiunta dopo il riferimento, per lo stesso strumento, file e regola; oppure una
base rifatta con 'inizia --forza --motivo', che vale per tutto lo strumento. Così una modifica a mano
di debito.json, o un 'rinomina' improprio, non passano in silenzio.
"""

from __future__ import annotations

import json
import subprocess

from lettori import MISURA


def _vecchio(rif: str, percorso: str) -> dict | None:
    # "./" rende il percorso relativo alla cartella corrente, cioè alla radice del progetto:
    # in un repo singolo è la radice git, in un monorepo il sottoprogetto (apps/web, services/api).
    try:
        fuori = subprocess.run(
            ["git", "show", f"{rif}:./{percorso}"], capture_output=True, text=True, check=True
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return json.loads(fuori.stdout)


def _git_ok(*argomenti: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(["git", *argomenti], capture_output=True, text=True)
    except FileNotFoundError:
        return None


def _sottoprogetto_nuovo(rif: str) -> bool:
    """Vero solo in un sottoprogetto di monorepo che nel riferimento non esiste ancora.

    Il riferimento deve esistere, la cartella corrente deve essere sotto la radice git e mancare
    del tutto nel riferimento. In un repo singolo è sempre falso; se la cartella c'è e manca solo
    il file del debito, il file è stato tolto e il confronto deve fallire.
    """
    commit = _git_ok("rev-parse", "--verify", "--quiet", f"{rif}^{{commit}}")
    prefisso = _git_ok("rev-parse", "--show-prefix")
    if commit is None or prefisso is None or commit.returncode or prefisso.returncode:
        return False
    if not prefisso.stdout.strip():
        return False
    # La cartella deve mancare davvero: ls-tree riuscito e vuoto. Un errore di git (albero non
    # scaricato, repo danneggiato) non vale come assenza.
    albero = _git_ok("ls-tree", rif, "--", ".")
    if albero is None or albero.returncode or albero.stdout.strip():
        return False
    # Un sottoprogetto rinominato non è nuovo: il suo debito si confronta con quello dell'origine.
    # Una copia invece sì: l'origine resta in piedi con il suo debito, e un debito.json nuovo che
    # somiglia a quello di un altro sottoprogetto (lo scheletro del kit) non va scambiato per una
    # copia. Il diff è su tutto l'albero, perché la rinomina si riconosce solo vedendo l'origine.
    origine = _git_ok("diff", "-M", "--name-status", "--diff-filter=R", rif, "HEAD")
    if origine is None or origine.returncode:
        return False
    mio = prefisso.stdout.strip() + "qualita/debito.json"
    return all(riga.split("\t")[-1] != mio for riga in origine.stdout.splitlines())


def _coperta(deroghe: list, strumento: str, file: str, chiave: str) -> bool:
    for d in deroghe:
        if d.get("strumento") != strumento:
            continue
        if d.get("file") == "*":
            return True
        regola = d.get("regola", "")
        if d.get("file") == file and (chiave == regola or chiave.startswith(regola + MISURA)):
            return True
    return False


def controlla(debito: dict, rif: str, percorso: str = "qualita/debito.json") -> int:
    prima = _vecchio(rif, percorso)
    if prima is None and _sottoprogetto_nuovo(rif):
        print(f"✓ sottoprogetto assente in {rif}: la base entra con questo ramo, nessun confronto")
        return 0
    if prima is None:
        print(f"✗ {rif} non disponibile qui: il debito non si può confrontare")
        print(
            f"    serve la storia del ramo di riferimento: git fetch origin {rif.split('/', 1)[-1]}"
        )
        print(
            "    (in CI: checkout con fetch-depth 0; in un repo senza quel ramo: RAMO_BETA e RAMO_MAIN in testa a qualita/controlli.sh)"
        )
        return 1
    gia = {json.dumps(d, sort_keys=True) for d in prima.get("deroghe", [])}
    nuove = [d for d in debito.get("deroghe", []) if json.dumps(d, sort_keys=True) not in gia]
    salite = []
    for strumento, voci in debito.get("voci", {}).items():
        vecchie = prima.get("voci", {}).get(strumento, {})
        for file, regole in voci.items():
            for chiave, n in regole.items():
                if n > vecchie.get(file, {}).get(chiave, 0) and not _coperta(
                    nuove, strumento, file, chiave
                ):
                    salite.append(f"{strumento} {file} {chiave}: {n}")
    if not salite:
        print(f"✓ debito non salito rispetto a {rif} senza deroga motivata")
        return 0
    print(f"✗ debito salito rispetto a {rif} senza deroga motivata:")
    for riga in salite[:25]:
        print(f"    {riga}")
    return 1
