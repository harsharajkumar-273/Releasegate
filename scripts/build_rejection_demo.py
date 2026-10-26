"""Run our own honest and plausible-wrong patches; retain actual counterexamples.

Local controlled experiment, not a live Duo run or agent performance benchmark.
No network, credentials, GitLab writes, merges, or deployment.
"""
import argparse
import hashlib
import json
import sys
import tempfile
from datetime import datetime,timezone
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts import demo_adversarial as demo
from scripts.adversarial_verify import attack,execute
from scripts.targets import CHECKOUT,REFUND


def build():
    rows=[]
    for spec in (CHECKOUT,REFUND):
        with tempfile.TemporaryDirectory(prefix='rejection-proof-') as directory:
            root=Path(directory);baseline=demo.build(root,spec)
            for index,name,source in ((0,'Correct repair',None),(1,'Plausible rounding repair',spec.plausible_source)):
                candidate=demo.candidate_tree(root,baseline,index,source,{},spec)
                outputs,unchanged,_=execute(candidate,spec,[spec.incident[0]],'local')
                incident_passes=outputs is not None and unchanged and spec.match(outputs[0][0],spec.incident[1])
                result=attack(candidate,seed=7,target=spec)
                examples=[{'attack':item['name'],**detail} for item in result['attacks']
                          if not item['passed'] and isinstance(item.get('detail'),list)
                          for detail in item['detail'] if isinstance(detail,dict)
                          and all(k in detail for k in ('input','expected','actual'))]
                rows.append({'target':spec.id,'parameters':list(spec.params),'candidate':name,'incident_passes':incident_passes,
                             'incident':{'input':list(spec.incident[0]),'expected':spec.incident[1],
                                         'actual':outputs[0][0] if outputs else None},
                             'adversarial_passed':result['passed'],
                             'decision':'survived_adversarial_checks' if result['passed'] else 'rejected',
                             'counterexamples':examples[:3],
                             'source_sha256':hashlib.sha256((candidate/spec.file).read_bytes()).hexdigest()})
    return {'schema_version':1,'generated_at':datetime.now(timezone.utc).isoformat(),'seed':7,
            'rows':rows,'scope':'Controlled local experiment using repository-generated patches. Passing the incident alone is insufficient. Not live Duo execution, full approval, or an agent benchmark.'}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',default='evidence/rejection-demo.json')
    args=parser.parse_args();report=build()
    path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
