"""Grade extractions against the hand-written test set (tests/data/orders.jsonl).

An expected item counts as correct when a predicted item has a matching name
AND the same quantity after normalising units (1 kg == 1000 g, 1 dozen == 12 pcs,
no unit == pcs). Accuracy = correct items / expected items, as in the plan.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from app.extraction import Extraction, ExtractedItem

DATA = Path(__file__).resolve().parent.parent / "tests" / "data" / "orders.jsonl"

_FACTOR = {"kg": ("g", 1000), "g": ("g", 1), "L": ("ml", 1000), "ml": ("ml", 1),
           "dozen": ("pcs", 12), "pcs": ("pcs", 1), None: ("pcs", 1)}


def load_cases(path: Path = DATA) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def normalise(qty: float | None, unit: str | None) -> tuple[str, float | None]:
    dim, factor = _FACTOR.get(unit, ("pcs", 1))
    return dim, None if qty is None else qty * factor


def name_matches(pred: ExtractedItem, accepted: list[str]) -> bool:
    full = f"{pred.brand or ''} {pred.name}".lower().strip()
    name = pred.name.lower().strip()
    return any(a in full or (len(name) >= 3 and name in a) for a in (s.lower() for s in accepted))


def qty_matches(pred: ExtractedItem, exp: dict) -> bool:
    if exp["qty"] is None:
        return pred.qty is None
    p_dim, p_q = normalise(pred.qty, pred.unit)
    e_dim, e_q = normalise(exp["qty"], exp["unit"])
    return p_q is not None and p_dim == e_dim and abs(p_q - e_q) < 1e-6


@dataclass
class CaseResult:
    case: dict
    extraction: Extraction
    correct: int = 0
    expected: int = 0
    extra: int = 0
    order_flag_ok: bool = True
    problems: list[str] = field(default_factory=list)

    @property
    def perfect(self) -> bool:
        return self.order_flag_ok and self.correct == self.expected and self.extra == 0


def grade(case: dict, ext: Extraction) -> CaseResult:
    r = CaseResult(case=case, extraction=ext, expected=len(case["items"]))
    r.order_flag_ok = ext.not_an_order == case["not_an_order"]
    if not r.order_flag_ok:
        r.problems.append(f"not_an_order={ext.not_an_order}, expected {case['not_an_order']}")

    unused = list(ext.items)
    for exp in case["items"]:
        match = next((p for p in unused if name_matches(p, exp["name"])), None)
        if match is None:
            r.problems.append(f"missing {exp['name'][0]!r}")
            continue
        unused.remove(match)
        if qty_matches(match, exp):
            r.correct += 1
        else:
            r.problems.append(
                f"{exp['name'][0]!r}: got {match.qty} {match.unit}, expected {exp['qty']} {exp['unit']}"
            )
    r.extra = len(unused)
    for p in unused:
        r.problems.append(f"extra item {p.name!r}")
    return r


@dataclass
class Summary:
    results: list[CaseResult]

    @property
    def item_accuracy(self) -> float:
        exp = sum(r.expected for r in self.results)
        return sum(r.correct for r in self.results) / exp if exp else 1.0

    @property
    def order_flag_accuracy(self) -> float:
        return sum(r.order_flag_ok for r in self.results) / len(self.results)

    @property
    def perfect_rate(self) -> float:
        return sum(r.perfect for r in self.results) / len(self.results)

    @property
    def extra_items(self) -> int:
        return sum(r.extra for r in self.results)
