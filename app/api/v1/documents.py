"""GET /documents/{transaction_id}/{type} — Serve generated PDFs."""

from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from app.services.engines.pdf_generator import PDF_DIR

router = APIRouter(tags=["documents"])


@router.get("/documents/{transaction_id}/buyer")
async def get_buyer_pdf(transaction_id: str):
    """Download the buyer savings summary PDF."""
    short_id = transaction_id[:8]
    matches = list(PDF_DIR.glob(f"buyer_{short_id}*.pdf"))
    if not matches:
        raise HTTPException(status_code=404, detail="Buyer PDF not found. Run /analyze first.")
    return FileResponse(
        str(matches[0]),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=DodgeTax_Buyer_{short_id}.pdf"},
    )


@router.get("/documents/{transaction_id}/dealer")
async def get_dealer_pdf(transaction_id: str):
    """Download the dealer tax breakdown PDF."""
    short_id = transaction_id[:8]
    matches = list(PDF_DIR.glob(f"dealer_{short_id}*.pdf"))
    if not matches:
        raise HTTPException(status_code=404, detail="Dealer PDF not found. Run /analyze first.")
    return FileResponse(
        str(matches[0]),
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=DodgeTax_Dealer_{short_id}.pdf"},
    )
