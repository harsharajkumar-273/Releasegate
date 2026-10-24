"""Local revision routing model. Cloud routing is a separate integration."""
from datetime import datetime, timezone
from copy import deepcopy
from threading import RLock
from app.checkout import total
from app.verifier import verify
from app.storage import StateStore


def seeded_defect(subtotal_cents, discount_percent, tax_percent):
    from fixtures.defective_checkout import total as defective_total
    return defective_total(subtotal_cents, discount_percent, tax_percent)


class EventConflict(ValueError):
    pass


class Controller:
    def __init__(self, state_path=None):
        self.lock = RLock()
        self.active = 'stable'
        self.events = []
        self.incidents = []
        self.processed = {}
        self.sequence = 0
        self.store = StateStore(state_path) if state_path else None
        self.refresh()

    def state(self):
        return deepcopy({'schema_version': 1, 'active': self.active, 'events': self.events,
                         'incidents': self.incidents, 'processed': self.processed, 'sequence': self.sequence})

    def restore(self, state):
        if state is not None:
            for key in ('active', 'events', 'incidents', 'processed', 'sequence'):
                setattr(self, key, deepcopy(state[key]))

    def refresh(self):
        if self.store:
            self.restore(self.store.load())

    def event(self, kind, message, **evidence):
        self.sequence += 1
        self.events.append({'id': self.sequence, 'at': datetime.now(timezone.utc).isoformat(), 'kind': kind, 'message': message, **evidence})

    def calculate(self, **inputs):
        return (seeded_defect if self.active == 'candidate-broken' else total)(**inputs)

    def release(self, event_id, scenario):
        if scenario not in ('broken', 'healthy', 'insufficient'):
            raise ValueError('Unknown release scenario')
        if not isinstance(event_id, str) or not 1 <= len(event_id) <= 128:
            raise ValueError('Invalid release event ID')
        with self.lock:
            if not self.store:
                return self._release(event_id, scenario)
            old_state = self.state()
            try:
                with self.store.transaction() as db:
                    self.restore(self.store.read(db))
                    result = self._release(event_id, scenario)
                    self.store.save(db, self.state())
                return result
            except BaseException:
                self.restore(old_state)
                raise

    def _release(self, event_id, scenario):
        with self.lock:
            if event_id in self.processed:
                if self.processed[event_id].get('_scenario', scenario) != scenario:
                    raise EventConflict('Event ID was already used for a different scenario')
                return {**{k: deepcopy(v) for k, v in self.processed[event_id].items() if k != '_scenario'}, 'duplicate': True}
            previous = self.active
            candidate = 'candidate-broken' if scenario == 'broken' else 'candidate-healthy'
            self.event('simulation', 'Local fixture evaluation requested. No CI pipeline was executed.', revision=candidate)
            self.active = candidate
            self.event('release', 'Candidate evaluated under an exclusive lock; it is not served to concurrent HTTP requests.', revision=candidate)
            if scenario == 'insufficient':
                self.active = previous
                self.event('hold', 'No sufficient verification evidence. Promotion held; previous revision restored.')
                result = {'status': 'held', 'active_revision': self.active, 'results': []}
            else:
                results = verify(self.calculate)
                self.event('verify', 'Independent checkout contracts evaluated.', results=results)
                failed = [row for row in results if not row['passed']]
                if failed:
                    self.active = previous
                    self.event('rollback', 'Business invariant failed. Previous working revision restored.', revision=previous)
                    incident = {'schema_version': 1, 'id': max((row['id'] for row in self.incidents), default=0) + 1, 'event_id': event_id, 'created_at': datetime.now(timezone.utc).isoformat(), 'mode': 'local', 'candidate': candidate, 'status': 'awaiting_duo', 'failures': failed, 'previous_revision': previous, 'reproduction': {'command': 'python3 -m scripts.reproduce_incident incident.json', 'implementation': 'app.controller.seeded_defect', 'note': 'Seeded local defect; not a deployed GitLab commit'}, 'repair_constraints': {'allowed_changes': ['app/checkout.py', 'tests/regressions/*.py'], 'max_attempts': 2, 'production_approval_required': True}}
                    self.incidents.append(incident)
                    self.event('incident', 'Local fixture evidence captured. Use the configured GitLab flow for a separate real agent run.', incident_id=incident['id'])
                    result = {'status': 'rolled_back', 'active_revision': self.active, 'results': results, 'incident': incident}
                else:
                    self.event('verified', 'All user outcome contracts passed. Candidate retained.')
                    result = {'status': 'verified', 'active_revision': self.active, 'results': results}
            self.processed[event_id] = {**deepcopy(result), '_scenario': scenario}
            self.events = self.events[-1000:]
            self.incidents = self.incidents[-1000:]
            while len(self.processed) > 1000:
                del self.processed[next(iter(self.processed))]
            return deepcopy(result)

    def incident(self, incident_id):
        with self.lock:
            self.refresh()
            return next((deepcopy(row) for row in self.incidents if row['id'] == incident_id), None)

    def snapshot(self):
        with self.lock:
            self.refresh()
            return deepcopy({'mode': 'local', 'active_revision': self.active, 'events': self.events[-100:], 'incidents': self.incidents[-100:], 'duo_connected': False})
