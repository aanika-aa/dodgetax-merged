"""POST /analyze — Run full exemption analysis.

Supports both:
1. Async DB path (AnalyzeRequest with TransactionInput)
2. Flat dict path (BuyerInput directly) for aanika's 17-feature pipeline
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.deps import get_db
from app.schemas.analyze import AnalyzeRequest, AnalyzeResponse
from app.schemas.buyer import BuyerInput
from app.services.engines.pdf_generator import generate_pdfs
from app.services.orchestrator import Orchestrator

router = APIRouter(tags=["analysis"])

_orchestrator = Orchestrator()


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze_deal(
    request: AnalyzeRequest,
    db: AsyncSession = Depends(get_db),
):
    """Run full analysis with all 17 compliance features."""
    return await _orchestrator.analyze(request, db)


@router.post("/analyze/flat")
async def analyze_flat(inp: BuyerInput):
    """Flat analysis using aanika's dict-based pipeline (no DB required).

    Accepts the same BuyerInput as the original DodgeTax v3 API.
    """
    if not inp.state or inp.vehicle_price <= 0:
        raise HTTPException(400, "state and vehicle_price required")

    result = _orchestrator.analyze_flat(inp)

    try:
        pdfs = generate_pdfs(result)
        result["documents"] = {
            "buyer_pdf": f"/api/v1/documents/{result['transaction_id']}/buyer",
            "dealer_pdf": f"/api/v1/documents/{result['transaction_id']}/dealer",
        }
    except Exception as e:
        result["documents"] = {"error": str(e)}

    return result
