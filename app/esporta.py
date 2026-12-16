# pyright: strict
"""File per l'utente: CSV, XLSX, PDF e JSON, con fonti e stato di verifica per riga."""

import csv
import io
import json
import re
from datetime import date
from urllib.parse import urlparse

from fpdf import FPDF
from fpdf.enums import TableBordersLayout
from fpdf.fonts import FontFace
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .dogane import scrivi_mese
from .lingua import da_tradurre, in_ogni_lingua, t
from .modelli import Criteri, Formato, Impresa
from .prodotti import DATI, nome_paese, nome_prodotto

STATI = {
    "verificata": da_tradurre("Verificata"),
    "parziale": da_tradurre("Parziale"),
    "non_verificata": da_tradurre("Non verificata"),
}
TIPI: dict[Formato, str] = {
    "csv": "text/csv; charset=utf-8",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "pdf": "application/pdf",
    "json": "application/json",
}
COLONNE = [
    (da_tradurre("Impresa"), 34), (da_tradurre("Stato di verifica"), 16), (da_tradurre("Motivo"), 44), (da_tradurre("Registro"), 26), (da_tradurre("Numero"), 18),
    (da_tradurre("Partita IVA"), 18), (da_tradurre("Paese"), 16), (da_tradurre("Indirizzo"), 36), (da_tradurre("CAP"), 10), (da_tradurre("Città"), 18), (da_tradurre("Ruolo"), 20),
    (da_tradurre("Attività"), 30), (da_tradurre("NACE"), 10), (da_tradurre("Mesi di importazione"), 24), (da_tradurre("Sito"), 30),
    (da_tradurre("Sito confermato"), 12), (da_tradurre("Email"), 28), (da_tradurre("Telefono"), 20), (da_tradurre("Descrizione"), 50),
    (da_tradurre("Fonti"), 60), (da_tradurre("Note delle fonti"), 70),
]  # fmt: skip
BLU = (13, 36, 60)


def _pubblicabile(i: Impresa) -> Impresa:
    """Le schede note solo da Google escono con identificativo e collegamento, senza i dati copiati.

    Google consente di conservare l'identificativo del luogo, non nome, indirizzo e telefono.
    """
    if not i.solo_google:
        if i.sito_da_google and not i.sito_confermato:
            # Il titolo può essere nella lingua di quando la verifica è stata fatta.
            prove = [
                e
                for e in i.evidenze
                # Solo l'evidenza del sito non confermato: altre fonti con lo stesso titolo restano.
                if e.titolo not in in_ogni_lingua("Sito ufficiale")
                or urlparse(e.url).netloc != urlparse(i.sito).netloc
            ]
            return i.model_copy(update={"sito": "", "evidenze": prove})
        return i
    return Impresa(
        nome=t("Scheda Google Maps da confermare"),
        paese=i.paese,
        google_id=i.google_id,
        ruolo=i.ruolo,
        motivo=t("Dati consultabili sulla scheda Google. Verifica l'impresa per averli nel file."),
        evidenze=i.evidenze,
    )


def _giorno(iso: str) -> str:
    return "/".join(reversed(iso.split("-")))


def _apostrofi(frase: str) -> str:
    """Apostrofo tipografico nei testi per il lettore."""
    return re.sub(r"(?<=\w)'(?=\w)", "\u2019", frase)


def _riga(i: Impresa) -> list[str]:
    fonti = [f"{e.titolo} ({e.data}) {e.url}".strip() for e in i.evidenze]
    return [
        i.nome, t(STATI[i.stato]), _apostrofi(i.motivo), i.registro, i.numero, i.piva, nome_paese(i.paese),
        i.indirizzo, i.cap, i.citta, i.ruolo, i.attivita, i.nace,
        ", ".join(scrivi_mese(m) for m in i.mesi ), i.sito,
        t("Sì") if i.sito_confermato else t("No") if i.sito else "", i.email, i.telefono, i.descrizione,
        " | ".join(fonti), " | ".join(e.nota for e in i.evidenze if e.nota),
    ]  # fmt: skip


def _innocua(cella: str) -> str:
    """Una cella che comincia come una formula si apre come testo, anche in Excel."""
    pulita = "".join(c for c in cella if c >= " " or c in "\n\t")
    return "'" + pulita if pulita.lstrip().startswith(("=", "+", "-", "@", "\t")) else pulita


def _csv(imprese: list[Impresa]) -> bytes:
    uscita = io.StringIO()
    scrittore = csv.writer(uscita, delimiter=";")
    scrittore.writerow([t(c) for c, _ in COLONNE])
    scrittore.writerows([_innocua(c) for c in _riga(i)] for i in imprese)
    return uscita.getvalue().encode("utf-8-sig")


def _xlsx(imprese: list[Impresa], titolo: str) -> bytes:
    cartella = Workbook()
    foglio = cartella.worksheets[0]
    foglio.title = t("Imprese")
    foglio.append([t(c) for c, _ in COLONNE])
    for i in imprese:
        foglio.append([_innocua(c) for c in _riga(i)])
    for numero, (_, larghezza) in enumerate(COLONNE, 1):
        foglio.column_dimensions[get_column_letter(numero)].width = larghezza
        cella = foglio.cell(1, numero)
        cella.font = Font(bold=True, color="FFFFFF")
        cella.fill = PatternFill("solid", fgColor="0D243C")
    for riga in foglio.iter_rows(min_row=2):
        for cella in riga:
            cella.alignment = Alignment(vertical="top", wrap_text=True)
            cella.number_format = "@"
    foglio.freeze_panes = "B2"
    foglio.auto_filter.ref = foglio.dimensions
    note = cartella.create_sheet(t("Lettura"))
    for voce in _legenda(titolo, len(imprese)):
        note.append([_apostrofi(voce)])
    note.column_dimensions["A"].width = 120
    uscita = io.BytesIO()
    cartella.save(uscita)
    return uscita.getvalue()


def _legenda(titolo: str, quante: int) -> list[str]:
    return [
        titolo,
        t(
            "{quante} imprese, elenco del {giorno}.",
            quante=quante,
            giorno=date.today().strftime("%d/%m/%Y"),
        ),
        t("Verificata: numero di registro, partita IVA o codice LEI attivo con nome coincidente."),
        t(
            "Parziale: sito confermato, partita IVA valida o file InfoCamere, "
            "senza riscontro ufficiale sul nome."
        ),
        t("Non verificata: presente in una fonte, identità da confermare prima dell'uso."),
        t("La verifica riguarda l'identità dell'impresa, non il suo interesse commerciale."),
    ]


class _Documento(FPDF):
    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("DejaVu", size=7)
        self.set_text_color(96, 114, 134)
        self.cell(0, 5, t("Scout · pagina {pagina} di {{nb}}", pagina=self.page_no()), align="R")


def _pdf(imprese: list[Impresa], titolo: str) -> bytes:
    pdf = _Documento(orientation="L", format="A4")
    pdf.add_font("DejaVu", "", DATI / "DejaVuSans.ttf")
    pdf.add_font("DejaVu", "B", DATI / "DejaVuSans-Bold.ttf")
    pdf.set_auto_page_break(True, margin=16)
    pdf.set_title(titolo)
    pdf.add_page()
    pdf.set_font("DejaVu", "B", 15)
    pdf.set_text_color(*BLU)
    pdf.multi_cell(0, 8, titolo, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("DejaVu", "", 8)
    pdf.set_text_color(80, 98, 118)
    for voce in _legenda(titolo, len(imprese))[1:]:
        pdf.multi_cell(0, 4.6, _apostrofi(voce), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("DejaVu", "", 7)
    pdf.set_text_color(18, 42, 67)
    testata = FontFace(emphasis="BOLD", color=(255, 255, 255), fill_color=BLU)
    with pdf.table(
        headings_style=testata,
        col_widths=(48, 50, 50, 52, 62),
        text_align="LEFT",
        line_height=3.9,
        padding=1.4,
        borders_layout=TableBordersLayout.HORIZONTAL_LINES,
    ) as tabella:
        tabella.row([t("Impresa e sede"), t("Verifica"), t("Attività"), t("Contatti"), t("Fonti")])
        for i in imprese:
            sede = ", ".join(p for p in (i.indirizzo, i.cap, i.citta, nome_paese(i.paese)) if p)
            da_confermare = "" if i.sito_confermato else t(" (da confermare)")
            sito = f"{i.sito}{da_confermare}" if i.sito else ""
            tabella.row(
                [
                    f"{i.nome}\n{sede}",
                    f"{t(STATI[i.stato])}\n{_apostrofi(i.motivo)}",
                    "\n".join(p for p in (i.ruolo, i.attivita, i.descrizione[:160]) if p),
                    "\n".join(p for p in (sito, i.email, i.telefono) if p) or t("Non trovati"),
                    "\n".join(f"{e.titolo}, {_giorno(e.data)}" for e in i.evidenze[:6]),
                ]
            )
    return bytes(pdf.output())


def _json(imprese: list[Impresa], criteri: Criteri, titolo: str) -> bytes:
    righe = [
        i.model_dump(
            exclude={
                "firma",
                # Il motivo del giudizio può citare la categoria di Google: resta in lista, come nel CSV.
                "perche",
                "solo_google",
                "sito_da_google",
                "controllata",
                "sito_titolo",
                "sito_immagine",
                "sito_icona",
                "lat",
                "lon",
                "social",
            }
        )
        for i in imprese
    ]
    documento = {
        "titolo": titolo,
        "data": date.today().isoformat(),
        "criteri": criteri.model_dump(exclude_defaults=True),
        "imprese": righe,
    }
    return json.dumps(documento, ensure_ascii=False, indent=2).encode()


def titolo_lista(c: Criteri) -> str:
    chi = {"buyer": t("Potenziali clienti"), "supplier": t("Potenziali fornitori")}.get(
        c.ruolo, t("Imprese")
    )
    cosa = nome_prodotto(c.prodotto) if c.prodotto else c.termine
    dove = ", ".join(p for p in (c.luogo, nome_paese(c.paese) if c.paese else "") if p)
    return " · ".join(p for p in (chi, cosa, dove) if p)


def crea(formato: Formato, imprese: list[Impresa], criteri: Criteri) -> bytes:
    pronte = [_pubblicabile(i) for i in imprese]
    titolo = titolo_lista(criteri)
    if formato == "csv":
        return _csv(pronte)
    if formato == "xlsx":
        return _xlsx(pronte, titolo)
    if formato == "pdf":
        return _pdf(pronte, titolo)
    return _json(pronte, criteri, titolo)
