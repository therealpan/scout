# pyright: strict
"""Strutture condivise: criteri, imprese, evidenze, impostazioni."""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .lingua import scegli, t

Stato = Literal["verificata", "parziale", "non_verificata"]
Ruolo = Literal["buyer", "supplier", "tutti"]
Formato = Literal["csv", "xlsx", "pdf", "json"]
Periodo = Literal["mai", "ora", "giorno", "settimana", "mese"]

Breve = Annotated[str, StringConstraints(max_length=300)]
Lungo = Annotated[str, StringConstraints(max_length=1500)]

FONTI: dict[str, str] = {
    "hmrc": "HMRC UK Trade Info",
    "companies_house": "Companies House",
    "cid": "Canadian Importers Database",
    "francia": "Annuaire des Entreprises (Francia)",
    "norvegia": "Brønnøysund (Norvegia)",
    "cechia": "ARES (Repubblica Ceca)",
    "finlandia": "PRH / YTJ (Finlandia)",
    "irlanda": "CRO (Irlanda)",
    "singapore": "ACRA via data.gov.sg (Singapore)",
    "estonia": "e-Business Register (Estonia)",
    "slovacchia": "RPO (Slovacchia)",
    "lettonia": "Registro imprese (Lettonia)",
    "infocamere": "InfoCamere HVD (Italia)",
    "gleif": "GLEIF, indice LEI",
    "vies": "VIES, partite IVA UE",
    "google": "Google Places",
    "osm": "OpenStreetMap",
    "siti": "Siti ufficiali delle imprese",
    "exa": "Exa, ricerca web",
}
# Solo i nomi che cambiano in inglese.
_FONTI_EN = {
    "francia": "Annuaire des Entreprises (France)",
    "norvegia": "Brønnøysund (Norway)",
    "cechia": "ARES (Czech Republic)",
    "finlandia": "PRH / YTJ (Finland)",
    "irlanda": "CRO (Ireland)",
    "estonia": "e-Business Register (Estonia)",
    "slovacchia": "RPO (Slovakia)",
    "lettonia": "Company register (Latvia)",
    "infocamere": "InfoCamere HVD (Italy)",
    "gleif": "GLEIF, LEI index",
    "vies": "VIES, EU VAT numbers",
    "siti": "Official company websites",
    "exa": "Exa, web search",
}


def nome_fonte(codice: str) -> str:
    """Il nome della fonte nella lingua della richiesta."""
    return scegli(FONTI[codice], _FONTI_EN.get(codice, ""))


class Base(BaseModel):
    model_config = ConfigDict(extra="ignore")


class Evidenza(Base):
    titolo: Breve
    url: Lungo = ""
    nota: Lungo = ""
    data: Breve = Field(default_factory=lambda: date.today().isoformat())


class Impresa(Base):
    nome: Breve
    paese: Annotated[str, StringConstraints(max_length=2)] = ""
    indirizzo: Breve = ""
    citta: Breve = ""
    cap: Breve = ""
    stato: Stato = "non_verificata"
    motivo: Breve = Field(default_factory=lambda: t("Nessun registro consultato."))
    registro: Breve = ""
    numero: Breve = ""
    piva: Breve = ""
    # Codice fiscale italiano riportato dalla fonte: non prova da solo la partita IVA.
    cf: Breve = ""
    attivita: Breve = ""
    ruolo: Breve = ""
    nace: Breve = ""
    mesi: list[int] = Field(default_factory=list[int], max_length=24)
    sito: Lungo = ""
    sito_confermato: bool = False
    email: Breve = ""
    telefono: Breve = ""
    descrizione: Lungo = ""
    google_id: Breve = ""
    solo_google: bool = False
    sito_da_google: bool = False
    controllata: bool = False
    # Giudizio del controllo di pertinenza rispetto alla richiesta; vuoto se non giudicata.
    pertinenza: Literal["", "pertinente", "incerta", "non_pertinente"] = ""
    perche: Breve = ""
    # Anteprima del sito per la scheda: non va nell'esportazione.
    sito_titolo: Breve = ""
    sito_immagine: Lungo = ""
    sito_icona: Lungo = ""
    # Posizione dalla fonte (Google Maps o OpenStreetMap), per la mappa della lista.
    lat: float = 0
    lon: float = 0
    social: list[Lungo] = Field(default_factory=list[str], max_length=8)
    evidenze: list[Evidenza] = Field(default_factory=list[Evidenza], max_length=30)
    firma: Breve = ""


class Criteri(Base):
    paese: Annotated[str, StringConstraints(pattern=r"^([A-Z]{2})?$")] = ""
    ruolo: Ruolo | Literal[""] = ""
    prodotto: Annotated[str, StringConstraints(max_length=80)] = ""
    termine: Annotated[str, StringConstraints(max_length=48)] = ""
    # Altre parole, separate da spazi, con cui si chiamano le stesse imprese. Solo per l'Italia.
    varianti: Annotated[str, StringConstraints(max_length=120)] = ""
    luogo: Annotated[str, StringConstraints(max_length=60)] = ""
    hs: Annotated[str, StringConstraints(pattern=r"^(\d{6})?$")] = ""
    nace: Annotated[str, StringConstraints(pattern=r"^(\d{2}(\.\d{1,2})?)?$")] = ""
    osm: Annotated[str, StringConstraints(pattern=r"^([a-z]+=[a-z_]+)?$", max_length=60)] = ""
    cf: Annotated[str, StringConstraints(pattern=r"^(\d{11})?$")] = ""
    da_mese: Annotated[int, Field(ge=0, le=209912)] = 0
    a_mese: Annotated[int, Field(ge=0, le=209912)] = 0
    # Filtri applicati alla lista già trovata.
    ricorrenti: bool = False
    con_sito: bool = False
    con_contatti: bool = False
    solo_verificate: bool = False
    cap: Annotated[str, StringConstraints(pattern=r"^[A-Z0-9 ]{0,8}$")] = ""
    limite: Annotated[int, Field(ge=0, le=2000)] = 0
    # Voci, separate da virgole, nascoste dalla lista: nome o attività che le contiene.
    escludi: Annotated[str, StringConstraints(pattern=r"^[a-z0-9' ,]{0,120}$")] = ""
    # Mostra anche le imprese che il controllo di pertinenza ha scartato.
    scartate: bool = False


def _tutte_attive() -> dict[str, bool]:
    return dict.fromkeys(FONTI, True)


class Impostazioni(Base):
    modello_attivo: bool = True
    modello: Annotated[
        str, StringConstraints(pattern=r"^[\w.-]+/[\w.:-]+$", max_length=100, strip_whitespace=True)
    ] = "openai/gpt-6-luna"
    fonti: dict[str, bool] = Field(default_factory=_tutte_attive)
    pausa_dominio: Annotated[float, Field(ge=0.5, le=30)] = 2.0
    cache_ore: Annotated[int, Field(ge=0, le=720)] = 24
    pagine_sito: Annotated[int, Field(ge=1, le=10)] = 4
    risultati_max: Annotated[int, Field(ge=10, le=2000)] = 500
    verifica_auto: Annotated[int, Field(ge=0, le=200)] = 25
    formati: list[Formato] = Field(default_factory=lambda: ["csv", "xlsx", "pdf", "json"])
    sessione_ore: Annotated[int, Field(ge=1, le=720)] = 12
    google_tetto_mese: Annotated[int, Field(ge=0, le=100000)] = 900
    google_risultati: Annotated[int, Field(ge=20, le=60)] = 60
    google_arricchisce: bool = True
    # Dati di Google aperti in scheda: valutazione, recensioni e orari; foto principale.
    # Scheda Google (Places UI Kit): 10.000 aperture gratis al mese, il tetto resta sotto.
    google_scheda_mese: Annotated[int, Field(ge=0, le=100000)] = 9000
    esporta_giorno: Annotated[int, Field(ge=0, le=10000)] = 200
    guest_attivo: bool = True
    guest_limite: Annotated[int, Field(ge=0, le=1000)] = 3
    guest_periodo: Periodo = "mai"
    guest_chiavi_comuni: bool = True
    guest_risultati: Annotated[int, Field(ge=5, le=500)] = 50
    guest_esporta_giorno: Annotated[int, Field(ge=0, le=1000)] = 5

    def attiva(self, fonte: str) -> bool:
        return self.fonti.get(fonte, True)
