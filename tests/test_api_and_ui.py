from fastapi.testclient import TestClient

import api
import app as ui
from invoice_extractor.limits import DailyLimiter
from invoice_extractor.schema import ExtractionResult


def fake_result(invoice, flags=()):
    return ExtractionResult(data=invoice, needs_review=list(flags))


def test_health():
    assert TestClient(api.app).get("/health").json()["status"] == "ok"


def test_extract_endpoint_success(monkeypatch, invoice, tmp_path):
    monkeypatch.setattr(api, "limiter", DailyLimiter(tmp_path / "u.json", 5))
    monkeypatch.setattr(api, "is_cached", lambda data: False)
    monkeypatch.setattr(api, "extract_invoice", lambda data, mime: fake_result(invoice))
    r = TestClient(api.app).post("/extract", files={"file": ("a.pdf", b"%PDF-x", "application/pdf")})
    assert r.status_code == 200
    assert r.json()["data"]["invoice_number"] == invoice.invoice_number


def test_extract_endpoint_rejects_wrong_file_type():
    r = TestClient(api.app).post("/extract", files={"file": ("notes.txt", b"hi", "text/plain")})
    assert r.status_code == 400


def test_extract_endpoint_enforces_the_daily_limit(monkeypatch, invoice, tmp_path):
    monkeypatch.setattr(api, "limiter", DailyLimiter(tmp_path / "u.json", 1))
    monkeypatch.setattr(api, "is_cached", lambda data: False)
    monkeypatch.setattr(api, "extract_invoice", lambda data, mime: fake_result(invoice))
    client = TestClient(api.app)
    files = {"file": ("a.pdf", b"%PDF-x", "application/pdf")}
    assert client.post("/extract", files=files).status_code == 200
    assert client.post("/extract", files=files).status_code == 429


def test_ui_handler_shows_results_and_writes_a_csv(monkeypatch, invoice, tmp_path):
    monkeypatch.setattr(ui, "limiter", DailyLimiter(tmp_path / "u.json", 5))
    monkeypatch.setattr(ui, "is_cached", lambda data: False)
    monkeypatch.setattr(ui, "extract_invoice", lambda data, mime: fake_result(invoice, ["Check line 2"]))
    status, rows, raw, csv_path = ui.run(ui.sample_names()[0], None)
    assert "Needs review (1)" in status and "Check line 2" in status
    assert len(rows) == len(invoice.line_items)
    assert raw["data"]["invoice_number"] == invoice.invoice_number
    assert open(csv_path, encoding="utf-8").read().startswith("invoice_number")


def test_ui_handler_handles_empty_selection():
    status, rows, raw, csv_path = ui.run(None, None)
    assert "Pick a sample" in status and rows == [] and raw is None and csv_path is None


def test_ui_handler_stops_when_the_budget_is_used_up(monkeypatch, tmp_path):
    monkeypatch.setattr(ui, "limiter", DailyLimiter(tmp_path / "u.json", 0))
    monkeypatch.setattr(ui, "is_cached", lambda data: False)
    status, *_ = ui.run(ui.sample_names()[0], None)
    assert "limit" in status
