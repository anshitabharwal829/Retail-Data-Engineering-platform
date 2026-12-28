"""The summary table each job prints when it finishes."""

from collections.abc import Sequence


def summary_table(title: str, headers: Sequence[str], rows: Sequence[Sequence[str]], right: Sequence[int] = ()) -> str:
    """A box-drawn table. `right` lists the columns to right-align (numbers)."""
    widths = [max(len(str(h)), *(len(str(r[i])) for r in rows)) if rows else len(str(h)) for i, h in enumerate(headers)]

    def cell(text: object, i: int) -> str:
        text = str(text)
        return f" {text.rjust(widths[i]) if i in right else text.ljust(widths[i])} "

    def line(left: str, mid: str, end: str) -> str:
        return left + mid.join("═" * (w + 2) for w in widths) + end

    inner = sum(w + 3 for w in widths) - 1
    out = [
        "╔" + "═" * inner + "╗",
        "║" + f" {title} ".center(inner) + "║",
        line("╠", "╦", "╣"),
        "║" + "║".join(cell(h, i) for i, h in enumerate(headers)) + "║",
        line("╠", "╬", "╣"),
    ]
    out += ["║" + "║".join(cell(value, i) for i, value in enumerate(row)) + "║" for row in rows]
    out.append(line("╚", "╩", "╝"))
    return "\n".join(out)


def duration(seconds: float) -> str:
    return f"{seconds:.1f}s"
