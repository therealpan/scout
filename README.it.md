<p align="center"><img src="docs/img/scout-ita.webp" alt="Scout: l'agente conversazionale che trova, filtra e ordina i lead B2B" width="100%"></p>

# Scout

[![qualita](https://github.com/therealpan/scout/actions/workflows/qualita.yml/badge.svg)](https://github.com/therealpan/scout/actions/workflows/qualita.yml) [![Licenza: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE) ![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)

Scout costruisce elenchi di imprese da una conversazione. Scrivi cosa ti serve ("importatori di caffè in Norvegia", "produttori farmaceutici in Lombardia"): Scout trova i candidati nei registri ufficiali delle imprese e nei dati aperti, controlla che ogni impresa corrisponda alla richiesta, arricchisce la scheda ed esporta l'elenco.

Istanza in linea: [scout.pallanca.net](https://scout.pallanca.net) (accesso con login).

[English](README.md) · [Contribuire](CONTRIBUTING.it.md) · [Sicurezza](SECURITY.md#italiano) · [Licenza](LICENSE)

## Cosa fa

1. **Capisce la richiesta.** Un modello linguistico piccolo (tramite OpenRouter) trasforma la frase in criteri strutturati: paese, zona, ruolo (acquirente o fornitore), prodotto e codici ufficiali di attività (NACE, NAF). Senza chiave del modello, le regole fanno lo stesso lavoro con meno flessibilità.
2. **Trova le imprese nelle fonti ufficiali.** Registri nazionali delle imprese, dati doganali e dati aperti (vedi [Copertura](#copertura)). Per i paesi senza registro integrato, Scout cerca dati aperti ufficiali, li prova e li propone come nuova fonte.
3. **Controlla la pertinenza di ogni impresa.** Ogni candidata viene giudicata rispetto all'intento della richiesta. Nei casi dubbi Scout legge il sito dell'impresa prima di rispondere.
4. **Arricchisce ed esporta.** Sito, profili social e mappa; esportazione in CSV, XLSX, PDF o JSON.

```mermaid
flowchart LR
  U[Richiesta in chat] --> I[Interprete<br/>modello o regole]
  I --> C[Criteri<br/>paese, zona, ruolo, NACE]
  C --> S{Fonti}
  S --> R[Registri nazionali]
  S --> H[Dati doganali<br/>HMRC, CID]
  S --> O[OpenStreetMap]
  S --> F[Ripiego<br/>GLEIF, dati aperti trovati]
  R & H & O & F --> M[Unione e doppioni]
  M --> P[Pertinenza<br/>per impresa, legge il sito se dubbia]
  P --> E[Arricchimento<br/>VIES, sito, mappa]
  E --> X[Elenco ed esportazione<br/>CSV, XLSX, PDF, JSON]
```

Scout tiene basso il numero di richieste (cache, attese tra i tentativi, API ufficiali) per non sovraccaricare le fonti.

## Copertura

| Paese | Fonte | Stato |
|---|---|---|
| Regno Unito | Companies House, HMRC UK Trade Info (importatori per prodotto) | Integrato |
| Francia | Annuaire des Entreprises | Integrato |
| Norvegia | Brønnøysund | Integrato |
| Repubblica Ceca | ARES | Integrato |
| Finlandia | PRH / YTJ | Integrato |
| Irlanda | CRO | Integrato |
| Estonia | e-Business Register | Integrato |
| Slovacchia | RPO | Integrato |
| Lettonia | Registro imprese (dati aperti) | Integrato |
| Singapore | ACRA tramite data.gov.sg | Integrato |
| Canada | Canadian Importers Database | Integrato |
| Italia | OpenStreetMap per regione e provincia; InfoCamere per codice fiscale | Parziale |
| Spagna | Solo ricerca per nome | Parziale: [cercasi aiuto](https://github.com/therealpan/scout/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22) |
| Tutti i paesi | GLEIF (indice LEI), VIES (partite IVA UE), Google Places (facoltativo), OpenStreetMap | Ripiego e arricchimento |

Vuoi aggiungere il tuo paese? Usa il modello [nuova fonte](.github/ISSUE_TEMPLATE/fonte.md) e la guida [Aggiungere un registro](docs/aggiungere-un-registro.md).

## Esempi di richieste

| Richiesta | Cosa fa Scout |
|---|---|
| "Imprese farmaceutiche in Lombardia" | Cerca i produttori (NACE 21), esclude farmacie, ospedali e associazioni |
| "Importatori di caffè in Germania", poi "e in Spagna?" | Tiene i criteri e ripete la ricerca nel nuovo paese |
| "Importatori di pasta nel Regno Unito" | Usa i dati doganali HMRC: imprese che hanno importato pasta negli ultimi mesi |
| "Pastifici in provincia di Napoli", poi "solo quelli con sito" | Filtra l'elenco senza una nuova ricerca |
| "Gelaterie a Bologna" | Usa OpenStreetMap per i negozi e controlla ciascuno rispetto alla richiesta |

La batteria di collaudo in [`collaudo/casi.json`](collaudo/casi.json) elenca casi reali con il risultato atteso, scritto prima di ogni rilascio.

## Avvio in locale

Requisiti: Python 3.12 e [uv](https://docs.astral.sh/uv/).

```bash
uv venv --python 3.12
uv pip install -r requirements-dev.txt
cp .env.example .env          # compila almeno i tre valori obbligatori
set -a; . ./.env; set +a
.venv/bin/python strumenti/avvia.py
```

Scout risponde su `http://localhost:8710/scout`. Gli hash delle password si creano con `app.accesso.cifra(password)`.

## Configurazione

| Variabile | Serve a | Obbligatoria |
|---|---|---|
| `SCOUT_ADMIN_HASH`, `SCOUT_GUEST_HASH` | Password dei due account, solo hash scrypt | Sì |
| `SCOUT_SEGRETO` | Firma sessioni e righe, cifra le chiavi personali. Almeno 32 caratteri | Sì |
| `OPENROUTER_API_KEY` | Modello linguistico | No |
| `COMPANIES_HOUSE_API_KEY` | Registro britannico | No |
| `GOOGLE_MAPS_API_KEY` | Google Places | No |
| `SCOUT_MAPPA_CHIAVE` | Mappa nella scheda impresa (Maps Embed API, limitata al tuo dominio) | No |
| `HVD_TOKEN` | InfoCamere, ricerca per codice fiscale | No |
| `EXA_API_KEY` | Ricerca web, a consumo | No |
| `BLOB_READ_WRITE_TOKEN` | Archivio privato su Vercel | In produzione |

Ogni utente può salvare anche chiavi personali in Impostazioni. Sono cifrate con AES-256-GCM e valgono solo per le sue ricerche ([scheda di decisione](docs/decisioni/0002-chiavi-personali.md)).

## Controlli di qualità

```bash
git config core.hooksPath .githooks    # una volta per clone
qualita/controlli.sh completo
```

I test non usano la rete. Gli stessi controlli girano in CI a ogni push e pull request, inclusa la ricerca di segreti con gitleaks.

## Struttura

| Percorso | Contenuto |
|---|---|
| `app/` | Server (FastAPI): conversazione, fonti, pertinenza, esportazione |
| `scout/` | Interfaccia web (JavaScript semplice, senza build) |
| `api/scout.py` | Punto d'ingresso della funzione Python su Vercel |
| `tests/` | Test, con risposte registrate delle fonti in `tests/dati/` |
| `collaudo/` | Batteria di collaudo: ricerche reali con risultati attesi scritti prima |
| `docs/decisioni/` | Schede di decisione architetturale |
| `qualita/` | Controlli di qualità |

Codice, commenti e schede di decisione sono in italiano. Issue e pull request sono benvenute in inglese o in italiano.

## Contribuire

Buoni punti di partenza: il registro di un nuovo paese, regole di pertinenza migliori per un settore, un nuovo formato di esportazione. Cerca le issue con etichetta [good first issue](https://github.com/therealpan/scout/labels/good%20first%20issue), leggi [CONTRIBUTING.it.md](CONTRIBUTING.it.md) e chiedi nelle [Discussions](https://github.com/therealpan/scout/discussions).

## Licenza

[Apache License 2.0](LICENSE).
