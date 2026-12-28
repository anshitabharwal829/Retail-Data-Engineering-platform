"""Row-count reconciliation: every input row is accounted for (phase B5).

    input rows = valid (written to processed/) + rejected (written to rejected/) + duplicates removed

The valid and rejected counts are read back from the files actually written, not taken from the
DataFrames, so a write that lost rows fails the check too. A job whose counts do not add up
raises ReconciliationError, and its output is not published.
"""

from dataclasses import asdict, dataclass
from typing import Any

from pipeline.common.report import summary_table


class ReconciliationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Reconciliation:
    dataset: str
    input_rows: int
    valid_rows: int
    rejected_rows: int
    duplicates_removed: int

    @property
    def accounted(self) -> int:
        return self.valid_rows + self.rejected_rows + self.duplicates_removed

    @property
    def balanced(self) -> bool:
        return self.input_rows == self.accounted

    def check(self) -> "Reconciliation":
        if not self.balanced:
            raise ReconciliationError(
                f"{self.dataset}: {self.input_rows:,} rows in, but {self.valid_rows:,} valid + {self.rejected_rows:,} rejected"
                f" + {self.duplicates_removed:,} duplicates = {self.accounted:,} ({self.input_rows - self.accounted:+,} unaccounted)")
        return self

    def as_dict(self) -> dict[str, Any]:
        return {**asdict(self), "balanced": self.balanced}

    def render(self) -> str:
        """The box for one job, as in the job's log."""
        mark = "✓" if self.balanced else "✗"
        rows = [
            ("Input rows", f"{self.input_rows:,}"),
            ("Valid (output)", f"{self.valid_rows:,}"),
            ("Rejected", f"{self.rejected_rows:,}"),
            ("Duplicates removed", f"{self.duplicates_removed:,}"),
            ("Input = V + R + D", f"{self.valid_rows:,} + {self.rejected_rows:,} + {self.duplicates_removed:,}"),
            ("", f"= {self.accounted:,} {mark}"),
        ]
        left = max(len(a) for a, _ in rows) + 2
        right = max(len(b) for _, b in rows) + 2
        title = f"clean_{self.dataset} Reconciliation"
        width = max(left + right + 1, len(title) + 4)
        right = width - left - 1
        lines = ["╔" + "═" * width + "╗", "║" + title.center(width) + "║", "╠" + "═" * left + "╦" + "═" * right + "╣"]
        lines += [f"║ {a:<{left - 1}}║ {b:<{right - 1}}║" for a, b in rows]
        lines.append("╚" + "═" * left + "╩" + "═" * right + "╝")
        return "\n".join(lines)


def render_summary(title: str, items: list[Reconciliation]) -> str:
    rows = [[r.dataset, f"{r.input_rows:,}", f"{r.valid_rows:,}", f"{r.rejected_rows:,}", f"{r.duplicates_removed:,}",
             "✓" if r.balanced else "✗"] for r in items]
    return summary_table(title, ["Dataset", "Input", "Valid", "Rejected", "Duplicates", "Balanced"], rows, right=(1, 2, 3, 4))
