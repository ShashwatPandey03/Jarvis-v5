import unittest

from inventory.pricing import order_total
from inventory.stock import Stock


class InventoryTest(unittest.TestCase):
    def test_add_accumulates(self):
        s = Stock()
        s.add("a", 2)
        s.add("a", 3)
        self.assertEqual(s.count("a"), 5)

    def test_remove_too_many(self):
        s = Stock()
        s.add("a", 1)
        with self.assertRaises(ValueError):
            s.remove("a", 2)

    def test_total_uses_quantity(self):
        self.assertEqual(order_total([(10, 3), (2.5, 2)], 0.1), 38.5)
