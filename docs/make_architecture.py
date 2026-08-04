# docs/make_architecture.py
"""Generate docs/architecture.png for the README.

Run once:  python docs/make_architecture.py
"""

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

OUT = Path(__file__).resolve().parent / "architecture.png"

INK = "#1b1b1b"
MUTED = "#8a8a85"
LLM = "#e6f1fb"
LLM_EDGE = "#378add"
DET = "#eaf3de"
DET_EDGE = "#639922"
STORE = "#f1efe8"
STORE_EDGE = "#b4b2a9"


def box(ax, x, y, w, h, title, subtitle, face, edge):
    ax.add_patch(
        FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.02,rounding_size=0.06",
            facecolor=face, edgecolor=edge, linewidth=1.4,
        )
    )
    ax.text(x + w / 2, y + h * 0.62, title, ha="center", va="center",
            fontsize=10.5, color=INK, weight="medium")
    ax.text(x + w / 2, y + h * 0.28, subtitle, ha="center", va="center",
            fontsize=8.5, color="#5f5e5a")


def arrow(ax, x1, y1, x2, y2):
    ax.add_patch(
        FancyArrowPatch((x1, y1), (x2, y2), arrowstyle="-|>", mutation_scale=13,
                        color=MUTED, linewidth=1.3, shrinkA=0, shrinkB=0)
    )


def main() -> None:
    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 4.6)
    ax.axis("off")

    y = 2.5
    h = 0.95

    box(ax, 0.15, y, 1.75, h, "Raw invoice", "unstructured text", STORE, STORE_EDGE)
    box(ax, 2.35, y, 2.0, h, "Ingestion agent", "Gemini 2.5 Flash", LLM, LLM_EDGE)
    box(ax, 4.8, y, 1.9, h, "Pydantic schema", "type validation", STORE, STORE_EDGE)
    box(ax, 7.15, y, 2.7, h, "3-way matcher", "pure Python, zero LLM", DET, DET_EDGE)

    arrow(ax, 1.95, y + h / 2, 2.3, y + h / 2)
    arrow(ax, 4.4, y + h / 2, 4.75, y + h / 2)
    arrow(ax, 6.75, y + h / 2, 7.1, y + h / 2)

    box(ax, 7.15, 1.05, 2.7, 0.85, "Resolution agent", "drafts vendor dispute", LLM, LLM_EDGE)
    arrow(ax, 8.5, y, 8.5, 1.95)
    ax.text(8.62, 2.2, "only if variance found", fontsize=7.8, color="#5f5e5a", va="center")

    # Ring the one step that authorises payment. That step, and only that step, is LLM-free.
    ax.add_patch(
        FancyBboxPatch(
            (7.02, y - 0.16), 2.96, h + 0.32,
            boxstyle="round,pad=0.02,rounding_size=0.06",
            facecolor="none", edgecolor=DET_EDGE, linewidth=1.6, linestyle=(0, (5, 3)),
        )
    )
    ax.text(8.5, y + h + 0.3, "no LLM in this step", ha="center", fontsize=9,
            color=DET_EDGE, weight="medium")

    ax.add_patch(FancyBboxPatch((0.15, 0.72), 0.28, 0.22, boxstyle="round,pad=0.01",
                                facecolor=LLM, edgecolor=LLM_EDGE, linewidth=1.2))
    ax.text(0.55, 0.83, "probabilistic (LLM)", fontsize=8.4, color="#5f5e5a", va="center")
    ax.add_patch(FancyBboxPatch((2.35, 0.72), 0.28, 0.22, boxstyle="round,pad=0.01",
                                facecolor=DET, edgecolor=DET_EDGE, linewidth=1.2))
    ax.text(2.75, 0.83, "deterministic (Python)", fontsize=8.4, color="#5f5e5a", va="center")

    ax.text(0.15, 0.3, "The LLM turns text into structured data, and later writes prose. "
                       "It never performs the arithmetic that authorises payment.",
            fontsize=8.6, color="#5f5e5a", va="center")

    fig.tight_layout()
    fig.savefig(OUT, dpi=180, bbox_inches="tight", facecolor="white")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
