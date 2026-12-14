"""Exclusive rejection axes preserve documentary evidence and consultant choices."""
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from ipbox import analytics, motif_taxonomy, storage


class RejectionClassificationTests(unittest.TestCase):
    def classify(self, *args, **kwargs):
        classifier = getattr(motif_taxonomy, 'rejection_classification', None)
        self.assertTrue(callable(classifier), 'Exclusive rejection classification is missing')
        return classifier(*args, **kwargs)

    def test_explicit_categories_have_exactly_one_axis_despite_transversal_wording(self):
        examples = [
            ('Nexus / lien dépenses-actif', 'Lien R&D et dépenses', 'Financier'),
            ('R&D éligible', 'Dépenses de personnel', 'Technique'),
            ('Originalité / droit d’auteur', 'Valorisation du logiciel', 'Technique'),
            ('Nature des revenus / concession', 'Originalité du contrat', 'Financier'),
            ('Revenus éligibles', 'R&D', 'Financier'),
            ('Calcul du résultat net', 'Personnel de recherche', 'Financier'),
            ('Formel / procédure', 'Réclamation hors délai', 'Procédural'),
            ('Formel', '', 'Procédural'),
        ]
        for category, fact, expected in examples:
            with self.subTest(category=category):
                result = self.classify(category, fact=fact)
                self.assertEqual(result['axis'], expected)
                self.assertEqual(result['basis'], 'category')
                self.assertIsInstance(result['reason'], str)

    def test_documentary_classification_uses_only_an_unambiguous_documented_subject(self):
        examples = [
            ('Personnel R&D', 'Les qualifications et fonctions du personnel ne sont pas précisées.', 'Technique'),
            ('Contrats', 'Les revenus de concession ne sont pas rapprochés de la comptabilité.', 'Financier'),
            ('Calcul', 'Le résultat net éligible n’est pas justifié.', 'Financier'),
            ('Nexus', 'Le lien entre les dépenses de R&D et le logiciel n’est pas établi.', 'Financier'),
            ('Recevabilité', 'La date de dépôt de la réclamation manque.', 'Procédural'),
            ('Annexes', 'Les annexes ne sont pas transmises.', 'À qualifier'),
            ('Plusieurs objets', 'L’originalité et la ventilation des revenus ne sont pas justifiées.', 'À qualifier'),
            ('Originalité', 'L’adoption de cette architecture ne suffit pas à démontrer son originalité.', 'Technique'),
        ]
        for subject, fact, expected in examples:
            with self.subTest(subject=subject):
                result = self.classify('Justificatifs / traçabilité', subject, fact)
                self.assertEqual(result['axis'], expected)
                self.assertEqual(result['basis'], 'unqualified' if expected == 'À qualifier' else 'documented_subject')

    def test_procedural_flag_survives_manual_reclassification(self):
        automatic = self.classify('Formel / procédure', 'Délai', 'Déposée hors délai')
        manual = self.classify('Formel / procédure', manual_axis='Technique')
        self.assertEqual(automatic['axis'], 'Procédural')
        self.assertTrue(automatic['procedural'])
        self.assertEqual(manual['axis'], 'Technique')
        self.assertEqual(manual['basis'], 'manual')
        self.assertTrue(manual['procedural'])

    def test_canonical_manual_axis_wins_and_empty_value_resets_to_automatic(self):
        for axis in ('Technique', 'Financier', 'Procédural'):
            result = self.classify('Nexus', manual_axis=axis)
            self.assertEqual((result['axis'], result['basis']), (axis, 'manual'))
        self.assertEqual(self.classify('Nexus', manual_axis='')['axis'], 'Financier')

    def test_manual_values_are_strict_and_unknown_categories_stay_unqualified(self):
        for value in ('Technique,Financier', 'technique', ' Technique ', 'À qualifier', 'Autre', None, 1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.classify('Nexus', manual_axis=value)
        self.assertEqual(self.classify('Autre thème')['axis'], 'À qualifier')

    def test_legacy_navigation_can_remain_multiaxis_while_rejection_is_exclusive(self):
        fact = 'L’originalité et la ventilation des revenus ne sont pas démontrées.'
        self.assertEqual(motif_taxonomy.project_motif('Justificatifs / traçabilité', fact=fact)['families'], ['Technique', 'Financier'])
        self.assertEqual(self.classify('Justificatifs / traçabilité', fact=fact)['axis'], 'À qualifier')


class RejectionAxisStorageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        override = patch.object(storage, 'DB_PATH', Path(temp.name) / 'rejection.db')
        override.start()
        self.addCleanup(override.stop)

    def seed(self):
        storage.init_db()
        with storage.db() as con:
            con.execute("INSERT INTO case_families(id,company_norm,company_display) VALUES('IP','IP','Client')")
            for case_id, mid in [('SOURCE1', 101), ('SOURCE2', 102)]:
                con.execute("INSERT INTO cases(id,family_id,company,validated,outcome,source_quality,source_file) VALUES(?,'IP','Client',1,'defavorable','decision_admin','source.pdf')", (case_id,))
                con.execute("INSERT INTO motif_observations(id,case_id,category,submotive,fact,pages,human_status) VALUES(?,?,'Nexus','Lien direct','Fait source inchangé','4','confirmed')", (mid, case_id))

    def test_migration_is_repeatable_and_does_not_rewrite_source_facts(self):
        with closing(sqlite3.connect(storage.DB_PATH)) as con:
            con.execute('CREATE TABLE motif_observations(id INTEGER PRIMARY KEY,case_id TEXT,category TEXT,submotive TEXT,fact TEXT)')
            con.execute("INSERT INTO motif_observations VALUES(1,NULL,'Nexus','Lien direct','Fait historique')")
            con.commit()
        storage.init_db()
        storage.init_db()
        result = storage.row('SELECT * FROM motif_observations WHERE id=1')
        self.assertIn('rejection_axis', result)
        self.assertEqual(result['rejection_axis'], '')
        self.assertEqual((result['category'], result['submotive'], result['fact']), ('Nexus', 'Lien direct', 'Fait historique'))

    def test_edit_persists_manual_axis_on_exact_source_and_other_edits_keep_it(self):
        self.seed()
        result = analytics.update_motif(101, {'rejection_axis': 'Technique'})
        by_id = {m['id']: m for m in result['raw_motifs']}
        self.assertEqual(by_id[101].get('rejection_axis'), 'Technique')
        self.assertEqual(by_id[101].get('rejection_classification', {}).get('axis'), 'Technique')
        self.assertEqual(by_id[102].get('rejection_axis'), '')
        self.assertEqual(by_id[102].get('rejection_classification', {}).get('axis'), 'Financier')
        analytics.update_motif(101, {'reading_note': 'Relecture'})
        source = storage.row('SELECT * FROM motif_observations WHERE id=101')
        self.assertEqual(source['rejection_axis'], 'Technique')
        self.assertEqual((source['case_id'], source['category'], source['fact'], source['pages']), ('SOURCE1', 'Nexus', 'Fait source inchangé', '4'))

    def test_reset_restores_automatic_and_invalid_axis_cannot_partially_update(self):
        self.seed()
        analytics.update_motif(101, {'rejection_axis': 'Procédural'})
        analytics.update_motif(101, {'rejection_axis': ''})
        result = analytics.family_user_detail('IP')
        source = next(m for m in result['raw_motifs'] if m['id'] == 101)
        self.assertEqual(source.get('rejection_classification', {}).get('axis'), 'Financier')
        before = storage.row('SELECT * FROM motif_observations WHERE id=101')
        with self.assertRaises(ValueError):
            analytics.update_motif(101, {'rejection_axis': 'Les deux', 'fact': 'Must not be saved'})
        self.assertEqual(storage.row('SELECT * FROM motif_observations WHERE id=101'), before)

    def test_update_route_returns_bad_request_without_writing_invalid_axis(self):
        from ipbox import server
        self.seed()
        handler = object.__new__(server.Handler)
        handler.path = '/api/motifs/101/update'
        handler.body_json = lambda: {'rejection_axis': 'technique', 'fact': 'Invalid edit'}
        handler.send_json = lambda payload, status=200: (payload, status)
        result, status = handler.do_POST()
        self.assertEqual(status, 400)
        self.assertEqual(result['error'], 'invalid_motif')
        self.assertEqual(storage.row('SELECT fact FROM motif_observations WHERE id=101')['fact'], 'Fait source inchangé')


if __name__ == '__main__':
    unittest.main()
