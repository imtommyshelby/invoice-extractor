"""A small web API.   Start it with:   uvicorn api:app --reload
Then open http://127.0.0.1:8000/docs to try it in your browser.
"""
import os
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile

from invoice_extractor.extractor import (
    InvoiceExtractorError, MissingKeyError, NotAnInvoiceError, RateLimitedError,
    UnsupportedFileError, extract_invoice, is_cached, max_upload_bytes, mime_for,
)
from invoice_extractor.limits import DailyLimiter
from invoice_extractor.schema import ExtractionResult

ROOT = Path(__file__).resolve().parent
limiter = DailyLimiter(ROOT / "usage.json", int(os.getenv("DAILY_LIMIT", "30")))
app = FastAPI(title="Invoice Extractor", version="1.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "requests_left_today": limiter.remaining()}


@app.post("/extract", response_model=ExtractionResult)
def extract(file: UploadFile = File(...)) -> ExtractionResult:
    try:
        mime = mime_for(file.filename or "")
        data = file.file.read(max_upload_bytes() + 1)
        if len(data) > max_upload_bytes():
            raise UnsupportedFileError(f"File is too large (limit is {os.getenv('MAX_UPLOAD_MB', '5')} MB).")
        if not is_cached(data) and not limiter.try_acquire():
            raise RateLimitedError("Today's request limit has been reached. Please try again tomorrow.")
        return extract_invoice(data, mime)
    except UnsupportedFileError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except NotAnInvoiceError as e:
        raise HTTPException(status_code=422, detail=str(e))
    except RateLimitedError as e:
        raise HTTPException(status_code=429, detail=str(e))
    except MissingKeyError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except InvoiceExtractorError as e:
        raise HTTPException(status_code=502, detail=str(e))
