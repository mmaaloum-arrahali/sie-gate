"""Local-context query forwarding through the real handler, without a server or database."""
import unittest
from unittest.mock import patch

from ipbox.server import Handler


@patch('ipbox.consultant_portal.enabled', return_value=False)
class ComparableHttpTests(unittest.TestCase):
    def get(self, query):
        handler = object.__new__(Handler)
        handler.path = '/api/local-context?scope_type=region&scope_value=Grand%20Est&' + query
        handler.send_json = lambda data, status=200: (data, status)

        def related(scope_type, scope_value, **filters):
            return {'scope_type': scope_type, 'scope_value': scope_value,
                    'shown': int(filters.get('limit', 20))}

        with patch('ipbox.local_context.related_cases', side_effect=related):
            return handler.do_GET()

    def test_load_fifty_reaches_the_comparable_service(self, _mode):
        data, status = self.get('limit=50')
        self.assertEqual(status, 200)
        self.assertEqual(data['shown'], 50)
        self.assertEqual(data['scope_value'], 'Grand Est')

    def test_missing_limit_retains_twenty(self, _mode):
        data, status = self.get('')
        self.assertEqual((data['shown'], status), (20, 200))

    def test_invalid_limit_returns_a_scope_error(self, _mode):
        data, status = self.get('limit=invalid')
        self.assertEqual(status, 400)
        self.assertEqual(data['error'], 'invalid_scope')

    def test_direct_entry_options_include_canonical_fiscal_years(self, _mode):
        handler = object.__new__(Handler)
        handler.path = '/api/options'
        handler.send_json = lambda data, status=200: (data, status)
        with patch('ipbox.server._cached', return_value={'years': ['2023', '2020']}), \
                patch('ipbox.server.active_family_ids', return_value=set()), \
                patch('ipbox.server.rows', return_value=[]), \
                patch('ipbox.server.theme_catalog', return_value={'themes': []}):
            data, status = handler.do_GET()
        self.assertEqual(status, 200)
        self.assertEqual(data.get('years'), ['2023', '2020'])


if __name__ == '__main__':
    unittest.main()
