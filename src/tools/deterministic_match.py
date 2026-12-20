"""The 3-way match. No LLM appears anywhere in this file, by design.

Everything here is exact Decimal arithmetic over data the ingestion agent produced.
If a hallucinated value reaches this point the result will be deterministic about the
wrong number, which is why the Pydantic schema in ../schemas/data_models.py is the
guardrail this module depends on.
"""

from collections import defaultdict
from decimal import Decimal

from src.schemas.data_models import MatchResult, ProcurementDocument

# A discrepancy worth more than this blocks payment outright rather than going to
# routine review. Severity follows money, not the number of findings.
DEFAULT_BLOCK_THRESHOLD = Decimal("1000")


def _quantities(doc: ProcurementDocument) -> dict[str, Decimal]:
    quantities: dict[str, Decimal] = defaultdict(Decimal)
    for item in doc.items:
        quantities[item.item_code] += item.quantity
    return quantities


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
        ordered = _quantities(po)
        received = _quantities(grn)
        billed = _quantities(invoice)

        # 1. A receipt covers the whole SKU once, even on a split invoice.
        # Allocate the shortage pro rata across the billed prices so reordering
        # differently priced rows cannot change the severity.
        billed_value: dict[str, Decimal] = defaultdict(Decimal)
        for item in invoice.items:
            billed_value[item.item_code] += item.quantity * item.unit_price
        for code, qty in billed.items():
            grn_qty = received.get(code, Decimal("0"))
            if code in po_items and qty > grn_qty and qty > 0:
                over = qty - grn_qty
                value = over * billed_value[code] / qty
                exposure += value
                discrepancies.append(
                    f"Item {code}: billed for {qty}, only {grn_qty} received "
                    f"({over} units over, {value})."
                )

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
        for code, qty in received.items():
            if code in ordered and qty > ordered[code]:
                over = qty - ordered[code]
                discrepancies.append(
                    f"Item {code}: {qty} received against an order of "
                    f"{ordered[code]} ({over} over-delivered)."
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
