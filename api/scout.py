# pyright: strict
"""Ingresso della funzione Vercel: espone `app` (ASGI).

Nel repository di lab il pacchetto sta in `api/_scout/`, qui nella cartella accanto.
"""

import sys
from pathlib import Path

_qui = Path(__file__).resolve().parent
sys.path.insert(0, str(_qui / "_scout" if (_qui / "_scout").exists() else _qui.parent))

from app.web import app  # noqa: E402

__all__ = ["app"]
