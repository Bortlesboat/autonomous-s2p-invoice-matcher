from decimal import Decimal

from src.schemas.data_models import LineItem, ProcurementDocument
from src.tools.deterministic_match import ThreeWayMatcher


def doc(doc_id: str, *items: tuple[str, str, str]) -> ProcurementDocument:
    """(item_code, quantity, unit_price) as strings, so no float ever enters a test."""
    return ProcurementDocument(
        document_id=doc_id,
        po_reference="PO-1",
        items=[
            LineItem(item_code=c, quantity=Decimal(q), unit_price=Decimal(p))
            for c, q, p in items
        ],
    )


def test_perfect_match():
    m = ThreeWayMatcher()
    result = m.execute_match(
        po=doc("PO-1", ("A1", "10", "100.00")),
        grn=doc("GRN-1", ("A1", "10", "100.00")),
        invoice=doc("INV-1", ("A1", "10", "100.00")),
    )
    assert result.status == "GREEN"
    assert result.requires_human_review is False
    assert result.discrepancies == []


def test_quantity_short_delivery_is_flagged():
    m = ThreeWayMatcher()
    result = m.execute_match(
        po=doc("PO-1", ("A1", "10", "100.00")),
        grn=doc("GRN-1", ("A1", "8", "100.00")),
        invoice=doc("INV-1", ("A1", "10", "100.00")),
    )
    assert result.requires_human_review is True
    assert "only 8 received" in result.discrepancies[0]
    assert result.exposure == Decimal("200.00")


def test_overcharge_beyond_tolerance_is_flagged():
    m = ThreeWayMatcher(tolerance_percentage="0.05")
    result = m.execute_match(
        po=doc("PO-1", ("A1", "10", "100.00")),
        grn=doc("GRN-1", ("A1", "10", "100.00")),
        invoice=doc("INV-1", ("A1", "10", "110.00")),
    )
    assert result.requires_human_review is True
    assert "exceeds PO price" in result.discrepancies[0]


def test_price_within_tolerance_passes():
    m = ThreeWayMatcher(tolerance_percentage="0.05")
    result = m.execute_match(
        po=doc("PO-1", ("A1", "10", "100.00")),
        grn=doc("GRN-1", ("A1", "10", "100.00")),
        invoice=doc("INV-1", ("A1", "10", "104.00")),
    )
    assert result.status == "GREEN"


def test_undercharge_is_also_flagged():
    """An undercharge usually means the wrong item, currency or credit, not a gift."""
    m = ThreeWayMatcher(tolerance_percentage="0.05")
    result = m.execute_match(
        po=doc("PO-1", ("A1", "10", "100.00")),
        grn=doc("GRN-1", ("A1", "10", "100.00")),
        invoice=doc("INV-1", ("A1", "10", "80.00")),
    )
    assert result.requires_human_review is True
    assert "is below PO price" in result.discrepancies[0]


def test_item_never_ordered_is_flagged():
    """The regression that matters: an invoice line absent from the PO used to be
    skipped entirely and the invoice passed GREEN."""
    m = ThreeWayMatcher()
    result = m.execute_match(
        po=doc("PO-1", ("A1", "10", "100.00")),
        grn=doc("GRN-1", ("A1", "10", "100.00")),
        invoice=doc("INV-1", ("A1", "10", "100.00"), ("GHOST-9", "5", "400.00")),
    )
    assert result.status == "RED"
    assert any("does not appear on the purchase order" in d for d in result.discrepancies)
    assert result.exposure == Decimal("2000.00")


def test_over_delivery_is_flagged():
    m = ThreeWayMatcher()
    result = m.execute_match(
        po=doc("PO-1", ("A1", "10", "100.00")),
        grn=doc("GRN-1", ("A1", "14", "100.00")),
        invoice=doc("INV-1", ("A1", "10", "100.00")),
    )
    assert result.requires_human_review is True
    assert any("over-delivered" in d for d in result.discrepancies)


def test_severity_follows_money_not_count():
    """One large variance outranks two small ones."""
    m = ThreeWayMatcher(block_threshold=Decimal("1000"))

    big = m.execute_match(
        po=doc("PO-1", ("A1", "100", "100.00")),
        grn=doc("GRN-1", ("A1", "100", "100.00")),
        invoice=doc("INV-1", ("A1", "100", "150.00")),
    )
    small = m.execute_match(
        po=doc("PO-1", ("A1", "1", "100.00"), ("A2", "1", "100.00")),
        grn=doc("GRN-1", ("A1", "1", "100.00"), ("A2", "1", "100.00")),
        invoice=doc("INV-1", ("A1", "1", "110.00"), ("A2", "1", "110.00")),
    )

    assert big.status == "RED"
    assert len(small.discrepancies) == 2
    assert small.status == "AMBER"


def test_float_input_is_converted_without_binary_artefacts():
    """The LLM returns JSON floats. Decimal(1650.1) carries a binary artefact;
    the schema converts through str so it does not reach the tolerance comparison."""
    item = LineItem(item_code="A1", quantity=1, unit_price=1650.1)
    assert item.unit_price == Decimal("1650.1")
    assert str(item.unit_price) == "1650.1"


def test_exposure_accumulates_across_discrepancies():
    m = ThreeWayMatcher()
    result = m.execute_match(
        po=doc("PO-1", ("A1", "10", "100.00")),
        grn=doc("GRN-1", ("A1", "8", "100.00")),
        invoice=doc("INV-1", ("A1", "10", "120.00")),
    )
    # 2 units unreceived at 120 = 240, plus 20 over on price across 10 units = 200.
    assert result.exposure == Decimal("440.00")
