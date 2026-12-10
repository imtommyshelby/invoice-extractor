"""Generate fake Indian GST invoices (PDFs and phone-photo style JPGs) with exactly known answers.

Because every invoice is built from a Python dict, the correct values are known for certain.
They are saved to eval/ground_truth.json and used to measure accuracy.

All business names, GSTINs and addresses are made up.
"""
import json
import random
import string
from datetime import date, timedelta
from pathlib import Path

import pymupdf  # PyMuPDF: used to turn a PDF page into an image
from PIL import Image, ImageEnhance, ImageFilter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

W, H = A4
MARGIN = 35

STATES = [
    ("27", "Maharashtra"), ("07", "Delhi"), ("29", "Karnataka"), ("33", "Tamil Nadu"),
    ("09", "Uttar Pradesh"), ("24", "Gujarat"), ("36", "Telangana"), ("19", "West Bengal"),
]
VENDORS = [
    "Sharma Office Supplies", "Greenleaf Traders", "Nimbus Tech Solutions", "Kaveri Stationers",
    "BlueOak Logistics", "Patel & Sons Hardware", "Lotus Print House", "Orbit IT Services",
    "Sunrise Packaging Co", "Meridian Electricals", "Anand Cycle Works", "Zenith Catering",
]
BUYERS = [
    "Acme Retail Pvt Ltd", "Horizon Clinics LLP", "Bright Minds Academy", "Urban Nest Interiors",
    "Pixel Forge Studios", "Coastal Foods Pvt Ltd", "Maple Leaf Hotels", "Vertex Auto Parts",
    "Silverline Textiles", "Harbor Light Cafe", "Northwind Traders", "Evergreen Pharma",
]
STREETS = ["MG Road", "Industrial Area Phase 2", "Station Road", "Market Street", "Park Avenue", "Civil Lines"]
ITEMS = [  # (description, HSN/SAC, base price, GST rate %)
    ("A4 copier paper, 500 sheets", "4802", 280, 12),
    ("Ball pen box (50 pcs)", "9608", 320, 12),
    ("Wireless mouse", "8471", 650, 18),
    ("USB-C cable 1m", "8544", 220, 18),
    ("Laptop stand, aluminium", "8473", 1450, 18),
    ("Website maintenance (monthly)", "998314", 8500, 18),
    ("Cloud hosting, 1 year", "998315", 14400, 18),
    ("Packaged drinking water, 20L", "2201", 60, 5),
    ("Cotton uniform shirt", "6205", 540, 5),
    ("LED panel light 18W", "9405", 380, 12),
    ("Courier and freight charges", "996812", 1200, 18),
    ("Printer toner cartridge", "8443", 2850, 18),
    ("Steel office chair", "9401", 3900, 18),
    ("Soft drink crate", "2202", 480, 28),
]
DATE_FORMATS = ["%d/%m/%Y", "%d-%b-%Y", "%d %B %Y", "%d.%m.%Y"]
INVOICE_NO_PATTERNS = ["INV-{y}-{n:04d}", "SI/{y2}-{y3}/{n:04d}", "GST/{n:04d}", "A-{n:05d}"]


# ---------------------------------------------------------------------------------------
# Data generation
# ---------------------------------------------------------------------------------------
def fake_gstin(rng: random.Random, state_code: str) -> str:
    """Build a GSTIN in the valid *format* (the checksum character is random, so it is fake)."""
    letters = string.ascii_uppercase
    return (
        state_code
        + "".join(rng.choice(letters) for _ in range(5))
        + "".join(rng.choice(string.digits) for _ in range(4))
        + rng.choice(letters)
        + rng.choice("123456789" + letters)
        + "Z"
        + rng.choice(string.digits + letters)
    )


def _party(rng: random.Random, name: str, state: tuple[str, str]) -> dict:
    code, state_name = state
    address = f"{rng.randint(1, 250)}, {rng.choice(STREETS)}, {state_name} - {rng.randint(100000, 999999)}"
    return {"name": name, "gstin": fake_gstin(rng, code), "address": address}


def make_invoice_data(rng: random.Random, intra_state: bool, layout: int) -> tuple[dict, dict]:
    """Return (truth, display). `truth` is the correct answer; `display` is only how it is printed."""
    vendor_state = rng.choice(STATES)
    buyer_state = vendor_state if intra_state else rng.choice([s for s in STATES if s != vendor_state])
    vendor = _party(rng, rng.choice(VENDORS), vendor_state)
    buyer = _party(rng, rng.choice(BUYERS), buyer_state)

    inv_date = date(2025, 1, 1) + timedelta(days=rng.randint(0, 600))
    due_date = inv_date + timedelta(days=rng.choice([15, 30, 45])) if rng.random() < 0.7 else None
    y = inv_date.year
    number = INVOICE_NO_PATTERNS[layout % len(INVOICE_NO_PATTERNS)].format(
        y=y, y2=str(y - 1)[2:], y3=str(y)[2:], n=rng.randint(1, 9999)
    )

    lines = []
    for desc, hsn, base, rate in rng.sample(ITEMS, rng.randint(1, 8)):
        is_service = len(hsn) == 6
        qty = rng.randint(1, 12) if is_service else rng.randint(1, 40)
        price = round(base * rng.choice([0.9, 1.0, 1.1, 1.25]), 2)
        lines.append({
            "description": desc, "hsn_sac": hsn, "quantity": float(qty),
            "unit_price": price, "tax_rate": float(rate), "amount": round(qty * price, 2),
        })

    subtotal = round(sum(li["amount"] for li in lines), 2)
    if intra_state:
        cgst = round(sum(round(li["amount"] * li["tax_rate"] / 200, 2) for li in lines), 2)
        sgst, igst = cgst, 0.0
    else:
        cgst = sgst = 0.0
        igst = round(sum(round(li["amount"] * li["tax_rate"] / 100, 2) for li in lines), 2)
    grand_total = round(subtotal + cgst + sgst + igst, 2)

    truth = {
        "invoice_number": number,
        "invoice_date": inv_date.isoformat(),
        "due_date": due_date.isoformat() if due_date else None,
        "currency": "INR",
        "vendor": vendor,
        "buyer": buyer,
        "line_items": lines,
        "subtotal": subtotal, "cgst": cgst, "sgst": sgst, "igst": igst,
        "grand_total": grand_total,
    }
    display = {"date_fmt": rng.choice(DATE_FORMATS), "intra": intra_state}
    return truth, display


# ---------------------------------------------------------------------------------------
# Drawing helpers
# ---------------------------------------------------------------------------------------
def money(x: float) -> str:
    return f"{x:,.2f}"


def fdate(iso: str | None, fmt: str) -> str:
    return date.fromisoformat(iso).strftime(fmt) if iso else "-"


def fit(text: str, font: str, size: float, width: float) -> str:
    while text and stringWidth(text, font, size) > width and len(text) > 1:
        text = text[:-1]
    return text


def put(c, text, x, y, font="Helvetica", size=9, color=colors.black, align="left"):
    c.setFillColor(color)
    c.setFont(font, size)
    {"left": c.drawString, "right": c.drawRightString, "center": c.drawCentredString}[align](x, y, str(text))


def draw_table(c, x, y, cols, rows, *, font, bold, size, row_h, header_bg=None, header_fg=colors.black,
               grid=False, zebra=None, rule=colors.black):
    """cols = [(title, width, align)]. Returns the y position below the table."""
    total_w = sum(w for _, w, _ in cols)

    def cell_x(cx, w, align):
        return {"left": cx + 4, "right": cx + w - 4, "center": cx + w / 2}[align]

    top = y
    if header_bg is not None:
        c.setFillColor(header_bg)
        c.rect(x, top - row_h, total_w, row_h, fill=1, stroke=0)
    cx = x
    for title, w, align in cols:
        put(c, title, cell_x(cx, w, align), top - row_h + (row_h - size) / 2 + 1, bold, size, header_fg, align)
        cx += w
    y = top - row_h
    for i, row in enumerate(rows):
        if zebra is not None and i % 2 == 1:
            c.setFillColor(zebra)
            c.rect(x, y - row_h, total_w, row_h, fill=1, stroke=0)
        cx = x
        for (title, w, align), value in zip(cols, row):
            put(c, fit(str(value), font, size, w - 8), cell_x(cx, w, align),
                y - row_h + (row_h - size) / 2 + 1, font, size, colors.black, align)
            cx += w
        y -= row_h

    c.setStrokeColor(rule)
    c.setLineWidth(0.6)
    if grid:
        c.rect(x, y, total_w, top - y, fill=0, stroke=1)
        c.line(x, top - row_h, x + total_w, top - row_h)
        cx = x
        for _, w, _ in cols[:-1]:
            cx += w
            c.line(cx, top, cx, y)
        for i in range(1, len(rows)):
            c.line(x, top - row_h * (i + 1), x + total_w, top - row_h * (i + 1))
    else:
        c.line(x, top - row_h, x + total_w, top - row_h)
        c.line(x, y, x + total_w, y)
    return y


def tax_rows(t: dict) -> list[tuple[str, float]]:
    rows = [("Sub Total", t["subtotal"])]
    if t["igst"]:
        rows.append(("IGST", t["igst"]))
    else:
        rows += [("CGST", t["cgst"]), ("SGST", t["sgst"])]
    return rows


def item_row(i: int, li: dict) -> dict:
    return {
        "no": i, "desc": li["description"], "hsn": li["hsn_sac"], "qty": f"{li['quantity']:g}",
        "rate": money(li["unit_price"]), "tax": f"{li['tax_rate']:g}%", "amt": money(li["amount"]),
    }


# ---------------------------------------------------------------------------------------
# Four layouts
# ---------------------------------------------------------------------------------------
def layout_classic(c, t, d):
    f, fb = "Helvetica", "Helvetica-Bold"
    put(c, "TAX INVOICE", W / 2, H - 50, fb, 16, align="center")
    c.setLineWidth(0.8)
    c.rect(MARGIN, H - 150, W - 2 * MARGIN, 85)
    v = t["vendor"]
    put(c, v["name"], MARGIN + 8, H - 85, fb, 12)
    put(c, v["address"], MARGIN + 8, H - 100, f, 8.5)
    put(c, f"GSTIN: {v['gstin']}", MARGIN + 8, H - 114, f, 9)
    mx = W - MARGIN - 190
    for k, (label, val) in enumerate([("Invoice No.", t["invoice_number"]),
                                      ("Invoice Date", fdate(t["invoice_date"], d["date_fmt"])),
                                      ("Due Date", fdate(t["due_date"], d["date_fmt"]))]):
        put(c, label, mx, H - 85 - k * 15, fb, 9)
        put(c, val, mx + 70, H - 85 - k * 15, f, 9)
    b = t["buyer"]
    put(c, "Bill To:", MARGIN, H - 175, fb, 10)
    put(c, b["name"], MARGIN, H - 190, fb, 10)
    put(c, b["address"], MARGIN, H - 203, f, 8.5)
    put(c, f"GSTIN: {b['gstin']}", MARGIN, H - 216, f, 9)

    cols = [("S.No", 32, "center"), ("Description", 213, "left"), ("HSN/SAC", 60, "center"),
            ("Qty", 40, "right"), ("Rate", 62, "right"), ("GST %", 40, "right"), ("Amount (Rs.)", 78, "right")]
    rows = []
    for i, li in enumerate(t["line_items"], 1):
        r = item_row(i, li)
        rows.append([r["no"], r["desc"], r["hsn"], r["qty"], r["rate"], r["tax"], r["amt"]])
    y = draw_table(c, MARGIN, H - 240, cols, rows, font=f, bold=fb, size=8.5, row_h=20,
                   header_bg=colors.HexColor("#e8e8e8"), grid=True)
    y -= 22
    for label, val in tax_rows(t):
        put(c, label, W - MARGIN - 110, y, f, 9.5, align="right")
        put(c, money(val), W - MARGIN - 6, y, f, 9.5, align="right")
        y -= 16
    y -= 10
    c.rect(W - MARGIN - 230, y - 6, 230, 22)
    put(c, "Grand Total", W - MARGIN - 110, y, fb, 10.5, align="right")
    put(c, money(t["grand_total"]), W - MARGIN - 6, y, fb, 10.5, align="right")
    put(c, "This is a computer generated invoice and does not require a signature.", MARGIN, 45, f, 7.5)


def layout_modern(c, t, d):
    f, fb = "Helvetica", "Helvetica-Bold"
    teal, grey = colors.HexColor("#0f4c5c"), colors.HexColor("#6b7280")
    c.setFillColor(teal)
    c.rect(0, H - 95, W, 95, fill=1, stroke=0)
    v = t["vendor"]
    put(c, v["name"], MARGIN, H - 55, fb, 20, colors.white)
    put(c, "INVOICE", W - MARGIN, H - 55, fb, 20, colors.white, "right")
    put(c, v["address"], MARGIN, H - 125, f, 8.5, grey)
    put(c, f"GST No: {v['gstin']}", MARGIN, H - 139, f, 9)
    for k, (label, val) in enumerate([("Invoice #", t["invoice_number"]),
                                      ("Issued", fdate(t["invoice_date"], d["date_fmt"])),
                                      ("Payment due", fdate(t["due_date"], d["date_fmt"]))]):
        put(c, label, W - MARGIN - 150, H - 120 - k * 15, f, 9, grey)
        put(c, val, W - MARGIN, H - 120 - k * 15, fb, 9, align="right")
    b = t["buyer"]
    put(c, "BILLED TO", MARGIN, H - 185, fb, 8, grey)
    put(c, b["name"], MARGIN, H - 200, fb, 11)
    put(c, b["address"], MARGIN, H - 213, f, 8.5, grey)
    put(c, f"GST No: {b['gstin']}", MARGIN, H - 226, f, 9)

    cols = [("Description", 225, "left"), ("HSN/SAC", 62, "center"), ("Qty", 40, "right"),
            ("Unit Price", 70, "right"), ("GST", 43, "right"), ("Amount", 85, "right")]
    rows = []
    for li in t["line_items"]:
        r = item_row(0, li)
        rows.append([r["desc"], r["hsn"], r["qty"], r["rate"], r["tax"], r["amt"]])
    y = draw_table(c, MARGIN, H - 255, cols, rows, font=f, bold=fb, size=8.5, row_h=22,
                   header_bg=teal, header_fg=colors.white, zebra=colors.HexColor("#f1f5f9"), rule=teal)
    y -= 24
    box_h = 18 * (len(tax_rows(t)) + 1) + 10
    c.setFillColor(colors.HexColor("#f1f5f9"))
    c.rect(W - MARGIN - 220, y - box_h + 14, 220, box_h, fill=1, stroke=0)
    for label, val in tax_rows(t):
        put(c, label, W - MARGIN - 205, y, f, 9.5, grey)
        put(c, money(val), W - MARGIN - 10, y, f, 9.5, align="right")
        y -= 18
    put(c, "Total Due", W - MARGIN - 205, y, fb, 11, teal)
    put(c, f"Rs. {money(t['grand_total'])}", W - MARGIN - 10, y, fb, 11, teal, "right")
    put(c, "Thank you for your business.", MARGIN, 45, f, 8.5, grey)


def layout_minimal(c, t, d):
    f, fb, fi = "Times-Roman", "Times-Bold", "Times-Italic"
    v, b = t["vendor"], t["buyer"]
    put(c, v["name"], MARGIN + 5, H - 60, fb, 18)
    put(c, "Invoice", W - MARGIN - 5, H - 60, fi, 24, align="right")
    put(c, v["address"], MARGIN + 5, H - 76, f, 9)
    put(c, f"GSTIN/UIN: {v['gstin']}", MARGIN + 5, H - 89, f, 9)
    for k, (label, val) in enumerate([("Number", t["invoice_number"]),
                                      ("Date", fdate(t["invoice_date"], d["date_fmt"])),
                                      ("Due", fdate(t["due_date"], d["date_fmt"]))]):
        put(c, label, W - MARGIN - 135, H - 105 - k * 14, fi, 10)
        put(c, val, W - MARGIN - 5, H - 105 - k * 14, f, 10, align="right")
    put(c, "Billed to", MARGIN + 5, H - 140, fi, 10)
    put(c, b["name"], MARGIN + 5, H - 155, fb, 11)
    put(c, b["address"], MARGIN + 5, H - 168, f, 9)
    put(c, f"GSTIN/UIN: {b['gstin']}", MARGIN + 5, H - 181, f, 9)

    cols = [("Item", 232, "left"), ("SAC/HSN", 60, "center"), ("Qty", 40, "right"),
            ("Price", 65, "right"), ("Tax", 40, "right"), ("Total", 88, "right")]
    rows = []
    for li in t["line_items"]:
        r = item_row(0, li)
        rows.append([r["desc"], r["hsn"], r["qty"], r["rate"], r["tax"], r["amt"]])
    y = draw_table(c, MARGIN, H - 215, cols, rows, font=f, bold=fb, size=10, row_h=21, rule=colors.HexColor("#555555"))
    y -= 22
    for label, val in tax_rows(t):
        put(c, label, W - MARGIN - 110, y, f, 10, align="right")
        put(c, money(val), W - MARGIN - 8, y, f, 10, align="right")
        y -= 15
    c.setStrokeColor(colors.black)
    c.line(W - MARGIN - 200, y + 10, W - MARGIN - 8, y + 10)
    put(c, "Amount payable", W - MARGIN - 110, y - 4, fb, 11, align="right")
    put(c, money(t["grand_total"]), W - MARGIN - 8, y - 4, fb, 11, align="right")


def layout_compact(c, t, d):
    f, fb = "Helvetica", "Helvetica-Bold"
    v, b = t["vendor"], t["buyer"]
    put(c, "TAX INVOICE", MARGIN, H - 45, fb, 13)
    put(c, "ORIGINAL FOR RECIPIENT", W - MARGIN, H - 45, f, 7.5, align="right")
    c.setLineWidth(0.6)
    half = (W - 2 * MARGIN) / 2
    for k, (label, p) in enumerate([("Sold by", v), ("Billed to", b)]):
        x0 = MARGIN + k * half
        c.rect(x0, H - 130, half, 70)
        put(c, label, x0 + 6, H - 72, f, 7, colors.HexColor("#666666"))
        put(c, p["name"], x0 + 6, H - 85, fb, 9)
        put(c, p["address"], x0 + 6, H - 97, f, 7.5)
        put(c, f"GSTIN: {p['gstin']}", x0 + 6, H - 109, f, 8)
    third = (W - 2 * MARGIN) / 3
    for k, (label, val) in enumerate([("Invoice No.", t["invoice_number"]),
                                      ("Invoice Date", fdate(t["invoice_date"], d["date_fmt"])),
                                      ("Due Date", fdate(t["due_date"], d["date_fmt"]))]):
        x0 = MARGIN + k * third
        c.rect(x0, H - 160, third, 30)
        put(c, label, x0 + 6, H - 142, f, 7, colors.HexColor("#666666"))
        put(c, val, x0 + 6, H - 154, fb, 9)

    cols = [("Sr", 26, "center"), ("Description of goods / services", 190, "left"), ("HSN/SAC", 56, "center"),
            ("GST %", 38, "right"), ("Qty", 36, "right"), ("Rate", 70, "right"), ("Amount", 109, "right")]
    rows = []
    for i, li in enumerate(t["line_items"], 1):
        r = item_row(i, li)
        rows.append([r["no"], r["desc"], r["hsn"], r["tax"], r["qty"], r["rate"], r["amt"]])
    y = draw_table(c, MARGIN, H - 185, cols, rows, font=f, bold=fb, size=8, row_h=18,
                   header_bg=colors.HexColor("#dddddd"), grid=True)
    y -= 34
    c.rect(MARGIN, y - 18 * len(tax_rows(t)) - 14, 230, 18 * len(tax_rows(t)) + 32)
    put(c, "Tax summary", MARGIN + 6, y, fb, 8.5)
    for label, val in tax_rows(t):
        y -= 16
        put(c, label, MARGIN + 6, y, f, 8.5)
        put(c, money(val), MARGIN + 224, y, f, 8.5, align="right")
    put(c, "Total", MARGIN + 6, y - 16, fb, 9.5)
    put(c, f"Rs. {money(t['grand_total'])}", MARGIN + 224, y - 16, fb, 9.5, align="right")


LAYOUTS = [layout_classic, layout_modern, layout_minimal, layout_compact]


def render_pdf(path: Path, truth: dict, display: dict, layout: int) -> None:
    c = canvas.Canvas(str(path), pagesize=A4)
    LAYOUTS[layout % len(LAYOUTS)](c, truth, display)
    c.showPage()
    c.save()


# ---------------------------------------------------------------------------------------
# Make a PDF look like a phone photo
# ---------------------------------------------------------------------------------------
def pdf_to_phone_jpg(pdf_path: Path, jpg_path: Path, rng: random.Random) -> None:
    page = pymupdf.open(str(pdf_path))[0]
    pix = page.get_pixmap(dpi=130)
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    angle = rng.choice([-1, 1]) * rng.uniform(1.0, 3.0)
    img = img.rotate(angle, expand=True, fillcolor=(222, 218, 210), resample=Image.BICUBIC)
    img = img.filter(ImageFilter.GaussianBlur(rng.uniform(0.6, 1.1)))
    img = ImageEnhance.Brightness(img).enhance(rng.uniform(0.88, 1.0))
    img = ImageEnhance.Contrast(img).enhance(rng.uniform(0.85, 0.97))
    noise = Image.effect_noise(img.size, 14).convert("RGB")
    img = Image.blend(img, noise, 0.05)
    img.save(jpg_path, "JPEG", quality=68)


# ---------------------------------------------------------------------------------------
# Build the whole sample set
# ---------------------------------------------------------------------------------------
def generate(samples_dir: Path, truth_path: Path, seed: int = 42, n_pdf: int = 8, n_jpg: int = 4) -> dict:
    samples_dir, truth_path = Path(samples_dir), Path(truth_path)
    samples_dir.mkdir(parents=True, exist_ok=True)
    truth_path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    all_truth: dict[str, dict] = {}

    for i in range(1, n_pdf + n_jpg + 1):
        layout = (i - 1) % len(LAYOUTS)
        intra = i % 3 != 0  # a mix of CGST+SGST and IGST invoices
        truth, display = make_invoice_data(rng, intra, layout)
        pdf_path = samples_dir / f"invoice_{i:02d}.pdf"
        render_pdf(pdf_path, truth, display, layout)
        if i <= n_pdf:
            name = pdf_path.name
        else:
            name = f"invoice_{i:02d}.jpg"
            pdf_to_phone_jpg(pdf_path, samples_dir / name, rng)
            pdf_path.unlink()  # keep only the photo-style version
        all_truth[name] = truth

    truth_path.write_text(json.dumps(all_truth, indent=2, ensure_ascii=False))
    return all_truth
