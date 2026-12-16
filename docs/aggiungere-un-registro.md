# Aggiungere un registro nazionale delle imprese

[English](adding-a-register.md)

Questa guida spiega come aggiungere a Scout il registro delle imprese di un paese. L'esempio di riferimento è il registro norvegese (Brønnøysund) in `app/registri.py`.

## Prima di iniziare

1. Apri una issue con il modello [nuova fonte](../.github/ISSUE_TEMPLATE/fonte.md).
2. Controlla che il registro sia ufficiale, gratuito, documentato e che permetta l'accesso automatico.
3. Controlla se il registro cerca per codice di attività (NACE o codice nazionale). La ricerca per codice dà risultati molto migliori della ricerca per nome.

## Passi

1. **Dai un nome alla fonte.** Aggiungi una voce a `FONTI` in `app/modelli.py`, per esempio `"danimarca": "CVR (Danimarca)"`.
2. **Scrivi la richiesta.** In `app/registri.py` aggiungi `_cerca_<paese>(d: Domanda) -> Richiesta`. Usa `d.termine` per il nome, `d.nace` per il codice di attività (`d.cinque` dà la forma a cinque cifre) e `d.pagina` per le pagine.
3. **Leggi la risposta.** Aggiungi `_leggi_<paese>(dato: object) -> tuple[list[Impresa], int]`. Leggi i campi solo con le funzioni di `app/json_sicuro.py` (`testo`, `lista`, `nodo`, `intero`). Salta le imprese in liquidazione. Crea ogni riga con `_verificata(...)` e compila indirizzo, città, CAP, codice di attività, sito e partita IVA quando il registro li dà. Restituisci le righe e il totale.
4. **Registra la fonte.** Aggiungi una riga `Registro(...)` a `REGISTRI`, con la dimensione della pagina e `per_nace=True` se il registro cerca per codice di attività. Imposta `nuova_nace=True` se il registro usa già la NACE rev. 2.1.
5. **Aggiungi le parole del paese.** Controlla che il paese sia negli schemi di `app/prodotti.py` e nell'elenco delle fonti mostrato agli utenti in `scout/js/fonti.js`.
6. **Registra una risposta vera, poi rendila sintetica.** Salva una risposta vera del registro in `tests/dati/registri.json` sotto il codice del paese. Prima del commit sostituisci ogni campo personale con valori sintetici: email (`post@example.com`), telefono (`+00 000 00 000`), indirizzi, nome e identificativi di ditte individuali o di qualsiasi persona fisica. Mantieni la struttura della risposta.
7. **Prova.** `tests/test_fonti.py` esegue da solo i controlli generici su ogni registro. Aggiungi un test per ciò che è specifico del tuo registro.
8. **Esegui i controlli.** `qualita/controlli.sh completo` deve passare.

## Regole

- Tieni basso il numero di richieste. Usa la `pausa` del registro quando l'API lo chiede.
- Non mettere mai chiavi API nel codice. Se il registro richiede una chiave, leggila con `chiave(...)` e documenta la variabile in `README.md` e `.env.example`.
- I test non usano la rete.
