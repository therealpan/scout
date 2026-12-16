# Contributing to Scout

[Italiano](CONTRIBUTING.it.md)

Thank you for helping. This file tells you how to propose a change that can be merged quickly.

## Before you start

- For a bug, open an issue with the request you typed, what Scout returned and what you expected.
- For a new feature or a new source, open an issue first and describe it. Wait for a reply before you write a large change.
- Small fixes (typos, tests, documentation) can go directly to a pull request.

## Rules for sources

Scout uses official business registers, open data and official APIs. A new source must:

1. be an official register, a public open-data service or a documented API;
2. allow automated access in its terms of use;
3. work with a low request rate, cache and backoff (see `app/rete.py`).

Do not add scraping of search engines, social networks or sites that forbid automated access. Do not add proxy rotation or CAPTCHA bypass.

## Development

```bash
uv venv --python 3.12
uv pip install -r requirements-dev.txt
git config core.hooksPath .githooks
qualita/controlli.sh completo
```

- Tests must not use the network. Record source answers in `tests/dati/` and use synthetic data (`example.com`, invented names) for personal fields such as email addresses.
- Each change to behaviour needs a test.
- A significant design choice needs a short decision record in `docs/decisioni/`.
- To add a country register, follow [docs/adding-a-register.md](docs/adding-a-register.md).
- Keep the existing style: Italian names and comments in the code, as in the rest of the project.

## Secrets

Never commit API keys, passwords, tokens or `.env` files. Use `.env.example` for variable names only. CI runs gitleaks on every push; a pull request with a secret is closed and the secret must be treated as compromised.

## Pull requests

- One topic per pull request.
- Describe what changes and how you tested it.
- CI must be green before review.

By contributing you agree that your contribution is licensed under the [Apache License 2.0](LICENSE).
