"""The web page.   Start it with:   python app.py     then open http://127.0.0.1:7860"""
import os
import tempfile
from pathlib import Path

import gradio as gr

from invoice_extractor.export import to_csv_text
from invoice_extractor.extractor import (
    InvoiceExtractorError, extract_invoice, is_cached, mime_for, max_upload_bytes,
)
from invoice_extractor.limits import DailyLimiter
from invoice_extractor.schema import ExtractionResult

ROOT = Path(__file__).resolve().parent
SAMPLES_DIR = ROOT / "samples"
ALLOW_UPLOADS = os.getenv("ALLOW_UPLOADS", "true").lower() == "true"
limiter = DailyLimiter(ROOT / "usage.json", int(os.getenv("DAILY_LIMIT", "30")))

TABLE_HEADERS = ["#", "Description", "HSN/SAC", "Qty", "Unit price", "GST %", "Amount"]
EMPTY = ("", [], None, None)


def sample_names() -> list[str]:
    if not SAMPLES_DIR.exists():
        return []
    return sorted(p.name for p in SAMPLES_DIR.iterdir() if p.suffix.lower() in (".pdf", ".png", ".jpg", ".jpeg"))


def build_status(result: ExtractionResult) -> str:
    d = result.data
    head = (
        f"**{d.vendor.name or 'Unknown vendor'}** to **{d.buyer.name or 'unknown buyer'}**  \n"
        f"Invoice {d.invoice_number or '?'} dated {d.invoice_date or '?'}, "
        f"total {d.grand_total if d.grand_total is not None else '?'} {d.currency or ''}\n\n"
    )
    if not result.needs_review:
        return head + "**All checks passed.** Line items, taxes and totals are consistent."
    items = "\n".join(f"- {w}" for w in result.needs_review)
    return head + f"**Needs review ({len(result.needs_review)}):**\n{items}"


def run(sample_name, uploaded_path):
    """Called when you click Extract. Returns (status, line-items table, full JSON, CSV file)."""
    try:
        if uploaded_path:
            if not ALLOW_UPLOADS:
                return ("Uploads are turned off in this demo. Please pick a sample invoice.", [], None, None)
            path = Path(uploaded_path)
        elif sample_name:
            path = SAMPLES_DIR / sample_name
        else:
            return ("Pick a sample invoice or upload your own file first.", [], None, None)

        mime = mime_for(path.name)
        data = path.read_bytes()
        if len(data) > max_upload_bytes():
            return (f"That file is too large (limit {os.getenv('MAX_UPLOAD_MB', '5')} MB).", [], None, None)

        # Saved answers are free; only brand-new requests use up today's budget.
        if not is_cached(data) and not limiter.try_acquire():
            return ("Today's request limit for this demo has been reached. Please try again tomorrow.", [], None, None)

        result = extract_invoice(data, mime)
    except InvoiceExtractorError as e:
        return (f"**Could not process this file:** {e}", [], None, None)

    rows = [
        [i, li.description, li.hsn_sac, li.quantity, li.unit_price, li.tax_rate, li.amount]
        for i, li in enumerate(result.data.line_items, start=1)
    ]
    tmp = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False, newline="", encoding="utf-8")
    tmp.write(to_csv_text(result))
    tmp.close()
    return build_status(result), rows, result.model_dump(), tmp.name


with gr.Blocks(title="Invoice Extractor") as demo:
    gr.Markdown(
        "# Invoice Extractor\n"
        "Upload an Indian GST invoice (PDF or photo) and get clean, structured data, "
        "with automatic checks that flag anything that does not add up.\n\n"
        "*Demo only: please use sample or fake invoices. Free-tier API data may be used by the provider "
        "to improve its products, so do not upload confidential documents.*"
    )
    with gr.Row():
        with gr.Column():
            sample = gr.Dropdown(choices=sample_names(), label="Try a sample invoice", value=None)
            upload = gr.File(
                label="...or upload your own (PDF, PNG or JPG)",
                file_types=[".pdf", ".png", ".jpg", ".jpeg"],
                visible=ALLOW_UPLOADS,
            )
            go = gr.Button("Extract", variant="primary")
        with gr.Column():
            status = gr.Markdown()
    table = gr.Dataframe(headers=TABLE_HEADERS, label="Line items", interactive=False)
    with gr.Row():
        csv_file = gr.File(label="Download as CSV")
    raw = gr.JSON(label="Full result (JSON)")

    go.click(run, inputs=[sample, upload], outputs=[status, table, raw, csv_file])

if __name__ == "__main__":
    demo.launch()
