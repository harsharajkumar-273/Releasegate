"""Multi-process invariants for the verification queue.

Real OS processes share one database file, so these exercise the same fencing and
lease rules a worker fleet relies on, which thread-based tests cannot show
(a killed process takes its lease with it and never runs cleanup).
"""
import multiprocessing
import os
from pathlib import Path
import signal
import tempfile
import time
import unittest

from service.store import Store, open_store
from tests import test_service_store as fixtures

CONFIG, HEAD, BASE, evidence = fixtures.CONFIG, fixtures.HEAD, fixtures.BASE, fixtures.evidence
CONTEXT = multiprocessing.get_context('spawn')


def claim_until_empty(path, results):
    store = open_store(path)
    while True:
        job = store.claim(lease=60)
        if job is None:
            return
        results.put(job['id'])
        store.finish(job['id'], job['token'], 'passed', evidence(job))


def submit_same_delivery(path, results):
    results.put(open_store(path).submit('project', 1, HEAD, BASE, 'same-delivery', b'payload')[0])


def hold_lease_then_hang(path, ready):
    job = open_store(path).claim(lease=1)
    ready.put((job['id'], job['token']))
    time.sleep(60)


class DistributedQueueTests(unittest.TestCase):
    def setUp(self):
        self.path = self.make_path()
        self.store = open_store(self.path)
        self.store.register('project', CONFIG, 'policy1')

    def make_path(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        return Path(directory.name) / 'state.db'

    def run_processes(self, target, count, *args):
        results = CONTEXT.Queue()
        workers = [CONTEXT.Process(target=target, args=(str(self.path), results, *args)) for _ in range(count)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(60)
            self.assertEqual(worker.exitcode, 0)
        values = []
        while not results.empty():
            values.append(results.get())
        return values

    def test_competing_processes_claim_each_job_exactly_once(self):
        ids = {self.store.submit('project', number, HEAD, BASE, f'delivery{number}', b'x')[0] for number in range(1, 13)}
        claimed = self.run_processes(claim_until_empty, 6)
        self.assertEqual(len(claimed), 12)
        self.assertEqual(set(claimed), ids)
        self.assertTrue(all(self.store.get(job)['status'] == 'passed' for job in ids))

    def test_duplicate_delivery_across_processes_creates_one_job(self):
        ids = self.run_processes(submit_same_delivery, 6)
        self.assertEqual(len(ids), 6)
        self.assertEqual(len(set(ids)), 1)

    def test_killed_worker_loses_its_job_and_is_fenced_out(self):
        job_id = self.store.submit('project', 1, HEAD, BASE, 'delivery', b'x')[0]
        ready = CONTEXT.Queue()
        worker = CONTEXT.Process(target=hold_lease_then_hang, args=(str(self.path), ready))
        worker.start()
        try:
            claimed_id, stale_token = ready.get(timeout=30)
            self.assertEqual(claimed_id, job_id)
            os.kill(worker.pid, signal.SIGKILL)
            worker.join(10)
            self.assertIsNone(self.store.claim(lease=60), 'a live lease must not be taken early')
            time.sleep(1.2)
            reclaimed = self.store.claim(lease=60)
        finally:
            if worker.is_alive():
                worker.kill()
        self.assertEqual(reclaimed['id'], job_id)
        self.assertNotEqual(reclaimed['token'], stale_token)
        self.assertEqual(reclaimed['attempts'], 2)
        self.assertFalse(self.store.finish(job_id, stale_token, 'passed', evidence(reclaimed)))
        self.assertTrue(self.store.finish(job_id, reclaimed['token'], 'passed', evidence(reclaimed)))
        self.assertEqual(self.store.get(job_id)['status'], 'passed')


if __name__ == '__main__':
    unittest.main()
