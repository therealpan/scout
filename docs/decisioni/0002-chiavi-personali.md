# 0002. Chiavi personali cifrate

- **Data:** 2026-12-14
- **Stato:** accettata

## Contesto

Ogni utente deve poter usare Scout con le proprie chiavi API, la propria email di contatto e il proprio modello. Le chiavi non devono tornare al browser né finire nei log o nelle ricerche di altri.

## Decisione

- Un documento per utente nell'archivio privato. Le chiavi sono cifrate e autenticate (`app/cassaforte.py`, AES-256-GCM di `cryptography`) con una chiave derivata da `SCOUT_SEGRETO`, e legate a utente e servizio.
- `app/mazzo.py` consegna le chiavi alla singola richiesta. Senza un mazzo dichiarato non ce n'è nessuna, quindi una dimenticanza spegne una fonte invece di usare la chiave di un altro.
- La chiave personale vince su quella comune. Il guest usa le comuni solo se l'amministratore lo consente. I limiti del guest valgono sempre.
- Le ricerche conservate e il conteggio di Google sono separati per proprietario della chiave.
- Il modello personale vale solo con la propria chiave OpenRouter, salvo per l'amministratore.

## Alternative scartate

- HMAC-SHA256 in modo contatore con sigillo separato, solo libreria standard → è stata la prima versione, quando la dipendenza non era ancora approvata. Sostituita lo stesso giorno, su approvazione del proprietario: una libreria verificata vale più di una costruzione nostra.
- Passare le chiavi come argomento a ogni funzione → tocca tutte le fonti e le espone nelle firme.

## Conseguenze

Cambiando `SCOUT_SEGRETO` le chiavi personali vanno reinserite. L'account guest è uno solo: chi lo condivide condivide anche le sue chiavi.

Le chiavi salvate con la prima versione si leggono ancora e vengono ricifrate al primo uso (nei log: «Chiavi personali ricifrate»). Una versione di Scout precedente non legge il formato nuovo: tornando indietro, le chiavi vanno reinserite. Il lettore del formato precedente si toglie solo dopo aver controllato che nei documenti di entrambi gli utenti ogni chiave cominci con «v2:» e che la prima versione non serva più richieste.
