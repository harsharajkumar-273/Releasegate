import unittest
from threading import Event
from app.verification import VerificationJob


class VerificationJobTests(unittest.TestCase):
    def test_invalid_mr_cannot_start_a_command(self):
        job=VerificationJob(lambda:self.fail('Invalid request ran'))
        for value in (True,0,-1,'1; deploy',1000001):
            with self.assertRaises(ValueError):job.start(value)
        self.assertEqual(job.snapshot()['status'],'idle')

    def test_single_flight_and_success(self):
        entered=Event();release=Event()
        def execute():
            entered.set();release.wait(2);return True
        job=VerificationJob(execute)
        first=job.start()
        self.assertTrue(entered.wait(1))
        self.assertEqual(job.start()['id'],first['id'])
        release.set()
        self.assertTrue(job.completed.wait(2))
        self.assertEqual(job.snapshot()['status'],'passed')

    def test_failure_cannot_claim_success(self):
        job=VerificationJob(lambda:False)
        job.finish()
        self.assertEqual(job.snapshot()['status'],'failed')

    def test_missing_docker_records_blocker(self):
        def unavailable(): raise OSError('unavailable')
        job=VerificationJob(unavailable)
        job.finish()
        self.assertEqual(job.snapshot()['status'],'failed')
