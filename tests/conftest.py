import random

import pytest

from invoice_extractor.samplegen import make_invoice_data
from invoice_extractor.schema import InvoiceData


@pytest.fixture
def truth_and_invoice():
    """A correct invoice (same-state, so CGST+SGST) built from the sample generator."""
    truth, _ = make_invoice_data(random.Random(1), intra_state=True, layout=0)
    return truth, InvoiceData.model_validate({**truth, "is_invoice": True})


@pytest.fixture
def invoice(truth_and_invoice):
    return truth_and_invoice[1]
