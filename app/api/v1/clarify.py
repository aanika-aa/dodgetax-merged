"""POST /clarify — Re-analyze after buyer answers a clarification question."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.deps import get_db
from app.schemas.analyze import AnalyzeResponse, ClarifyRequest
from app.schemas.buyer import BuyerInput
from app.services.engines.pdf_generator import generate_pdfs
from app.services.orchestrator import Orchestrator

router = APIRouter(tags=["analysis"])

_orchestrator = Orchestrator()


@router.post("/clarify", response_model=AnalyzeResponse)
async def clarify_deal(
    request: ClarifyRequest,
    db: AsyncSession = Depends(get_db),
):
    """Clarify via the async DB path (requires a stored deal)."""
    return await _orchestrator.clarify(request, db)


@router.post("/clarify/flat")
async def clarify_flat(request: ClarifyRequest):
    """Clarify via the flat path — re-runs analysis with the updated field.

    The frontend stores the last analysis result and sends back:
      { transaction_id, field, value }

    Since the flat path has no persistent DB, the frontend must also send
    the full buyer input. For convenience, if `buyer_input` is absent we
    return an error telling the caller to re-submit the full payload
    via /analyze/flat with the field already updated.
    """
    # For flat path, advise frontend to re-submit updated BuyerInput
    raise HTTPException(
        status_code=400,
        detail=(
            "Flat clarify requires re-submitting the full buyer payload. "
            "Update the field on the client side and POST to /analyze/flat again."
        ),
    )
