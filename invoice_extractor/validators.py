"""Sanity checks on extracted data.

We never silently "fix" numbers. If something does not add up, we add a plain
English warning to `needs_review` so a human can look at it.
"""
import re
from datetime import date
from typing import Optional

from .schema import InvoiceData

GSTIN_RE = re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$")
TOLERANCE = 1.0  # rupees


def _close(a: float, b: float, tol: float = TOLERANCE) -> bool:
    return abs(a - b) <= tol


def _parse_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def validate_invoice(d: InvoiceData) -> list[str]:
    flags: list[str] = []

    # --- required basics ---
    if not d.invoice_number:
        flags.append("Invoice number not found.")
    if not d.invoice_date:
        flags.append("Invoice date not found.")
    if d.grand_total is None:
        flags.append("Grand total not found.")

    # --- dates ---
    inv = _parse_date(d.invoice_date)
    due = _parse_date(d.due_date)
    if d.invoice_date and inv is None:
        flags.append(f"Invoice date '{d.invoice_date}' is not a valid YYYY-MM-DD date.")
    if d.due_date and due is None:
        flags.append(f"Due date '{d.due_date}' is not a valid YYYY-MM-DD date.")
    if inv and due and due < inv:
        flags.append("Due date is earlier than the invoice date.")

    # --- GSTIN format ---
    if not d.vendor.gstin:
        flags.append("Vendor GSTIN not found.")
    for label, party in (("Vendor", d.vendor), ("Buyer", d.buyer)):
        if party.gstin and not GSTIN_RE.match(party.gstin):
            flags.append(f"{label} GSTIN '{party.gstin}' is not in a valid format.")

    # --- state code vs tax type (CGST+SGST inside a state, IGST between states) ---
    vg, bg = d.vendor.gstin, d.buyer.gstin
    if vg and bg and GSTIN_RE.match(vg) and GSTIN_RE.match(bg):
        has_igst = bool(d.igst)
        has_cgst_sgst = bool(d.cgst) or bool(d.sgst)
        if vg[:2] == bg[:2] and has_igst:
            flags.append("Vendor and buyer are in the same state, but IGST is charged (expected CGST + SGST).")
        if vg[:2] != bg[:2] and has_cgst_sgst:
            flags.append("Vendor and buyer are in different states, but CGST/SGST is charged (expected IGST).")

    # --- line items ---
    items = d.line_items
    if not items:
        flags.append("No line items found.")
    for i, li in enumerate(items, start=1):
        if li.quantity is not None and li.unit_price is not None and li.amount is not None:
            expected = li.quantity * li.unit_price
            if not _close(expected, li.amount, max(TOLERANCE, 0.001 * abs(li.amount))):
                flags.append(
                    f"Line {i}: quantity x unit price = {expected:.2f}, but the amount is {li.amount:.2f}."
                )

    amounts = [li.amount for li in items if li.amount is not None]
    if amounts and d.subtotal is not None and not _close(sum(amounts), d.subtotal):
        flags.append(f"Line items add up to {sum(amounts):.2f}, but the subtotal is {d.subtotal:.2f}.")

    # --- taxes and totals ---
    taxes = sum(x or 0.0 for x in (d.cgst, d.sgst, d.igst))
    if d.subtotal is not None and d.grand_total is not None:
        if not _close(d.subtotal + taxes, d.grand_total):
            flags.append(
                f"Subtotal {d.subtotal:.2f} + taxes {taxes:.2f} = {d.subtotal + taxes:.2f}, "
                f"but the grand total is {d.grand_total:.2f}."
            )
    if d.cgst is not None and d.sgst is not None and not _close(d.cgst, d.sgst):
        flags.append(f"CGST ({d.cgst:.2f}) and SGST ({d.sgst:.2f}) should be equal.")

    rates_ok = items and all(li.tax_rate is not None and li.amount is not None for li in items)
    if rates_ok:
        expected_tax = sum(li.amount * li.tax_rate / 100.0 for li in items)  # type: ignore[operator]
        if not _close(expected_tax, taxes, TOLERANCE + 0.01 * len(items)):
            flags.append(
                f"Tax amounts total {taxes:.2f}, but the line tax rates imply about {expected_tax:.2f}."
            )

    return flags
