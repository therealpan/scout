# pyright: strict
"""Scheda Google (Places UI Kit) nella scheda aperta: conta le aperture contro il tetto mensile.

Voto, recensioni, orari e foto li mostra il componente ufficiale di Google nel browser, come chiedono
i termini per lo Spazio economico europeo: il server non li chiede e non li vede. Qui si decide solo
se un'apertura rientra nel tetto, perché ogni apertura del componente è fatturata.
"""

import re

from .archivio import Archivio, ArchivioNonDisponibile
from .lingua import t
from .modelli import Impostazioni
from .territorio import TettoGoogle, prenota_google

IDENTIFICATIVO = re.compile(r"^[A-Za-z0-9_-]{10,300}$")


def apertura(archivio: Archivio, imp: Impostazioni, identificativo: str) -> dict[str, object]:
    """Se la scheda Google si può aprire; altrimenti un avviso in una riga, o nessuno."""
    if not IDENTIFICATIVO.match(identificativo) or not imp.attiva("google"):
        return {"ok": False, "avviso": ""}
    try:
        prenota_google(archivio, imp.google_scheda_mese, "-scheda")
    except TettoGoogle:
        return {"ok": False, "avviso": t("Scheda Google: tetto mensile raggiunto.")}
    except ArchivioNonDisponibile:
        return {"ok": False, "avviso": t("Scheda Google non disponibile in questo momento.")}
    return {"ok": True, "avviso": ""}
