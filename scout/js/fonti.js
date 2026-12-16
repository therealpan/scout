// Presentazione delle fonti: nome (uguale al server), contenuto, pagina ufficiale.
// Nome e descrizione sono in italiano e passano da t() quando si mostrano.
export const FONTI = [
  ["HMRC UK Trade Info", "Società britanniche che importano per codice doganale HS, con i mesi di importazione. Nessun valore in denaro.", "https://www.uktradeinfo.com/api-documentation/"],
  ["Companies House", "Registro delle società del Regno Unito: numero, stato, sede e codice attività.", "https://developer.company-information.service.gov.uk/"],
  ["Canadian Importers Database", "Maggiori importatori canadesi per codice HS e anno.", "https://ised-isde.canada.ca/site/canadian-importers-database/en"],
  ["Annuaire des Entreprises (Francia)", "Registro francese, con ricerca per attività e luogo.", "https://recherche-entreprises.api.gouv.fr/docs/"],
  ["Brønnøysund (Norvegia)", "Registro norvegese, con ricerca per attività. Riporta spesso il sito.", "https://data.brreg.no/enhetsregisteret/api/dokumentasjon/en/index.html"],
  ["ARES (Repubblica Ceca)", "Registro economico ceco, con ricerca per attività.", "https://ares.gov.cz/"],
  ["PRH / YTJ (Finlandia)", "Registro finlandese, con ricerca per attività.", "https://avoindata.prh.fi/en"],
  ["CRO (Irlanda)", "Registro delle società irlandesi, con codice attività.", "https://opendata.cro.ie/"],
  ["ACRA via data.gov.sg (Singapore)", "Registro delle imprese di Singapore, per nome.", "https://data.gov.sg/"],
  ["e-Business Register (Estonia)", "Registro estone, per nome. Al massimo dieci risultati per ricerca.", "https://avaandmed.ariregister.rik.ee/en"],
  ["RPO (Slovacchia)", "Registro slovacco delle persone giuridiche, per nome.", "https://susrrpo.docs.apiary.io/"],
  ["Registro imprese (Lettonia)", "Dati aperti del registro lettone, per nome.", "https://data.gov.lv/"],
  ["InfoCamere HVD (Italia)", "Dati camerali italiani da file CSV o XML, oppure per codice fiscale quando il servizio è configurato.", "https://hvdataset.infocamere.it/"],
  ["GLEIF, indice LEI", "Imprese di tutto il mondo che hanno un codice LEI.", "https://www.gleif.org/en/lei-data/gleif-api"],
  ["VIES, partite IVA UE", "Controllo ufficiale delle partite IVA europee.", "https://ec.europa.eu/taxation_customs/vies/"],
  ["Google Places", "Attività sul territorio, siti e telefoni. Google Maps resta la fonte da consultare: i suoi dati non si copiano nei file.", "https://developers.google.com/maps/documentation/places/web-service/overview"],
  ["OpenStreetMap", "Attività sul territorio da mappa aperta. © contributori di OpenStreetMap, licenza ODbL.", "https://www.openstreetmap.org/copyright"],
  ["Siti ufficiali delle imprese", "Contatti aziendali, descrizione e partita IVA pubblicati dall’impresa.", "https://www.robotstxt.org/robotstxt.html"],
  ["Exa, ricerca web", "Ricerca di siti quando le altre fonti non bastano. Può avere un costo.", "https://exa.ai/docs/reference/search"],
];
