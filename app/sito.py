# pyright: strict
"""Lettura del sito ufficiale: riconoscimento dell'impresa, contatti aziendali, descrizione."""

import json
import re
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from .json_sicuro import lista, nodo, testo
from .lingua import t
from .modelli import Impresa
from .prodotti import nome_breve, piano
from .rete import Lettore, NonRaggiungibile, Pagina

GENERICHE = (
    "info|contact|contacts|contatti|contatto|contacto|kontakt|hello|hallo|ciao|office|ufficio|"
    "sales|vendite|commerciale|vertrieb|verkauf|ventes|ventas|export|import|trade|wholesale|"
    "orders|order|ordini|enquiries|enquiry|inquiry|customerservice|customerservices|service|"
    "servizioclienti|assistenza|support|marketing|press|mail|email|post|accueil|bonjour|"
    "segreteria|amministrazione|purchasing|acquisti|buying|retail|shop|store|myynti|salg|obchod"
)
EMAIL = re.compile(r"[\w.+-]{1,64}@[\w-]+(?:\.[\w-]+)+")
EMAIL_GENERICA = re.compile(rf"^(?:{GENERICHE})(?:[._-]?\w{{2,12}})?@", re.I)
# Profili dell'impresa, non pulsanti di condivisione: serve un percorso dopo il dominio.
SOCIAL = re.compile(
    # Il dominio finisce sempre con «/»: instagram.com.altro.it non passa per Instagram.
    r"^https://(?:[a-z]{2,3}\.|www\.)?(?:linkedin\.com/(?:company|in|school)/|instagram\.com/|facebook\.com/|"
    r"x\.com/|twitter\.com/|youtube\.com/(?:@|c/|channel/|user/)|tiktok\.com/@)[\w.%-]{2,}"
    r"(?:/[\w.%-]+)?(?:\?id=\d+)?$",
    re.I | re.A,
)
SOCIAL_ESCLUSI = re.compile(r"/(?:sharer|share|intent|plugins|dialog|tr|login)\b", re.I)
SOCIAL_MAX = 6
NOME_MIN = 4
NUMERO_MIN = 6
CIFRE_TELEFONO = range(7, 16)
CONTATTI = re.compile(
    r"contatt|contact|kontakt|contacto|impressum|legal|mentions|privacy|terms|chi-siamo|about|"
    r"yhteystiedot|kontakty",
    re.I,
)
PRIORITA = re.compile(r"contatt|contact|kontakt|contacto|impressum|yhteystiedot", re.I)
IVA_UE = {
    "AT": r"U\d{8}", "BE": r"[01]\d{9}", "BG": r"\d{9,10}", "CY": r"\d{8}[A-Z]", "CZ": r"\d{8,10}",
    "DE": r"\d{9}", "DK": r"\d{8}", "EE": r"\d{9}", "EL": r"\d{9}", "ES": r"[A-Z0-9]\d{7}[A-Z0-9]",
    "FI": r"\d{8}", "FR": r"[A-Z0-9]{2}\d{9}", "HR": r"\d{11}", "HU": r"\d{8}",
    "IE": r"\d[A-Z0-9+*]\d{5}[A-Z]{1,2}", "IT": r"\d{11}", "LT": r"\d{9}(?:\d{3})?", "LU": r"\d{8}",
    "LV": r"\d{11}", "MT": r"\d{8}", "NL": r"\d{9}B\d{2}", "PL": r"\d{10}", "PT": r"\d{9}",
    "RO": r"\d{2,10}", "SE": r"\d{12}", "SI": r"\d{8}", "SK": r"\d{10}",
}  # fmt: skip
DOMINI = {"GB": ["co.uk", "com", "uk"], "US": ["com"], "SG": ["com.sg", "sg", "com"],
          "IE": ["ie", "com"], "CA": ["ca", "com"]}  # fmt: skip


@dataclass
class Lettura:
    """Ciò che le pagine lette dicono dell'impresa."""

    sito: str = ""
    pagine: list[str] = field(default_factory=list[str])
    testo: str = ""
    email: str = ""
    telefono: str = ""
    descrizione: str = ""
    indirizzo: str = ""
    partite_iva: list[str] = field(default_factory=list[str])
    errore: str = ""
    # Anteprima per la scheda, dalla prima pagina: titolo, immagine di condivisione o logo, icona.
    titolo: str = ""
    immagine: str = ""
    icona: str = ""
    social: list[str] = field(default_factory=list[str])


def prefisso_iva(paese: str) -> str:
    return "EL" if paese == "GR" else paese


def _cifra_controllo_it(numero: str) -> bool:
    somma = 0
    for posto, cifra in enumerate(numero):
        valore = int(cifra) * (2 if posto % 2 else 1)
        somma += sum(divmod(valore, 10))
    return somma % 10 == 0


def trova_iva(corpo: str, paese: str) -> list[str]:
    """Partite IVA plausibili del paese, precedute dal prefisso o da una dicitura esplicita."""
    prefisso = prefisso_iva(paese)
    forma = IVA_UE.get(prefisso)
    if not forma:
        return []
    dicitura = (
        r"(?:p(?:artita)?\.?\s*iva|vat|ust-?id(?:-?nr)?|tva|btw|nip|di[cč]|alv|nif|cif|iva)"
        r"[^0-9A-Z]{0,20}(?:(?:no|nr|number|reg)[^0-9A-Z]{0,5})?"
    )
    elastica = forma.replace(r"\d", r"(?:\d[ .]?)")
    modello = rf"(?:{dicitura}(?:{prefisso}[ .]?)?|\b{prefisso}[ .]?)({elastica})(?![0-9])"
    trovate: list[str] = []
    for m in re.finditer(modello, corpo, re.I):
        numero = re.sub(r"[ .]", "", m[1]).upper()
        if prefisso == "IT" and not _cifra_controllo_it(numero):
            continue
        if prefisso + numero not in trovate:
            trovate.append(prefisso + numero)
    return trovate[:3]


def _organizzazioni(documento: BeautifulSoup) -> list[object]:
    trovate: list[object] = []
    for s in documento.select('script[type="application/ld+json"]'):
        try:
            dato: object = json.loads(s.get_text())
        except ValueError:
            continue
        trovate.extend([dato, *lista({"elenco": dato}, "elenco"), *lista(dato, "@graph")])
    return [x for x in trovate if testo(x, "telephone") or nodo(x, "address") is not None]


def _email(documento: BeautifulSoup, corpo: str, host: str) -> str:
    """Solo indirizzi aziendali generici, preferendo quelli sul dominio del sito."""
    dirette = [str(a["href"])[7:].split("?")[0] for a in documento.select('a[href^="mailto:"]')]
    tutte = [e.strip().lower().rstrip(".") for e in [*dirette, *EMAIL.findall(corpo)]]
    adatte = [e for e in tutte if EMAIL.fullmatch(e) and EMAIL_GENERICA.match(e)]
    radice = host.removeprefix("www.")
    return next((e for e in adatte if e.endswith(radice)), adatte[0] if adatte else "")


def _telefono(documento: BeautifulSoup, organizzazioni: list[object]) -> str:
    collegamenti = [str(a["href"])[4:] for a in documento.select('a[href^="tel:"]')]
    for grezzo in [*collegamenti, *(testo(o, "telephone") for o in organizzazioni)]:
        pulito = re.sub(r"[^\d+ ()./-]", "", grezzo.replace("%20", " ")).strip()
        if len(re.sub(r"\D", "", pulito)) in CIFRE_TELEFONO:
            return pulito
    return ""


def _descrizione(documento: BeautifulSoup) -> str:
    for selettore in ('meta[name="description"]', 'meta[property="og:description"]'):
        trovato = documento.select_one(selettore)
        if isinstance(trovato, Tag) and trovato.get("content"):
            return re.sub(r"\s+", " ", str(trovato["content"])).strip()[:500]
    return ""


def _contenuto(documento: BeautifulSoup, selettori: tuple[str, ...], attributo: str) -> str:
    for selettore in selettori:
        trovato = documento.select_one(selettore)
        if isinstance(trovato, Tag) and trovato.get(attributo):
            return re.sub(r"\s+", " ", str(trovato[attributo])).strip()
    return ""


def _sicuro(base: str, indirizzo: str) -> str:
    """Solo immagini su https: il browser le chiede direttamente, senza dire da dove arriva."""
    try:
        assoluto = urljoin(base, indirizzo) if indirizzo else ""
    except ValueError:  # Un indirizzo malformato nella pagina vale come assente.
        return ""
    return assoluto[:500] if assoluto.startswith("https://") else ""


def _anteprima(lettura: Lettura, documento: BeautifulSoup, url: str) -> None:
    titolo = documento.title.get_text(" ", strip=True) if documento.title else ""
    lettura.titolo = (_contenuto(documento, ('meta[property="og:title"]',), "content") or titolo)[
        :160
    ]
    immagine = _contenuto(
        documento, ('meta[property="og:image"]', 'meta[name="twitter:image"]'), "content"
    )
    lettura.immagine = _sicuro(url, immagine)
    icone = ('link[rel~="apple-touch-icon"]', 'link[rel~="icon"]')
    lettura.icona = _sicuro(url, _contenuto(documento, icone, "href") or "/favicon.ico")


def _indirizzo(organizzazioni: list[object]) -> str:
    for o in organizzazioni:
        campi = ("streetAddress", "postalCode", "addressLocality")
        parti = [testo(o, "address", c) for c in campi]
        if parti[0]:
            return ", ".join(p for p in parti if p)[:300]
    return ""


def _rete(profilo: str) -> str:
    """Il social di un profilo: uno per social, anche se il sito ne collega più versioni."""
    trovata = re.search(
        r"(linkedin|instagram|facebook|youtube|tiktok|x|twitter)\.com", profilo, re.I
    )
    nome = trovata[1].lower() if trovata else profilo
    return "x" if nome == "twitter" else nome


def _assorbi(lettura: Lettura, pagina: Pagina, paese: str) -> BeautifulSoup:
    documento = BeautifulSoup(pagina.html, "html.parser")
    organizzazioni = _organizzazioni(documento)
    lettura.descrizione = lettura.descrizione or _descrizione(documento)
    for nodo_inutile in documento(["script", "style", "noscript", "template"]):
        nodo_inutile.decompose()
    corpo = re.sub(r"\s+", " ", documento.get_text(" ", strip=True))
    lettura.pagine.append(pagina.url)
    lettura.testo += " " + corpo[:200_000]
    host = urlsplit(pagina.url).hostname or ""
    lettura.email = lettura.email or _email(documento, corpo, host)
    lettura.telefono = lettura.telefono or _telefono(documento, organizzazioni)
    lettura.indirizzo = lettura.indirizzo or _indirizzo(organizzazioni)
    for a in documento.select("a[href]"):
        indirizzo = str(a["href"])
        # Su Facebook il profilo senza nome si riconosce solo dal parametro id.
        profilo = (
            indirizzo if "profile.php?id=" in indirizzo else indirizzo.split("?")[0].rstrip("/")
        )
        if (
            SOCIAL.match(profilo)
            and not SOCIAL_ESCLUSI.search(profilo)
            and _rete(profilo) not in {_rete(x) for x in lettura.social}
            and len(lettura.social) < SOCIAL_MAX
        ):
            lettura.social.append(profilo[:300])
    for iva in trova_iva(corpo, paese):
        if iva not in lettura.partite_iva:
            lettura.partite_iva.append(iva)
    return documento


def _pagine_utili(documento: BeautifulSoup, base: str) -> list[str]:
    host = urlsplit(base).hostname
    trovate: list[str] = []
    for a in documento.select("a[href]"):
        url = urljoin(base, str(a["href"])).split("#")[0]
        parti = urlsplit(url)
        utile = CONTATTI.search(parti.path) or CONTATTI.search(a.get_text(" ", strip=True)[:60])
        nuova = url not in trovate and url != base and not parti.path.endswith(".pdf")
        if parti.scheme in ("http", "https") and parti.hostname == host and utile and nuova:
            trovate.append(url)
    return sorted(trovate, key=lambda u: not PRIORITA.search(u))


def leggi(url: str, paese: str, lettore: Lettore) -> Lettura:
    """Prima pagina, poi contatti e note legali, fino al numero massimo di pagine."""
    lettura = Lettura()
    try:
        prima = lettore.pagina(url)
    except NonRaggiungibile as e:
        lettura.errore = str(e)
        return lettura
    parti = urlsplit(prima.url)
    lettura.sito = f"{parti.scheme}://{parti.netloc}/"
    documento = _assorbi(lettura, prima, paese)
    _anteprima(lettura, documento, prima.url)
    for seguente in _pagine_utili(documento, prima.url):
        if lettore.restanti <= 0:
            break
        try:
            _assorbi(lettura, lettore.pagina(seguente), paese)
        except NonRaggiungibile:
            continue
    return lettura


def domini_probabili(impresa: Impresa) -> list[str]:
    """Indirizzi da provare quando nessuna fonte dà il sito. Valgono solo se la pagina conferma."""
    parole = re.sub(r"[^a-z0-9 ]", "", nome_breve(impresa.nome)).split()
    parole = [p for p in parole if p not in ("the", "and", "di", "de", "of")]
    if not parole or len("".join(parole)) < NOME_MIN:
        return []
    paese = impresa.paese
    estensioni = DOMINI.get(paese, [paese.lower(), "com"] if paese else ["com"])
    radici = ["".join(parole)]
    if len(parole) > 1:
        radici.append("-".join(parole))
    return [f"https://www.{r}.{e}/" for r in radici for e in estensioni if not r[40:]][:5]


def conferma(impresa: Impresa, lettura: Lettura) -> str:
    """Motivo per cui il sito è di questa impresa, oppure vuoto."""
    # Le cifre spezzate da spazi o punti si ricompongono: «04 934 963» vale «04934963».
    cifre = re.sub(r"(?<=\d)[ .](?=\d)", "", lettura.testo)
    if len(impresa.numero) >= NUMERO_MIN and re.search(
        rf"(?<![0-9A-Za-z]){re.escape(impresa.numero)}(?![0-9A-Za-z])", cifre, re.I
    ):
        return t("il sito riporta il numero {numero}", numero=impresa.numero)
    if impresa.piva and impresa.piva in lettura.partite_iva:
        return t("il sito riporta la partita IVA {piva}", piva=impresa.piva)
    pagina = " " + re.sub(r"[^a-z0-9]+", " ", piano(lettura.testo)) + " "
    nome = re.sub(r"[^a-z0-9]+", " ", nome_breve(impresa.nome)).strip()
    cap = re.sub(r"[^a-z0-9]+", " ", piano(impresa.cap)).strip()
    if (
        len(nome) >= NOME_MIN
        and f" {nome} " in pagina
        and len(cap) >= NOME_MIN
        and f" {cap} " in pagina
    ):
        return t("il sito riporta nome e CAP {cap}", cap=impresa.cap)
    return ""
