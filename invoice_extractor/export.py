"""Turn an extraction result into a CSV (one row per line item) for spreadsheets."""
import csv
import io

from .schema import ExtractionResult

HEADERS = [
    "invoice_number", "invoice_date", "due_date", "currency",
    "vendor_name", "vendor_gstin", "buyer_name", "buyer_gstin",
    "line_no", "description", "hsn_sac", "quantity", "unit_price", "tax_rate", "amount",
    "subtotal", "cgst", "sgst", "igst", "grand_total", "needs_review",
]


def to_csv_text(result: ExtractionResult) -> str:
    d = result.data
    header_values = [
        d.invoice_number, d.invoice_date, d.due_date, d.currency,
        d.vendor.name, d.vendor.gstin, d.buyer.name, d.buyer.gstin,
    ]
    totals = [d.subtotal, d.cgst, d.sgst, d.igst, d.grand_total, " | ".join(result.needs_review)]
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(HEADERS)
    items = d.line_items or [None]
    for i, li in enumerate(items, start=1):
        line = (
            [i, li.description, li.hsn_sac, li.quantity, li.unit_price, li.tax_rate, li.amount]
            if li else [None] * 7
        )
        writer.writerow(header_values + line + totals)
    return out.getvalue()
