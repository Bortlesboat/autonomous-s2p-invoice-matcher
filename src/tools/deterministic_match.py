"""The 3-way match. No LLM appears anywhere in this file, by design.

Everything here is exact Decimal arithmetic over data the ingestion agent produced.
If a hallucinated value reaches this point the result will be deterministic about the
wrong number, which is why the Pydantic schema in ../schemas/data_models.py is the
guardrail this module depends on.
"""

from decimal import Decimal

from src.schemas.data_models import MatchResult, ProcurementDocument

# A discrepancy worth more than this blocks payment outright rather than going to
# routine review. Severity follows money, not the number of findings.
DEFAULT_BLOCK_THRESHOLD = Decimal("1000")


class ThreeWayMatcher:
    """Compares a Purchase Order, Goods Received Note and vendor invoice.

    Four checks run:
      1. invoice quantity against goods actually received
      2. invoice unit price against the agreed PO price, within tolerance
      3. invoice lines billing for an item that never appeared on the PO
      4. goods received in excess of what was ordered
    """

    def __init__(
        self,
        tolerance_percentage: float | Decimal = Decimal("0.05"),
        block_threshold: Decimal = DEFAULT_BLOCK_THRESHOLD,
    ):
        self.tolerance = Decimal(str(tolerance_percentage))
        self.block_threshold = Decimal(str(block_threshold))

    def execute_match(
        self,
        po: ProcurementDocument,
        grn: ProcurementDocument,
        invoice: ProcurementDocument,
    ) -> MatchResult:
        discrepancies: list[str] = []
        exposure = Decimal("0")

        po_items = {item.item_code: item for item in po.items}
        grn_items = {item.item_code: item for item in grn.items}

        for item in invoice.items:
            code = item.item_code

            # 3. Billed for something never ordered. Checked first: without a PO line
            # there is no baseline price, so the tolerance check below cannot run and
            # would otherwise skip the line silently.
            if code not in po_items:
                value = item.quantity * item.unit_price
                exposure += value
                discrepancies.append(
                    f"Item {code}: billed {item.quantity} @ {item.unit_price} "
                    f"({value}) but this item does not appear on the purchase order."
                )
                continue

            po_item = po_items[code]

            # 1. Quantity: billed against actually received.
            grn_qty = grn_items[code].quantity if code in grn_items else Decimal("0")
            if item.quantity > grn_qty:
                over = item.quantity - grn_qty
                value = over * item.unit_price
                exposure += value
                discrepancies.append(
                    f"Item {code}: billed for {item.quantity}, only {grn_qty} received "
                    f"({over} units over, {value})."
                )

            # 2. Price against the PO, in both directions. An undercharge is not a gift
            # -- it usually means the wrong item, the wrong currency, or a misapplied
            # credit, and it needs a human just as much as an overcharge does.
            if po_item.unit_price > 0:
                variance = (item.unit_price - po_item.unit_price) / po_item.unit_price
                if abs(variance) > self.tolerance:
                    value = abs(item.unit_price - po_item.unit_price) * item.quantity
                    exposure += value
                    direction = "exceeds" if variance > 0 else "is below"
                    discrepancies.append(
                        f"Item {code}: price {item.unit_price} {direction} PO price "
                        f"{po_item.unit_price} by {abs(variance) * 100:.2f}% "
                        f"(tolerance {self.tolerance * 100:.2f}%, {value} at stake)."
                    )

        # 4. Over-delivery. Receiving more than was ordered is a real exposure even
        # before an invoice arrives for it.
        for code, grn_item in grn_items.items():
            if code in po_items and grn_item.quantity > po_items[code].quantity:
                over = grn_item.quantity - po_items[code].quantity
                discrepancies.append(
                    f"Item {code}: {grn_item.quantity} received against an order of "
                    f"{po_items[code].quantity} ({over} over-delivered)."
                )

        if not discrepancies:
            return MatchResult(status="GREEN", requires_human_review=False)

        status = "RED" if exposure > self.block_threshold else "AMBER"
        return MatchResult(
            status=status,
            discrepancies=discrepancies,
            requires_human_review=True,
            exposure=exposure,
        )
