"""End-to-end run for a single invoice.

    python -m src.pipeline

The PO and GRN are hardcoded below. There is no ERP integration -- wiring one in is
the obvious next step, and is deliberately out of scope here.
"""

import asyncio
from decimal import Decimal

from src.agents.ingestion_agent import ingestion_agent
from src.agents.resolution_agent import resolution_agent
from src.schemas.data_models import LineItem, ProcurementDocument
from src.tools.audit_logger import init_db, log_transaction
from src.tools.deterministic_match import ThreeWayMatcher


async def run_autonomous_match(
    raw_invoice_text: str,
    po_data: ProcurementDocument,
    grn_data: ProcurementDocument,
):
    print("\n1. Running agentic ingestion (Gemini 2.5 Flash)...")
    ingested = await ingestion_agent.run(raw_invoice_text)
    invoice = ingested.data

    print("2. Running deterministic match (zero LLM)...")
    matcher = ThreeWayMatcher(tolerance_percentage=Decimal("0.05"))
    result = matcher.execute_match(po=po_data, grn=grn_data, invoice=invoice)

    log_transaction(
        invoice_id=invoice.document_id,
        po_reference=invoice.po_reference,
        rag_status=result.status,
        discrepancies=" | ".join(result.discrepancies) or "None",
    )

    if result.status == "GREEN":
        print("   GREEN. Cleared for payment.")
        return result

    print(f"   {result.status}. Exposure {result.exposure}. Discrepancies:")
    for d in result.discrepancies:
        print(f"     - {d}")

    print("\n3. Running agentic resolution...")
    prompt = (
        "Draft an email to the vendor regarding these invoice discrepancies:\n"
        + "\n".join(f"- {d}" for d in result.discrepancies)
    )
    email_draft = await resolution_agent.run(prompt)

    print("\nDrafted vendor email:\n")
    print(email_draft.data)
    return result


async def main():
    po = ProcurementDocument(
        document_id="PO-2026-089",
        po_reference="PO-2026-089",
        items=[
            LineItem(
                item_code="LPT-THINKPAD-X1",
                quantity=Decimal("100"),
                unit_price=Decimal("1500.00"),
            )
        ],
    )

    grn = ProcurementDocument(
        document_id="GRN-8812",
        po_reference="PO-2026-089",
        items=[
            LineItem(
                item_code="LPT-THINKPAD-X1",
                quantity=Decimal("90"),
                unit_price=Decimal("1500.00"),
            )
        ],
    )

    raw_invoice_text = """
    INVOICE #INV-99213
    Vendor: TechSupply Co.
    Ref PO: PO-2026-089

    Items Billed:
    - Code: LPT-THINKPAD-X1
    - Qty: 100
    - Price: $1650.00 (Updated 2026 pricing)

    Please pay within 30 days.
    """

    init_db()
    await run_autonomous_match(raw_invoice_text, po, grn)


if __name__ == "__main__":
    asyncio.run(main())
