import csv
import io

from invoice_extractor.export import HEADERS, to_csv_text
from invoice_extractor.samplegen import generate
from invoice_extractor.schema import ExtractionResult, InvoiceData
from invoice_extractor.validators import validate_invoice


def test_every_generated_invoice_is_internally_consistent(tmp_path):
    """If the generator's maths were wrong, the 'correct answers' would be wrong too."""
    truth = generate(tmp_path / "samples", tmp_path / "truth.json", seed=7)
    assert len(truth) == 12
    for name, t in truth.items():
        assert validate_invoice(InvoiceData.model_validate({**t, "is_invoice": True})) == [], name
    assert len(list((tmp_path / "samples").glob("*.pdf"))) == 8
    assert len(list((tmp_path / "samples").glob("*.jpg"))) == 4


def test_csv_has_one_row_per_line_item(invoice):
    result = ExtractionResult(data=invoice, needs_review=["something odd"])
    rows = list(csv.reader(io.StringIO(to_csv_text(result))))
    assert rows[0] == HEADERS
    assert len(rows) == 1 + len(invoice.line_items)
    assert rows[1][HEADERS.index("invoice_number")] == invoice.invoice_number
    assert rows[1][HEADERS.index("needs_review")] == "something odd"
