# Evaluation results

- Model: `gemini-3.8-flash`
- Run on: 2026-12-10 14:03
- Files evaluated: 12
- **Overall field accuracy: 100.0%** (180/180 fields)
- Invoices with every field correct: 12/12
- Invoices with a wrong money value: 0; of those, flagged for review by the validators: 0

## Accuracy by field

| Field | Correct | Accuracy |
| --- | --- | --- |
| invoice_number | 12/12 | 100.0% |
| invoice_date | 12/12 | 100.0% |
| due_date | 12/12 | 100.0% |
| vendor_name | 12/12 | 100.0% |
| vendor_gstin | 12/12 | 100.0% |
| buyer_name | 12/12 | 100.0% |
| buyer_gstin | 12/12 | 100.0% |
| subtotal | 12/12 | 100.0% |
| cgst | 12/12 | 100.0% |
| sgst | 12/12 | 100.0% |
| igst | 12/12 | 100.0% |
| grand_total | 12/12 | 100.0% |
| line_item_count | 12/12 | 100.0% |
| line_item_amounts | 12/12 | 100.0% |
| line_item_hsn_codes | 12/12 | 100.0% |

## Per file

| File | Fields correct | Flagged for review |
| --- | --- | --- |
| invoice_01.pdf | 15/15 | no |
| invoice_02.pdf | 15/15 | no |
| invoice_03.pdf | 15/15 | no |
| invoice_04.pdf | 15/15 | no |
| invoice_05.pdf | 15/15 | no |
| invoice_06.pdf | 15/15 | no |
| invoice_07.pdf | 15/15 | no |
| invoice_08.pdf | 15/15 | no |
| invoice_09.jpg | 15/15 | no |
| invoice_10.jpg | 15/15 | no |
| invoice_11.jpg | 15/15 | no |
| invoice_12.jpg | 15/15 | no |

## Weakest files (look at these first)

- **invoice_01.pdf**: wrong fields: none
- **invoice_02.pdf**: wrong fields: none
- **invoice_03.pdf**: wrong fields: none
