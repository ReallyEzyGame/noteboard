"""Unit tests for pure-Python calendar recurrence calculation and edge cases."""

from __future__ import annotations

import ast
import unittest
from datetime import date
from pathlib import Path

from noteboard.features.tasks.model import RecurrenceFrequency, RecurrenceRule
from noteboard.features.tasks.recurrence import (
    RecurrenceEngine,
    clamp_day_of_month,
    compute_next_due_date,
)


class TestRecurrenceEngine(unittest.TestCase):
    """Verifies calendar recurrence math across month-ends, leap years, and intervals."""

    def test_daily_and_weekly_intervals(self) -> None:
        daily = RecurrenceRule(frequency=RecurrenceFrequency.DAILY, interval_value=1)
        self.assertEqual(compute_next_due_date(date(2026, 12, 31), daily), date(2027, 1, 1))

        every_3_days = RecurrenceRule(frequency=RecurrenceFrequency.DAILY, interval_value=3)
        self.assertEqual(compute_next_due_date(date(2026, 2, 27), every_3_days), date(2026, 3, 2))

        biweekly = RecurrenceRule(frequency=RecurrenceFrequency.WEEKLY, interval_value=2)
        self.assertEqual(compute_next_due_date(date(2026, 5, 1), biweekly), date(2026, 5, 15))

    def test_monthly_standard_and_short_month_clamping(self) -> None:
        monthly = RecurrenceRule(frequency=RecurrenceFrequency.MONTHLY, interval_value=1)

        # Scenario 2: 5th of month -> 5th of following month
        self.assertEqual(compute_next_due_date(date(2026, 4, 5), monthly), date(2026, 5, 5))

        # 31st -> 28th in non-leap February
        self.assertEqual(compute_next_due_date(date(2026, 1, 31), monthly), date(2026, 2, 28))

        # 31st -> 29th in leap-year February (2028)
        self.assertEqual(compute_next_due_date(date(2028, 1, 31), monthly), date(2028, 2, 29))

        # 31st -> 30th in April
        self.assertEqual(compute_next_due_date(date(2026, 3, 31), monthly), date(2026, 4, 30))

        # December -> January year boundary rollover
        self.assertEqual(compute_next_due_date(date(2026, 12, 31), monthly), date(2027, 1, 31))

        # Multi-month interval across year boundary into February
        quarterly = RecurrenceRule(frequency=RecurrenceFrequency.MONTHLY, interval_value=3)
        self.assertEqual(compute_next_due_date(date(2026, 11, 30), quarterly), date(2027, 2, 28))

    def test_yearly_leap_day_clamping(self) -> None:
        yearly = RecurrenceRule(frequency=RecurrenceFrequency.YEARLY, interval_value=1)
        # Leap day + 1 year -> Feb 28
        self.assertEqual(compute_next_due_date(date(2024, 2, 29), yearly), date(2025, 2, 28))

        every_4_years = RecurrenceRule(frequency=RecurrenceFrequency.YEARLY, interval_value=4)
        # Leap day + 4 years -> Feb 29
        self.assertEqual(
            compute_next_due_date(date(2024, 2, 29), every_4_years),
            date(2028, 2, 29),
        )

    def test_end_date_inclusive_and_cutoff(self) -> None:
        rule_exact = RecurrenceRule(
            frequency=RecurrenceFrequency.WEEKLY,
            interval_value=1,
            end_date=date(2026, 6, 8),
        )
        # Next date equals end_date -> still valid
        self.assertEqual(
            RecurrenceEngine.compute_next_due_date(date(2026, 6, 1), rule_exact),
            date(2026, 6, 8),
        )
        # Next date exceeds end_date -> returns None
        self.assertIsNone(
            RecurrenceEngine.compute_next_due_date(date(2026, 6, 2), rule_exact)
        )

    def test_invalid_inputs_raise_value_error(self) -> None:
        bad_rule = RecurrenceRule(frequency=RecurrenceFrequency.DAILY, interval_value=0)
        with self.assertRaises(ValueError):
            compute_next_due_date(date(2026, 1, 1), bad_rule)

        with self.assertRaises(ValueError):
            clamp_day_of_month(2026, 13, 1)

        with self.assertRaises(ValueError):
            clamp_day_of_month(2026, 1, 0)

    def test_recurrence_module_has_zero_gtk_or_sqlite_imports(self) -> None:
        """Architecture seam check: recurrence.py must have no UI or DB imports."""
        recurrence_file = (
            Path(__file__).resolve().parents[2]
            / "src"
            / "noteboard"
            / "features"
            / "tasks"
            / "recurrence.py"
        )
        tree = ast.parse(recurrence_file.read_text(encoding="utf-8"))
        forbidden = {"sqlite3", "gi", "Gtk", "Adw"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    self.assertNotIn(root, forbidden)
            elif isinstance(node, ast.ImportFrom) and node.module:
                root = node.module.split(".")[0]
                self.assertNotIn(root, forbidden)
                for alias in node.names:
                    self.assertNotIn(alias.name, forbidden)


if __name__ == "__main__":
    unittest.main()
