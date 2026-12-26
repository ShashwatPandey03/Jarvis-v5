import unittest

from intervals import merge


class MergeTest(unittest.TestCase):
    def test_unsorted(self):
        self.assertEqual(merge([(5, 7), (1, 3)]), [(1, 3), (5, 7)])

    def test_touching(self):
        self.assertEqual(merge([(1, 3), (3, 4)]), [(1, 4)])

    def test_contained(self):
        self.assertEqual(merge([(1, 10), (2, 3)]), [(1, 10)])
