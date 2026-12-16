# Contribuire a Scout

[English](CONTRIBUTING.md)

Grazie per l'aiuto. Questo file spiega come proporre una modifica che si possa unire in fretta.

## Prima di iniziare

- Per un errore, apri una issue con la richiesta scritta, la risposta di Scout e il risultato atteso.
- Per una nuova funzione o una nuova fonte, apri prima una issue e descrivila. Aspetta una risposta prima di scrivere una modifica grande.
- Le correzioni piccole (refusi, test, documentazione) possono andare direttamente in una pull request.

## Regole per le fonti

Scout usa registri ufficiali delle imprese, dati aperti e API ufficiali. Una nuova fonte deve:

1. essere un registro ufficiale, un servizio pubblico di dati aperti o un'API documentata;
2. permettere l'accesso automatico nelle sue condizioni d'uso;
3. funzionare con poche richieste, cache e attese tra i tentativi (vedi `app/rete.py`).

Non aggiungere scraping di motori di ricerca, social network o siti che vietano l'accesso automatico. Non aggiungere rotazione di proxy o aggiramento di CAPTCHA.

## Sviluppo

```bash
uv venv --python 3.12
uv pip install -r requirements-dev.txt
git config core.hooksPath .githooks
qualita/controlli.sh completo
```

- I test non usano la rete. Registra le risposte delle fonti in `tests/dati/` e usa dati sintetici (`example.com`, nomi inventati) per i campi personali, come gli indirizzi email.
- Ogni modifica al comportamento ha bisogno di un test.
- Una scelta di progetto importante ha bisogno di una breve scheda di decisione in `docs/decisioni/`.
- Per aggiungere il registro di un paese, segui [docs/aggiungere-un-registro.md](docs/aggiungere-un-registro.md).
- Mantieni lo stile esistente: nomi e commenti in italiano nel codice.

## Segreti

Non fare mai commit di chiavi API, password, token o file `.env`. Usa `.env.example` solo per i nomi delle variabili. La CI esegue gitleaks a ogni push. Una pull request con un segreto viene chiusa e il segreto va considerato compromesso.

## Pull request

- Un argomento per pull request.
- Descrivi cosa cambia e come l'hai provato.
- La CI deve essere verde prima della revisione.

Contribuendo accetti che il tuo contributo sia distribuito con la [Apache License 2.0](LICENSE).
