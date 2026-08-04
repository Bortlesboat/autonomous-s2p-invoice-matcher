from decimal import Decimal

import pytest
from pydantic import ValidationError

from src.schemas.data_models import LineItem, ProcurementDocument


def test_schema_blocks_llm_hallucinations():
    """The guardrail the whole design rests on.

    If a hallucinated value reaches ThreeWayMatcher, the deterministic layer is
    deterministic about the wrong number. Pydantic has to reject it first.
    """
    bad_llm_output = {
        "document_id": "INV-123",
        "po_reference": "PO-456",
        "items": [
            {
                "item_code": "LPT-1",
                "quantity": "TEN",  # should be numeric
                "unit_price": 1500.0,
            }
        ],
    }

    with pytest.raises(ValidationError) as exc_info:
        ProcurementDocument(**bad_llm_output)

    assert "valid decimal" in str(exc_info.value)
    assert "quantity" in str(exc_info.value)


def test_schema_rejects_missing_required_field():
    with pytest.raises(ValidationError):
        LineItem(item_code="LPT-1", quantity=Decimal("1"))


def test_numeric_strings_are_accepted():
    """Models often return '1500.00' rather than 1500.00. That is fine, and the
    string route is in fact the exact one."""
    item = LineItem(item_code="A1", quantity="10", unit_price="1500.00")
    assert item.unit_price == Decimal("1500.00")
    assert item.quantity == Decimal("10")
