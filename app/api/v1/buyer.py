"""GET /buyer/{buyer_id}/identity — Retrieve buyer identity profile."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.deps import get_db
from app.models.buyer import BuyerProfile
from app.schemas.buyer import BuyerIdentityResponse

router = APIRouter(tags=["buyer"])


@router.get("/buyer/{buyer_id}/identity", response_model=BuyerIdentityResponse)
async def get_buyer_identity(buyer_id: str, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(BuyerProfile).where(BuyerProfile.id == buyer_id))
    buyer = result.scalar_one_or_none()
    if not buyer:
        raise HTTPException(status_code=404, detail="Buyer not found")
    return BuyerIdentityResponse(
        id=buyer.id,
        state=buyer.state,
        entity_type=buyer.entity_type,
        verified_documents=[],
        prior_exemptions=[],
    )
