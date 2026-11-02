import hashlib
from pathlib import Path
import tempfile
import shutil
import unittest
from unittest.mock import patch
from service.crosslayer import extract
from service.idempotency import investigate, probe, FIXTURES


class CrossLayerTests(unittest.TestCase):
    def test_routes_sql_transactions_and_schema_constraints_have_source_citations(self):
        graph=extract(FIXTURES/'repaired','source-sha')
        nodes={node['id']:node for node in graph['nodes']}
        self.assertTrue(any(edge['kind']=='declares_handler' for edge in graph['edges']))
        self.assertTrue(any(node['kind']=='transaction_statement' for node in nodes.values()))
        unique=[node for node in nodes.values() if node['kind']=='unique_constraint']
        self.assertEqual({tuple(n['columns']) for n in unique},{('account_id','order_key'),('account_id','event_id')})
        self.assertTrue(any(edge['kind']=='references_table' for edge in graph['edges']))
        for node in nodes.values():
            file=FIXTURES/'repaired'/node['file']
            self.assertEqual(node['file_sha256'],hashlib.sha256(file.read_bytes()).hexdigest())
            self.assertLessEqual(node['line'],len(file.read_text().splitlines()))
        self.assertFalse(graph['can_authorize_repair'])

    def test_static_analysis_never_imports_handlers_or_executes_sql(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);sentinel=root/'executed'
            (root/'handler.py').write_text(f"from pathlib import Path\nPath({str(sentinel)!r}).write_text('bad')\n")
            (root/'schema.sql').write_text("ATTACH DATABASE '/should-not-be-created' AS outside;")
            graph=extract(root,'snapshot')
            self.assertFalse(sentinel.exists());self.assertFalse(graph['can_authorize_repair'])

    def test_unsupported_python_is_an_explicit_gap(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);(root/'bad.py').write_text('def broken(')
            self.assertTrue(extract(root,'snapshot')['gaps'])

    def test_broken_schema_does_not_claim_a_business_unique_constraint(self):
        graph=extract(FIXTURES/'broken','baseline')
        self.assertFalse(any(node['kind']=='unique_constraint' for node in graph['nodes']))


class IdempotencyExperimentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.report=investigate(FIXTURES/'broken',FIXTURES/'repaired','local')

    def cases(self,stage):return {row['name']:row for row in self.report[stage]['observations']['cases']}

    def test_same_inputs_fail_before_and_pass_after_without_authorizing_merge(self):
        self.assertTrue(self.report['fail_before_pass_after'])
        self.assertEqual(self.report['baseline']['observations']['experiment_input'],
                         self.report['candidate']['observations']['experiment_input'])
        self.assertFalse(self.report['can_authorize_repair']);self.assertFalse(self.report['ready_for_review'])
        self.assertTrue(self.report['baseline']['source_unchanged']);self.assertTrue(self.report['candidate']['source_unchanged'])

    def test_retry_and_concurrent_duplicate_effects_are_observed_in_database(self):
        left,right=self.cases('baseline'),self.cases('candidate')
        self.assertEqual(left['duplicate_delivery']['observed']['orders'],2)
        self.assertEqual(left['concurrent_duplicate_delivery']['observed']['orders'],6)
        for name in ['duplicate_delivery','lost_response_retry','concurrent_duplicate_delivery']:
            self.assertTrue(right[name]['passed']);self.assertEqual(right[name]['observed']['orders'],1)
        self.assertEqual(right['same_order_different_event']['observed']['deliveries'],2)
        self.assertEqual(right['duplicate_delivery']['outcomes'][0]['order_id'],right['duplicate_delivery']['outcomes'][1]['order_id'])

    def test_partial_failure_rolls_back_order_before_retry(self):
        left,right=self.cases('baseline')['crash_then_retry'],self.cases('candidate')['crash_then_retry']
        self.assertEqual(left['observed']['orphans'],1)
        self.assertEqual(right['observed'],{'orders':0,'deliveries':0,'orphans':0})
        self.assertEqual(right['after_retry_orders'],1);self.assertEqual(right['after_retry_deliveries'],1)

    def test_conflicts_and_legitimate_separate_orders_are_both_checked(self):
        cases=self.cases('candidate')
        self.assertTrue(all(case['passed'] for case in cases.values()))
        self.assertEqual(cases['payload_conflict']['outcomes'][1]['result'],'ValueError')
        self.assertEqual(cases['account_isolation']['observed']['orders'],2)
        self.assertEqual(cases['distinct_orders']['observed']['orders'],2)

    def test_database_constraint_rejects_a_writer_that_bypasses_the_handler(self):
        left=self.cases('baseline')['database_business_uniqueness']
        right=self.cases('candidate')['database_business_uniqueness']
        self.assertFalse(left['database_rejected_duplicate'])
        self.assertTrue(right['database_rejected_duplicate'])
        self.assertTrue(right['passed'])

    def test_chain_connects_source_and_real_transaction_observations(self):
        chain=next(row for row in self.report['evidence_chains']['candidate'] if row['scenario']=='duplicate_delivery')
        self.assertTrue(chain['route_handler_links']);self.assertTrue(chain['transaction_source_nodes'])
        self.assertTrue(any(sql.startswith('BEGIN') for sql in chain['transaction_statements_observed']))
        self.assertIn(['account_id','order_key'],chain['database_unique_indexes_observed']['orders'])
        self.assertEqual(chain['delivery_attempts_observed'],2)
        self.assertTrue(all(h['status']=='supported_in_controlled_experiment' for h in self.report['hypotheses']))

    def test_unchanged_broken_candidate_does_not_count_as_a_repair(self):
        report=investigate(FIXTURES/'broken',FIXTURES/'broken','local')
        self.assertFalse(report['fail_before_pass_after'])
        self.assertTrue(all(h['status']=='still_failing' for h in report['hypotheses']))

    def test_arbitrary_repository_cannot_use_unsandboxed_local_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(ValueError):probe(directory,'local')

    def test_docker_unavailable_is_not_a_supported_hypothesis(self):
        with patch('service.idempotency.run',return_value={'exit_code':125,'stdout':'','stderr':'unavailable'}):
            report=investigate(FIXTURES/'broken',FIXTURES/'repaired','docker')
        self.assertEqual(report['status'],'experiment_unavailable')
        self.assertFalse(report['fail_before_pass_after']);self.assertEqual(report['hypotheses'],[])

    def test_copy_race_cannot_bind_execution_to_an_older_source_fingerprint(self):
        original=shutil.copytree
        def changed(source,destination,**kwargs):
            result=original(source,destination,**kwargs)
            (Path(destination)/'handler.py').write_text('# different snapshot\n')
            return result
        with patch('service.idempotency.shutil.copytree',side_effect=changed):
            with self.assertRaises(ValueError):probe(FIXTURES/'repaired','local')
