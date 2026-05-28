"""TCC PDF — matches the video reference layout."""
from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

from database import age_from_dob
from pdf_draw import (
    BLACK,
    GREY_BORDER,
    GREY_LIGHT,
    HEADER_GREEN,
    WHITE,
    account_bubble,
    client_bubble,
    gray_pill,
    money_full,
    money_short,
    section_label_text,
)

PAGE = landscape(letter)


def _liability_box(c, x, y_bottom, w, items, total, report_date):
    """Auto-sized liability box. Returns its rendered height."""
    pad_top = 14
    title_h = 14
    sub_h = 12
    line_h = 11
    pad_bottom = 10
    h = pad_top + title_h + sub_h + len(items) * line_h + pad_bottom

    c.setFillColor(GREY_LIGHT)
    c.setStrokeColor(GREY_BORDER)
    c.setLineWidth(0.6)
    c.roundRect(x, y_bottom, w, h, 5, fill=1, stroke=1)

    c.setFillColor(BLACK)
    ty = y_bottom + h - pad_top
    c.setFont("Helvetica-Bold", 9)
    c.drawString(x + 8, ty, "Liabilities:")
    c.drawRightString(x + w - 8, ty, money_full(total))
    ty -= title_h
    c.setFont("Helvetica", 7)
    c.drawRightString(x + w - 8, ty, f"a/o {report_date}")
    ty -= sub_h
    for acc in items:
        rate = f" @{acc['interest_rate']:.1f}%" if acc.get("interest_rate") else ""
        c.setFont("Helvetica", 7.5)
        c.drawString(x + 8, ty, (acc.get("label") or "")[:14])
        c.drawRightString(x + w - 8, ty, f"{money_short(acc['balance'])}{rate}")
        ty -= line_h
    return h


def _grid_positions(x_center, y_top, n_items, r, cols=2, col_gap=0.28 * inch, row_gap=0.28 * inch):
    """Return (positions, rows) for a centered N-item grid (2 cols by default)."""
    if n_items <= 0:
        return [], 0
    rows = (n_items + cols - 1) // cols
    total_w = cols * (2 * r) + (cols - 1) * col_gap
    x_start = x_center - total_w / 2 + r
    positions = []
    for i in range(n_items):
        col = i % cols
        row = i // cols
        cx = x_start + col * (2 * r + col_gap)
        cy = y_top - r - row * (2 * r + row_gap)
        positions.append((cx, cy))
    return positions, rows


def generate_tcc_pdf(client: dict, tcc: dict, report_date: str) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=PAGE)
    w, h = PAGE

    mid_x = w / 2
    margin = 0.45 * inch

    # ---------- Header ----------
    c.setFillColor(BLACK)
    c.setFont("Helvetica-Bold", 9)
    c.drawString(margin, h - 0.45 * inch, "NAME:")
    c.setFont("Helvetica", 9)
    c.drawString(margin + 36, h - 0.45 * inch, client.get("display_name", ""))
    c.setFont("Helvetica-Bold", 9)
    c.drawString(margin, h - 0.62 * inch, "DATE:")
    c.setFont("Helvetica", 9)
    c.drawString(margin + 36, h - 0.62 * inch, report_date)

    # GRAND TOTAL pill (top center)
    gt_w = 1.9 * inch
    gray_pill(
        c,
        mid_x - gt_w / 2,
        h - 0.6 * inch,
        gt_w,
        f"GRAND TOTAL  {money_full(tcc['grand_total'])}",
        font_size=8,
    )

    # ---------- Partition accounts ----------
    c1_ret, c2_ret, c1_nr, c2_nr, joint_nr = [], [], [], [], []
    for acc in tcc["accounts"]:
        if acc["category"] == "retirement":
            (c1_ret if acc["owner"] == "client1" else c2_ret).append(acc)
        elif acc["category"] == "non_retirement":
            if acc["owner"] == "client2":
                c2_nr.append(acc)
            elif acc["owner"] == "client1":
                c1_nr.append(acc)
            else:
                joint_nr.append(acc)
    liabilities = tcc.get("liability_items") or []

    age1 = age_from_dob(client.get("client1_dob"))
    age2 = age_from_dob(client.get("client2_dob"))

    # ---------- Client bubbles + retirement-only pills (row under header) ----------
    y_client = h - 1.45 * inch
    r_client = 0.65 * inch
    x_c1 = mid_x - 1.65 * inch
    x_c2 = mid_x + 1.65 * inch

    client_bubble(c, x_c1, y_client, r_client, client.get("client1_name"), client.get("client1_dob"), client.get("client1_ssn_last4"), age1)
    if client.get("client2_name"):
        client_bubble(c, x_c2, y_client, r_client, client.get("client2_name"), client.get("client2_dob"), client.get("client2_ssn_last4"), age2)

    pill_w = 1.55 * inch
    gray_pill(
        c,
        margin,
        y_client - 0.07 * inch,
        pill_w,
        f"Client 1 Retirement Only  {money_full(tcc['client1_retirement_total'])}",
        font_size=7,
    )
    gray_pill(
        c,
        w - margin - pill_w,
        y_client - 0.07 * inch,
        pill_w,
        f"Client 2 Retirement Only  {money_full(tcc['client2_retirement_total'])}",
        font_size=7,
    )

    # ---------- Retirement section ----------
    r_acct = 0.5 * inch
    y_ret_top = h - 2.0 * inch  # top edge of first account row
    x_left_center = margin + pill_w / 2 + 0.05 * inch
    x_right_center = w - margin - pill_w / 2 - 0.05 * inch

    pos1, rows1 = _grid_positions(x_left_center, y_ret_top, len(c1_ret), r_acct)
    pos2, rows2 = _grid_positions(x_right_center, y_ret_top, len(c2_ret), r_acct)
    for (cx, cy), acc in zip(pos1, c1_ret):
        account_bubble(c, cx, cy, acc, report_date, r=r_acct)
    for (cx, cy), acc in zip(pos2, c2_ret):
        account_bubble(c, cx, cy, acc, report_date, r=r_acct)

    rows_ret = max(rows1, rows2, 1)
    y_after_ret = y_ret_top - rows_ret * (2 * r_acct) - (rows_ret - 1) * 0.28 * inch
    section_label_text(c, x_left_center, y_after_ret - 0.18 * inch, "RETIREMENT")
    section_label_text(c, x_right_center, y_after_ret - 0.18 * inch, "RETIREMENT")

    # ---------- Family Trust (large center circle) ----------
    cy_trust = h / 2 - 0.05 * inch
    r_trust = 0.95 * inch
    c1_trust_name = (client.get("client1_name") or "Client 1")[:14]
    c2_trust_name = (client.get("client2_name") or "")[:14]
    c.setFillColor(WHITE)
    c.setStrokeColor(GREY_BORDER)
    c.setLineWidth(1.0)
    c.circle(mid_x, cy_trust, r_trust, fill=1, stroke=1)
    c.setFillColor(BLACK)
    c.setFont("Helvetica-Bold", 9)
    if c2_trust_name:
        c.drawCentredString(mid_x, cy_trust + r_trust * 0.32, c1_trust_name)
        c.drawCentredString(mid_x, cy_trust + r_trust * 0.16, "and")
        c.drawCentredString(mid_x, cy_trust, c2_trust_name)
    else:
        c.drawCentredString(mid_x, cy_trust + r_trust * 0.18, c1_trust_name)
    c.setFont("Helvetica-Bold", 9)
    c.drawCentredString(mid_x, cy_trust - r_trust * 0.18, "Family Trust")
    c.setFont("Helvetica-Bold", 11)
    c.drawCentredString(mid_x, cy_trust - r_trust * 0.42, money_short(tcc["trust_value"]))
    c.setFont("Helvetica", 6)
    c.drawCentredString(mid_x, cy_trust - r_trust * 0.62, f"a/o {report_date[:10]}")

    addr = (client.get("trust_address") or "")[:40]
    if addr:
        c.setFont("Helvetica", 7)
        c.drawCentredString(mid_x, cy_trust - r_trust - 0.14 * inch, addr)

    # ---------- Non-retirement section ----------
    y_nr_top = cy_trust - r_trust - 0.45 * inch
    left_nr = c1_nr + joint_nr
    posL, rowsL = _grid_positions(x_left_center, y_nr_top, len(left_nr), r_acct)
    posR, rowsR = _grid_positions(x_right_center, y_nr_top, len(c2_nr), r_acct)
    for (cx, cy), acc in zip(posL, left_nr):
        account_bubble(c, cx, cy, acc, report_date, r=r_acct)
    for (cx, cy), acc in zip(posR, c2_nr):
        account_bubble(c, cx, cy, acc, report_date, r=r_acct)
    section_label_text(c, x_left_center, y_nr_top + 0.14 * inch, "NON RETIREMENT")
    section_label_text(c, x_right_center, y_nr_top + 0.14 * inch, "NON RETIREMENT")

    # ---------- Bottom: NR total pill (lowest), liabilities box above it ----------
    nr_total_w = 2.5 * inch
    nr_total_h = 0.28 * inch
    nr_pill_y = 0.55 * inch
    gray_pill(
        c,
        mid_x - nr_total_w / 2,
        nr_pill_y,
        nr_total_w,
        f"NON RETIREMENT TOTAL  {money_full(tcc['non_retirement_total'])}",
        font_size=8,
        h=nr_total_h,
    )

    # Liabilities box just above NR pill, with breathing room
    box_w = 2.5 * inch
    box_y_bottom = nr_pill_y + nr_total_h + 0.1 * inch
    _liability_box(
        c, mid_x - box_w / 2, box_y_bottom, box_w, liabilities, tcc["liabilities_total"], report_date
    )

    c.setFillColor(colors.HexColor("#c0392b"))
    c.setFont("Helvetica-Oblique", 7)
    c.drawRightString(w - margin, 0.32 * inch, "* Indicates we do not have up to date information.")

    c.save()
    return buf.getvalue()
