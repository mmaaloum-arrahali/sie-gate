import unittest
from unittest.mock import patch

from ipbox import workspace_overview as service


class OverviewTests(unittest.TestCase):
    def fixtures(self, **extra):
        values = dict(
            families=[{'family_id': 'A', 'lifecycle': 'en_cours', 'has_pdf': True,
                       'has_probative_document': False, 'priority': {'required_now': True}},
                      {'family_id': 'B', 'lifecycle': 'cloture', 'has_pdf': False,
                       'has_probative_document': True}],
            finance={'kpis': [{'key': key, 'amount': value} for key, value in
                     [('tracked', 100), ('active', 40), ('secured', 20), ('adverse', 40),
                      ('contested', 30), ('refunded', 10)]]},
            financials=[{'family_id': 'A', 'money_known': True},
                        {'family_id': 'A', 'money_known': False}],
            documents=[{'document_id': 1, 'case_id': 'c1', 'family_id': 'A',
                        'inspector': ' Alice ', 'sie': 'SIE Paris', 'service': 'DRFIP',
                        'analysis_status': 'review', 'validated': 0},
                       {'document_id': 2, 'case_id': None, 'family_id': None},
                       {'document_id': 3, 'case_id': 'c3', 'family_id': 'deleted',
                        'inspector': 'Someone else'}],
            pages={1: [{'page': 1, 'text': 'source'}, {'page': 2, 'text': 'source'}],
                   2: [{'page': 1, 'text': '  '}]},
            lessons=[{'document_id': 1, 'family_id': 'A', 'topic': 'nexus'},
                     {'document_id': 1, 'family_id': 'A', 'topic': 'nexus'},
                     {'document_id': 3, 'family_id': 'deleted', 'topic': 'nexus'}],
            cards=[{'validated': 1}, {'validated': 0}],
            alerts=[{'status': 'open'}, {'status': 'resolved'}, {'status': 'dismissed'}])
        values.update(extra)
        return values

    def test_canonical_amounts_and_family_counts(self):
        result = service.build_overview(**self.fixtures())
        self.assertEqual(result['portfolio'], dict(families=2, active=1, priority=1,
                                                  documented=1, without_probative=1))
        self.assertEqual(result['portfolio']['documented'] + result['portfolio']['without_probative'], 2)
        only_pdf = service.build_overview([self.fixtures()['families'][0]])
        self.assertEqual(only_pdf['portfolio']['documented'], 0)
        self.assertEqual(result['finance'], dict(tracked=100, active=40, secured=20,
                         adverse=40, contested=30, known_families=1, unknown_families=1))

    def test_duplicate_family_does_not_inflate_counts(self):
        data = self.fixtures()
        data['families'].append(dict(data['families'][0]))
        self.assertEqual(service.build_overview(**data)['portfolio'],
                         dict(families=2, active=1, priority=1, documented=1, without_probative=1))

    def test_document_counts_are_documents_not_cases_or_pages(self):
        result = service.build_overview(**self.fixtures())
        self.assertEqual(result['documents'], dict(total=3, indexed=1, analyzed=0, unassigned=1, needs_review=1))
        self.assertEqual(result['actors'], dict(inspectors=1, sies=1, directions=1))
        self.assertEqual(result['learning']['readings'], 2)
        self.assertEqual(result['learning']['documents'], 1)
        self.assertEqual(result['learning']['topics'][0],
                         dict(key='nexus', label=service.TOPICS['nexus'], families=1, readings=2))
        self.assertEqual(result['learning']['published'], 1)

    def test_priority_includes_high_band_without_required_now(self):
        data = self.fixtures()
        data['families'][1]['priority'] = {'band': 'haute', 'required_now': False}
        result = service.build_overview(**data)
        self.assertEqual(result['portfolio']['priority'], 2)

    def test_global_quality_is_hidden_for_consultants(self):
        self.assertIsNone(service.build_overview(**self.fixtures())['quality'])
        self.assertEqual(service.build_overview(**self.fixtures(), role='manager')['quality'],
                         {'open_alerts': 1})

    def test_unavailable_sections_never_become_zero(self):
        result = service.build_overview(None)
        for key in ('portfolio', 'finance', 'documents', 'learning', 'actors', 'quality'):
            self.assertIsNone(result[key])

    def test_excluded_fiscal_documents_never_seed_actors_or_lessons(self):
        data = self.fixtures()
        data['documents'][0]['fiscal_scheme'] = 'CIR'
        result = service.build_overview(**data)
        self.assertEqual(result['documents']['total'], 3)
        self.assertEqual(result['learning']['readings'], 0)
        self.assertEqual(result['actors']['inspectors'], 0)

    def test_published_card_failure_preserves_documentary_readings(self):
        result = service.build_overview(**self.fixtures(cards=None))
        self.assertIsNone(result['learning']['published'])
        self.assertEqual(result['learning']['readings'], 2)

    def test_route_uses_verified_actor_and_separates_cached_roles(self):
        from ipbox import server
        handler = object.__new__(server.Handler)
        handler.path = '/api/workspace/overview'
        handler.send_json = lambda data, status=200: (data, status)
        keys = []
        def cached(key, ttl, loader):
            keys.append(key)
            self.assertEqual(ttl, 15)
            return loader()
        for role in ('manager', 'consultant'):
            with patch.object(server.consultant_portal, 'enabled', return_value=False), \
                 patch.object(server, '_request_actor', return_value={'id': 'same', 'role': role}), \
                 patch.object(server, '_cached', side_effect=cached), \
                 patch.object(service, 'overview_payload', return_value={'role': role}) as payload:
                self.assertEqual(handler.do_GET(), ({'role': role}, 200))
                payload.assert_called_once_with(role)
        self.assertNotEqual(keys[0], keys[1])

    def test_consultant_loader_never_queries_global_alerts(self):
        queries = []
        def query(sql, params=()):
            queries.append(sql)
            if 'scope_quality_alerts' in sql:
                self.fail('Consultant queried governance alerts')
            return []
        with patch.object(service, 'rows', side_effect=query), \
             patch.object(service, 'family_worklist', return_value=[]), \
             patch.object(service, 'portfolio_kpis', return_value={'kpis': []}), \
             patch.object(service, 'financial_rows', return_value=[]), \
             patch.object(service, 'load_lessons', return_value={'entries': []}):
            self.assertIsNone(service.overview_payload('consultant')['quality'])
        self.assertTrue(queries)


if __name__ == '__main__':
    unittest.main()
