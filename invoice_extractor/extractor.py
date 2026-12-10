"""Send an invoice (PDF or image) to Gemini and get back validated structured data.

Run it from the terminal on a single file:
    python -m invoice_extractor.extractor samples/invoice_01.pdf
"""
import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import ValidationError

from .schema import ExtractionResult, InvoiceData
from .validators import validate_invoice

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

SUPPORTED_TYPES = {
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}
DEFAULT_MODEL = "gemini-3.6-flash"
CACHE_DIR = ROOT / ".cache"
RETRY_DELAYS = (5, 15, 45)  # seconds to wait before each retry on busy/rate-limit errors

SYSTEM_PROMPT = """You are a careful data-entry assistant for Indian GST invoices.
Read the attached document and fill in the requested fields.

Rules:
- Copy values exactly as printed. Do NOT guess, calculate or invent anything.
- If a value is not on the document, use null.
- Dates must be converted to YYYY-MM-DD.
- Money and quantities are plain numbers: no commas, no currency symbols.
- CGST, SGST and IGST are the tax AMOUNTS in rupees, not percentages.
- GSTIN is 15 characters, uppercase, with no spaces.
- Set is_invoice to false if the document is not an invoice or bill.
"""
USER_PROMPT = "Extract the invoice data from this document."

# Changes whenever the prompt or schema changes, so old cached answers are not reused by mistake.
PROMPT_VERSION = hashlib.sha256(
    (SYSTEM_PROMPT + USER_PROMPT + json.dumps(InvoiceData.model_json_schema(), sort_keys=True)).encode()
).hexdigest()[:12]


# ---- errors with friendly messages -------------------------------------------------
class InvoiceExtractorError(Exception):
    """Base class for all errors raised by this project."""


class MissingKeyError(InvoiceExtractorError):
    pass


class UnsupportedFileError(InvoiceExtractorError):
    pass


class NotAnInvoiceError(InvoiceExtractorError):
    pass


class RateLimitedError(InvoiceExtractorError):
    pass


class ExtractionError(InvoiceExtractorError):
    pass


# ---- helpers ------------------------------------------------------------------------
def max_upload_bytes() -> int:
    return int(float(os.getenv("MAX_UPLOAD_MB", "5")) * 1024 * 1024)


def get_model() -> str:
    return os.getenv("MODEL") or DEFAULT_MODEL


def get_client() -> genai.Client:
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not key or key.startswith("paste-"):
        raise MissingKeyError(
            "No Gemini API key found. Copy .env.example to .env and paste your key from Google AI Studio."
        )
    return genai.Client(api_key=key)


def mime_for(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED_TYPES:
        raise UnsupportedFileError("Unsupported file type. Please use a PDF, PNG or JPG.")
    return SUPPORTED_TYPES[ext]


def _cache_path(file_bytes: bytes, model: str) -> Path:
    h = hashlib.sha256()
    h.update(file_bytes)
    h.update(model.encode())
    h.update(PROMPT_VERSION.encode())
    return CACHE_DIR / f"{h.hexdigest()}.json"


def is_cached(file_bytes: bytes, model: Optional[str] = None) -> bool:
    return _cache_path(file_bytes, model or get_model()).exists()


def _call_gemini(client: genai.Client, model: str, file_bytes: bytes, mime_type: str) -> str:
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        response_mime_type="application/json",
        response_schema=InvoiceData,
        temperature=0,
    )
    contents = [types.Part.from_bytes(data=file_bytes, mime_type=mime_type), USER_PROMPT]

    for attempt in range(len(RETRY_DELAYS) + 1):
        try:
            response = client.models.generate_content(model=model, contents=contents, config=config)
            text = response.text
            if not text:
                raise ExtractionError("The model returned an empty answer. Try again, or try a clearer file.")
            return text
        except InvoiceExtractorError:
            raise
        except errors.APIError as e:
            code = getattr(e, "code", None)
            if code in (429, 500, 503) and attempt < len(RETRY_DELAYS):
                time.sleep(RETRY_DELAYS[attempt])
                continue
            if code == 429:
                raise RateLimitedError(
                    "Gemini's free-tier limit was reached. Wait a minute (or until tomorrow) and try again."
                ) from e
            if code in (500, 503):
                raise ExtractionError("Gemini is busy right now. Please try again in a moment.") from e
            if code == 404:
                raise ExtractionError(
                    f"Model '{model}' was not found. Run `python scripts/list_models.py` "
                    "and set MODEL in your .env file to a name from that list."
                ) from e
            if code in (400, 401, 403) and "api key" in str(e).lower():
                raise MissingKeyError("Gemini rejected the API key. Check the key in your .env file.") from e
            raise ExtractionError(f"Gemini API error ({code}): {e}") from e
        except Exception as e:  # no internet, DNS problems, timeouts...
            raise ExtractionError(
                f"Could not reach Gemini ({type(e).__name__}). Check your internet connection and try again."
            ) from e
    raise ExtractionError("Unexpected error while calling Gemini.")  # pragma: no cover


# ---- main entry points --------------------------------------------------------------
def extract_invoice(
    file_bytes: bytes,
    mime_type: str,
    *,
    use_cache: bool = True,
    client: Optional[genai.Client] = None,
    model: Optional[str] = None,
) -> ExtractionResult:
    """Extract data from one invoice and run sanity checks on it."""
    if mime_type not in SUPPORTED_TYPES.values():
        raise UnsupportedFileError("Unsupported file type. Please use a PDF, PNG or JPG.")
    if len(file_bytes) > max_upload_bytes():
        raise UnsupportedFileError(f"File is too large (limit is {os.getenv('MAX_UPLOAD_MB', '5')} MB).")
    if not file_bytes:
        raise UnsupportedFileError("The file is empty.")

    model = model or get_model()
    cache_file = _cache_path(file_bytes, model)
    from_cache = False
    raw: Optional[str] = None

    if use_cache and cache_file.exists():
        raw = cache_file.read_text()
        from_cache = True
    else:
        raw = _call_gemini(client or get_client(), model, file_bytes, mime_type)

    try:
        data = InvoiceData.model_validate_json(raw)
    except ValidationError as e:
        raise ExtractionError("The model's answer did not match the expected format. Please try again.") from e

    if not from_cache:
        CACHE_DIR.mkdir(exist_ok=True)
        cache_file.write_text(raw)

    if not data.is_invoice:
        raise NotAnInvoiceError("This document does not look like an invoice.")

    return ExtractionResult(data=data, needs_review=validate_invoice(data), from_cache=from_cache)


def extract_file(path: Path, **kwargs) -> ExtractionResult:
    path = Path(path)
    return extract_invoice(path.read_bytes(), mime_for(path.name), **kwargs)


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract data from one invoice file.")
    parser.add_argument("file", help="Path to a PDF, PNG or JPG invoice")
    parser.add_argument("--no-cache", action="store_true", help="Ignore saved results and call Gemini again")
    args = parser.parse_args()
    try:
        result = extract_file(Path(args.file), use_cache=not args.no_cache)
    except InvoiceExtractorError as e:
        print(f"Error: {e}")
        sys.exit(1)
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
