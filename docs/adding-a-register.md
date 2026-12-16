# Adding a national business register

[Italiano](aggiungere-un-registro.md)

This guide shows how to add a country register to Scout. The Norwegian register (Brønnøysund) in `app/registri.py` is the reference example.

## Before you start

1. Open an issue with the [new source](../.github/ISSUE_TEMPLATE/fonte.md) template.
2. Make sure that the register is official, free, documented, and allows automated access.
3. Find out if the register can search by activity code (NACE or a national code). Search by code gives much better results than search by name.

## Steps

1. **Name the source.** Add an entry to `FONTI` in `app/modelli.py`, for example `"danimarca": "CVR (Danimarca)"`.
2. **Write the request.** In `app/registri.py`, add `_cerca_<country>(d: Domanda) -> Richiesta`. Use `d.termine` for the name, `d.nace` for the activity code (`d.cinque` gives the five-digit form), and `d.pagina` for paging.
3. **Read the answer.** Add `_leggi_<country>(dato: object) -> tuple[list[Impresa], int]`. Read fields only with the helpers in `app/json_sicuro.py` (`testo`, `lista`, `nodo`, `intero`). Skip companies in liquidation. Create each row with `_verificata(...)` and fill address, city, postcode, activity code, website and VAT number when the register gives them. Return the rows and the total count.
4. **Register it.** Add a `Registro(...)` line to `REGISTRI`, with the page size and `per_nace=True` if the register searches by activity code. Set `nuova_nace=True` if the register already uses NACE rev. 2.1.
5. **Add the country words.** Check that the country is in the patterns of `app/prodotti.py` and in the source list shown to users in `scout/js/fonti.js`.
6. **Record a real answer, then make it synthetic.** Save one real answer of the register in `tests/dati/registri.json` under the country code. Before you commit, replace every personal field with synthetic values: email (`post@example.com`), phone (`+00 000 00 000`), street addresses, and the name and identifiers of sole traders or any natural person. Keep the structure of the answer.
7. **Test.** `tests/test_fonti.py` runs the generic checks on every register automatically. Add a test for anything specific to your register.
8. **Run the checks.** `qualita/controlli.sh completo` must pass.

## Rules

- Keep the request rate low. Use the `pausa` of the register when the API asks for it.
- Never add API keys to the code. If the register needs a key, read it with `chiave(...)` and document the variable in `README.md` and `.env.example`.
- Tests must not use the network.
