# 0005 · Interfaccia e agente in inglese e in italiano

- **Data:** 2026-12-16
- **Stato:** accettata

## Contesto

Il repository è pubblico e la documentazione è in inglese, ma interfaccia e risposte della chat erano solo
in italiano. Chi contribuisce o prova Scout da fuori Italia non lo poteva usare. Il codice resta in italiano.

## Decisione

1. La lingua si sceglie al primo avvio, in una finestra che propone quella del browser, e si cambia in
   Impostazioni. Si conserva nel browser (`localStorage`, chiave `scout-lingua`) e ogni richiesta la manda
   al server nell'intestazione `X-Lingua`.
2. Il testo italiano scritto nel codice è la chiave della traduzione. Server: `t()` e `da_tradurre()` di
   `app/lingua.py`, catalogo `app/dati/en.json`. Pagina: `t()` di `scout/js/lingua.js` e attributi
   `data-t`, catalogo `scout/js/en.js`. I valori variabili entrano con segnaposti `{nome}`.
3. I valori interni (nomi dei prodotti, criteri, stati) restano in italiano. Si traducono solo alla
   visualizzazione: paesi da `paesi.json`, prodotti da `app/dati/prodotti_en.json`, fonti da `nome_fonte()`.
4. L'interprete riconosce richieste e comandi in inglese. Il modello riceve la lingua dell'utente e scrive
   nella stessa lingua il motivo del giudizio di pertinenza.
5. I test falliscono se un testo non ha traduzione, se una traduzione non ha testo o se i segnaposti
   differiscono.

## Alternative scartate

- Chiavi astratte (`chat.lista_pronta`) → il codice diventa meno leggibile e l'italiano andrebbe in un
  secondo catalogo; con il testo come chiave il codice resta com'era.
- Libreria i18n (gettext, i18next) → dipendenza in più per due lingue e circa 600 testi.
- Lingua solo dal browser → chi ha il browser in una lingua e lavora in un'altra non potrebbe scegliere.

## Conseguenze

- Ogni testo nuovo richiede la riga inglese: i test lo segnalano.
- Cambiare una frase italiana cambia la chiave: va aggiornata anche la riga inglese.
- Una terza lingua richiede un catalogo per lato e una voce nel selettore.
