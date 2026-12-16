# 0001. Scout come funzione Python dentro il progetto Vercel di lab

- **Data:** 2026-12-14
- **Stato:** accettata

## Contesto

Scout deve stare in `lab.pallanca.net/scout`, con due account, impostazioni e conteggi sul server. Lab è un progetto Vercel con funzioni e un archivio Blob privato già attivo.

## Decisione

Il codice nasce qui e si copia in lab con uno script di rilascio che resta fuori da questo repository: pagina in `scout/`, funzione in `api/scout.py`, pacchetto in `api/_scout/app/`. Impostazioni, conteggi e ricerche recenti stanno nel Blob, con scrittura condizionata. Le conversazioni stanno nel browser. Le righe hanno una firma, così il server apre solo siti di imprese trovate da lui.

## Alternative scartate

- Contenitore su un server proprio con proxy → un servizio in più da mantenere accanto a produzione, senza vantaggi per un solo utente.
- Modello locale con llama.cpp → lento e poco preciso. Un modello piccolo via OpenRouter interviene solo dove le regole non bastano.
- Pagine Google Maps lette dal browser → blocchi frequenti. Si usa l'API ufficiale con tetto mensile.

## Conseguenze

Nessun server o DNS nuovo. Ogni chiamata dura al massimo cinque minuti e pesa al massimo 4,5 MB. Un browser headless non entra nella funzione: la lettura di siti che richiedono JavaScript, per esempio con Crawl4AI, vuole un servizio separato.

Il ritmo per dominio vale nella singola istanza della funzione. Con un utente e quattro imprese per volta basta; con più utenti insieme il calendario andrebbe spostato nell'archivio.
