# 0003. Fonti per paese scoperte in automatico

- **Data:** 2026-12-14
- **Stato:** accettata

## Contesto

Per i paesi senza un registro già integrato Scout trovava solo imprese con codice LEI. Il proprietario vuole che cerchi da sé registri e dati aperti, lo racconti in chat e li riusi.

## Decisione

- Il modello propone portali, sceglie fra gli archivi trovati e indica quali colonne leggere. Non produce mai codice: solo dati validati da `app/catalogo.py`.
- Un solo adattatore legge API JSON (CKAN, Socrata e simili) e file CSV fino a 8 MB.
- Una fonte entra in catalogo solo dopo una ricerca di controllo che trova imprese attive. Si escludono persone fisiche, imprese in liquidazione e archivi di un solo settore.
- Ciò che richiede chiavi, registrazione o lavoro dedicato va in coda, visibile all'amministratore.
- Le imprese trovate così restano «parziali»: la fonte non ha avuto un controllo umano.
- Indirizzi solo https verso IP pubblici, peso e tempo limitati, una richiesta al secondo per dominio. Un paese si esplora al massimo una volta ogni trenta giorni.

## Alternative scartate

- Adattatori scritti dal modello → codice non rivisto in esecuzione sul server.
- Elenco fisso di portali nel codice → invecchia e copre pochi paesi.

## Conseguenze

La qualità dipende dai portali nazionali: alcuni paesi resteranno senza fonte utilizzabile.
