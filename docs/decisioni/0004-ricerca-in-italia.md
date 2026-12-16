# 0004 · Ricerca di imprese in Italia

Data: 14 dicembre 2026. Stato: in uso.

## Problema

Una ricerca in Italia consultava solo GLEIF. La zona si confrontava con il comune della sede: con una
regione o una provincia tutte le righe venivano scartate e la lista restava vuota, senza spiegazioni.

## Scelta

1. `zone_it.py` riconosce regioni e province e le confronta con il codice ISO della fonte o con il CAP.
2. `osm_nomi.py` cerca per nome nei dati OpenStreetMap con Photon, entro la zona. Il modello propone fino
   a tre parole oltre al termine. I negozi entrano solo se il nome indica produzione, ingrosso o società.
3. GLEIF interviene se le altre fonti danno meno di 25 imprese, negozi esclusi, e la chat lo dice.
4. Con il token InfoCamere un'impresa con codice fiscale o partita IVA noti si conferma nel registro, se
   coincide anche il nome. Il numero riportato da GLEIF resta «codice fiscale»: diventa partita IVA solo
   se la conferma VIES.
5. Una lista vuota o corta dice che cosa è stato consultato e che cosa serve per ampliarla.

6. «Milano» è il comune, «provincia di Milano» la provincia: la chat propone di allargare.
7. Omonimi con sedi in comuni diversi restano schede separate.

## Scartato

- Scoperta automatica delle fonti per l'Italia: provata il 14/12, nessun archivio aperto di imprese.
- `ricercaImpreseParametri` di InfoCamere, per CAP e NACE: esiste, ma il 14/12 alle 20:38
  `getServiziDisponibili` la dichiarava non disponibile. Va provata con un token in orario di servizio.
- Altri server Overpass: quello principale era saturo, due alternativi rispondevano con errore.
