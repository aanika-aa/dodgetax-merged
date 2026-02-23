"""Transaction input and tax breakdown schemas."""

from pydantic import BaseModel


class TransactionInput(BaseModel):
    state: str
    vehicle_type: str
    vehicle_price: float
    purchase_type: str = "purchase"
    trade_in_value: float = 0.0
    trade_in_present: bool = False
    msrp: float | None = None
    vehicle_year: int | None = None
    vehicle_make: str | None = None
    vehicle_model: str | None = None
    is_new: bool = True
    fuel_type: str | None = None
    transfer_type: str | None = None
    out_of_state_tax_paid: float | None = None
    has_adaptive_equipment: bool | None = None


class TaxBreakdownResponse(BaseModel):
    state_code: str
    purchase_price: float
    trade_in_credit: float
    taxable_amount: float
    base_rate: float
    original_tax: float
    optimized_tax: float
    total_savings: float
