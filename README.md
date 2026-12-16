<p align="center"><img src="docs/img/scout.webp" alt="Scout: the conversational agent that finds, filters, and ranks B2B leads" width="100%"></p>

# Scout

Scout builds lists of companies from a conversation. You write what you need ("coffee importers in Norway", "pharmaceutical manufacturers in Lombardy"); Scout finds candidates in official business registers and open data, checks that each company matches your request, enriches the record and exports the list.

Live instance: [scout.pallanca.net](https://scout.pallanca.net) (login required).

[Italiano](#italiano) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [License](LICENSE)

## What it does

1. **Understands the request.** A small language model (through OpenRouter) turns the sentence into structured criteria: country, area, role (buyer or supplier), product and official activity codes (NACE, NAF). Without a model key, rules do the same job with less flexibility.
2. **Finds companies in official sources.** National business registers and open data, for example: Companies House (UK), Brønnøysund (NO), Recherche d'entreprises (FR), ARES (CZ), PRH (FI), Äriregister (EE), CRO (IE), Ur (LV), RPO (SK), ACRA via data.gov.sg (SG), Corporations Canada, InfoCamere (IT, by tax code), GLEIF, UK Trade Info, OpenStreetMap.
3. **Checks relevance per company.** Each candidate is judged against the intent of the request. For doubtful cases Scout reads the company website before it answers.
4. **Enriches and exports.** Website, social profiles and map; export to CSV, XLSX, PDF or JSON.

Scout keeps the request volume low (cache, backoff, official APIs) so that sources are not overloaded.

## Run it locally

Requirements: Python 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv venv --python 3.12
uv pip install -r requirements-dev.txt
cp .env.example .env          # fill in at least the three required values
set -a; . ./.env; set +a
.venv/bin/python strumenti/avvia.py
```

Scout answers on `http://localhost:8710/scout`. Create the password hashes with `app.accesso.cifra(password)`.

## Configuration

| Variable | Purpose | Required |
|---|---|---|
| `SCOUT_ADMIN_HASH`, `SCOUT_GUEST_HASH` | Passwords of the two accounts, scrypt hash only | Yes |
| `SCOUT_SEGRETO` | Signs sessions and rows, encrypts personal keys. At least 32 characters | Yes |
| `OPENROUTER_API_KEY` | Language model | No |
| `COMPANIES_HOUSE_API_KEY` | UK register | No |
| `GOOGLE_MAPS_API_KEY` | Google Places | No |
| `SCOUT_MAPPA_CHIAVE` | Map in the company card (Maps Embed API, restricted to your domain) | No |
| `HVD_TOKEN` | InfoCamere, lookup by tax code | No |
| `EXA_API_KEY` | Web search, paid per use | No |
| `BLOB_READ_WRITE_TOKEN` | Private storage on Vercel | Production |

Each user can also save personal keys in Settings. They are encrypted with AES-256-GCM and apply only to that user's searches ([decision record](docs/decisioni/0002-chiavi-personali.md)).

## Quality checks

```bash
git config core.hooksPath .githooks    # once per clone
qualita/controlli.sh completo
```

Tests do not use the network. The same checks run in CI on every push and pull request, including a secret scan with gitleaks.

## Project layout

| Path | Content |
|---|---|
| `app/` | Server (FastAPI): conversation, sources, relevance, export |
| `scout/` | Web interface (plain JavaScript, no build step) |
| `api/scout.py` | Entry point for the Vercel Python function |
| `tests/` | Test suite, with recorded source answers in `tests/dati/` |
| `collaudo/` | Acceptance battery: real searches with expected results written in advance |
| `docs/decisioni/` | Architecture decision records |
| `qualita/` | Quality gates |

Code, comments and decision records are in Italian. Issues and pull requests in English or Italian are welcome.

## Contributing

Good places to start: a register for a new country, better relevance rules for a sector, or a new export format. Read [CONTRIBUTING.md](CONTRIBUTING.md) first.

## License

[Apache License 2.0](LICENSE).

---

<a id="italiano"></a>

<p align="center"><img src="docs/img/scout-ita.webp" alt="Scout: l'agente conversazionale che trova, filtra e ordina i lead B2B" width="100%"></p>

## Italiano

Scout costruisce elenchi di imprese da una conversazione. Scrivi cosa cerchi ("importatori di caffè in Norvegia", "produttori farmaceutici in Lombardia"); Scout trova i candidati nei registri ufficiali delle imprese e nei dati aperti, controlla che ogni impresa corrisponda alla richiesta, arricchisce la scheda ed esporta l'elenco in CSV, XLSX, PDF o JSON.

Per avviarlo in locale, configurarlo e contribuire valgono le sezioni in inglese qui sopra. Codice, commenti e decisioni sono in italiano; issue e pull request sono benvenute in italiano o in inglese.
