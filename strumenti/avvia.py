# pyright: strict
"""Scout in locale su http://localhost:8710/scout, con l'archivio nella cartella temporanea."""

import sys
from pathlib import Path

import uvicorn
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

RADICE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RADICE))

from app.web import app  # noqa: E402


@app.get("/scout")
def pagina() -> FileResponse:
    return FileResponse(RADICE / "scout" / "index.html")


app.mount("/scout", StaticFiles(directory=RADICE / "scout"))

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8710)
