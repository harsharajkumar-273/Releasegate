import json
import tempfile
import unittest
from pathlib import Path
from app.evidence import Evidence, EvidenceError


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'evidence.json'
        self.db=Path(self.temp.name)/'reviews.db'
        self.data={'schema_version':1,'ready_for_review':True,'repair':{'sha':'a'*40},
                   'validation':{'passed':True,'bound_to_source':True,'backend':'docker','adversarial':{'passed':True}}}
        self.path.write_text(json.dumps(self.data))
        self.evidence=Evidence(self.path,self.db)

    def test_approval_bound_to_bundle_and_persists(self):
        snapshot=self.evidence.snapshot()
        receipt=self.evidence.record_review(snapshot['fingerprint'],'approved')
        self.assertEqual(receipt['candidate_sha'],'a'*40)
        self.assertEqual(Evidence(self.path,self.db).snapshot()['review'],receipt)
        self.assertEqual(self.evidence.record_review(snapshot['fingerprint'],'approved'),receipt)

    def test_stale_bundle_cannot_be_approved(self):
        old=self.evidence.snapshot()['fingerprint']
        self.data['repair']['sha']='b'*40
        self.path.write_text(json.dumps(self.data))
        with self.assertRaises(EvidenceError): self.evidence.record_review(old,'approved')

    def test_prior_approval_not_carried_to_new_bundle(self):
        self.evidence.record_review(self.evidence.snapshot()['fingerprint'],'approved')
        self.data['repair']['sha']='b'*40
        self.path.write_text(json.dumps(self.data))
        self.assertIsNone(self.evidence.snapshot()['review'])

    def test_failed_validation_cannot_be_approved(self):
        self.data['ready_for_review']=False
        self.path.write_text(json.dumps(self.data))
        with self.assertRaises(EvidenceError): self.evidence.record_review(self.evidence.snapshot()['fingerprint'],'approved')

    def test_conflicting_review_rejected(self):
        key=self.evidence.snapshot()['fingerprint']
        self.evidence.record_review(key,'rejected')
        with self.assertRaises(EvidenceError): self.evidence.record_review(key,'approved')

    def test_historical_ready_flag_cannot_authorize_current_review(self):
        self.data['validation'].pop('adversarial')
        self.path.write_text(json.dumps(self.data))
        snapshot=self.evidence.snapshot()
        self.assertTrue(snapshot['available'])
        self.assertFalse(snapshot['ready_for_review'])
        self.assertFalse(snapshot['verification_policy_current'])
        with self.assertRaises(EvidenceError):
            self.evidence.record_review(snapshot['fingerprint'],'approved')

    def test_pending_verification_hides_old_fallback_and_blocks_review(self):
        fallback=Path(self.temp.name)/'fallback.json'
        fallback.write_text(json.dumps(self.data))
        self.path.write_text(json.dumps({'schema_version':1,'ready_for_review':False,
                                        'verification_pending':True}))
        evidence=Evidence(self.path,self.db,fallback=fallback)
        current=evidence.snapshot()
        self.assertFalse(current['available'])
        self.assertFalse(current['ready_for_review'])
        self.assertIsNone(current['review'])
        for decision in ('approved','rejected'):
            with self.assertRaises(EvidenceError):
                evidence.record_review(current['fingerprint'],decision)

    def test_missing_evidence_explicit(self):
        self.assertFalse(Evidence().snapshot()['available'])

    def test_new_collection_replaces_packaged_fallback(self):
        live=Path(self.temp.name)/'collected.json'
        evidence=Evidence(live,self.db,fallback=self.path)
        old=evidence.snapshot()['fingerprint']
        updated={**self.data,'repair':{'sha':'b'*40}}
        live.write_text(json.dumps(updated))
        self.assertNotEqual(evidence.snapshot()['fingerprint'],old)
        self.assertEqual(evidence.snapshot()['repair']['sha'],'b'*40)

    def test_invalid_json_is_explicit_error(self):
        self.path.write_text('{')
        with self.assertRaises(EvidenceError): self.evidence.snapshot()

    def test_invalid_shape_is_explicit_error(self):
        self.path.write_text('[]')
        with self.assertRaises(EvidenceError): self.evidence.snapshot()
