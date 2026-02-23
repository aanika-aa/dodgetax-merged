"""DodgeTax — PDF document generator using ReportLab.

Generates branded buyer savings summary and dealer tax breakdown PDFs.
"""

import io
import logging
from datetime import datetime, timezone
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    HRFlowable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

logger = logging.getLogger(__name__)

# Brand colors
BLUE = colors.HexColor("#1B4F8C")
GREEN = colors.HexColor("#2E7D32")
LIGHT = colors.HexColor("#E3ECF7")
GRAY = colors.HexColor("#666666")
GRID_COLOR = colors.HexColor("#CCCCCC")
ALT_ROW = colors.HexColor("#F5F8FC")

# Default PDF output directory
PDF_DIR = Path("generated_pdfs")


def _styles() -> dict:
    """Create reusable paragraph styles for DodgeTax PDFs."""
    return {
        "h1": ParagraphStyle(
            "h1", fontSize=18, textColor=BLUE, spaceAfter=6, fontName="Helvetica-Bold"
        ),
        "h2": ParagraphStyle(
            "h2", fontSize=13, textColor=BLUE, spaceAfter=4, fontName="Helvetica-Bold"
        ),
        "sub": ParagraphStyle("sub", fontSize=14, textColor=GRAY, spaceAfter=2),
        "body": ParagraphStyle("body", fontSize=10, spaceAfter=4, leading=14),
        "small": ParagraphStyle("small", fontSize=8, textColor=GRAY, leading=10),
        "big_white": ParagraphStyle(
            "big_white",
            fontSize=20,
            textColor=colors.white,
            fontName="Helvetica-Bold",
            alignment=TA_CENTER,
        ),
    }


def _doc_margins() -> dict:
    return dict(
        pagesize=letter,
        leftMargin=0.75 * inch,
        rightMargin=0.75 * inch,
        topMargin=0.75 * inch,
        bottomMargin=0.75 * inch,
    )


def _standard_table_style() -> list:
    return [
        ("BACKGROUND", (0, 0), (-1, 0), BLUE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.5, GRID_COLOR),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, ALT_ROW]),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
    ]


def generate_buyer_pdf_bytes(result: dict) -> bytes:
    """Generate buyer savings summary PDF, returning raw bytes."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, **_doc_margins())
    st = _styles()

    txn_id = result["transaction_id"]
    audit_id = result["audit_id"]
    buyer = result.get("buyer_name", "Customer")
    state = result["state"]
    price = result["vehicle_price"]
    trade = result.get("trade_in_value", 0)
    orig = result["original_tax"]
    opt = result["optimized_tax"]
    savings = result["total_savings"]
    rate = result.get("state_rate", 0)
    exemptions = result.get("exemptions_applied", [])
    now = datetime.now(timezone.utc)

    story = []

    # Header
    story.append(Paragraph("DodgeTax", st["h1"]))
    story.append(Paragraph("Buyer Savings Summary", st["sub"]))
    story.append(
        Paragraph(
            f"Prepared for: <b>{buyer}</b>  |  State: <b>{state}</b>  |  "
            f"{now.strftime('%B %d, %Y')}",
            st["body"],
        )
    )
    story.append(HRFlowable(width="100%", thickness=2, color=BLUE, spaceAfter=12))

    # Savings banner
    story.append(
        Table(
            [[Paragraph(f"<b>Total Tax Savings: ${savings:,.2f}</b>", st["big_white"])]],
            colWidths=[6.5 * inch],
            style=[
                ("BACKGROUND", (0, 0), (-1, -1), GREEN),
                ("TOPPADDING", (0, 0), (-1, -1), 14),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 14),
            ],
        )
    )
    story.append(Spacer(1, 12))

    # Tax summary table
    rows = [
        ["", "Amount"],
        ["Vehicle Price", f"${price:,.2f}"],
        ["Trade-In Deduction", f"- ${trade:,.2f}"],
        [f"Tax Rate ({state})", f"{rate * 100:.2f}%"],
        ["Original Tax", f"${orig:,.2f}"],
        ["Optimized Tax", f"${opt:,.2f}"],
        ["Your Savings", f"${savings:,.2f}"],
    ]
    t = Table(rows, colWidths=[3.5 * inch, 3 * inch])
    t.setStyle(
        TableStyle(
            [
                *_standard_table_style(),
                ("BACKGROUND", (0, -1), (-1, -1), LIGHT),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 16))

    # Exemptions applied
    story.append(Paragraph("Exemptions Applied", st["h2"]))
    if exemptions:
        for ex in exemptions:
            cit = (ex.get("statutory_citations") or [""])[0]
            story.append(Paragraph(f"<b>\u2713 {ex['name']}</b>", st["body"]))
            if cit:
                story.append(Paragraph(f"   Statutory basis: {cit}", st["small"]))
            story.append(
                Paragraph(
                    f"   Confidence: {ex.get('confidence_label', '')} "
                    f"({ex.get('confidence_score', 0) * 100:.0f}%)",
                    st["small"],
                )
            )
            story.append(Spacer(1, 4))
    else:
        story.append(Paragraph("No exemptions applied.", st["body"]))

    story.append(Spacer(1, 12))
    story.append(Paragraph("What This Means", st["h2"]))
    if savings > 0:
        count = len(exemptions)
        plural = "s" if count != 1 else ""
        story.append(
            Paragraph(
                f"DodgeTax identified {count} legal exemption{plural} reducing your motor "
                f"vehicle sales tax from <b>${orig:,.2f} to ${opt:,.2f}</b> — a savings of "
                f"<b>${savings:,.2f}</b>. All exemptions are verified against {state} statutes. "
                f"Retain this document with your purchase records.",
                st["body"],
            )
        )
    else:
        story.append(
            Paragraph(
                f"No additional exemptions were identified. Tax of ${opt:,.2f} applies at "
                f"the {state} statutory rate of {rate * 100:.2f}%.",
                st["body"],
            )
        )

    # Footer
    story.append(Spacer(1, 24))
    story.append(HRFlowable(width="100%", thickness=1, color=GRAY))
    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            "Buyer Signature: ________________________________   Date: _______________",
            st["body"],
        )
    )
    story.append(Spacer(1, 24))
    story.append(
        Paragraph(
            f"Audit ID: {audit_id}  |  Rules DB v2.0  |  DodgeTax — Legally, of course.",
            st["small"],
        )
    )

    doc.build(story)
    return buf.getvalue()


def generate_dealer_pdf_bytes(result: dict) -> bytes:
    """Generate dealer tax breakdown & audit package PDF, returning raw bytes."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, **_doc_margins())
    st = _styles()

    txn_id = result["transaction_id"]
    audit_id = result["audit_id"]
    buyer = result.get("buyer_name", "Customer")
    state = result["state"]
    price = result["vehicle_price"]
    trade = result.get("trade_in_value", 0)
    orig = result["original_tax"]
    opt = result["optimized_tax"]
    savings = result["total_savings"]
    rate = result.get("state_rate", 0)
    exemptions = result.get("exemptions_applied", [])
    now = datetime.now(timezone.utc)

    story = []

    # Header
    story.append(Paragraph("DodgeTax", st["h1"]))
    story.append(Paragraph("Dealer Tax Breakdown & Audit Package", st["sub"]))
    story.append(
        Paragraph(
            f"Customer: <b>{buyer}</b>  |  State: <b>{state}</b>  |  "
            f"Audit ID: <b>{audit_id}</b>",
            st["body"],
        )
    )
    story.append(HRFlowable(width="100%", thickness=2, color=BLUE, spaceAfter=12))

    # Step-by-step calculation
    story.append(Paragraph("Tax Calculation — Step by Step", st["h2"]))
    steps = [
        ["Step", "Description", "Amount"],
        ["1", "Vehicle purchase price", f"${price:,.2f}"],
        ["2", "Trade-in deduction", f"- ${trade:,.2f}"],
        ["3", "Taxable base", f"${max(0, price - trade):,.2f}"],
        ["4", f"{state} rate \u00d7 taxable base", f"${orig:,.2f}"],
    ]
    for i, ex in enumerate(exemptions):
        steps.append([str(5 + i), f"Exemption: {ex['name']}", "Applied"])
    steps.append(["FINAL", "Optimized tax", f"${opt:,.2f}"])
    steps.append(["SAVINGS", "Total buyer savings", f"${savings:,.2f}"])

    t = Table(steps, colWidths=[0.6 * inch, 4 * inch, 1.9 * inch])
    t.setStyle(
        TableStyle(
            [
                *_standard_table_style(),
                ("BACKGROUND", (0, -2), (-1, -1), LIGHT),
                ("FONTNAME", (0, -2), (-1, -1), "Helvetica-Bold"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 16))

    # Confidence scores table
    story.append(Paragraph("Exemption Detail & Confidence Scores", st["h2"]))
    if exemptions:
        ex_data = [["Exemption", "Statute", "Confidence", "Score"]]
        for ex in exemptions:
            cit = (ex.get("statutory_citations") or ["N/A"])[0][:35]
            ex_data.append([
                ex["name"][:35],
                cit,
                ex.get("confidence_label", ""),
                f"{ex.get('confidence_score', 0) * 100:.0f}%",
            ])
        t2 = Table(ex_data, colWidths=[2.3 * inch, 2 * inch, 1 * inch, 0.7 * inch])
        t2.setStyle(
            TableStyle(
                [
                    *_standard_table_style(),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.append(t2)
    else:
        story.append(Paragraph("No exemptions applied.", st["body"]))

    # Audit section
    story.append(Spacer(1, 16))
    story.append(Paragraph("Audit Information", st["h2"]))
    story.append(Paragraph(f"Audit ID: <b>{audit_id}</b>", st["body"]))
    story.append(Paragraph(f"Transaction ID: {txn_id}", st["small"]))
    story.append(
        Paragraph(
            f"Rules DB Version: 2.0  |  Generated: {now.strftime('%Y-%m-%d %H:%M UTC')}",
            st["small"],
        )
    )
    story.append(
        Paragraph(
            "This document constitutes the DodgeTax audit trail. The dealer is responsible for "
            "filing applicable exemption certificates with the appropriate state authority. "
            "DodgeTax does not provide legal advice. Legally, of course.",
            st["small"],
        )
    )

    doc.build(story)
    return buf.getvalue()


def generate_pdfs(result: dict, output_dir: Path | None = None) -> dict[str, str]:
    """Generate buyer and dealer PDFs. Returns dict with file paths."""
    out = output_dir or PDF_DIR
    out.mkdir(exist_ok=True)

    txn_id = result["transaction_id"]
    short_id = txn_id[:8]

    buyer_path = out / f"buyer_{short_id}.pdf"
    dealer_path = out / f"dealer_{short_id}.pdf"

    buyer_path.write_bytes(generate_buyer_pdf_bytes(result))
    dealer_path.write_bytes(generate_dealer_pdf_bytes(result))

    return {"buyer": str(buyer_path), "dealer": str(dealer_path)}
