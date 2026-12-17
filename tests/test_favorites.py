"""Favourite-list rules: duplicates, limits, removal and reordering."""

import unittest

import fixtures  # noqa: F401  (puts the project on sys.path)
from weather_dashboard.controllers import favorites as favs
from weather_dashboard.models import Place

A = Place("Durban", "South Africa", -29.86, 31.02)
B = Place("Tokyo", "Japan", 35.69, 139.69)
C = Place("London", "Canada", 42.98, -81.23, "Ontario")
D = Place("Lima", "Peru", -12.05, -77.04)
A_RENAMED = Place("eThekwini", "ZA", -29.861, 31.024, "KwaZulu-Natal")  # same spot as A
LONDON_UK = Place("London", "United Kingdom", 51.51, -0.13, "England")  # same name as C


class AddRemoveTests(unittest.TestCase):
    def test_add_appends_in_order(self):
        self.assertEqual(favs.add(favs.add((), A), B), (A, B))

    def test_duplicates_are_by_location_not_name(self):
        self.assertEqual(favs.add((A,), A), (A,))
        self.assertEqual(favs.add((A,), A_RENAMED), (A,))  # same place, other name
        self.assertEqual(favs.add((C,), LONDON_UK), (C, LONDON_UK))  # same name, other place

    def test_full_list_is_unchanged(self):
        full = (A, B, C)
        self.assertIs(favs.add(full, D, limit=3), full)
        self.assertEqual(favs.add(full, D, limit=4), (A, B, C, D))

    def test_remove(self):
        self.assertEqual(favs.remove((A, B, C), B), (A, C))
        self.assertEqual(favs.remove((A, B), A_RENAMED), (B,))  # removal also by location
        self.assertEqual(favs.remove((A,), D), (A,))
        self.assertEqual(favs.remove((), A), ())

    def test_contains(self):
        self.assertTrue(favs.contains((A, B), A_RENAMED))
        self.assertFalse(favs.contains((A, B), C))
        self.assertFalse(favs.contains((A,), None))

    def test_unique_keeps_the_first_and_its_order(self):
        self.assertEqual(favs.unique([B, A, A_RENAMED, B, C]), (B, A, C))
        self.assertEqual(favs.unique([]), ())


class ReorderTests(unittest.TestCase):
    ITEMS = (A, B, C, D)

    def test_move_forward_and_back(self):
        self.assertEqual(favs.move(self.ITEMS, 0, 2), (B, C, A, D))
        self.assertEqual(favs.move(self.ITEMS, 3, 0), (D, A, B, C))
        self.assertEqual(favs.move(self.ITEMS, 1, 1), self.ITEMS)

    def test_out_of_range_targets_are_clamped(self):
        self.assertEqual(favs.move(self.ITEMS, 0, 99), (B, C, D, A))
        self.assertEqual(favs.move(self.ITEMS, 3, -5), (D, A, B, C))

    def test_invalid_source_changes_nothing(self):
        for index in (-1, 4, 99):
            with self.subTest(index=index):
                self.assertIs(favs.move(self.ITEMS, index, 0), self.ITEMS)

    def test_move_by_step(self):
        self.assertEqual(favs.move_by(self.ITEMS, B, -1), (B, A, C, D))
        self.assertEqual(favs.move_by(self.ITEMS, B, 1), (A, C, B, D))
        self.assertEqual(favs.move_by(self.ITEMS, A, -1), self.ITEMS)  # already first
        self.assertEqual(favs.move_by(self.ITEMS, D, 1), self.ITEMS)  # already last
        self.assertIs(favs.move_by(self.ITEMS, LONDON_UK, 1), self.ITEMS)  # not a favourite

    def test_moves_never_lose_or_duplicate_items(self):
        for old in range(4):
            for new in range(-1, 6):
                moved = favs.move(self.ITEMS, old, new)
                self.assertEqual(sorted(p.key for p in moved), sorted(p.key for p in self.ITEMS))


if __name__ == "__main__":
    unittest.main()
