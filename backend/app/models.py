from typing import Optional
from pydantic import BaseModel, Field


class LineItem(BaseModel):
    description: Optional[str] = Field(default=None, max_length=500)
    quantity: Optional[float] = Field(default=None, allow_inf_nan=False)
    unit_price: Optional[float] = Field(default=None, allow_inf_nan=False)
    line_total: Optional[float] = Field(default=None, allow_inf_nan=False)
    source_page: Optional[int] = None
    uncertain: bool = False


class ExtractedInvoice(BaseModel):
    vendor: Optional[str] = Field(default=None, max_length=300)
    invoice_number: Optional[str] = Field(default=None, max_length=100)
    invoice_date: Optional[str] = None
    due_date: Optional[str] = None
    line_items: list[LineItem] = Field(default_factory=list, max_length=500)
    subtotal: Optional[float] = Field(default=None, allow_inf_nan=False)
    tax: Optional[float] = Field(default=None, allow_inf_nan=False)
    total_amount: Optional[float] = Field(default=None, allow_inf_nan=False)
    evidence: dict[str, Optional[str]] = Field(default_factory=dict)
    uncertain_fields: list[str] = Field(default_factory=list, max_length=50)
