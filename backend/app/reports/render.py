"""Two presentations of the same snapshot. No generated prose or remote assets."""

import io
import re
from html import escape
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

from app.reports.builder import public_url
from app.schemas.report import ReportData

DISCLAIMER = "Stored research and recommendations, not measured campaign results. Recheck dated commercial terms before use."
_FONT_LOCK = Lock()


def citations(data, section, item):
    seen = set()
    for source in item.sources:
        identity = (source.url, source.label, source.quote if data.options.detail == "full" or section.key == "research" else "")
        if identity not in seen:
            seen.add(identity)
            yield source


def markdown(data: ReportData) -> bytes:
    def plain(text):
        # Stored prose must not manufacture Markdown headings or remote images.
        return re.sub(r"([\\`*_{}\[\]<>#!|])", r"\\\1", text)

    lines = [f"# Commercial report - {plain(data.brand_name)}", "",
             f"Exported {data.generated_at.strftime('%Y-%m-%d %H:%M UTC')} · {data.options.detail.capitalize()}",
             "", f"Audience: {plain(data.options.audience or 'All available audiences')}", "", DISCLAIMER]
    for section in data.sections:
        lines += ["", f"## {section.title}", "", plain(section.basis)]
        for item in section.items:
            if item.title:
                lines += ["", f"### {plain(item.title)}"]
            if item.status:
                lines += ["", f"*{plain(item.status)}*"]
            lines += ["", plain(item.text)]
            for source in citations(data, section, item):
                if source.quote and (data.options.detail == "full" or section.key == "research"):
                    lines += ["", *[f"> {plain(line)}" for line in source.quote.splitlines()]]
                lines += ["", f"Source: {plain(source.label)}" + (f" - <{public_url(source.url)}>" if public_url(source.url) else "")]
        if section.notes:
            lines += ["", "### Reading notes", "", *[f"- {plain(note)}" for note in section.notes]]
    return ("\n".join(lines).rstrip() + "\n").encode("utf-8")


def pdf(data: ReportData) -> bytes:
    # Heavy renderer imports belong to export requests, not every API cold start.
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer

    font_dir = Path(__file__).parent / "fonts"
    # DejaVu 2.37 is bundled with its license. Unlike Vera, it also covers
    # stars and common symbols found in captured reviews and proof quotes.
    with _FONT_LOCK:
        for name, file in (("ReportSans", "DejaVuSans.ttf"), ("ReportSansBold", "DejaVuSans-Bold.ttf")):
            if name not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont(name, str(font_dir / file)))
    ink, muted, accent = colors.HexColor("#17233b"), colors.HexColor("#59677c"), colors.HexColor("#6941c6")
    base = {"fontName": "ReportSans", "fontSize": 9.5, "leading": 14.5, "textColor": ink,
                "spaceAfter": 8, "splitLongWords": True, "alignment": TA_LEFT}
    styles = {"body": ParagraphStyle("body", **base)}
    for name, updates in {
        "hero": {"fontName": "ReportSansBold", "fontSize": 26, "leading": 32, "spaceAfter": 12},
        "section": {"fontName": "ReportSansBold", "fontSize": 17, "leading": 23, "spaceBefore": 20,
                        "spaceAfter": 9, "textColor": accent, "keepWithNext": True},
        "item": {"fontName": "ReportSansBold", "fontSize": 11, "leading": 16, "spaceBefore": 10,
                     "spaceAfter": 5, "keepWithNext": True},
        "meta": {"fontSize": 8, "leading": 12, "textColor": muted, "spaceAfter": 7},
        "status": {"fontSize": 8, "leading": 12, "textColor": muted, "spaceAfter": 7, "keepWithNext": True},
        "quote": {"fontSize": 8.5, "leading": 13, "leftIndent": 12, "textColor": muted, "spaceAfter": 5, "keepWithNext": True},
        "note": {"fontSize": 8.5, "leading": 13, "textColor": muted, "spaceAfter": 5},
    }.items():
        styles[name] = ParagraphStyle(name, **(base | updates))

    def text(value):
        # Smart punctuation is preserved; non-breaking hyphens are normalised for wrapping.
        return escape(value.replace("\u2011", "-")).replace("\n", "<br/>")

    def paragraph(value, style="body"):
        return Paragraph(text(value), styles[style])

    stream = io.BytesIO()
    document = SimpleDocTemplate(stream, pagesize=A4, rightMargin=43, leftMargin=43,
        topMargin=51, bottomMargin=49, title=f"Commercial report - {data.brand_name}",
        author="MarketingOS", pageCompression=1, invariant=True, lang="en")

    def page(canvas, doc):
        if doc.page > 60:
            raise ValueError("This report exceeds 60 pages. Choose fewer sections or a summary.")
        canvas.saveState()
        width, height = A4
        canvas.setStrokeColor(accent)
        canvas.setLineWidth(2)
        canvas.line(43, height - 31, width - 43, height - 31)
        canvas.setFillColor(muted)
        canvas.setFont("ReportSans", 7.5)
        canvas.drawString(43, 26, "MARKETINGOS  /  COMMERCIAL RESEARCH")
        canvas.drawRightString(width - 43, 26, f"{doc.page}")
        canvas.restoreState()

    story = [Spacer(1, 10), paragraph("MARKETINGOS / COMMERCIAL REPORT", "meta"),
             paragraph(data.brand_name, "hero"),
             paragraph(f"{data.options.detail.capitalize()} report · Exported {data.generated_at.strftime('%d %b %Y, %H:%M UTC')}", "meta"),
             paragraph(f"Audience: {data.options.audience or 'All available audiences'}", "meta"),
             paragraph(DISCLAIMER, "note"), Spacer(1, 5),
             HRFlowable(width="100%", thickness=0.5, color=colors.HexColor("#dde3ed")),
             paragraph("In this report: " + " / ".join(s.title for s in data.sections), "meta")]
    for section in data.sections:
        story += [paragraph(section.title, "section"), paragraph(section.basis, "status")]
        for item in section.items:
            if item.title:
                story.append(paragraph(item.title, "item"))
            if item.status:
                story.append(paragraph(item.status, "status"))
            story.append(paragraph(item.text))
            for source in citations(data, section, item):
                if source.quote and (data.options.detail == "full" or section.key == "research"):
                    story.append(paragraph('"' + source.quote + '"', "quote"))
                url = public_url(source.url)
                label = source.label
                if url:
                    label += " · " + (urlsplit(url).hostname or "Source")
                    story.append(Paragraph(f'<link href="{escape(url, quote=True)}" color="#6941c6">{text(label)}</link>', styles["meta"]))
                else:
                    story.append(paragraph(label, "meta"))
        if section.notes:
            story.append(paragraph("Reading notes", "item"))
            story += [paragraph("- " + note, "note") for note in section.notes]
    document.build(story, onFirstPage=page, onLaterPages=page)
    return stream.getvalue()
