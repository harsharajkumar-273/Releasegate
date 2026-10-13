import unittest
from app.controller import Controller
from scripts.reproduce_incident import reproduce


class IncidentTests(unittest.TestCase):
    def test_export_is_reproducible(self):
        controller = Controller()
        controller.release('export', 'broken')
        incident = controller.incident(1)
        self.assertTrue(reproduce(incident)['reproduced'])
        self.assertEqual(incident['repair_constraints']['max_attempts'], 2)

    def test_snapshot_and_response_cannot_mutate_internal_state(self):
        c = Controller()
        response = c.release('first', 'broken')
        response['incident']['failures'].clear()
        snapshot = c.snapshot()
        snapshot['incidents'].clear()
        self.assertTrue(c.incident(1)['failures'])
        self.assertEqual(len(c.snapshot()['incidents']), 1)
        self.assertTrue(c.release('first', 'broken')['incident']['failures'])

    def test_tampered_observation_does_not_reproduce(self):
        c = Controller()
        c.release('first', 'broken')
        incident = c.incident(1)
        incident['failures'][0]['actual_cents'] = 8800
        self.assertFalse(reproduce(incident)['reproduced'])

    def test_unknown_incident(self):
        self.assertIsNone(Controller().incident(999))
