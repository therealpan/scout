# 0006 · Ricerca da una foto

- **Data:** 2027-01-01
- **Stato:** accettata

## Contesto

Scout partiva solo da una frase. Chi vende un prodotto spesso ha davanti il prodotto o la sua etichetta,
non la parola giusta per cercarlo.

## Decisione

1. Una foto di un prodotto apre la ricerca. La legge il modello scelto in Impostazioni, attraverso
   OpenRouter: i modelli dell'elenco `MODELLI` vedono tutti le immagini. Con un modello fuori elenco la foto
   passa al primo dell'elenco, perché non sappiamo se l'altro vede.
2. Il modello propone soltanto prodotto, codice HS e marca. Il codice valida i tre campi con le stesse
   regole della chat. Paese e ruolo li dice l'utente: il modello non li deduce dalla foto.
3. Il browser riduce la foto a 1600 pixel e la riscrive in JPEG, così i dati nascosti (luogo, apparecchio)
   non partono. Il server controlla il tipo dai primi byte, non conserva la foto e non la scrive nei log.

## Alternative scartate

- Un servizio separato solo per le foto → una chiave e un percorso in più per la stessa funzione.
- Mostrare tutto il testo dell'etichetta → è testo di terzi che tornerebbe al modello nei messaggi seguenti.

## Conseguenze

- Senza chiave del modello il pulsante della foto non compare e Scout funziona come prima.
- Un modello nuovo entra in `MODELLI` solo se legge le immagini e accetta uno schema di risposta.
