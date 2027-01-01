# 0006 · Modelli di Nebius e ricerca da una foto

- **Data:** 2027-01-01
- **Stato:** accettata

## Contesto

Scout usava il modello solo attraverso OpenRouter e partiva solo da una frase. Chi vende un prodotto spesso
ha davanti il prodotto o la sua etichetta, non la parola giusta per cercarlo. Il Nebius AI Builder Hackathon
chiede inoltre che il modello si chiami direttamente da Nebius Token Factory, senza intermediari.

## Decisione

1. Nebius Token Factory è un secondo servizio per il modello, accanto a OpenRouter. `percorso()` in
   `app/modello_ai.py` decide quale usare: i modelli dell'elenco `MODELLI_NEBIUS` si chiamano da Nebius, gli
   altri da OpenRouter. Con una sola chiave, tutto passa dal servizio di quella chiave.
2. Una foto di un prodotto apre la ricerca. La legge Nemotron 3.5 Super VL, sempre da Nebius, e propone
   soltanto prodotto, codice HS e marca. Il codice valida i tre campi con le stesse regole della chat.
   Paese e ruolo li dice l'utente: il modello non li deduce dalla foto.
3. Il browser riduce la foto a 1600 pixel e la riscrive in JPEG, così i dati nascosti (luogo, apparecchio)
   non partono. Il server controlla il tipo dai primi byte, non conserva la foto e non la scrive nei log.

## Alternative scartate

- Libreria `openai` per Nebius → le due API hanno la stessa forma: basta cambiare indirizzo e chiave.
- Foto letta anche con i modelli di OpenRouter → due percorsi da provare per la stessa funzione.
- Mostrare tutto il testo dell'etichetta → è testo di terzi che tornerebbe al modello nei messaggi seguenti.

## Conseguenze

- Senza chiave Nebius il pulsante della foto non compare e Scout funziona come prima.
- I Nemotron ragionano prima di rispondere: il tetto di uscita è 8000 token invece di 4000.
- Se Nebius cambia il nome di un modello, `/scout/api/salute` lo segnala e va aggiornato l'elenco.
