"""Compare extracted data with the known-correct answers (used by eval/run_eval.py)."""
from typing import Optional

from .schema import InvoiceData

MONEY_TOLERANCE = 1.0
MONEY_FIELDS = ["subtotal", "cgst", "sgst", "igst", "grand_total"]


def _norm(s: Optional[str]) -> str:
    return " ".join((s or "").split()).casefold()


def _money_equal(a: Optional[float], b: Optional[float]) -> bool:
    return abs((a or 0.0) - (b or 0.0)) <= MONEY_TOLERANCE  # null and 0 count as the same


def score_invoice(pred: InvoiceData, truth: dict) -> dict[str, bool]:
    """Return {field_name: correct?} for one invoice."""
    t_items = truth.get("line_items", [])
    p_items = pred.line_items

    scores = {
        "invoice_number": _norm(pred.invoice_number) == _norm(truth.get("invoice_number")),
        "invoice_date": (pred.invoice_date or "") == (truth.get("invoice_date") or ""),
        "due_date": (pred.due_date or "") == (truth.get("due_date") or ""),
        "vendor_name": _norm(pred.vendor.name) == _norm(truth["vendor"]["name"]),
        "vendor_gstin": _norm(pred.vendor.gstin) == _norm(truth["vendor"]["gstin"]),
        "buyer_name": _norm(pred.buyer.name) == _norm(truth["buyer"]["name"]),
        "buyer_gstin": _norm(pred.buyer.gstin) == _norm(truth["buyer"]["gstin"]),
    }
    for f in MONEY_FIELDS:
        scores[f] = _money_equal(getattr(pred, f), truth.get(f))

    scores["line_item_count"] = len(p_items) == len(t_items)

    p_amounts = sorted(li.amount or 0.0 for li in p_items)
    t_amounts = sorted(li["amount"] for li in t_items)
    scores["line_item_amounts"] = len(p_amounts) == len(t_amounts) and all(
        abs(a - b) <= MONEY_TOLERANCE for a, b in zip(p_amounts, t_amounts)
    )

    p_hsn = sorted(_norm(li.hsn_sac) for li in p_items)
    t_hsn = sorted(_norm(li["hsn_sac"]) for li in t_items)
    scores["line_item_hsn_codes"] = p_hsn == t_hsn
    return scores
