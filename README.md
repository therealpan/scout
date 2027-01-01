<p align="center"><img src="docs/img/scout.webp" alt="Scout: the conversational agent that finds, filters, and ranks B2B leads" width="100%"></p>

# Scout

[![qualita](https://github.com/therealpan/scout/actions/workflows/qualita.yml/badge.svg)](https://github.com/therealpan/scout/actions/workflows/qualita.yml) [![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE) ![Python 3.12](https://img.shields.io/badge/python-3.12-blue.svg)

Scout builds lists of companies from a conversation. You write what you need ("coffee importers in Norway", "pharmaceutical manufacturers in Lombardy"); Scout finds candidates in official business registers and open data, checks that each company matches your request, enriches the record and exports the list.

Live instance: [scout.pallanca.net](https://scout.pallanca.net) (login required).

<p align="center"><img src="docs/img/demo.gif" alt="Scout demo: a request in chat for coffee roasters in Finland returns a list of verified companies from the Finnish register, then opens one company card" width="100%"></p>

*Scout works in English and Italian. It asks for the language at first launch; you can change it later in Settings.*

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [License](LICENSE)

## What it does

1. **Understands the request.** A language model (NVIDIA Nemotron on Nebius Token Factory, or a model on OpenRouter) turns the sentence into structured criteria: country, area, role (buyer or supplier), product and official activity codes (NACE, NAF). Without a model key, rules do the same job with less flexibility.
   You can also start from a **photo of a product or its label**: see [Search from a photo](#search-from-a-photo).
2. **Finds companies in official sources.** National business registers, customs data and open data (see [Coverage](#coverage)). For countries without an integrated register, Scout looks for official open data, tests it and proposes it as a new source.
3. **Checks relevance per company.** Each candidate is judged against the intent of the request. For doubtful cases Scout reads the company website before it answers.
4. **Enriches and exports.** Website, social profiles and map; export to CSV, XLSX, PDF or JSON.

<p align="center">
  <img src="docs/img/scout-lista.webp" alt="List of verified Finnish coffee roasters with register status" width="49%">
  <img src="docs/img/scout-scheda.webp" alt="Company card with register number, VAT number, address, activity code and sources" width="49%">
</p>

```mermaid
flowchart LR
  U[Request in chat] --> I[Interpreter<br/>model or rules]
  I --> C[Criteria<br/>country, area, role, NACE]
  C --> S{Sources}
  S --> R[National registers]
  S --> H[Customs data<br/>HMRC, CID]
  S --> O[OpenStreetMap]
  S --> F[Fallback<br/>GLEIF, discovered open data]
  R & H & O & F --> M[Merge and deduplicate]
  M --> P[Relevance check<br/>per company, reads the website if doubtful]
  P --> E[Enrichment<br/>VIES, website, map]
  E --> X[List and export<br/>CSV, XLSX, PDF, JSON]
```

Scout keeps the request volume low (cache, backoff, official APIs) so that sources are not overloaded.

## Search from a photo

Take a photo of a product, and Scout looks for the companies that could buy it or make it.

1. The browser reduces the photo to 1600 pixels and removes its hidden data, such as the location.
2. **NVIDIA Nemotron 3.5 Super VL**, called directly on **Nebius Token Factory**, proposes the product, its customs code (HS) and the brand.
3. Scout validates the proposal against its own lists. A product or code that fails the check is discarded.
4. You give the country and say if you need buyers or suppliers, in the same message or in the next one. The search then uses the official registers, as always.

Scout does not store the photo. This function needs `NEBIUS_API_KEY`; without the key, the button does not appear.

With `NEBIUS_API_KEY` and no `OPENROUTER_API_KEY`, every model call goes to Nebius Token Factory: request, relevance check and discovery of new sources ([decision record](docs/decisioni/0006-nebius-e-foto.md)).

## Coverage

| Country | Source | Status |
|---|---|---|
| United Kingdom | Companies House, HMRC UK Trade Info (importers by product) | Integrated |
| France | Annuaire des Entreprises | Integrated |
| Norway | Brønnøysund | Integrated |
| Czech Republic | ARES | Integrated |
| Finland | PRH / YTJ | Integrated |
| Ireland | CRO | Integrated |
| Estonia | e-Business Register | Integrated |
| Slovakia | RPO | Integrated |
| Latvia | Company register (open data) | Integrated |
| Singapore | ACRA via data.gov.sg | Integrated |
| Canada | Canadian Importers Database | Integrated |
| Italy | OpenStreetMap by region and province; InfoCamere for lookup by tax code | Partial |
| Spain | Search by name only | Partial: [help wanted](https://github.com/therealpan/scout/issues?q=is%3Aissue+is%3Aopen+label%3A%22help+wanted%22) |
| Any country | GLEIF (LEI index), VIES (EU VAT check), Google Places (optional), OpenStreetMap | Fallback and enrichment |

Want your country covered? Use the [new source](.github/ISSUE_TEMPLATE/fonte.md) template and the guide [Adding a register](docs/adding-a-register.md).

## Example requests

| Request | What Scout does |
|---|---|
| "Pharmaceutical companies in Lombardy" | Searches manufacturers (NACE 21), excludes pharmacies, hospitals and associations |
| "Coffee importers in Germany", then "and in Spain?" | Keeps the criteria and repeats the search in the new country |
| "Pasta importers in the UK" | Uses HMRC customs data: companies that imported pasta in recent months |
| "Pasta makers in the province of Naples", then "only those with a website" | Filters the list without a new search |
| "Gelato shops in Bologna" | Uses OpenStreetMap for shops and checks each one against the request |

The acceptance battery in [`collaudo/casi.json`](collaudo/casi.json) lists real test cases with the result expected before each release.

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
| `OPENROUTER_API_KEY` | Language model, through OpenRouter | No |
| `NEBIUS_API_KEY` | Language model and product photos, on Nebius Token Factory | No |
| `COMPANIES_HOUSE_API_KEY` | UK register | No |
| `GOOGLE_MAPS_API_KEY` | Google Places | No |
| `SCOUT_MAPPA_CHIAVE` | Map in the company card (Maps Embed API, restricted to your domain) | No |
| `HVD_TOKEN` | InfoCamere, lookup by tax code | No |
| `EXA_API_KEY` | Web search, paid per use | No |
| `BLOB_READ_WRITE_TOKEN` | Private storage on Vercel | Production |

The administrator can also save personal keys in Settings. They are encrypted with AES-256-GCM and apply only to that account's searches ([decision record](docs/decisioni/0002-chiavi-personali.md)). The guest is a shared account: it saves no keys and no email.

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

Good places to start: a register for a new country, better relevance rules for a sector, or a new export format. Look for issues labelled [good first issue](https://github.com/therealpan/scout/labels/good%20first%20issue), read [CONTRIBUTING.md](CONTRIBUTING.md), and ask in [Discussions](https://github.com/therealpan/scout/discussions).

## License

[Apache License 2.0](LICENSE).

