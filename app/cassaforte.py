# pyright: strict
"""Cifratura autenticata delle chiavi personali: AES-256-GCM, libreria `cryptography`.

La chiave deriva da SCOUT_SEGRETO, che sta solo nelle variabili d'ambiente: cambiandolo, le chiavi
personali non si leggono più e vanno inserite di nuovo. Il formato precedente si legge soltanto,
finché `personali` non lo ha ricifrato.
"""

import base64
import hashlib
import hmac
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .accesso import chiave_derivata

# I due punti non esistono in base64: il formato precedente non può cominciare così.
FORMATO = "v2:"
NONCE = 12
SALE, SIGILLO = 16, 32


def _flusso(chiave: bytes, sale: bytes, lunghezza: int) -> bytes:
    blocchi = range(lunghezza // 32 + 1)
    dati = (hmac.digest(chiave, sale + n.to_bytes(4, "big"), hashlib.sha256) for n in blocchi)
    return b"".join(dati)[:lunghezza]


def _misto(dato: bytes, flusso: bytes) -> bytes:
    return bytes(a ^ b for a, b in zip(dato, flusso, strict=True))


def _sigillo(posto: str, corpo: bytes) -> bytes:
    return hmac.digest(
        chiave_derivata("cassaforte-sigillo"), posto.encode() + b"\0" + corpo, hashlib.sha256
    )


def _aes() -> AESGCM:
    return AESGCM(chiave_derivata("cassaforte-aes-gcm"))


def chiudi(valore: str, posto: str) -> str:
    """`posto` lega il testo a utente e servizio: copiato altrove, non si apre."""
    nonce = secrets.token_bytes(NONCE)
    corpo = nonce + _aes().encrypt(nonce, valore.encode(), posto.encode())
    return FORMATO + base64.b64encode(corpo).decode()


def da_ricifrare(cifrato: str) -> bool:
    return bool(cifrato) and not cifrato.startswith(FORMATO)


def apri(cifrato: str, posto: str) -> str:
    """Vuoto se il testo è alterato, spostato o cifrato con un altro segreto."""
    try:
        tutto = base64.b64decode(cifrato.removeprefix(FORMATO), validate=True)
    except ValueError:
        return ""
    if da_ricifrare(cifrato):
        return _apri_precedente(tutto, posto)
    try:
        return _aes().decrypt(tutto[:NONCE], tutto[NONCE:], posto.encode()).decode()
    except (InvalidTag, ValueError):
        return ""


def _apri_precedente(tutto: bytes, posto: str) -> str:
    corpo, sigillo = tutto[:-SIGILLO], tutto[-SIGILLO:]
    if len(corpo) < SALE or not hmac.compare_digest(sigillo, _sigillo(posto, corpo)):
        return ""
    sale, dato = corpo[:SALE], corpo[SALE:]
    return _misto(dato, _flusso(chiave_derivata("cassaforte-cifra"), sale, len(dato))).decode()
