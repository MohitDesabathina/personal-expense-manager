"""Matplotlib Agg images; no Tk backend and no image files are opened."""

from __future__ import annotations

from io import BytesIO
from typing import TYPE_CHECKING

from pem.repo import RegisterRow

if TYPE_CHECKING:
    from matplotlib.figure import Figure


def prepare_agg() -> None:
    """Load the renderer on the main thread while the ledger is being checked."""
    from importlib import import_module

    import_module("matplotlib.backends.backend_agg")
    import_module("matplotlib.figure")


def _figure(size: tuple[float, float]) -> Figure:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    figure = Figure(figsize=size, dpi=100)
    FigureCanvasAgg(figure)
    return figure


def balance_chart(rows: list[RegisterRow]) -> bytes:
    figure = _figure((6.4, 2.2))
    axes = figure.add_subplot(111)
    if rows:
        axes.plot([row.transaction_id for row in rows], [row.running_balance for row in rows], marker="o")
        axes.set_xlabel("Entry number")
    else:
        axes.text(0.5, 0.5, "Add an entry to draw the balance", ha="center", va="center", transform=axes.transAxes)
        axes.set_xticks([])
        axes.set_yticks([])
    axes.set_title("Running balance (minor units)")
    axes.grid(True, alpha=0.25)
    # Fixed 640 x 220 canvas, numeric tick labels and a single line of text.
    # Reserve space directly instead of drawing once just to measure layout.
    figure.subplots_adjust(left=0.18, bottom=0.23, right=0.94, top=0.80)
    output = BytesIO()
    figure.savefig(output, format="png")
    return output.getvalue()


def spending_by_category_chart(items: list[tuple[str, int]]) -> bytes:
    figure = _figure((7.2, 3.0))
    axes = figure.add_subplot(111)
    visible = [(name, amount) for name, amount in items if amount != 0]
    if visible:
        positions = list(range(len(visible)))
        axes.bar(positions, [amount for _name, amount in visible])
        axes.set_xticks(positions, [name for name, _amount in visible], rotation=30, ha="right")
        for label in axes.get_xticklabels():
            label.set_parse_math(False)
        axes.axhline(0, color="black", linewidth=0.7)
    else:
        axes.text(0.5, 0.5, "No category spending this month", ha="center", va="center", transform=axes.transAxes)
        axes.set_xticks([])
        axes.set_yticks([])
    axes.set_title("Spending by category (signed minor units; refunds reduce spending)")
    axes.grid(True, axis="y", alpha=0.25)
    figure.tight_layout()
    output = BytesIO()
    figure.savefig(output, format="png")
    return output.getvalue()


def income_spending_history_chart(items: list[tuple[str, int, int]]) -> bytes:
    figure = _figure((7.2, 2.8))
    axes = figure.add_subplot(111)
    positions = list(range(len(items)))
    width = 0.38
    axes.bar(
        [position - width / 2 for position in positions],
        [income for _month, income, _spent in items],
        width,
        label="Income",
    )
    axes.bar(
        [position + width / 2 for position in positions],
        [spent for _month, _income, spent in items],
        width,
        label="Spending",
    )
    axes.set_xticks(positions, [month for month, _income, _spent in items], rotation=45, ha="right")
    axes.set_title("12 months of income and spending (minor units)")
    axes.legend()
    axes.grid(True, axis="y", alpha=0.25)
    figure.tight_layout()
    output = BytesIO()
    figure.savefig(output, format="png")
    return output.getvalue()
