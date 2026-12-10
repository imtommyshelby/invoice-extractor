"""The shape of the data we ask the AI to return.

Every field is required but can be null (Optional), so the model must always
answer for every field and say null when something is not on the invoice.
"""
from typing import Optional

from pydantic import BaseModel, Field


class Party(BaseModel):
    name: Optional[str] = Field(description="Business or person name exactly as printed. null if absent.")
    gstin: Optional[str] = Field(
        description="15-character GSTIN, uppercase, no spaces. null if not printed."
    )
    address: Optional[str] = Field(description="Full address on one line. null if absent.")


class LineItem(BaseModel):
    description: Optional[str] = Field(description="Item or service description as printed.")
    hsn_sac: Optional[str] = Field(description="HSN or SAC code as a string. null if not printed.")
    quantity: Optional[float] = Field(description="Quantity as a number. null if not printed.")
    unit_price: Optional[float] = Field(description="Price per unit as a number, no currency symbol.")
    tax_rate: Optional[float] = Field(description="GST rate for this line as a percentage, e.g. 18. null if absent.")
    amount: Optional[float] = Field(description="The line amount exactly as printed in the amount column.")


class InvoiceData(BaseModel):
    is_invoice: bool = Field(
        description="True only if this document is an invoice, bill or tax invoice. False for anything else."
    )
    invoice_number: Optional[str] = Field(description="Invoice number exactly as printed.")
    invoice_date: Optional[str] = Field(description="Invoice date converted to YYYY-MM-DD. null if absent.")
    due_date: Optional[str] = Field(description="Payment due date converted to YYYY-MM-DD. null if absent.")
    currency: Optional[str] = Field(description="ISO currency code such as INR. null if unclear.")
    vendor: Party = Field(description="The seller / supplier who issued the invoice.")
    buyer: Party = Field(description="The customer being billed.")
    line_items: list[LineItem] = Field(description="One entry per line item. Empty list if none are visible.")
    subtotal: Optional[float] = Field(description="Total value of items before taxes, as printed.")
    cgst: Optional[float] = Field(description="CGST tax AMOUNT in currency (not the percentage). null if absent.")
    sgst: Optional[float] = Field(description="SGST tax AMOUNT in currency (not the percentage). null if absent.")
    igst: Optional[float] = Field(description="IGST tax AMOUNT in currency (not the percentage). null if absent.")
    grand_total: Optional[float] = Field(description="Final total payable, as printed.")


class ExtractionResult(BaseModel):
    """What the app returns: the extracted data plus our own sanity-check warnings."""

    data: InvoiceData
    needs_review: list[str] = []
    from_cache: bool = False
