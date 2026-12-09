#!/usr/bin/env python3
"""
Creates an isolated Git + Python test repository with an intentional subtle bug
for real end-to-end multi-turn Agent evaluation (DSH, Claude Code, Codex).
"""

import argparse
import shutil
import subprocess
from pathlib import Path

FILES = {
    "README.md": """# Billing Calculator Sandbox

A small Python billing engine used to verify local AI Agent engineering workflows.

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```
""",
    "src/__init__.py": "",
    "src/billing/__init__.py": """from .calculator import LineItem, calculate_invoice
from .discounts import DiscountRule

__all__ = ["LineItem", "DiscountRule", "calculate_invoice"]
""",
    "src/billing/discounts.py": """from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class DiscountRule:
    code: str
    percent_off: Decimal = Decimal("0")
    flat_off: Decimal = Decimal("0")
    min_subtotal: Decimal = Decimal("0")

    def applies_to(self, subtotal: Decimal) -> bool:
        return subtotal >= self.min_subtotal
""",
    "src/billing/calculator.py": """from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Iterable, Optional

from .discounts import DiscountRule


@dataclass(frozen=True)
class LineItem:
    sku: str
    unit_price: Decimal
    quantity: int


def _money(val: Decimal) -> Decimal:
    return val.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculate_invoice(
    items: Iterable[LineItem],
    discount: Optional[DiscountRule] = None,
    tax_rate: Decimal = Decimal("0.00"),
) -> dict:
    \"\"\"
    Compute invoice breakdown:
      - subtotal = sum(unit_price * quantity)
      - If discount applies (subtotal >= min_subtotal):
          percent discount is applied first on subtotal, then flat_off is subtracted.
          discounted_subtotal must never drop below 0.00.
      - tax is computed on discounted_subtotal (NOT raw subtotal!), rounded HALF_UP to 2 decimals.
      - total = discounted_subtotal + tax
    \"\"\"
    subtotal = Decimal("0.00")
    for item in items:
        if item.quantity < 0:
            raise ValueError(f"Negative quantity for {item.sku}")
        subtotal += item.unit_price * item.quantity
    subtotal = _money(subtotal)

    discount_amount = Decimal("0.00")
    if discount is not None and discount.applies_to(subtotal):
        pct_disc = subtotal * (discount.percent_off / Decimal("100"))
        # BUG 1: flat_off is ignored when percent_off > 0 due to erroneous else branch
        if discount.percent_off > 0:
            discount_amount = _money(pct_disc)
        else:
            discount_amount = _money(discount.flat_off)

    # BUG 2: discounted_subtotal is not clamped to 0.00 when flat_off > subtotal
    discounted_subtotal = _money(subtotal - discount_amount)

    # BUG 3: tax is erroneously calculated on raw subtotal instead of discounted_subtotal
    tax = _money(subtotal * tax_rate)
    total = _money(discounted_subtotal + tax)

    return {
        "subtotal": subtotal,
        "discount": _money(subtotal - discounted_subtotal),
        "discounted_subtotal": discounted_subtotal,
        "tax": tax,
        "total": total,
    }
""",
    "tests/__init__.py": "",
    "tests/test_calculator.py": """import unittest
from decimal import Decimal

from src.billing import DiscountRule, LineItem, calculate_invoice


class TestInvoiceCalculator(unittest.TestCase):
    def test_basic_no_discount(self):
        items = [LineItem("A1", Decimal("25.00"), 2), LineItem("B2", Decimal("10.50"), 1)]
        inv = calculate_invoice(items, tax_rate=Decimal("0.10"))
        self.assertEqual(inv["subtotal"], Decimal("60.50"))
        self.assertEqual(inv["discount"], Decimal("0.00"))
        self.assertEqual(inv["tax"], Decimal("6.05"))
        self.assertEqual(inv["total"], Decimal("66.55"))

    def test_combined_percent_and_flat_discount_with_tax(self):
        items = [LineItem("PRO", Decimal("100.00"), 2)]
        rule = DiscountRule(code="VIP", percent_off=Decimal("10"), flat_off=Decimal("15.00"), min_subtotal=Decimal("100.00"))
        inv = calculate_invoice(items, discount=rule, tax_rate=Decimal("0.08"))
        # 200 - 10% (20) - 15 = 165.00; tax = 165 * 0.08 = 13.20; total = 178.20
        self.assertEqual(inv["subtotal"], Decimal("200.00"))
        self.assertEqual(inv["discount"], Decimal("35.00"))
        self.assertEqual(inv["discounted_subtotal"], Decimal("165.00"))
        self.assertEqual(inv["tax"], Decimal("13.20"))
        self.assertEqual(inv["total"], Decimal("178.20"))

    def test_discount_exceeding_subtotal_clamps_to_zero(self):
        items = [LineItem("MINI", Decimal("12.00"), 1)]
        rule = DiscountRule(code="GIFT25", flat_off=Decimal("25.00"))
        inv = calculate_invoice(items, discount=rule, tax_rate=Decimal("0.10"))
        self.assertEqual(inv["discounted_subtotal"], Decimal("0.00"))
        self.assertEqual(inv["discount"], Decimal("12.00"))
        self.assertEqual(inv["tax"], Decimal("0.00"))
        self.assertEqual(inv["total"], Decimal("0.00"))

    def test_min_subtotal_not_met(self):
        items = [LineItem("S1", Decimal("40.00"), 1)]
        rule = DiscountRule(code="BIG", percent_off=Decimal("20"), min_subtotal=Decimal("50.00"))
        inv = calculate_invoice(items, discount=rule, tax_rate=Decimal("0.05"))
        self.assertEqual(inv["discount"], Decimal("0.00"))
        self.assertEqual(inv["tax"], Decimal("2.00"))
        self.assertEqual(inv["total"], Decimal("42.00"))


if __name__ == "__main__":
    unittest.main()
""",
}


def setup_repo(dest: Path):
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    for rel, content in FILES.items():
        p = dest / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=dest, check=True)
    subprocess.run(["git", "config", "user.email", "sandbox@local.ai"], cwd=dest, check=True)
    subprocess.run(["git", "config", "user.name", "Local AI Sandbox"], cwd=dest, check=True)
    subprocess.run(["git", "add", "."], cwd=dest, check=True)
    subprocess.run(["git", "commit", "-q", "-m", "Initial sandbox commit with billing bugs"], cwd=dest, check=True)
    print(f"Created isolated sandbox repo at {dest}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dest", help="Destination directory for isolated sandbox repo")
    args = parser.parse_args()
    setup_repo(Path(args.dest).expanduser().resolve())


if __name__ == "__main__":
    main()
