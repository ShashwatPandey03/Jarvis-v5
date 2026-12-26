"""Independent unittest suite for sample_app.calculator (runs inside Docker sandbox)."""

import unittest

from sample_app.calculator import add, average, calculate_total, multiply, safe_divide


class TestCalculator(unittest.TestCase):
    # Regression checks (already working)
    def test_add_positive_and_negative(self) -> None:
        self.assertEqual(add(2, 3), 5)
        self.assertEqual(add(-4, 1), -3)

    def test_average_values(self) -> None:
        self.assertAlmostEqual(average([10, 20, 30]), 20.0)

    def test_average_empty_raises(self) -> None:
        with self.assertRaises(ValueError):
            average([])

    # Buggy behavior checks (expected to fail on baseline)
    def test_multiply_basic(self) -> None:
        self.assertEqual(multiply(5, 3), 15)
        self.assertEqual(multiply(0, 9), 0)
        self.assertEqual(multiply(-2, 4), -8)

    def test_calculate_total_no_discount(self) -> None:
        self.assertAlmostEqual(calculate_total(25.0, 4), 100.0)

    def test_calculate_total_with_discount(self) -> None:
        self.assertAlmostEqual(calculate_total(50.0, 2, discount_pct=10.0), 90.0)

    def test_calculate_total_negative_inputs(self) -> None:
        with self.assertRaises(ValueError):
            calculate_total(-10.0, 2)
        with self.assertRaises(ValueError):
            calculate_total(10.0, -1)
        with self.assertRaises(ValueError):
            calculate_total(10.0, 1, discount_pct=120.0)

    def test_safe_divide_normal(self) -> None:
        self.assertAlmostEqual(safe_divide(10, 2), 5.0)

    def test_safe_divide_zero_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            safe_divide(10, 0)


if __name__ == "__main__":
    unittest.main()
