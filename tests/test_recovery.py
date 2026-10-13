import unittest
from concurrent.futures import ThreadPoolExecutor
from app.checkout import total
from app.controller import Controller, seeded_defect
from app.verifier import verify


class RecoveryTests(unittest.TestCase):
    def test_independent_oracle_exposes_semantic_failure(self):
        results = verify(seeded_defect)
        self.assertEqual([r['name'] for r in results if not r['passed']], ['Loyalty discount with tax'])
        self.assertEqual(results[1]['actual_cents'], 9000)
        self.assertTrue(all(r['passed'] for r in verify(total)))

    def test_restores_last_working_revision(self):
        c = Controller()
        c.release('good', 'healthy')
        result = c.release('bad', 'broken')
        self.assertEqual(result['status'], 'rolled_back')
        self.assertEqual(c.active, 'candidate-healthy')
        self.assertEqual(c.calculate(subtotal_cents=10000, discount_percent=20, tax_percent=10), 8800)
        self.assertEqual(len(c.incidents), 1)

    def test_healthy_release_is_retained(self):
        c = Controller()
        self.assertEqual(c.release('good', 'healthy')['status'], 'verified')
        self.assertFalse(c.incidents)
        self.assertFalse(any(e['kind'] == 'rollback' for e in c.events))

    def test_missing_evidence_holds_release(self):
        c = Controller()
        self.assertEqual(c.release('unknown', 'insufficient')['status'], 'held')
        self.assertEqual(c.active, 'stable')

    def test_duplicate_events_are_idempotent_even_concurrently(self):
        c = Controller()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: c.release('same-event', 'broken'), range(8)))
        self.assertEqual(len(c.incidents), 1)
        self.assertEqual(sum(bool(r.get('duplicate')) for r in results), 7)

    def test_rounding_is_in_cents(self):
        self.assertEqual(total(999, 15, 7), 909)
