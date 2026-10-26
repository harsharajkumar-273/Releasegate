"""A dated evidence trail. Missing steps stay pending; no inferred agent actions."""
import json
from pathlib import Path


def read(path):
    path=Path(path)
    if not path.exists():return {}
    if path.stat().st_size>1000000:raise ValueError('Timeline evidence exceeds size limit')
    data=json.loads(path.read_text())
    if not isinstance(data,dict) or data.get('schema_version')!=1:raise ValueError('Invalid timeline evidence')
    return data


def timeline(directory,current):
    historical=read(Path(directory)/'connected-recovery.json')
    incident=historical.get('incident',{})
    repair=(historical.get('independent_evidence') or {}).get('repair',{})
    validation=(historical.get('independent_evidence') or {}).get('validation',{})
    captured=historical.get('status')=='awaiting_human_review' and bool(repair.get('sha'))
    same=current.get('available') and (current.get('repair') or {}).get('sha')==repair.get('sha')
    reviewed=same and current.get('ready_for_review') and current.get('review')
    stages=[
      {'name':'Business failure observed','status':'captured' if captured else 'pending',
       'actor':'Operator-captured cloud drill','detail':incident.get('fault_revision','No captured cloud incident')},
      {'name':'Stable revision restored','status':'captured' if captured else 'pending',
       'actor':'Human operator','detail':incident.get('stable_revision','No routing evidence')},
      {'name':'Duo repair published','status':'captured' if captured else 'pending',
       'actor':'GitLab Duo','detail':repair.get('sha','No published repair evidence'),'url':repair.get('url')},
      {'name':'Independent CI verified','status':'captured' if captured and validation.get('passed') else 'pending',
       'actor':'Owner-controlled GitLab CI','detail':'Historical fail-before/pass-after and 131 pricing cases; predates adversarial checks.',
       'url':historical.get('validation_pipeline_url')},
      {'name':'Current policy verified','status':'verified' if same and current.get('ready_for_review') and
       current.get('validation',{}).get('adversarial',{}).get('passed') is True else 'pending',
       'actor':'Independent validator','detail':'Requires fresh evidence for the same repair commit.'},
      {'name':'Human decision','status':reviewed['decision'] if reviewed else 'pending',
       'actor':'Human reviewer','detail':'Local receipt only. No merge or repair deployment is claimed.'}]
    return {'schema_version':1,'available':captured,'event_id':incident.get('event_id'),
            'recorded_at':historical.get('verified_at'),'stages':stages,
            'scope':'Historical connected run, with separately identified current checks. Rollback was operator-driven.'}
