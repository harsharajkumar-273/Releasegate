import unittest
from scripts.cloud_release import release, traffic_spec

IMAGE = 'us-central1-docker.pkg.dev/example-project/images/checkout@sha256:'+'a'*64


class CloudReleaseTests(unittest.TestCase):
    def run_release(self, passed):
        calls=[]
        def execute(args):
            calls.append(args)
            if args[:3] == ['run','services','describe']:
                if len(calls)==1:
                    return {'status':{'traffic':[{'revisionName':'stable-001','percent':100}]}}
                return {'status':{'traffic':[{'revisionName':'stable-001','percent':100}, {'revisionName':'candidate-002','percent':0,'tag':'trial','url':'https://trial.example'}]}}
            return {}
        result=release('example-project','us-central1','checkout',IMAGE,'trial',execute,lambda url:{'passed':passed})
        return result,calls

    def test_passing_candidate_waits_for_human(self):
        result,calls=self.run_release(True)
        self.assertEqual(result['status'],'awaiting_human_approval')
        self.assertIn('--no-traffic',calls[1])
        self.assertFalse(any('update-traffic' in call for call in calls))

    def test_failure_restores_named_stable_revision(self):
        result,calls=self.run_release(False)
        self.assertEqual(result['status'],'candidate_rejected_stable_retained')
        self.assertIn('stable-001=100',calls[-1])

    def test_missing_baseline_rejected(self):
        with self.assertRaises(ValueError): traffic_spec({'status':{'traffic':[]}})

    def test_unpinned_image_rejected(self):
        with self.assertRaises(ValueError):
            release('example-project','us-central1','checkout','image:latest','trial')

    def test_does_not_overwrite_external_traffic_change(self):
        calls=[]
        def execute(args):
            calls.append(args)
            if args[:3]==['run','services','describe']:
                descriptions=sum(call[:3]==['run','services','describe'] for call in calls)
                stable='stable-001' if descriptions<3 else 'operator-newer-003'
                return {'status':{'traffic':[{'revisionName':stable,'percent':100},{'revisionName':'candidate-002','percent':0,'tag':'trial','url':'https://trial.example'}]}}
            return {}
        result=release('example-project','us-central1','checkout',IMAGE,'trial',execute,lambda url:{'passed':False})
        self.assertEqual(result['status'],'routing_changed_external_review_required')
        self.assertFalse(any('update-traffic' in call for call in calls))
