"""SACS PDF — matches the video reference (Page 1: cashflow diagram, Page 2: FICA + Investment)."""
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

from pdf_draw import (
    BLACK,
    BLUE,
    BRAND_BLUE,
    DARK_NAVY,
    GREEN,
    LIGHT_BLUE,
    RED,
    WHITE,
    amount_chip,
    arrow,
    block_arrow_diagonal,
    block_arrow_double_horizontal,
    block_arrow_horizontal,
    double_arrow,
    floor_pill,
    label_on_line,
    money_full,
    money_short,
)


def _inflow_splits(client, inflow):
    c1 = float(client.get("client1_inflow_share") or inflow * 0.53)
    c2 = float(client.get("client2_inflow_share") or inflow - c1)
    return c1, c2


def _money_bag_icon(c, x, y, scale=1.0):
    """Simple green money-bag icon (top-left of page 1)."""
    s = scale
    c.setFillColor(GREEN)
    c.circle(x, y, 14 * s, fill=1, stroke=0)
    c.setFillColor(WHITE)
    c.setFont("Helvetica-Bold", int(16 * s))
    c.drawCentredString(x, y - 6 * s, "$")
    c.setStrokeColor(GREEN)
    c.setLineWidth(2 * s)
    c.line(x - 10 * s, y + 12 * s, x + 10 * s, y + 12 * s)


def _stack_icon(c, x, y, scale=1.0):
    """Simple stacked-cards icon (top-right of page 1)."""
    s = scale
    for i, color in enumerate([colors.HexColor("#444"), colors.HexColor("#777"), colors.HexColor("#aaa")]):
        c.setFillColor(color)
        c.rect(x - 14 * s, y - 8 * s + i * 4 * s, 28 * s, 6 * s, fill=1, stroke=0)


def _piggy_icon(c, x, y, scale=1.0):
    s = scale
    c.setFillColor(colors.HexColor("#f29bb1"))
    c.circle(x, y + 6 * s, 9 * s, fill=1, stroke=0)
    c.circle(x - 6 * s, y, 4 * s, fill=1, stroke=0)
    c.circle(x + 6 * s, y, 4 * s, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#f4b04a"))
    for i in range(3):
        c.rect(x - 7 * s + i * 5 * s, y - 9 * s, 4 * s, 5 * s, fill=1, stroke=0)


def _sacs_circle(c, cx, cy, r, fill, title, amount, floor_text=None):
    """Solid SACS bubble: title at top, white amount chip, optional floor pill at bottom."""
    c.setFillColor(fill)
    c.setStrokeColor(BLACK)
    c.setLineWidth(1.4)
    c.circle(cx, cy, r, fill=1, stroke=1)

    c.setFillColor(WHITE)
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(cx, cy + r * 0.40, title)

    chip_w = r * 1.35
    chip_h = 0.30 * inch
    amount_chip(c, cx, cy - 0.02 * inch, chip_w, chip_h, money_short(amount), size=14)

    if floor_text:
        # Place pill INSIDE the circle near the bottom; width derived from
        # the chord at that vertical offset so the pill never breaches the
        # circle boundary on left/right or bottom.
        pill_h = 0.20 * inch
        pill_y = cy - r * 0.65
        # chord width at vertical distance |pill_y - cy| from the center
        d = abs(pill_y - cy)
        chord_w = 2 * (max(0.0, r * r - d * d)) ** 0.5
        pill_w = min(r * 1.40, chord_w - 6)
        floor_pill(c, cx, pill_y, pill_w, pill_h, floor_text, fill)


def generate_sacs_pdf(client: dict, sacs: dict, report_date: str) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    w, h = letter

    inflow = sacs["inflow"]
    outflow = sacs["outflow"]
    excess = sacs["excess"]
    target = sacs["target"]
    investment = sacs["schwab_brokerage_balance"]
    private_reserve = sacs["private_reserve_balance"]
    c1_share, c2_share = _inflow_splits(client, inflow)
    c1_name = client.get("client1_name") or "Client 1"
    c2_name = client.get("client2_name") or ""
    display = client.get("display_name", "Client")

    # ---------- PAGE 1 ----------
    _money_bag_icon(c, 0.65 * inch, h - 0.7 * inch, 1.0)
    _stack_icon(c, w - 0.85 * inch, h - 0.65 * inch, 1.1)

    c.setFillColor(BLACK)
    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(w / 2, h - 0.55 * inch, "Simple Automated Cashflow System (SACS)")
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(w / 2, h - 0.78 * inch, display)

    c.setFont("Helvetica", 9)
    c.drawString(0.5 * inch, h - 1.05 * inch, f"${c1_share:,.0f} - {c1_name[:16]}")
    if c2_name:
        c.drawString(0.5 * inch, h - 1.20 * inch, f"${c2_share:,.0f} - {c2_name[:16]}")

    c.setFont("Helvetica", 8)
    c.drawRightString(w - 0.5 * inch, h - 1.05 * inch, "X = Monthly")
    c.drawRightString(w - 0.5 * inch, h - 1.18 * inch, "Expenses")

    cy_top = h - 2.55 * inch
    cx_in = 2.05 * inch
    cx_out = w - 2.05 * inch
    r_top = 1.0 * inch

    # Big green arrow from money-bag (top-left) entering INFLOW circle
    block_arrow_diagonal(c, 0.95 * inch, h - 1.20 * inch,
                         cx_in - r_top - 8, cy_top + r_top * 0.30,
                         GREEN, shaft=14, head=26)
    # Red arrow from "X = Monthly Expenses" (top-right) into OUTFLOW circle
    block_arrow_diagonal(c, w - 0.95 * inch, h - 1.20 * inch,
                         cx_out + r_top + 8, cy_top + r_top * 0.30,
                         RED, shaft=10, head=22)

    _sacs_circle(c, cx_in, cy_top, r_top, GREEN, "INFLOW", inflow, floor_text="$1,000 Floor")
    _sacs_circle(c, cx_out, cy_top, r_top, RED, "OUTFLOW", outflow, floor_text="$1,000 Floor")

    # Red horizontal block arrow INFLOW → OUTFLOW (centered between circles)
    block_arrow_horizontal(c, cx_in + r_top + 8, cx_out - r_top - 8, cy_top,
                           RED, shaft=14, head=28)
    c.setFillColor(RED)
    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(w / 2, cy_top + 0.42 * inch, f"X = {money_short(outflow)}/month*")
    c.setFillColor(BLACK)
    c.setFont("Helvetica", 8)
    c.drawCentredString(w / 2, cy_top + 0.26 * inch, "Automated transfer on the 28th")

    cy_pr = 1.85 * inch
    r_pr = 1.0 * inch
    c.setFillColor(BLUE)
    c.setStrokeColor(BLACK)
    c.setLineWidth(1.4)
    c.circle(w / 2, cy_pr, r_pr, fill=1, stroke=1)
    c.setFillColor(WHITE)
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(w / 2, cy_pr + r_pr * 0.42, "PRIVATE")
    c.drawCentredString(w / 2, cy_pr + r_pr * 0.18, "RESERVE")
    _piggy_icon(c, w / 2, cy_pr - r_pr * 0.30, 1.6)

    # Green block arrow from INFLOW (bottom edge) → PRIVATE RESERVE (top edge)
    arrow_x1 = cx_in
    arrow_y1 = cy_top - r_top - 4
    arrow_x2 = w / 2 - r_pr * 0.45
    arrow_y2 = cy_pr + r_pr + 4
    block_arrow_diagonal(c, arrow_x1, arrow_y1, arrow_x2, arrow_y2,
                         GREEN, shaft=12, head=24)

    # Label kept on the LEFT side of the arrow path with white backing so the
    # arrow never covers the value.
    label_text = f"{money_short(excess)}/mo*"
    c.setFont("Helvetica-Bold", 11)
    tw = c.stringWidth(label_text, "Helvetica-Bold", 11)
    label_x = arrow_x1 - tw - 0.55 * inch
    label_y = (arrow_y1 + arrow_y2) / 2
    c.setFillColor(WHITE)
    c.rect(label_x - 4, label_y - 3, tw + 8, 16, fill=1, stroke=0)
    c.setFillColor(GREEN)
    c.drawString(label_x, label_y, label_text)

    c.setFillColor(BLACK)
    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(w / 2, cy_pr - r_pr - 0.22 * inch, "MONTHLY CASHFLOW")

    c.setFillColor(colors.grey)
    c.setFont("Helvetica-Oblique", 7)
    c.drawString(0.5 * inch, 0.35 * inch, f"* Agreed monthly cashflow automation amounts.   Date: {report_date}")

    c.showPage()

    # ---------- PAGE 2 ----------
    c.setFillColor(BLACK)
    c.setFont("Helvetica-Bold", 16)
    c.drawCentredString(w / 2, h - 0.7 * inch, "Simple Automated Cashflow System (SACS)")

    cy = h / 2 + 0.4 * inch
    cx_l = 2.6 * inch
    cx_r = w - 2.6 * inch
    r2 = 1.25 * inch

    # FICA Account (light blue)
    c.setFillColor(LIGHT_BLUE)
    c.setStrokeColor(BLACK)
    c.setLineWidth(1.4)
    c.circle(cx_l, cy, r2, fill=1, stroke=1)
    c.setFillColor(WHITE)
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(cx_l, cy + r2 * 0.35, "FICA")
    c.drawCentredString(cx_l, cy + r2 * 0.10, "ACCOUNT")
    amount_chip(c, cx_l, cy - r2 * 0.18, r2 * 1.15, 0.32 * inch, money_short(target), fill=WHITE, text_color=BLACK, size=14)
    c.setFillColor(BLACK)
    c.setFont("Helvetica", 9)
    c.drawCentredString(cx_l, cy - r2 - 0.25 * inch, "6X Monthly Expenses + Deductibles")

    # Investment Account (dark navy)
    c.setFillColor(DARK_NAVY)
    c.setStrokeColor(BLACK)
    c.circle(cx_r, cy, r2, fill=1, stroke=1)
    c.setFillColor(WHITE)
    c.setFont("Helvetica-Bold", 14)
    c.drawCentredString(cx_r, cy + r2 * 0.35, "INVESTMENT")
    c.drawCentredString(cx_r, cy + r2 * 0.10, "ACCOUNT")
    amount_chip(c, cx_r, cy - r2 * 0.18, r2 * 1.15, 0.32 * inch, money_short(investment) + "+", fill=WHITE, text_color=BLACK, size=14)
    c.setFillColor(BLACK)
    c.setFont("Helvetica", 9)
    c.drawCentredString(cx_r, cy - r2 - 0.25 * inch, "Remainder")

    block_arrow_double_horizontal(c, cx_l + r2 + 8, cx_r - r2 - 8, cy, BLUE, shaft=12, head=24)

    # Detail rows below
    y = cy - r2 - 1.0 * inch
    for label, val in [
        ("Private Reserve Balance (Pinnacle)", private_reserve),
        ("Schwab Brokerage Balance", investment),
        ("Schwab Cash Balance", sacs["schwab_cash_balance"]),
        ("Monthly Inflow", inflow),
        ("Monthly Outflow", outflow),
        ("Monthly Excess", excess),
        ("Target (6× expenses + deductibles)", target),
    ]:
        c.setFillColor(colors.HexColor("#f1f4f8"))
        c.rect(0.7 * inch, y - 0.04 * inch, w - 1.4 * inch, 0.26 * inch, fill=1, stroke=0)
        c.setFillColor(BLACK)
        c.setFont("Helvetica", 9.5)
        c.drawString(0.85 * inch, y, label)
        c.setFont("Helvetica-Bold", 9.5)
        c.drawRightString(w - 0.85 * inch, y, money_full(val))
        y -= 0.32 * inch

    c.setFillColor(colors.grey)
    c.setFont("Helvetica-Oblique", 7)
    c.drawString(0.5 * inch, 0.35 * inch, f"{display}   ·   Date: {report_date}")

    c.save()
    return buf.getvalue()
