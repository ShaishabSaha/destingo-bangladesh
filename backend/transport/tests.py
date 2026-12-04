from decimal import Decimal

from django.test import TestCase

from core.testing import make_company
from transport.services import FareError, calculate_fare, search_trips


class FareTests(TestCase):
    def setUp(self):
        self.w = make_company()

    def test_fare_rule(self):
        r = self.w["route"]
        self.assertEqual(calculate_fare(r, 1, 2, 1), Decimal("15.00"))  # max(min 15, 10+5)
        self.assertEqual(calculate_fare(r, 1, 4, 1), Decimal("25.00"))  # 10 + 5*3
        self.assertEqual(calculate_fare(r, 1, 4, 2), Decimal("50.00"))

    def test_invalid_inputs(self):
        r = self.w["route"]
        with self.assertRaises(FareError):
            calculate_fare(r, 3, 2, 1)
        with self.assertRaises(FareError):
            calculate_fare(r, 2, 2, 1)
        with self.assertRaises(FareError):
            calculate_fare(r, 1, 2, 0)
        with self.assertRaises(FareError):
            calculate_fare(r, 1, 2, 99)


class SearchTests(TestCase):
    def setUp(self):
        self.w = make_company()

    def test_finds_route_in_order(self):
        trips = search_trips("gabtoli", "motijheel")
        self.assertEqual(len(trips), 1)
        self.assertEqual(trips[0]["fare"], Decimal("25.00"))
        self.assertEqual(trips[0]["hops"], 3)

    def test_reverse_direction_not_matched(self):
        self.assertEqual(search_trips("Motijheel", "Gabtoli"), [])

    def test_unpublished_and_unapproved_hidden(self):
        r = self.w["route"]
        r.is_published = False
        r.save()
        self.assertEqual(search_trips("Gabtoli", "Motijheel"), [])
        r.is_published = True
        r.save()
        self.w["company"].status = "pending"
        self.w["company"].save()
        self.assertEqual(search_trips("Gabtoli", "Motijheel"), [])

    def test_match_by_coordinates(self):
        trips = search_trips("Some Place", "Another Place", (23.7805, 90.3405), (23.7335, 90.4172))
        self.assertEqual(len(trips), 1)

    def test_no_invented_results(self):
        self.assertEqual(search_trips("Nowhere", "Elsewhere"), [])
