"""Comparable selection and documentary provenance on an isolated database."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ipbox import storage
from ipbox.local_context import related_cases
from ipbox.procedure_truth import normalize_procedure
from ipbox.workspace_intake import create_intake


class ComparableContextTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        database = patch.object(storage, 'DB_PATH', Path(self.tmp.name) / 'comparables.db')
        database.start()
        self.addCleanup(database.stop)
        storage.init_db()
        self.families = []
        worklist = patch('ipbox.local_context.family_worklist', side_effect=lambda: self.families)
        worklist.start()
        self.addCleanup(worklist.stop)

    def family(self, fid='A', years=('2020', '2023'), lanes=('CF', 'RPC'), manual_city=''):
        with storage.db() as con:
            con.execute('INSERT INTO case_families(id,company_norm,company_display,manual_city) VALUES(?,?,?,?)',
                        (fid, fid, fid, manual_city))
        self.families.append({'family_id': fid, 'company': fid, 'region': 'Grand Est',
                              'sie': 'SIE Nancy', 'years': list(years), 'process_lanes': list(lanes),
                              'consultant_in_charge': 'Camille',
                              'activity': {'version': 'NAFRev2', 'division': '62', 'code': '62.01Z'}})

    def event(self, fid, procedure, year):
        event_type = {'CF': 'controle_fiscal', 'RPC': 'reclamation',
                      'CONTENTIEUX': 'saisine_ta', 'DIC': 'demande_information'}[procedure]
        with storage.db() as con:
            con.execute('INSERT INTO case_events(family_id,event_type,fiscal_years) VALUES(?,?,?)',
                        (fid, event_type, year))

    def document(self, cid, *, fid='A', procedure='RPC', year='2023', city='Nancy',
                 validated=1, quality='decision_admin', outcome='defavorable', event=True):
        with storage.db() as con:
            con.execute('''INSERT INTO cases(id,family_id,company,procedure_type,fiscal_years,
                           service_city,validated,source_quality,outcome) VALUES(?,?,?,?,?,?,?,?,?)''',
                        (cid, fid, fid, procedure, year, city, validated, quality, outcome))
            did = con.execute('INSERT INTO documents(case_id,filename) VALUES(?,?)',
                              (cid, cid + '.pdf')).lastrowid
        if event:
            self.event(fid, procedure, year)
        return did

    def motif(self, cid, *, status='confirmed', evidence_id=None, source_file=''):
        with storage.db() as con:
            return con.execute('''INSERT INTO motif_observations(case_id,category,submotive,fact,
                                  pages,human_status,evidence_id,source_file)
                                  VALUES(?,'NEXUS','Dépenses','Fait confirmé','2',?,?,?)''',
                               (cid, status, evidence_id, source_file)).lastrowid

    def related(self, **kwargs):
        return related_cases('region', 'Grand Est', **kwargs)

    def test_procedure_and_year_must_belong_to_the_same_process(self):
        self.family()
        self.document('CF2020', procedure='CF', year='2020')
        self.document('RPC2023')
        self.assertEqual(self.related(procedure='CF', year='2023')['total'], 0)

    def test_operational_annual_link_is_inferred_without_a_reviewed_document(self):
        self.family(years=('2020',), lanes=('CF',))
        self.event('A', 'CF', '2020')
        case = self.related(procedure='CF', year='2020')['cases'][0]
        self.assertEqual(case.get('matching_years'), ['2020'])
        self.assertEqual(case.get('annual_membership', {}).get('status'), 'inferred')
        self.assertEqual(case['documents'], [])

    def test_new_rpc_intake_year_remains_selectable_without_snapshot_years_or_documents(self):
        self.family(years=(), lanes=('RPC',))
        create_intake({'request_id': 'comparable-intake-2023', 'family_id': 'A',
                       'procedure': 'RPC', 'fiscal_years': '2023', 'stage_code': 'rpc_preparation'},
                      {'id': 'consultant'})
        for table in ('source_records', 'case_year_financials', 'cases', 'documents'):
            self.assertEqual(storage.rows('SELECT * FROM ' + table), [])
        for procedure in ('RPC', ''):
            with self.subTest(procedure=procedure):
                data = self.related(procedure=procedure, year='2023')
                self.assertEqual(data['total'], 1)
                case = data['cases'][0]
                self.assertEqual(case['matching_years'], ['2023'])
                self.assertEqual(case['annual_membership']['status'], 'inferred')
                self.assertEqual(case['documents'], [])
                self.assertEqual(case['motifs'], [])

    def test_explicit_reviewed_document_confirms_annual_link_without_an_event(self):
        self.family()
        self.document('RPC2023', event=False)
        case = self.related(procedure='RPC', year='2023')['cases'][0]
        self.assertEqual(case.get('matching_years'), ['2023'])
        self.assertEqual(case.get('annual_membership', {}).get('status'), 'confirmed')
        self.assertEqual(case.get('consultant_in_charge'), 'Camille')

    def test_litigation_portfolio_label_matches_the_canonical_filter(self):
        self.family(lanes=('Contentieux / TA',))
        self.document('TA2023', procedure='CONTENTIEUX')
        self.assertEqual(self.related(procedure='CONTENTIEUX', year='2023')['total'], 1)
        self.assertEqual(normalize_procedure('Contentieux / TA'), 'CONTENTIEUX')
        self.assertEqual(normalize_procedure('Contentieux TA / CAA'), 'CONTENTIEUX')

    def test_city_on_another_procedure_year_cannot_support_the_selected_perimeter(self):
        self.family()
        self.document('CFNancy2020', procedure='CF', year='2020')
        self.document('RPCMetz2023', city='Metz')
        self.assertEqual(related_cases('city', 'Nancy', procedure='RPC', year='2023')['total'], 0)
        case = related_cases('city', 'Metz', procedure='RPC', year='2023')['cases'][0]
        self.assertEqual(case.get('cities'), ['Metz'])
        self.assertEqual(case.get('city_basis'), 'validated_case')

    def test_city_filter_keeps_only_pieces_from_that_city_in_the_same_year_and_procedure(self):
        self.family()
        nancy = self.document('RPCNancy2023')
        self.document('RPCMetz2023', city='Metz')
        case = related_cases('city', 'Nancy', procedure='RPC', year='2023')['cases'][0]
        self.assertEqual([d['id'] for d in case['documents']], [nancy])

    def test_manual_city_is_an_explicit_override_for_the_family(self):
        self.family(manual_city='Épinal')
        self.document('RPCMetz2023', city='Metz')
        case = related_cases('city', 'Epinal', procedure='RPC', year='2023')['cases'][0]
        self.assertEqual(case.get('cities'), ['Épinal'])
        self.assertEqual(case.get('city_basis'), 'manual_family')
        self.assertEqual(related_cases('city', 'Metz', procedure='RPC', year='2023')['total'], 0)

    def test_prose_years_neither_supply_a_document_nor_qualify_its_city(self):
        self.family()
        self.event('A', 'RPC', '2023')
        self.document('Ambiguous', year='2019; courrier reçu en 2023', event=False)
        case = self.related(procedure='RPC', year='2023')['cases'][0]
        self.assertEqual(case['documents'], [])
        self.assertEqual(case.get('cities'), [])
        self.assertEqual(case.get('city_basis'), 'missing')
        self.assertEqual(related_cases('city', 'Nancy', procedure='RPC', year='2023')['total'], 0)

    def test_year_only_filter_cannot_use_a_context_year_from_the_portfolio_snapshot(self):
        self.family(years=('Courrier reçu en 2023',))
        self.document('Ambiguous', year='2019; courrier reçu en 2023', event=False)
        self.assertEqual(self.related(year='2023')['total'], 0)
        self.assertEqual(self.related()['total'], 1, 'global portfolio context remains available')

    def test_year_only_filter_retains_canonical_and_strict_reviewed_document_links(self):
        self.family('A')
        self.family('B')
        self.document('AReviewed', fid='A', event=False)
        self.event('B', 'CF', '2023')
        cases = self.related(year='2023')['cases']
        self.assertEqual([c['family_id'] for c in cases], ['A', 'B'])
        self.assertEqual([c['annual_membership']['status'] for c in cases], ['confirmed', 'inferred'])

    def test_a_family_missing_from_prefetch_is_loaded_without_a_key_error(self):
        self.family(years=('2023',), lanes=('CF',))
        self.event('A', 'CF', '2023')
        with patch('ipbox.local_context.bulk_journey_inputs', return_value={}):
            self.assertEqual(self.related(procedure='CF', year='2023')['total'], 1)

    def test_only_confirmed_adverse_reviewed_administrative_facts_are_rejection_motifs(self):
        self.family()
        accepted_document = self.document('Accepted')
        accepted_motif = self.motif('Accepted')
        variants = [('Submission', {'quality': 'taxpayer_submission'}),
                    ('Procedure', {'quality': 'procedure_admin'}),
                    ('UnreviewedImport', {'quality': 'imported_unreviewed'}),
                    ('Favorable', {'outcome': 'favorable'}),
                    ('NotReviewed', {'validated': 0})]
        for cid, options in variants:
            self.document(cid, **options)
            self.motif(cid)
        for cid, status in [('Proposed', 'proposed'), ('ValidatedOnly', 'validated')]:
            self.document(cid)
            self.motif(cid, status=status)
        case = self.related(procedure='RPC', year='2023')['cases'][0]
        self.assertEqual(len(case['motifs']), 1)
        self.assertEqual(case['motifs'][0].get('id'), accepted_motif)
        self.assertEqual(case['motifs'][0].get('case_id'), 'Accepted')
        self.assertEqual(case['motifs'][0]['document_ids'], [accepted_document])
        self.assertTrue(any(not d['validated'] for d in case['documents']))

    def test_motif_evidence_points_to_its_actual_document(self):
        self.family()
        actual = self.document('RPC2023')
        with storage.db() as con:
            con.execute("UPDATE documents SET filename='Renamed decision.pdf' WHERE id=?", (actual,))
            con.execute("INSERT INTO documents(case_id,filename) VALUES('RPC2023','Other attachment.pdf')")
            eid = con.execute("INSERT INTO evidence_proposals(case_id,document_id,page_no) VALUES('RPC2023',?,2)",
                              (actual,)).lastrowid
        self.motif('RPC2023', evidence_id=eid, source_file='Original decision.pdf')
        motif = self.related(procedure='RPC', year='2023')['cases'][0]['motifs'][0]
        self.assertEqual(motif['document_ids'], [actual])

    def test_a_renamed_legacy_document_keeps_its_unambiguous_case_motif(self):
        self.family()
        actual = self.document('RPC2023')
        self.motif('RPC2023', source_file='Original decision.pdf')
        with storage.db() as con:
            con.execute("UPDATE documents SET filename='Renamed decision.pdf' WHERE id=?", (actual,))
        motifs = self.related(procedure='RPC', year='2023')['cases'][0]['motifs']
        self.assertEqual(len(motifs), 1)
        self.assertEqual(motifs[0]['document_ids'], [actual])

    def test_an_ambiguous_legacy_filename_does_not_claim_an_unrelated_attachment(self):
        self.family()
        self.document('RPC2023')
        self.motif('RPC2023', source_file='Missing decision.pdf')
        with storage.db() as con:
            con.execute("INSERT INTO documents(case_id,filename) VALUES('RPC2023','Other attachment.pdf')")
        self.assertEqual(self.related(procedure='RPC', year='2023')['cases'][0]['motifs'], [])

    def test_summary_counts_only_presented_families_with_distinct_evidence_levels(self):
        self.family('A')
        self.family('B')
        self.family('C')
        self.document('AUnreviewed', fid='A', validated=0)
        self.document('BReviewed', fid='B')
        self.motif('BReviewed')
        self.document('CHidden', fid='C')
        self.motif('CHidden')
        data = self.related(limit=2)
        self.assertEqual((data['total'], data['shown']), (3, 2))
        self.assertEqual(data.get('summary'), {'shown': 2, 'with_documents': 2,
                                             'with_validated_documents': 1, 'with_motifs': 1})

    def test_activity_nomenclature_and_geography_remain_conjunctive(self):
        self.family()
        self.document('RPC2023')
        self.assertEqual(self.related(sie='SIE Nancy', sector='NAFRev2:62')['total'], 1)
        self.assertEqual(self.related(sie='SIE Nancy', sector='NAF2025:62')['total'], 0)
        self.assertEqual(self.related(city='Metz', activity='NAFRev2:62.01Z')['total'], 0)

    def test_family_exclusion_and_existing_pagination_limits_are_preserved(self):
        for number in range(52):
            self.family('F' + str(number).zfill(2))
        default = self.related(exclude='F00')
        self.assertEqual((default['total'], default['shown']), (51, 20))
        self.assertNotIn('F00', [c['family_id'] for c in default['cases']])
        capped = self.related(limit=100)
        self.assertEqual((capped['total'], capped['shown']), (52, 50))


if __name__ == '__main__':
    unittest.main()
