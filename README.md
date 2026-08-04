# Autonomous S2P Invoice Matcher

A 3-way invoice matcher (Purchase Order vs Goods Received Note vs Invoice) built on one
rule: **the language model never performs the arithmetic that authorises payment.**

Gemini turns unstructured invoice text into a validated Pydantic schema. From that point
on, pure Python decides whether the invoice gets paid. If it doesn't, a second agent drafts
the vendor dispute from the deterministic discrepancy report.

![architecture](docs/architecture.png)

## Why this boundary matters

Most GenAI procurement demos hand the whole task to the model, including the tolerance
maths. That fails in production for a reason unrelated to model quality: a probabilistic
system cannot guarantee the same answer twice on the same input, and accounts payable
cannot run on an approval that might flip between Tuesday and Wednesday.

So the split is deliberate:

| Step | Who does it | Why |
|---|---|---|
| Read messy invoice text | Gemini 2.5 Flash | Extraction is what LLMs are genuinely good at |
| Validate types and shape | Pydantic | Catches a hallucinated `"TEN"` before it reaches the maths |
| Compare PO / GRN / invoice | Pure Python | Must be reproducible and auditable |
| Draft the dispute email | Gemini 2.5 Flash | Prose, downstream of the decision, changes nothing financial |

The design was informed by reading about the **Zycus Merlin Agentic Platform** and the
Intake-to-Outcomes model in procurement, where the same neuro-symbolic split appears.

## What it does

Given a raw invoice plus the corresponding PO and GRN, four checks run:

| Check | Catches |
|---|---|
| Invoice quantity vs GRN | Billed for goods that never arrived |
| Invoice price vs PO, both directions | Overcharges, and undercharges that signal a wrong item or currency |
| Invoice line not present on the PO | Billed for something never ordered |
| GRN quantity vs PO quantity | Over-delivery |

Each finding carries a monetary value, and those accumulate into a total exposure. The
RAG status follows the money rather than the number of findings:

| Status | Meaning |
|---|---|
| `GREEN` | No discrepancies. Clear for payment. |
| `AMBER` | Exposure at or below the block threshold. Human review. |
| `RED` | Exposure above the threshold. Payment blocked. |

That distinction matters: one $50,000 overcharge should outrank two $10 rounding
differences, and a count-based rule gets that backwards.

When the status is not GREEN, the resolution agent drafts a vendor email citing the
specific variances.

## Example run

`python -m src.pipeline` against an invoice billing 100 units at $1650 when 90 units were
received at an agreed $1500:

```
1. Running agentic ingestion (Gemini 2.5 Flash)...
2. Running deterministic match (zero LLM)...
   RED. Exposure 16500.00. Discrepancies:
     - Item LPT-THINKPAD-X1: billed for 100, only 90 received (10 units over, 16500.00).
     - Item LPT-THINKPAD-X1: price 1650.00 exceeds PO price 1500.00 by 10.00%
       (tolerance 5.00%, 15000.00 at stake).

3. Running agentic resolution...

Drafted vendor email:

Subject: Urgent: Invoice Discrepancy - Invoice #INV-99213 - PO #PO-2026-089

1. Item LPT-THINKPAD-X1 - Quantity Discrepancy:
   - Invoice bills for 100 units.
   - Our Goods Received Note (GRN) confirms only 90 units were received.

2. Item LPT-THINKPAD-X1 - Price Discrepancy:
   - Invoice lists a unit price of $1650.00.
   - Our Purchase Order states the agreed unit price is $1500.00.

Payment will be held until an accurate invoice matching our GRN and PO terms is received.
```

Both discrepancies were found by Python. The model only wrote the letter.

## Setup

```bash
git clone https://github.com/Sivakumarraj/autonomous-s2p-invoice-matcher.git
```

```bash
cd autonomous-s2p-invoice-matcher
```

```bash
pip install -r requirements.txt
```

The `pydantic-ai-slim` version is pinned deliberately. Later releases rename `result_type`
to `output_type` and `.data` to `.output`, which breaks `src/pipeline.py`.

Add your Gemini API key. On Windows use `Set-Content` — PowerShell's `>` writes UTF-16 and
`python-dotenv` cannot read it:

```bash
Set-Content -Path .env -Value 'GEMINI_API_KEY=your-key-here' -Encoding utf8
```

On macOS or Linux:

```bash
echo 'GEMINI_API_KEY=your-key-here' > .env
```

## Run

Tests first. These exercise the deterministic layer and need no API key:

```bash
python -m pytest tests/ -v
```

Then the full pipeline:

```bash
python -m src.pipeline
```

The free Gemini tier allows 20 requests per day on `gemini-2.5-flash`. A 429 means you have
hit that cap, not that the code is broken.

## Layout

```
src/
  agents/
    llm_config.py          Gemini model configuration
    ingestion_agent.py     unstructured text -> ProcurementDocument
    resolution_agent.py    discrepancy report -> vendor email
  schemas/
    data_models.py         LineItem, ProcurementDocument, MatchResult
  tools/
    deterministic_match.py the 3-way match. No LLM anywhere in this file.
    audit_logger.py        SQLite transaction log + CSV export
  pipeline.py              end-to-end single-invoice run
tests/
  test_matcher.py          match logic, 10 tests
  test_ingestion.py        schema rejects bad types before they reach the maths
docs/
  make_architecture.py     regenerates the diagram above
```

## Testing

Thirteen tests, none of which need an API key.

```bash
python -m pytest tests/ -v
```

Two are worth reading:

`test_schema_blocks_llm_hallucinations` feeds `"quantity": "TEN"` into the schema and
asserts Pydantic rejects it. That is the guardrail the whole design rests on — if a
hallucinated value can reach `ThreeWayMatcher`, the deterministic layer becomes
deterministic about the wrong number.

`test_item_never_ordered_is_flagged` covers a real regression. An earlier version looked
up the PO price with `.get(item_code, 0)` and then skipped any line where that returned
zero, so an invoice billing for an item that was never ordered passed clean as GREEN.

## Money is Decimal, not float

`0.1 + 0.2 != 0.3` in binary floating point, and tolerance comparisons sit exactly on
that edge. The schema takes numbers through `str` before constructing a `Decimal`,
because `Decimal(1650.1)` is `1650.0999999999999090505...` while `Decimal("1650.1")` is
`1650.1`. The LLM returns JSON floats, so that conversion has to be explicit rather than
assumed.

Claiming exact financial arithmetic while computing it in float would undercut the entire
premise of the project.

## Scope and limitations

A proof of concept, not a production system. Stated plainly:

- **PO and GRN are hardcoded** in `pipeline.py`. There is no ERP integration.
- **Plain text invoices only.** No PDF parsing, no email ingestion.
- **Single-currency.** No FX handling, and no check that the invoice currency matches the PO.
- **No partial-delivery or instalment-billing logic.** A legitimate second invoice against a partly-received PO would be flagged.
- **The audit log is a standard SQLite table.** Every transaction is recorded, but nothing enforces append-only, so it is a log rather than an immutable ledger.
- **The block threshold is a flat amount**, not a percentage of order value or a per-category policy.

## Known gap being worked on

The deterministic layer is reproducible. The extraction step above it is not — it is a
single Gemini call, so the same invoice can yield slightly different line items across
runs, and the maths will then compute faithfully on whichever version it received.

The fix is a Ralph loop: run extraction repeatedly with fresh context, take consensus per
field, and pass only a stabilised document to the rule engine. That makes the pipeline
reproducible end to end rather than only in its second half. Work in progress.

## Stack

Python 3.10 · PydanticAI 0.0.18 · Gemini 2.5 Flash · Pydantic v2 · SQLite · pytest

## Licence

MIT.
