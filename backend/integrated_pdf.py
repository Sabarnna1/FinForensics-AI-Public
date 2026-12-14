"""Offline, bounded export of an authorized integrated report version."""
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore, Lock
from xml.sax.saxutils import escape

from reportlab import rl_config
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from .brief_semantics import display_number
from .document_storage import DocumentError


FONT = "FinForensicsReport"
INK = colors.HexColor("#172D42")
MUTED = colors.HexColor("#43586B")
LINE = colors.HexColor("#D4DFE9")
_fonts = Lock()
_slots = BoundedSemaphore(2)


def load_font():
    with _fonts:
        if FONT not in pdfmetrics.getRegisteredFontNames():
            for path in (Path("C:/Windows/Fonts/arial.ttf"),
                         Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                         Path(rl_config.TTFSearchPath[-1]) / "Vera.ttf"):
                if path.is_file():
                    pdfmetrics.registerFont(TTFont(FONT, str(path)))
                    break
            else:
                pdfmetrics.registerFont(TTFont(FONT, "Vera.ttf"))
        return pdfmetrics.getFont(FONT).face.charWidths


def render(report):
    if not _slots.acquire(blocking=False):
        raise DocumentError(503, "integrated_export_busy", "PDF rendering is busy. Try again shortly.")
    try:
        return _render(report)
    finally:
        _slots.release()


def _render(report):
    glyphs = load_font()
    version, evidence = report["report"], report["evidence"]
    financial = evidence.financial
    small = ParagraphStyle("small", fontName=FONT, fontSize=8, leading=11, textColor=MUTED, spaceAfter=5)
    body = ParagraphStyle("body", parent=small, fontSize=10, leading=15, spaceAfter=7, textColor=INK)
    title = ParagraphStyle("title", parent=body, fontSize=29, leading=36, spaceAfter=16)
    heading = ParagraphStyle("heading", parent=body, fontSize=16, leading=22, spaceBefore=12, keepWithNext=True)
    centered = ParagraphStyle("centered", parent=small, alignment=TA_CENTER)

    def paragraph(value, style=body):
        plain = " ".join(str(value).split())[:800]
        safe = "".join(c if ord(c) in glyphs else f"[U+{ord(c):04X}]" for c in plain)
        return Paragraph(escape(safe), style)

    def table(labels, values, widths):
        rows = [[paragraph(cell, small) for cell in row] for row in [labels, *values]]
        block = LongTable(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
        block.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E5EDF5")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), (colors.white, colors.HexColor("#F6F9FC"))),
            ("LINEBELOW", (0, 0), (-1, 0), 0.5, LINE), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ]))
        return block

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(MUTED)
        canvas.setFont(FONT, 8)
        canvas.setStrokeColor(LINE)
        canvas.line(44, 38, A4[0] - 44, 38)
        canvas.drawString(44, 24, "FinForensics AI | Investigation report")
        canvas.drawRightString(A4[0] - 44, 24, str(doc.page))
        canvas.restoreState()

    years = ", ".join(map(str, financial.years))
    mode = {"source_only": "Source-only", "hosted_review_required": "Hosted synthesis | Independent review pending",
            "injected_review_required": "Injected synthesis | Independent review pending"}[report["mode"]]
    story = [
        Spacer(1, 75), paragraph("FINFORENSICS AI", heading), paragraph("Integrated forensic investigation", title),
        paragraph(financial.company, heading), paragraph(f"{financial.basis} | {financial.currency} | FY {years}"),
        paragraph("Synthetic demonstration data." if financial.synthetic else "Registered company data."),
        Spacer(1, 20), paragraph(f"Report {version['id']} | Version {version['version']}"),
        paragraph(f"Created {version['created_at']}"), paragraph(mode),
        paragraph("Authorized saved version | Local export", centered), PageBreak(),
        paragraph("Executive investigation summary", heading),
        paragraph(evidence.findings.executive_summary.text),
        paragraph(f"Financial references: {', '.join(evidence.findings.executive_summary.evidence_ids)}", small),
    ]
    for label, key in (("Investigation questions", "investigation_questions"), ("Financial limitations", "data_limitations")):
        observations = getattr(evidence.findings, key)
        if observations:
            story.append(paragraph(label, heading))
            story.extend(paragraph(f"{item.text} [{', '.join(item.evidence_ids)}]") for item in observations)
    story.append(paragraph("Quantitative financial evidence", heading))
    rows = [(f.label, f.year or "Sample", display_number(f.value, f.unit, financial.currency)
             if f.value is not None else "Unavailable", f.id) for f in financial.facts]
    if rows:
        story.append(table(("Measure", "Period", "Value and unit", "Evidence ID"), rows, (170, 59, 118, 153)))
    story.extend(paragraph(f"{f.id}: {f.note}", small) for f in financial.facts
                 if f.note and (f.value is None or f.id.endswith((".BENEISH", ".ALTMAN"))))

    if evidence.documents:
        for document in evidence.documents:
            labels = {"audit_report_readback": "Documentary audit evidence", "disclosed_business_risks": "Disclosed business risks",
                      "management_highlights": "Management-reported highlights"}
            if document.observations:
                story.extend([paragraph(labels[document.objective], heading),
                              paragraph(f"{document.scope.document_type} | {document.scope.reporting_basis} | Filing "
                                        f"{document.source.series_id} v{document.source.version}", small)])
            for observation in document.observations:
                pages = ", ".join(str(page) for page in sorted({span.page for span in observation.passage.spans}))
                framing = observation.business.statement_form.replace("_", " ") if observation.business else "auditor-report excerpt"
                story.append(paragraph(f"{observation.summary_label}. {framing.capitalize()}. Physical page {pages}."))
                story.append(paragraph(f"Evidence reference {observation.observation_id}", small))
            story.append(paragraph(f"{labels[document.objective]}: {len(document.observations)} retained observations. "
                                   f"{document.coverage.chunks} eligible chunks.", small))
            story.extend(paragraph(item, small) for item in document.limitations)
        story.append(paragraph("Source excerpts and associated qualifications are available through verified local readback. "
                               "This export uses source locators under its current excerpt restrictions.", small))

    story.append(paragraph("Relationships, review and coverage", heading))
    story.extend(paragraph(item) for item in evidence.limitations)
    if report["claims"] or report["reviews"]:
        story.append(paragraph("Generated interpretations require independent review and are withheld from the export. "
                               f"Recorded operator review events: {len(report['reviews'])}.", small))
    story.append(paragraph("Evidence appendix", heading))
    story.append(paragraph(f"Integrated evidence contract {evidence.contract} | Identity {evidence.fingerprint}", small))
    references = [(f.id, src.year, src.sheet, src.cell, src.unit)
                  for f in financial.facts for src in f.sources]
    if references:
        story.append(table(("Evidence ID", "Period", "Worksheet", "Cell", "Source unit"), references, (105, 55, 190, 50, 100)))
    story.extend([
        paragraph("Responsible use", heading),
        paragraph("This report is an investigative screening aid. It provides no determination of fraud, audit assurance, "
                  "regulatory compliance or investment recommendations."),
    ])
    if len(references) > 2000 or len(rows) > 450:
        raise DocumentError(422, "integrated_export_size", "Select a smaller evidence scope for PDF export.")
    result = BytesIO()
    document = SimpleDocTemplate(result, pagesize=A4, leftMargin=44, rightMargin=44, topMargin=50, bottomMargin=53,
                                 title="FinForensics AI | Integrated forensic investigation", author="FinForensics AI")
    document.build(story, onFirstPage=footer, onLaterPages=footer)
    if result.tell() > 2 * 1024 * 1024:
        raise DocumentError(422, "integrated_export_size", "Select a smaller evidence scope for PDF export.")
    return result.getvalue()
