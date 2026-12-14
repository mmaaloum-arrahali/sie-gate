"""Retain all sourced applied grounds as proposals requiring human review."""
import unittest

from ipbox.document_intelligence import extract_rejection_motifs
from ipbox.pdf_engine import propose_evidence


class MultipleRejectionProposalTests(unittest.TestCase):
    def proposal(self, category, page, passage, role='principal_candidat'):
        return {'category': category, 'page': page, 'passage': passage,
                'decision_role': role, 'confidence': .86, 'human_validation_required': True}

    def pages(self):
        sentences = [
            'En conséquence, le service rejette la demande car la société ne justifie pas les dépenses de recherche et développement présentées.',
            'En conséquence, le service rejette la demande car la société ne démontre pas l’originalité de son logiciel.',
            'En conséquence, le service rejette la demande car la ventilation des revenus présentée par la société est non justifiée.',
            'En conséquence, le service rejette la demande car le nexus présenté par la société est incorrect.',
        ]
        return [{'page': index, 'text': 'Conclusion\n' + text} for index, text in enumerate(sentences, 1)]

    def test_every_applied_ground_retains_its_documentary_role_beyond_two(self):
        findings = extract_rejection_motifs(self.pages(), 'rpc_decision', 'defavorable')
        applied = [f for f in findings if f['decision_role'] in {'principal_candidat', 'secondaire_candidat'}]
        self.assertTrue({1, 2, 3, 4}.issubset({f['page'] for f in applied}), 'Grounds after the second are downgraded solely by their rank')
        proposals = propose_evidence(self.pages(), {'rejection_motifs': findings})
        self.assertTrue({1, 2, 3, 4}.issubset({p['page'] for p in proposals}))
        self.assertTrue(all(f['human_validation_required'] for f in findings))
        self.assertTrue(all(p['evidence_required'] for p in proposals))

    def test_distinct_facts_in_one_category_keep_both_source_pages(self):
        pages = [{'page': 1, 'text': 'Conclusion\nEn conséquence, le service rejette la demande car la société ne démontre pas l’originalité de son architecture.'},
                 {'page': 2, 'text': 'Conclusion\nEn conséquence, le service rejette la demande car la société ne démontre pas l’originalité de son interface.'}]
        findings = extract_rejection_motifs(pages, 'rpc_decision', 'defavorable')
        original = [f for f in findings if f['category'] == "Originalité / droit d'auteur"]
        self.assertEqual({f['page'] for f in original}, {1, 2})
        self.assertTrue(any('architecture' in f['passage'] for f in original))
        self.assertTrue(any('interface' in f['passage'] for f in original))

    def test_multiple_rules_matching_the_same_ground_do_not_repeat_it(self):
        findings = extract_rejection_motifs(self.pages()[:1], 'rpc_decision', 'defavorable')
        rd = [f for f in findings if f['category'] == 'R&D éligible']
        self.assertEqual(len(rd), 1, 'The applied-rule excerpt and its contained sentence are one source statement')
        self.assertIn('dépenses de recherche et développement présentées.', rd[0]['passage'])

    def test_more_than_two_precise_proposals_survive_but_context_and_invalid_pages_do_not(self):
        facts = [self.proposal(category, page, 'Fait adverse distinct et précisément sourcé ' + str(page))
                 for page, category in enumerate(['R&D éligible', "Originalité / droit d'auteur", 'Ventilation des revenus', 'Nexus'], 1)]
        facts += [facts[0], self.proposal('Formel / procédure', 5, 'Mention du contribuable à vérifier', 'argument_a_confirmer'),
                  self.proposal('Formel / procédure', 6, 'Mention de contexte', 'mention_contextuelle'),
                  self.proposal('Formel / procédure', 0, 'Absence de page'), self.proposal('Formel / procédure', -1, 'Page invalide'),
                  self.proposal('Formel / procédure', 7, '')]
        result = propose_evidence([], {'rejection_motifs': facts})
        self.assertEqual([p['page'] for p in result], [1, 2, 3, 4])
        self.assertEqual([p['excerpt'] for p in result], ['Fait adverse distinct et précisément sourcé 1',
            'Fait adverse distinct et précisément sourcé 2', 'Fait adverse distinct et précisément sourcé 3',
            'Fait adverse distinct et précisément sourcé 4'])

    def test_shared_introduction_does_not_merge_distinct_facts_and_quotes_keep_their_end(self):
        introduction = 'Le service expose précisément les éléments du dossier. ' * 4
        long_passage = 'Le service rejette les éléments suivants : ' + 'x' * 1160 + ' Conclusion factuelle intégrale.'
        facts = [self.proposal('R&D éligible', 3, introduction + 'Premier fait de recherche.'),
                 self.proposal('R&D éligible', 3, introduction + 'Deuxième fait de recherche.'),
                 self.proposal('Nexus', 4, long_passage)]
        result = propose_evidence([], {'rejection_motifs': facts})
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0]['excerpt'], introduction + 'Premier fait de recherche.')
        self.assertEqual(result[1]['excerpt'], introduction + 'Deuxième fait de recherche.')
        self.assertEqual(result[2]['excerpt'], long_passage)

    def test_favorable_or_weak_context_never_creates_a_rejection_proposal(self):
        finding = self.proposal('R&D éligible', 1, 'Fait apparent sans décision adverse')
        self.assertEqual(propose_evidence([], {'overall_outcome': 'favorable', 'rejection_motifs': [finding]}), [])
        finding['decision_role'] = 'mention_contextuelle'
        self.assertEqual(propose_evidence([{'page': 1, 'text': 'Le service rejette la recherche.'}], {'rejection_motifs': [finding]}), [])


if __name__ == '__main__':
    unittest.main()
