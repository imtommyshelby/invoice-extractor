import random

from invoice_extractor.samplegen import make_invoice_data
from invoice_extractor.schema import InvoiceData
from invoice_extractor.validators import validate_invoice


def test_a_correct_invoice_has_no_warnings(invoice):
    assert validate_invoice(invoice) == []


def test_correct_inter_state_invoice_has_no_warnings():
    truth, _ = make_invoice_data(random.Random(5), intra_state=False, layout=1)
    assert validate_invoice(InvoiceData.model_validate({**truth, "is_invoice": True})) == []


def test_wrong_grand_total_is_flagged(invoice):
    invoice.grand_total += 500
    assert any("grand total" in f for f in validate_invoice(invoice))


def test_line_items_not_adding_up_to_subtotal_is_flagged(invoice):
    invoice.subtotal += 100
    flags = validate_invoice(invoice)
    assert any("Line items add up" in f for f in flags)


def test_bad_gstin_format_is_flagged(invoice):
    invoice.vendor.gstin = "NOT-A-GSTIN"
    assert any("Vendor GSTIN" in f and "valid format" in f for f in validate_invoice(invoice))


def test_missing_vendor_gstin_is_flagged(invoice):
    invoice.vendor.gstin = None
    assert "Vendor GSTIN not found." in validate_invoice(invoice)


def test_igst_charged_inside_same_state_is_flagged(invoice):
    invoice.igst = 100.0
    assert any("same state" in f for f in validate_invoice(invoice))


def test_cgst_charged_between_different_states_is_flagged(invoice):
    # change the buyer's state code so the two GSTINs are from different states
    other = "29" if invoice.vendor.gstin[:2] != "29" else "27"
    invoice.buyer.gstin = other + invoice.buyer.gstin[2:]
    assert any("different states" in f for f in validate_invoice(invoice))


def test_line_quantity_times_price_mismatch_is_flagged(invoice):
    invoice.line_items[0].amount *= 2
    assert any("Line 1" in f for f in validate_invoice(invoice))


def test_cgst_and_sgst_should_match(invoice):
    invoice.sgst += 25
    assert any("should be equal" in f for f in validate_invoice(invoice))


def test_due_date_before_invoice_date_is_flagged(invoice):
    invoice.due_date = "2000-01-01"
    assert any("earlier than" in f for f in validate_invoice(invoice))


def test_invalid_date_is_flagged(invoice):
    invoice.invoice_date = "13/06/2025"
    assert any("not a valid YYYY-MM-DD" in f for f in validate_invoice(invoice))


def test_tax_rates_not_matching_tax_amounts_is_flagged(invoice):
    for li in invoice.line_items:
        li.tax_rate = 28.0
    assert any("line tax rates imply" in f for f in validate_invoice(invoice))


def test_small_rounding_differences_are_allowed(invoice):
    invoice.grand_total += 0.4
    assert validate_invoice(invoice) == []
