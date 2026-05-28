"""Shared drawing helpers for SACS/TCC PDF templates (video-style)."""
from math import atan2, cos, sin

from reportlab.lib import colors
from reportlab.lib.units import inch

BRAND_BLUE = colors.HexColor("#1e4a7a")
HEADER_GREEN = colors.HexColor("#3a8a4a")
GREEN = colors.HexColor("#2f8b46")
RED = colors.HexColor("#d64545")
BLUE = colors.HexColor("#2f7fbf")
DARK_NAVY = colors.HexColor("#1f3a5f")
LIGHT_BLUE = colors.HexColor("#9ec0d8")
GREY_BOX = colors.HexColor("#5a5a5a")
GREY_LIGHT = colors.HexColor("#eceff4")
GREY_BORDER = colors.HexColor("#7c8590")
WHITE = colors.white
BLACK = colors.HexColor("#222222")


def arrow(c, x1, y1, x2, y2, color, width=2):
    c.setStrokeColor(color)
    c.setFillColor(color)
    c.setLineWidth(width)
    c.line(x1, y1, x2, y2)
    angle = atan2(y2 - y1, x2 - x1)
    size = 9
    c.line(x2, y2, x2 - size * cos(angle - 0.4), y2 - size * sin(angle - 0.4))
    c.line(x2, y2, x2 - size * cos(angle + 0.4), y2 - size * sin(angle + 0.4))


def double_arrow(c, x1, y1, x2, y2, color, width=2):
    arrow(c, x1, y1, x2, y2, color, width)
    arrow(c, x2, y2, x1, y1, color, width)


def block_arrow_horizontal(c, x1, x2, y, color, shaft=10, head=18):
    """Filled horizontal block arrow (PowerPoint style). x1 → x2."""
    direction = 1 if x2 >= x1 else -1
    length = abs(x2 - x1)
    head_len = min(head, length * 0.5)
    shaft_len = length - head_len
    sx = x1
    sy = y - shaft / 2
    p = c.beginPath()
    if direction > 0:
        p.moveTo(sx, sy)
        p.lineTo(sx + shaft_len, sy)
        p.lineTo(sx + shaft_len, sy - (head - shaft) / 2)
        p.lineTo(sx + shaft_len + head_len, y)
        p.lineTo(sx + shaft_len, sy + shaft + (head - shaft) / 2)
        p.lineTo(sx + shaft_len, sy + shaft)
        p.lineTo(sx, sy + shaft)
    else:
        p.moveTo(sx, sy)
        p.lineTo(sx - shaft_len, sy)
        p.lineTo(sx - shaft_len, sy - (head - shaft) / 2)
        p.lineTo(sx - shaft_len - head_len, y)
        p.lineTo(sx - shaft_len, sy + shaft + (head - shaft) / 2)
        p.lineTo(sx - shaft_len, sy + shaft)
        p.lineTo(sx, sy + shaft)
    p.close()
    c.setFillColor(color)
    c.setStrokeColor(color)
    c.drawPath(p, fill=1, stroke=0)


def block_arrow_double_horizontal(c, x1, x2, y, color, shaft=10, head=18):
    """Single double-headed block arrow (one shaft, two arrow heads).

    Drawn as one continuous path so the shaft is visually connected end-to-end.
    """
    left = min(x1, x2)
    right = max(x1, x2)
    length = right - left
    head_len = min(head, length * 0.30)
    sy_b = y - shaft / 2
    sy_t = y + shaft / 2
    head_b = y - head / 2
    head_t = y + head / 2

    p = c.beginPath()
    # Start at the left arrow tip, go around the shape clockwise back to start.
    p.moveTo(left, y)
    p.lineTo(left + head_len, head_t)
    p.lineTo(left + head_len, sy_t)
    p.lineTo(right - head_len, sy_t)
    p.lineTo(right - head_len, head_t)
    p.lineTo(right, y)
    p.lineTo(right - head_len, head_b)
    p.lineTo(right - head_len, sy_b)
    p.lineTo(left + head_len, sy_b)
    p.lineTo(left + head_len, head_b)
    p.close()
    c.setFillColor(color)
    c.setStrokeColor(color)
    c.drawPath(p, fill=1, stroke=0)


def block_arrow_diagonal(c, x1, y1, x2, y2, color, shaft=10, head=18):
    """Filled diagonal block arrow rendered with rotation around (x1,y1)."""
    from math import atan2, degrees, hypot
    length = hypot(x2 - x1, y2 - y1)
    angle = degrees(atan2(y2 - y1, x2 - x1))
    c.saveState()
    c.translate(x1, y1)
    c.rotate(angle)
    block_arrow_horizontal(c, 0, length, 0, color, shaft=shaft, head=head)
    c.restoreState()


def dashed_line(c, x1, y1, x2, y2, color="#bbbbbb"):
    c.setStrokeColor(colors.HexColor(color))
    c.setLineWidth(1)
    c.setDash(5, 4)
    c.line(x1, y1, x2, y2)
    c.setDash()


def money_short(value: float) -> str:
    return f"${value:,.0f}"


def money_full(value: float) -> str:
    return f"${value:,.2f}"


def _fit_font(c, text, font_name, start_size, max_width):
    size = start_size
    while size >= 4:
        c.setFont(font_name, size)
        if c.stringWidth(text, font_name, size) <= max_width:
            return size
        size -= 0.5
    c.setFont(font_name, 4)
    return 4


def _ellipsize(c, text, font_name, size, max_width):
    if c.stringWidth(text, font_name, size) <= max_width:
        return text
    if max_width <= c.stringWidth("…", font_name, size):
        return ""
    s = text
    while s:
        cand = s[:-1].rstrip() + "…"
        if c.stringWidth(cand, font_name, size) <= max_width:
            return cand
        s = s[:-1]
    return ""


def account_bubble(c, x, y, acc, report_date, r=0.5 * inch):
    """Video-style account circle: white fill, gray border, dark text.

    Inner layout (top → bottom):
      ACCT #
      <account_type>
      $balance
      a/o <report_date>
    Optional cash sub-circle as a satellite to the upper-right (no text overlap).
    """
    title = (acc.get("account_type") or acc.get("label") or "Account")[:18]
    balance = float(acc.get("balance") or 0)
    cash = float(acc.get("cash_balance") or 0)
    asof = f"a/o {report_date[:10]}" if report_date else ""

    c.setFillColor(WHITE)
    c.setStrokeColor(GREY_BORDER)
    c.setLineWidth(0.9)
    c.circle(x, y, r, fill=1, stroke=1)

    inner_w = r * 1.55
    c.setFillColor(BLACK)
    c.setFont("Helvetica-Bold", 6.6)
    c.drawCentredString(x, y + r * 0.55, "ACCT #")

    title_size = _fit_font(c, title, "Helvetica-Bold", 7.6, inner_w)
    title = _ellipsize(c, title, "Helvetica-Bold", title_size, inner_w)
    c.drawCentredString(x, y + r * 0.28, title)

    c.setFont("Helvetica-Bold", 9.0)
    c.drawCentredString(x, y - r * 0.05, money_short(balance))

    asof_size = _fit_font(c, asof, "Helvetica", 6.0, inner_w)
    c.drawCentredString(x, y - r * 0.42, asof)

    if cash:
        # Satellite circle outside the upper-right edge; never overlaps inner text
        bx = x + r * 0.85
        by = y + r * 0.6
        br = r * 0.34
        c.setFillColor(WHITE)
        c.setStrokeColor(GREY_BORDER)
        c.circle(bx, by, br, fill=1, stroke=1)
        c.setFillColor(BLACK)
        c.setFont("Helvetica-Bold", 6.0)
        c.drawCentredString(bx, by + 1, money_short(cash))
        c.setFont("Helvetica", 4.8)
        c.drawCentredString(bx, by - 5.5, "Cash")


def client_bubble(c, x, y, r, name, dob, ssn4, age, label_position="below"):
    """Large green client circle with name/age/DOB/SSN inside (video style)."""
    c.setFillColor(HEADER_GREEN)
    c.setStrokeColor(BLACK)
    c.setLineWidth(1.6)
    c.circle(x, y, r, fill=1, stroke=1)

    inner_w = r * 1.7
    c.setFillColor(WHITE)

    name_text = (name or "Client").strip()
    name_size = _fit_font(c, name_text, "Helvetica-Bold", 11.0, inner_w)
    name_text = _ellipsize(c, name_text, "Helvetica-Bold", name_size, inner_w)
    c.drawCentredString(x, y + r * 0.45, name_text)

    c.setFont("Helvetica", 7.6)
    if age is not None:
        c.drawCentredString(x, y + r * 0.18, f"Age {age}")
    if dob:
        c.drawCentredString(x, y - r * 0.10, f"DOB {dob[5:10]}/{dob[2:4]}")
    c.drawCentredString(x, y - r * 0.38, f"SSN ***{ssn4 or '----'}")


def section_label_text(c, cx, y, text, color=HEADER_GREEN, size=10):
    """Text-only section label (no pill) — matches video TCC."""
    c.setFillColor(color)
    c.setFont("Helvetica-Bold", size)
    c.drawCentredString(cx, y, text)


def gray_pill(c, x, y, w, text, font_size=7.5, h=0.26 * inch):
    """Dark-gray rounded label pill — used for totals and 'Retirement Only'."""
    c.setFillColor(GREY_BOX)
    c.roundRect(x, y, w, h, 3, fill=1, stroke=0)
    c.setFillColor(WHITE)
    size = _fit_font(c, text, "Helvetica-Bold", font_size, w - 10)
    c.drawCentredString(x + w / 2, y + h / 2 - size * 0.34, text)


def summary_box(c, x, y, w, text, font_size=7.5):
    gray_pill(c, x, y, w, text, font_size=font_size)


def label_on_line(c, x, y, text, color=BLACK, font_size=8, align="center"):
    c.setFillColor(color)
    c.setFont("Helvetica", font_size)
    if align == "center":
        c.drawCentredString(x, y, text)
    elif align == "right":
        c.drawRightString(x, y, text)
    else:
        c.drawString(x, y, text)


def floor_pill(c, cx, cy, w, h, text, fill):
    """White text pill placed at bottom of a SACS circle (e.g. '$1,000 Floor')."""
    c.setFillColor(fill)
    c.setStrokeColor(fill)
    c.roundRect(cx - w / 2, cy - h / 2, w, h, 3, fill=1, stroke=0)
    c.setFillColor(WHITE)
    size = _fit_font(c, text, "Helvetica-Bold", 8, w - 6)
    c.drawCentredString(cx, cy - size * 0.34, text)


def amount_chip(c, cx, cy, w, h, text, fill=WHITE, text_color=BLACK, size=12):
    c.setFillColor(fill)
    c.roundRect(cx - w / 2, cy - h / 2, w, h, 3, fill=1, stroke=0)
    c.setFillColor(text_color)
    c.setFont("Helvetica-Bold", size)
    c.drawCentredString(cx, cy - size * 0.34, text)
