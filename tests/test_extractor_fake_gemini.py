"""Tests the real Gemini SDK code path against a fake Gemini server running on your own machine.
No internet, no API key and no quota needed."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from google import genai
from google.genai import types

from invoice_extractor import extractor
from invoice_extractor.extractor import (
    ExtractionError, NotAnInvoiceError, RateLimitedError, UnsupportedFileError, extract_invoice,
)


class FakeGemini:
    """Replies to generateContent calls with whatever is queued: ('ok', text) or ('status', code)."""

    def __init__(self):
        self.queue, self.requests = [], []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                outer.requests.append({"path": self.path, "body": body})
                kind, value = outer.queue.pop(0)
                if kind == "ok":
                    payload = {"candidates": [{"content": {"role": "model", "parts": [{"text": value}]},
                                               "finishReason": "STOP", "index": 0}]}
                    code = 200
                else:
                    code = value
                    payload = {"error": {"code": code, "message": f"fake error {code}", "status": "ERR"}}
                data = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.client = genai.Client(
            api_key="test-key",
            http_options=types.HttpOptions(base_url=f"http://127.0.0.1:{self.server.server_port}"),
        )

    def close(self):
        self.server.shutdown()


@pytest.fixture
def fake(tmp_path, monkeypatch):
    monkeypatch.setattr(extractor, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(extractor, "RETRY_DELAYS", (0, 0, 0))
    f = FakeGemini()
    yield f
    f.close()


def answer(invoice, **overrides) -> str:
    return json.dumps({**invoice.model_dump(), **overrides})


def test_happy_path_returns_validated_data_and_sends_the_right_request(fake, invoice):
    fake.queue.append(("ok", answer(invoice)))
    result = extract_invoice(b"%PDF-fake", "application/pdf", client=fake.client, model="test-model")

    assert result.data.invoice_number == invoice.invoice_number
    assert result.needs_review == [] and result.from_cache is False

    sent = fake.requests[0]
    assert "test-model:generateContent" in sent["path"]
    cfg = sent["body"]["generationConfig"]
    assert cfg["responseMimeType"] == "application/json"
    assert "is_invoice" in json.dumps(cfg["responseSchema"])
    assert cfg["temperature"] == 0
    parts = sent["body"]["contents"][0]["parts"]
    inline = [p["inlineData"] for p in parts if "inlineData" in p]
    assert inline and (inline[0].get("mime_type") or inline[0].get("mimeType")) == "application/pdf"


def test_validators_run_on_the_model_answer(fake, invoice):
    fake.queue.append(("ok", answer(invoice, grand_total=invoice.grand_total + 999)))
    result = extract_invoice(b"%PDF-fake", "application/pdf", client=fake.client, model="m")
    assert any("grand total" in w for w in result.needs_review)


def test_second_call_with_same_file_uses_the_cache(fake, invoice):
    fake.queue.append(("ok", answer(invoice)))
    extract_invoice(b"%PDF-same", "application/pdf", client=fake.client, model="m")
    second = extract_invoice(b"%PDF-same", "application/pdf", client=fake.client, model="m")
    assert second.from_cache is True
    assert len(fake.requests) == 1
    assert extractor.is_cached(b"%PDF-same", "m")


def test_retries_after_a_rate_limit_then_succeeds(fake, invoice):
    fake.queue += [("status", 429), ("status", 503), ("ok", answer(invoice))]
    result = extract_invoice(b"%PDF-retry", "application/pdf", client=fake.client, model="m")
    assert result.data.invoice_number == invoice.invoice_number
    assert len(fake.requests) == 3


def test_gives_a_friendly_error_when_rate_limited_for_good(fake):
    fake.queue += [("status", 429)] * 4
    with pytest.raises(RateLimitedError):
        extract_invoice(b"%PDF-limited", "application/pdf", client=fake.client, model="m")


def test_unknown_model_gives_a_helpful_message(fake):
    fake.queue.append(("status", 404))
    with pytest.raises(ExtractionError, match="list_models"):
        extract_invoice(b"%PDF-404", "application/pdf", client=fake.client, model="nope")


def test_non_invoice_is_rejected(fake, invoice):
    fake.queue.append(("ok", answer(invoice, is_invoice=False)))
    with pytest.raises(NotAnInvoiceError):
        extract_invoice(b"%PDF-menu", "application/pdf", client=fake.client, model="m")


def test_garbage_model_output_gives_a_clear_error(fake):
    fake.queue.append(("ok", '{"unexpected": true}'))
    with pytest.raises(ExtractionError, match="expected format"):
        extract_invoice(b"%PDF-garbage", "application/pdf", client=fake.client, model="m")


def test_bad_inputs_are_rejected_before_calling_the_api(fake):
    with pytest.raises(UnsupportedFileError):
        extract_invoice(b"hello", "text/plain", client=fake.client)
    with pytest.raises(UnsupportedFileError):
        extract_invoice(b"", "application/pdf", client=fake.client)
    with pytest.raises(UnsupportedFileError):
        extract_invoice(b"x" * (extractor.max_upload_bytes() + 1), "application/pdf", client=fake.client)
    assert fake.requests == []


def test_missing_key_message(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(extractor.MissingKeyError, match=".env"):
        extractor.get_client()


def test_no_internet_gives_a_friendly_error(tmp_path, monkeypatch):
    monkeypatch.setattr(extractor, "CACHE_DIR", tmp_path / "cache")
    nowhere = genai.Client(api_key="k", http_options=types.HttpOptions(base_url="http://127.0.0.1:1"))
    with pytest.raises(ExtractionError, match="internet connection"):
        extract_invoice(b"%PDF-x", "application/pdf", client=nowhere, model="m")
