"""The user-confirmed (M) convention records relationships, never legal merges."""
import sqlite3
import unittest
from contextlib import contextmanager
from unittest.mock import patch

from ipbox import identity, storage


class ParentMarkerTests(unittest.TestCase):
    def setUp(self):
        self.con = sqlite3.connect(':memory:')
        self.con.row_factory = sqlite3.Row
        self.con.executescript(storage.SCHEMA)
        self.addCleanup(self.con.close)

    def family(self, fid, display):
        self.con.execute('INSERT INTO case_families(id,company_norm,company_display) VALUES(?,?,?)',
                         (fid, identity._norm(display), display))

    def sync(self):
        self.assertTrue(callable(getattr(identity, 'sync_parent_markers', None)),
                        'Missing synchronization of the user-confirmed (M) convention')
        return identity.sync_parent_markers(self.con)

    def test_composite_parent_and_separate_subsidiary_remain_distinct(self):
        self.family('P', 'SOFINEX(M)-VALOREX')
        self.family('S', 'VALOREX')
        self.con.execute("INSERT INTO case_year_financials(family_id,fiscal_year,is_gain_claimed) VALUES('P',2023,1200)")
        before = [tuple(r) for r in self.con.execute('SELECT * FROM case_year_financials')]
        self.sync()
        group = self.con.execute('SELECT * FROM entity_groups').fetchone()
        self.assertEqual((group['id'], group['structure_status'], group['parent_label']),
                         ('GRP_SOFINEX', 'confirmed', 'SOFINEX'))
        roles = {r['family_id']: r['role'] for r in self.con.execute('SELECT * FROM entity_group_members')}
        self.assertEqual(roles, {'P': 'parent_company', 'S': 'operating_entity'})
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM case_families').fetchone()[0], 2)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM entity_aliases').fetchone()[0], 0)
        self.assertEqual(before, [tuple(r) for r in self.con.execute('SELECT * FROM case_year_financials')])

    def test_source_label_upgrades_existing_rule_and_is_idempotent(self):
        self.family('P', 'CBF')
        self.con.execute("INSERT INTO source_records(source_name,family_id,company) VALUES('tracker','P','CBF (M) - MADIC DIGITAL')")
        self.con.execute("INSERT INTO entity_groups(id,name,structure_type,structure_status,parent_label,operating_label) VALUES('GRP_MADIC','CBF / MADIC DIGITAL','parent_operating','inferred_from_label','CBF','MADIC DIGITAL')")
        self.con.execute("INSERT INTO entity_group_members(group_id,family_id,member_label,role,source) VALUES('GRP_MADIC','P','CBF','parent_taxpayer','Leyton opportunity: CBF - GROUPE MADIC; OneLaw: CBF (M) - MADIC DIGITAL.')")
        self.sync()
        self.sync()
        members = self.con.execute('SELECT * FROM entity_group_members').fetchall()
        self.assertEqual(len(members), 2)
        self.assertEqual(members[0]['role'], 'parent_company')
        self.assertIn('User confirmed', members[0]['source'])
        self.assertIn('(M)', members[0]['source'])
        self.assertIsNone(members[1]['family_id'])

    def test_only_literal_standalone_marker_is_accepted(self):
        for index, name in enumerate(['ACME (m) - OTHER', 'ACME ( M ) - OTHER', 'ACME(M)ATE', 'ACME M OTHER', 'ACME (MA) - OTHER']):
            self.family(str(index), name)
        self.sync()
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM entity_groups').fetchone()[0], 0)

    def test_new_parent_and_multiple_operating_mentions(self):
        self.family('P', 'NEW HOLDING (M) - FIRST / SECOND')
        self.sync()
        group = self.con.execute('SELECT * FROM entity_groups').fetchone()
        self.assertEqual(group['parent_label'], 'NEW HOLDING')
        related = self.con.execute('SELECT member_label FROM entity_group_members WHERE family_id IS NULL ORDER BY member_label').fetchall()
        self.assertEqual([r[0] for r in related], ['FIRST', 'SECOND'])

    def test_unrelated_manually_confirmed_member_role_is_preserved(self):
        self.family('P', 'CBF (M) - MADIC DIGITAL')
        self.family('X', 'OTHER')
        self.con.execute("INSERT INTO entity_groups(id,name,structure_status,parent_label) VALUES('GRP_MADIC','CBF / MADIC DIGITAL','confirmed','CBF')")
        self.con.execute("INSERT INTO entity_group_members(group_id,family_id,member_label,role,source) VALUES('GRP_MADIC','X','OTHER','legal_adviser','Manually confirmed by reviewer')")
        self.sync()
        member = self.con.execute("SELECT * FROM entity_group_members WHERE family_id='X'").fetchone()
        self.assertEqual((member['role'], member['source']), ('legal_adviser', 'Manually confirmed by reviewer'))

    def test_composite_normalized_display_can_use_linked_raw_source(self):
        self.family('P', 'ISP PILOTE ISP SYSTEM')
        self.con.execute("INSERT INTO source_records(source_name,family_id,company) VALUES('tracker','P','ISP PILOTE(M)-ISP SYSTEM')")
        self.sync()
        parent = self.con.execute("SELECT family_id FROM entity_group_members WHERE role='parent_company'").fetchone()
        self.assertEqual(parent['family_id'], 'P')

    def test_repeated_full_reconciliation_keeps_manual_members_and_no_duplicate_mentions(self):
        self.family('P', 'CBF (M) - MADIC DIGITAL')
        self.family('X', 'OTHER')
        self.con.execute("INSERT INTO entity_groups(id,name,parent_label) VALUES('GRP_MADIC','CBF','CBF')")
        self.con.execute("INSERT INTO entity_group_members(group_id,family_id,member_label,role,source) VALUES('GRP_MADIC','X','OTHER','legal_adviser','Manually confirmed')")
        @contextmanager
        def connection():
            yield self.con
        with patch.object(identity, 'db', connection):
            identity.reconcile_identity()
            identity.reconcile_identity()
        members = self.con.execute("SELECT * FROM entity_group_members WHERE group_id='GRP_MADIC'").fetchall()
        self.assertEqual(len(members), 3)
        self.assertEqual(next(m['role'] for m in members if m['family_id'] == 'X'), 'legal_adviser')

    def test_marker_does_not_downgrade_documented_fiscal_roles(self):
        self.family('P', 'GDLX (M) - ALX TECHNOLOGIES')
        rule = next(r for r in identity.GROUP_RULES if r['id'] == 'GRP_GDLX')
        self.con.execute("INSERT INTO entity_groups(id,name,structure_type,structure_status,parent_label) VALUES('GRP_GDLX','GDLX','fiscal_integration','confirmed','GDLX')")
        self.con.execute("INSERT INTO entity_group_members(group_id,family_id,member_label,role,relation,source) VALUES('GRP_GDLX','P','GDLX','parent_taxpayer','fiscal_integration',?)", (rule['source'],))
        self.sync()
        member = self.con.execute("SELECT * FROM entity_group_members WHERE family_id='P'").fetchone()
        self.assertEqual((member['role'], member['relation'], member['source']),
                         ('parent_taxpayer', 'fiscal_integration', rule['source']))


if __name__ == '__main__':
    unittest.main()
