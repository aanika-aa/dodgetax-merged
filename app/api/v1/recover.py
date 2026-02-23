"""POST /recover/{cart_id} — Cart recovery with exemption pitch."""

from fastapi import APIRouter, HTTPException

router = APIRouter(tags=["recovery"])


@router.post("/recover/{cart_id}")
async def recover_cart(cart_id: str):
    raise HTTPException(
        status_code=501,
        detail="Cart recovery not yet implemented",
    )
