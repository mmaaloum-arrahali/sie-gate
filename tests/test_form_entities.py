import unittest
from ipbox.admin_units import administration_parts, form_entity, form_label


class FormEntitiesTests(unittest.TestCase):
    def test_equivalent_names_and_roundtrip(self):
        for a,b,kind in [
            ('Service des impôts des entreprises de Marseille République','S.I.E. Marseille Republique','sie'),
            ('Tribunal administratif de Nîmes','T.A. Nimes','tribunal'),
            ('Direction régionale des finances publiques de Bretagne','DRFIP Bretagne','direction'),
            ('Pôle de gestion fiscale','POLE GESTION FISCALE','pole'),
            ('Pôle de contrôle et d’expertise de Nancy','PCE de Nancy','pole')]:
            with self.subTest(name=a):
                expected=form_entity(kind,b)
                self.assertEqual(form_entity('service',a),expected)
                self.assertEqual(form_entity(kind,expected['name']),expected)

    def test_distinct_units(self):
        self.assertNotEqual(form_entity('tribunal','TA Nantes'),form_entity('tribunal','CAA Nantes'))
        self.assertNotEqual(form_entity('service','DDFIP Nord'),form_entity('service','DRFIP Nord'))
        self.assertNotEqual(form_entity('pole','Pôle 1'),form_entity('pole','Pôle 2'))
        with self.assertRaises(ValueError):
            form_label('sie','TA Nantes')

    def test_document_headers_and_tracker_aliases(self):
        for variants, parent, unit in [
            (['DDFIP HERAULT Division des 0ffaires juridiques','Division des affaires juridiques DDFIP de l’Hérault'],
             'DDFIP Hérault','Division des affaires juridiques'),
            (['DSCF EST - 2ème brigade de vérification','DIR SPEC. DE CONTROLE FISCAL EST, 2EME BRIGADE DE VERIFICATION'],
             'DIRCOFI Est','2e brigade de vérification'),
            (['Direction riglonale des Finances pubUques de Nouvelle-Aquitaine et du departement de la Gironde Division des affaires juridiques'],
             'DRFIP Nouvelle-Aquitaine et Gironde','Division des affaires juridiques')]:
            for raw in variants:
                with self.subTest(raw=raw):
                    expected=dict(kind='direction',name=parent,units=[unit])
                    self.assertEqual(administration_parts('service',raw),expected)
                    self.assertEqual(administration_parts('direction',form_entity('direction',raw)['name']),expected)

    def test_numbered_brigades_keep_their_identity(self):
        units=[administration_parts('service',f'DSCF EST - {n}e brigade de vérification') for n in (2,9)]
        self.assertEqual(units[0]['name'],units[1]['name'])
        self.assertNotEqual(units[0]['units'],units[1]['units'])
