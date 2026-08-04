from decimal import Decimal
from typing import List

from pydantic import BaseModel, Field, field_validator


class LineItem(BaseModel):
    """A single billable line on a PO, GRN or invoice.

    Money is Decimal, not float. The whole point of this project is that the
    arithmetic authorising payment is exact and reproducible, and binary floats are
    neither -- 0.1 + 0.2 != 0.3, and tolerance comparisons sit right on that edge.
    """

    item_code: str = Field(description="The exact SKU or item identifier")
    quantity: Decimal = Field(description="Number of units")
    unit_price: Decimal = Field(description="Price per individual unit")

    @field_validator("quantity", "unit_price", mode="before")
    @classmethod
    def _decimal_via_str(cls, v):
        """Convert through str so a JSON float never leaks its binary artefact.

        Decimal(1650.1) is 1650.0999999999999090505298227071762084960937500.
        Decimal("1650.1") is 1650.1. The LLM hands us JSON numbers, so the
        conversion has to happen here rather than being assumed.
        """
        if isinstance(v, float):
            return Decimal(str(v))
        return v


class ProcurementDocument(BaseModel):
    document_id: str = Field(description="Unique ID of the document (PO, GRN, or Invoice)")
    po_reference: str = Field(description="The Purchase Order this document refers to")
    items: List[LineItem] = Field(description="List of line items included in the document")


class MatchResult(BaseModel):
    status: str = Field(description="RAG status: GREEN (pass), AMBER (review), RED (block)")
    discrepancies: List[str] = Field(
        default_factory=list, description="Specific deterministic variance reasons"
    )
    requires_human_review: bool = Field(default=False, description="Flag for ERP routing")
    exposure: Decimal = Field(
        default=Decimal("0"),
        description="Total monetary value at risk across all discrepancies",
    )
