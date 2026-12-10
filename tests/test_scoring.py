from invoice_extractor.scoring import score_invoice


def test_perfect_extraction_scores_all_correct(truth_and_invoice):
    truth, invoice = truth_and_invoice
    assert all(score_invoice(invoice, truth).values())


def test_wrong_invoice_number_only_fails_that_field(truth_and_invoice):
    truth, invoice = truth_and_invoice
    invoice.invoice_number = "WRONG"
    scores = score_invoice(invoice, truth)
    assert scores["invoice_number"] is False
    assert sum(not v for v in scores.values()) == 1


def test_small_money_difference_is_still_correct(truth_and_invoice):
    truth, invoice = truth_and_invoice
    invoice.grand_total += 0.5
    assert score_invoice(invoice, truth)["grand_total"] is True


def test_null_and_zero_tax_count_as_equal(truth_and_invoice):
    truth, invoice = truth_and_invoice
    invoice.igst = None  # truth says 0.0
    assert score_invoice(invoice, truth)["igst"] is True


def test_missing_line_item_fails_count_and_amounts(truth_and_invoice):
    truth, invoice = truth_and_invoice
    invoice.line_items = invoice.line_items[:-1] if len(invoice.line_items) > 1 else []
    scores = score_invoice(invoice, truth)
    assert scores["line_item_count"] is False
    assert scores["line_item_amounts"] is False


def test_names_ignore_case_and_extra_spaces(truth_and_invoice):
    truth, invoice = truth_and_invoice
    invoice.vendor.name = "  " + invoice.vendor.name.upper() + "  "
    assert score_invoice(invoice, truth)["vendor_name"] is True
