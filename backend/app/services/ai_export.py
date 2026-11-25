"""Render AI Writer documents: Markdown -> letterhead HTML/PDF, and Word (.docx)."""

import io
from datetime import date
from typing import Any

from docx import Document as DocxDocument
from docx.shared import Pt, RGBColor
from markdown_it import MarkdownIt
from markdown_it.token import Token

from app.models import Business, Customer
from app.services.formatting import format_date
from app.services.rendering import _env, _write_pdf

# Raw HTML in the Markdown is NOT rendered (html=False): whatever the model or owner types
# stays text, so a document can't inject markup or scripts into the preview or the PDF.
_md = MarkdownIt("commonmark", {"html": False, "linkify": False}).enable("table")

_LONG_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def long_date(d: date) -> str:
    return f"{d.day} {_LONG_MONTHS[d.month - 1]} {d.year}"


def markdown_to_html(md: str) -> str:
    html: str = _md.render(md)
    return html


def render_html(
    business: Business, title: str, content_md: str, customer: Customer | None, today: date
) -> str:
    return _env.get_template("letter.html").render(
        business=business,
        title=title,
        body=markdown_to_html(content_md),
        customer=customer,
        date_label=long_date(today),
        short_date=format_date(today),
        accent=business.brand_color or "#3B6EF6",
    )


def render_pdf(
    business: Business, title: str, content_md: str, customer: Customer | None, today: date
) -> bytes:
    return _write_pdf(render_html(business, title, content_md, customer, today))


# --- Word -----------------------------------------------------------------------------


def _add_inline(paragraph: Any, token: Token) -> None:
    """Add a Markdown inline token's text to a docx paragraph, keeping bold/italic."""
    bold = italic = False
    for child in token.children or []:
        if child.type == "strong_open":
            bold = True
        elif child.type == "strong_close":
            bold = False
        elif child.type == "em_open":
            italic = True
        elif child.type == "em_close":
            italic = False
        elif child.type in ("text", "code_inline"):
            run = paragraph.add_run(child.content)
            run.bold, run.italic = bold, italic
        elif child.type in ("softbreak", "hardbreak"):
            paragraph.add_run().add_break()


def render_docx(
    business: Business, title: str, content_md: str, customer: Customer | None, today: date
) -> bytes:
    doc = DocxDocument()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    accent = business.brand_color or "#3B6EF6"
    rgb = RGBColor.from_string(accent.lstrip("#").upper())
    head = doc.add_paragraph()
    run = head.add_run(business.trading_name or business.name)
    run.bold, run.font.size, run.font.color.rgb = True, Pt(14), rgb
    details = [
        x
        for x in (
            business.address and business.address.replace("\n", ", "),
            business.phone,
            business.email,
            business.vat_registered and business.vat_no and f"VAT no. {business.vat_no}",
        )
        if x
    ]
    if details:
        doc.add_paragraph(" · ".join(str(d) for d in details)).runs[0].font.size = Pt(9)
    doc.add_paragraph(long_date(today))
    if customer:
        p = doc.add_paragraph()
        p.add_run(customer.name).bold = True
        if customer.contact_person:
            p.add_run(f"\nAttn: {customer.contact_person}")
        if customer.address:
            p.add_run("\n" + customer.address)
    if title:
        doc.add_heading(title, level=1)

    tokens = _md.parse(content_md)
    list_style: list[str] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.type == "heading_open":
            level = min(int(t.tag[1]) + 1, 4)
            h = doc.add_heading(level=level)
            _add_inline(h, tokens[i + 1])
            i += 3
            continue
        if t.type == "bullet_list_open":
            list_style.append("List Bullet")
        elif t.type == "ordered_list_open":
            list_style.append("List Number")
        elif t.type in ("bullet_list_close", "ordered_list_close"):
            list_style.pop()
        elif t.type == "paragraph_open":
            style_name = list_style[-1] if list_style else None
            p = doc.add_paragraph(style=style_name) if style_name else doc.add_paragraph()
            _add_inline(p, tokens[i + 1])
            i += 3
            continue
        elif t.type == "table_open":
            rows: list[list[Token]] = []
            j = i
            while tokens[j].type != "table_close":
                if tokens[j].type == "tr_open":
                    rows.append([])
                elif tokens[j].type == "inline":
                    rows[-1].append(tokens[j])
                j += 1
            if rows:
                table = doc.add_table(rows=len(rows), cols=max(len(r) for r in rows))
                table.style = "Table Grid"
                for r, row in enumerate(rows):
                    for c, cell_token in enumerate(row):
                        _add_inline(table.cell(r, c).paragraphs[0], cell_token)
            i = j + 1
            continue
        elif t.type == "hr":
            doc.add_paragraph("―" * 20)
        i += 1

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
