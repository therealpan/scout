#!/usr/bin/env bash
# Un solo ingresso per i controlli di qualità: lo chiamano i ganci git, la CI e le sessioni di lavoro.
#
#   qualita/controlli.sh veloce      prima del commit: segreti, lint, formato, righe, strict, confini
#   qualita/controlli.sh spinta      prima del push: veloce + tipi + prove veloci
#   qualita/controlli.sh completo    in CI: spinta + prove intere + duplicati + codice morto
#   qualita/controlli.sh file F...   i file appena toccati (gancio di Claude Code)
#
# Blocca, non segnala: esce diverso da zero al primo controllo che non passa.
# Fonte: kit qualità PiirZ
set -u
cd "$(git rev-parse --show-toplevel)"

# I ganci partono anche da ambienti senza il profilo della shell (editor, app): in coda al PATH
# vanno i posti soliti di uv, gitleaks e node, così un controllo non fallisce per un comando non trovato.
for d in "$HOME/.local/bin" /opt/homebrew/bin /usr/local/bin "$HOME"/.nvm/versions/node/*/bin; do
    [ -d "$d" ] && case ":$PATH:" in *":$d:"*) ;; *) PATH="$PATH:$d" ;; esac
done
export PATH

# --- da adattare al progetto ---------------------------------------------------
RAMO_BETA=origin/beta
RAMO_MAIN=origin/main
PROVE_VELOCI=(.venv/bin/pytest -q -m "not lento")
PROVE_INTERE=(.venv/bin/pytest -q)
# -------------------------------------------------------------------------------

CRICCHETTO=(python3 qualita/cricchetto.py)
esito=0
passo() { local nome="$1"; shift; echo "→ $nome"; "$@" || { echo "✗ $nome"; esito=1; }; }

segreti() {
    if ! command -v gitleaks >/dev/null 2>&1; then
        echo "  gitleaks non installato: controllo saltato qui, lo fa la CI (brew install gitleaks)"; return 0
    fi
    if [ "$1" = "staged" ]; then
        gitleaks git --pre-commit --staged --redact --no-banner --log-level error --verbose; return
    fi
    # Albero: solo ciò che è in git, da una copia pulita e con percorsi relativi. Così restano
    # fuori node_modules e ambienti virtuali, e valgono le eccezioni note di .gitleaksignore.
    local copia esito
    copia=$(mktemp -d) || return 1
    git archive HEAD | tar -x -C "$copia"
    (cd "$copia" && gitleaks dir . --redact --no-banner --log-level error --verbose); esito=$?
    rm -rf "$copia"
    return $esito
}
# I tipi si misurano con le dipendenze installate: senza .venv pyright vedrebbe import mancanti
# e accuserebbe il codice. In quel caso il controllo si fa da parte e resta alla CI.
tipi() {
    if [ ! -d .venv ]; then echo "  ambiente .venv assente: tipi saltati qui, li fa la CI"; return 0; fi
    "${CRICCHETTO[@]}" verifica pyright
}
confini() { uvx --from import-linter==2.15 lint-imports; }
duplicati() { npx --yes jscpd@5.4.0 --config .jscpd.json . ; }
# Riferimento per il confronto del debito: la base da cui il ramo discende. Un ramo di lavoro
# discende da origin/beta; un ramo di correzione, e main stesso, discendono da origin/main ma non
# dalla beta, che puo avere gia abbassato il debito su file che la correzione non tocca.
# Senza ne l'una ne l'altra resta RAMO_BETA, e il cricchetto dice che manca.
riferimento_debito() {
    if git merge-base --is-ancestor "$RAMO_BETA" HEAD 2>/dev/null; then echo "$RAMO_BETA"
    elif git merge-base --is-ancestor "$RAMO_MAIN" HEAD 2>/dev/null; then echo "$RAMO_MAIN"
    else echo "$RAMO_BETA"; fi
}

veloce() {
    passo "segreti" segreti "${1:-staged}"
    passo "lint, formato, righe, strict" "${CRICCHETTO[@]}" verifica ruff formato righe strict
    passo "confini fra moduli" confini
}
spinta() {
    veloce "${1:-staged}"
    passo "tipi" tipi
    if [ -x "${PROVE_VELOCI[0]}" ]; then passo "prove veloci" "${PROVE_VELOCI[@]}"
    else echo "  ambiente di prova assente (${PROVE_VELOCI[0]}): prove saltate qui, le fa la CI"; fi
}
completo() {
    veloce albero
    passo "tipi" tipi
    passo "prove intere" "${PROVE_INTERE[@]}"
    passo "codice morto" "${CRICCHETTO[@]}" verifica vulture
    passo "duplicati" duplicati
    local rif; rif=$(riferimento_debito)
    passo "debito rispetto a ${rif#origin/}" "${CRICCHETTO[@]}" base "$rif"
}

case "${1:-}" in
    veloce) veloce ;;
    spinta) spinta ;;
    completo) completo ;;
    file) shift; [ $# -gt 0 ] || exit 0
          "${CRICCHETTO[@]}" verifica ruff formato righe strict --silenzioso --file "$@" || esito=1 ;;
    *) sed -n '2,10p' "$0"; exit 64 ;;
esac
exit $esito
