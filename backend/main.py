from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

try:
    from converter import (
        SUPPORTED_EXTENSIONS,
        ConversionError,
        convert_document,
    )
except ImportError:
    from backend.converter import (
        SUPPORTED_EXTENSIONS,
        ConversionError,
        convert_document,
    )

APP_VERSION = "2.0.0"

app = FastAPI(title="TokenShrink API", version=APP_VERSION)

# Spec-compliant CORS for local frontend usage (file:// or different port)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "version": APP_VERSION,
        "supported_formats": sorted(SUPPORTED_EXTENSIONS),
    }


@app.post("/convert")
async def convert_file(
    file: UploadFile = File(...),
    compact: bool = Form(False),
    include_headers_footers: bool = Form(False),
) -> JSONResponse:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename.")

    content = await file.read()

    try:
        result = await asyncio.to_thread(
            convert_document,
            content,
            file.filename,
            include_headers_footers=include_headers_footers,
            compact=compact,
        )
    except ConversionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Conversion failed: {exc}") from exc

    return JSONResponse(
        content={
            "markdown": result.markdown,
            "filename": result.filename,
            "stats": result.stats.to_dict(),
            "warning": result.warning,
        }
    )


# Serve the frontend directly from http://127.0.0.1:8000 when present
_FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
if _FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(_FRONTEND_DIR), html=True), name="frontend")
else:
    @app.get("/")
    def root() -> dict:
        return {"message": "TokenShrink API is running.", "version": APP_VERSION}
