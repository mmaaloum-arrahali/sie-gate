"""Court filters preserve every explicitly named association without inventing a seat."""
import unittest
from ipbox import bi_engine


class CourtMappingTests(unittest.TestCase):
    def test_primary_and_additional_courts_are_available_as_exact_filters(self):
        self.assertTrue(callable(getattr(bi_engine, '_tribunal_values', None)))
        values = bi_engine._tribunal_values({'tribunal': 'CAA · juridiction à qualifier',
                                          'tribunals_all': ['CAA · juridiction à qualifier', 'TA Versailles', 'TA Versailles', '']})
        self.assertEqual(values, {'CAA · juridiction à qualifier', 'TA Versailles'})

    def test_missing_courts_do_not_produce_an_association(self):
        self.assertEqual(bi_engine._tribunal_values({'tribunal': '', 'tribunals_all': []}), set())


if __name__ == '__main__':
    unittest.main()
