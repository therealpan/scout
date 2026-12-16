# pyright: strict
"""Verifica e arricchimento di una singola impresa, con motivo esplicito dello stato."""

import logging
import re
import time

from . import catalogo, hvd, sito
from .archivio import Archivio, ArchivioNonDisponibile
from .fonti_base import nel_luogo
from .lingua import in_ogni_lingua, t
from .mazzo import chiave
from .modelli import Evidenza, Impostazioni, Impresa, nome_fonte
from .prodotti import nome_normale
from .registri import REGISTRI, per_nome
from .registri_uk_lei import chiave_uk, controlla_iva, lei_per_nome, uk_per_nome
from .rete import Lettore, NonRaggiungibile, entro
from .territorio import TettoGoogle, sito_da_google

SECONDI = 220


def _cerca_nel_registro(i: Impresa, imp: Impostazioni) -> Impresa | None:
    if i.paese == "GB" and chiave_uk() and imp.attiva("companies_house"):
        trovata = uk_per_nome(i.nome, imp.cache_ore)
        if trovata:
            return trovata
    elif i.paese in REGISTRI and imp.attiva(REGISTRI[i.paese].fonte):
        trovata = per_nome(i.paese, i.nome, imp.cache_ore)
        if trovata:
            return trovata
    return lei_per_nome(i.nome, i.paese, imp.cache_ore) if imp.attiva("gleif") else None


def _altrove(trovata: Impresa, sede: Impresa) -> bool:
    """Stesso nome ma sede diversa: può essere un'altra impresa."""
    solo_citta = trovata.model_copy(update={"indirizzo": ""})
    if sede.citta and trovata.citta and not nel_luogo(solo_citta, sede.citta):
        return True
    return bool(sede.cap and trovata.cap and sede.cap != trovata.cap)


def _arricchisci(i: Impresa, archivio: Archivio, sede: Impresa) -> None:
    """Completa la scheda con le fonti aggiunte per il paese, se il nome coincide."""
    for f in [] if i.numero else catalogo.attive(archivio, i.paese):
        try:
            trovata = catalogo.per_nome(f, i.nome)
        except NonRaggiungibile:
            continue
        if trovata is None or _altrove(trovata, sede):
            continue
        i.nome = trovata.nome if i.solo_google else i.nome
        for campo in ("registro", "numero", "indirizzo", "citta", "cap", "attivita", "sito"):
            setattr(i, campo, getattr(i, campo) or getattr(trovata, campo))
        for campo in ("telefono", "email"):
            setattr(i, campo, getattr(i, campo) or getattr(trovata, campo))
        if i.stato == "non_verificata":
            i.stato, i.motivo = "parziale", trovata.motivo
        i.evidenze.extend(trovata.evidenze)
        return


def _verifica_registro(i: Impresa, imp: Impostazioni) -> None:
    if i.stato == "verificata" or not i.paese:
        return
    try:
        trovata = _cerca_nel_registro(i, imp)
    except NonRaggiungibile as e:
        i.motivo = t("Registro non raggiungibile in questo momento ({errore}).", errore=e)[:300]
        return
    if trovata is None:
        return
    i.stato, i.motivo = "verificata", trovata.motivo
    i.registro, i.numero = trovata.registro, trovata.numero
    i.nome = trovata.nome if i.solo_google else i.nome
    i.piva = i.piva or trovata.piva
    i.nace = i.nace or trovata.nace
    i.indirizzo = i.indirizzo or trovata.indirizzo
    i.citta, i.cap = i.citta or trovata.citta, i.cap or trovata.cap
    i.evidenze.extend(trovata.evidenze)


def _applica_lettura(i: Impresa, letto: sito.Lettura, motivo: str) -> None:
    i.sito, i.sito_confermato = letto.sito, bool(motivo)
    # Il sito indicato da Google può essere scaduto o di altri: vale solo se riporta l'impresa.
    if motivo or not i.sito_da_google:
        i.email = i.email or letto.email
        i.telefono = i.telefono or letto.telefono
        i.descrizione = i.descrizione or letto.descrizione
        i.indirizzo = i.indirizzo or letto.indirizzo
        i.sito_titolo, i.sito_immagine, i.sito_icona = letto.titolo, letto.immagine, letto.icona
        i.social = i.social or (letto.social if motivo else [])
    nota = t("Pagine lette: {n_pagine}.", n_pagine=len(letto.pagine))
    nota += (
        t(" Corrispondenza: {motivo}.", motivo=motivo)
        if motivo
        else t(" Corrispondenza con l'impresa non provata.")
    )
    i.evidenze.append(Evidenza(titolo=t("Sito ufficiale"), url=letto.pagine[0], nota=nota))


def _candidati(i: Impresa, imp: Impostazioni, archivio: Archivio) -> list[str]:
    """Siti da provare: quelli probabili per nome, poi quello indicato da Google."""
    candidati = sito.domini_probabili(i)
    usa_google = imp.attiva("google") and imp.google_arricchisce and not i.google_id
    if usa_google and chiave("google"):
        try:
            indicato, i.google_id = sito_da_google(archivio, imp.google_tetto_mese, i)
            if indicato:
                candidati.insert(0, indicato)
        except (TettoGoogle, NonRaggiungibile, ArchivioNonDisponibile):
            pass
    return candidati


def _leggi_sito(i: Impresa, imp: Impostazioni, archivio: Archivio) -> sito.Lettura | None:
    if i.sito:
        letto = sito.leggi(i.sito, i.paese, Lettore(imp.pausa_dominio, imp.pagine_sito))
        if not letto.errore:
            _applica_lettura(i, letto, sito.conferma(i, letto))
            return letto
        nota = t("Sito non leggibile: {errore}.", errore=letto.errore)
        i.evidenze.append(Evidenza(titolo=t("Sito ufficiale"), url=i.sito, nota=nota))
        return None
    for candidato in _candidati(i, imp, archivio):
        letto = sito.leggi(candidato, i.paese, Lettore(imp.pausa_dominio, imp.pagine_sito, 25))
        motivo = "" if letto.errore else sito.conferma(i, letto)
        # Un sito soltanto ipotizzato entra nella scheda solo se la pagina lo prova.
        if motivo:
            _applica_lettura(i, letto, motivo)
            return letto
    return None


def _iva_dichiarate(i: Impresa) -> list[str]:
    """Partite IVA date da una fonte. In Italia il codice fiscale di una società è anche partita IVA."""
    codici = [c for c in (i.numero, i.cf) if i.paese == "IT" and re.fullmatch(r"\d{11}", c)]
    return list(dict.fromkeys(p for p in (i.piva, *(f"IT{c}" for c in codici)) if p))


def _verifica_iva(i: Impresa, letto: sito.Lettura | None, imp: Impostazioni) -> None:
    if not imp.attiva("vies"):
        return
    ufficiali = _iva_dichiarate(i)
    for piva in [*ufficiali, *(letto.partite_iva if letto else [])][:3]:
        if piva[:2] not in sito.IVA_UE:
            continue
        try:
            valida, nome, sede = controlla_iva(piva, imp.cache_ore)
        except (NonRaggiungibile, ValueError):
            continue
        if not valida:
            continue
        coincide = bool(nome) and nome_normale(nome) == nome_normale(i.nome)
        if not coincide and piva not in ufficiali and i.stato == "verificata":
            continue
        dettaglio = t("Partita IVA {piva} valida", piva=piva)
        dettaglio += (
            t(", intestata a {nome}", nome=nome)
            if nome
            else t(", intestatario non comunicato dallo Stato")
        )
        url = "https://ec.europa.eu/taxation_customs/vies/"
        i.evidenze.append(Evidenza(titolo=nome_fonte("vies"), url=url, nota=f"{dettaglio}."))
        i.piva = piva
        if coincide:
            i.indirizzo = i.indirizzo or sede[:300]
            i.sito_confermato |= letto is not None and piva in letto.partite_iva
            if i.stato != "verificata":
                i.stato = "verificata"
                i.registro, i.numero = nome_fonte("vies"), piva
                i.motivo = t("Partita IVA {piva} valida in VIES, nome coincidente.", piva=piva)
        elif i.stato == "non_verificata":
            i.stato, i.motivo = "parziale", f"{dettaglio}. Il nome non coincide o non è noto."[:300]
        return


def _verifica_infocamere(i: Impresa, letto: sito.Lettura | None, imp: Impostazioni) -> bool:
    """Conferma per codice fiscale e nome. Falso se il registro non risponde: è da ripetere."""
    if i.paese != "IT" or not chiave("infocamere") or not imp.attiva("infocamere"):
        return True
    candidate = [*_iva_dichiarate(i), *(letto.partite_iva if letto else [])]
    for piva in list(dict.fromkeys(p for p in candidate if p.startswith("IT")))[:2]:
        try:
            trovate = hvd.per_cf(piva[2:])
        except NonRaggiungibile as e:
            logging.warning("InfoCamere: %s", e)
            nota = t("Non ha risposto durante la verifica: conferma non eseguita, da ripetere.")
            i.evidenze.append(Evidenza(titolo=nome_fonte("infocamere"), url=hvd.PORTALE, nota=nota))
            return False
        for trovata in trovate:
            if nome_normale(trovata.nome) != nome_normale(i.nome):
                continue
            i.stato, i.motivo = trovata.stato, trovata.motivo
            i.registro, i.numero, i.cf = trovata.registro, trovata.numero, trovata.numero
            # La sede legale e il codice attività sono quelli del registro.
            for campo in ("nace", "indirizzo", "citta", "cap"):
                setattr(i, campo, getattr(trovata, campo) or getattr(i, campo))
            i.sito_confermato |= letto is not None and piva in letto.partite_iva
            i.evidenze.extend(trovata.evidenze)
            return True
    return True


DI_GOOGLE = ("telefono", "indirizzo", "citta", "cap", "attivita")


def _riscontri(i: Impresa, imp: Impostazioni, archivio: Archivio, sede: Impresa) -> bool:
    _verifica_registro(i, imp)
    _arricchisci(i, archivio, sede)
    del_registro, i.cap = i.cap, i.cap or sede.cap
    letto = _leggi_sito(i, imp, archivio) if imp.attiva("siti") else None
    segni = [s.partition("{")[0] for s in in_ogni_lingua("il sito riporta nome e CAP {cap}")]
    if not any(segno in e.nota for e in i.evidenze for segno in segni):
        i.cap = del_registro
    _verifica_iva(i, letto, imp)
    return _verifica_infocamere(i, letto, imp)


def completa(i: Impresa, imp: Impostazioni, archivio: Archivio) -> Impresa:
    """Registro, sito, partita IVA. Una fonte che non risponde non ferma le altre."""
    originale = i.model_copy()
    if i.solo_google:
        # Ogni dato deve tornare da registro o sito: la scheda Google serve solo a cercarli.
        for campo in DI_GOOGLE:
            setattr(i, campo, "")
    with entro(time.monotonic() + SECONDI):
        completi = _riscontri(i, imp, archivio, originale)
    if i.stato == "non_verificata" and i.sito_confermato:
        i.stato = "parziale"
        i.motivo = t("Sito dell'impresa confermato. Manca un registro con nome coincidente.")
    if i.stato == "non_verificata" and t("non raggiungibile") not in i.motivo:
        i.motivo = t("Nessun registro consultato riporta un'unica impresa attiva con questo nome.")
    i.evidenze = i.evidenze[:30]
    # Finché nulla conferma l'impresa, i dati di Google restano in lista e non nei file.
    # Con un numero di iscrizione i dati vengono già da un registro, anche aggiunto in automatico.
    confermata = i.stato == "verificata" or i.sito_confermato or bool(i.numero)
    i.solo_google = i.solo_google and not confermata
    if i.solo_google:
        for campo in DI_GOOGLE:
            setattr(i, campo, getattr(originale, campo))
    i.controllata = completi
    return i
