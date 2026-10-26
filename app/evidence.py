"""Read-only, bounded evidence plus a local review receipt. Never merges or deploys."""
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from contextlib import closing


class EvidenceError(ValueError):
    pass


class Evidence:
    def __init__(self, path=None, review_db=None, fallback=None):
        self.path = Path(path) if path else None
        self.fallback = Path(fallback) if fallback else None
        self.review_db = Path(review_db) if review_db else None

    def snapshot(self):
        path = self.path if self.path and self.path.exists() else self.fallback
        if not path or not path.exists():
            return {'available': False, 'reason': 'No evidence bundle collected yet', 'review': None}
        if path.stat().st_size > 1000000:
            raise EvidenceError('Evidence bundle exceeds size limit')
        raw = path.read_bytes()
        try:
            data = json.loads(raw)
        except (ValueError, TypeError) as exc:
            raise EvidenceError('Evidence bundle is unreadable') from exc
        if not isinstance(data, dict) or data.get('schema_version') != 1:
            raise EvidenceError('Unsupported evidence format')
        fingerprint = hashlib.sha256(raw).hexdigest()
        if data.get('verification_pending') is True:
            return {**data, 'available': False, 'fingerprint': fingerprint,
                    'reason': data.get('scope', 'Verification is pending'), 'review': None}
        review = None
        if self.review_db and self.review_db.exists():
            with closing(sqlite3.connect(self.review_db)) as db, db:
                row = db.execute('SELECT payload FROM reviews WHERE fingerprint=?', (fingerprint,)).fetchone()
                review = json.loads(row[0]) if row else None
        validation=data.get('validation') or {}
        policy_current=(validation.get('passed') is True
                        and validation.get('bound_to_source') is True
                        and validation.get('backend')=='docker'
                        and (validation.get('adversarial') or {}).get('passed') is True)
        return {**data, 'available': True, 'fingerprint': fingerprint, 'review': review,
                'verification_policy_current':policy_current,
                'ready_for_review':data.get('ready_for_review') is True and policy_current}

    def record_review(self, fingerprint, decision):
        if decision not in ('approved', 'rejected'):
            raise EvidenceError('Unknown decision')
        current = self.snapshot()
        if not current.get('available') or fingerprint != current['fingerprint']:
            raise EvidenceError('Evidence changed; refresh before reviewing')
        if decision == 'approved' and not current.get('ready_for_review'):
            raise EvidenceError('Validation requirements have not passed')
        if not self.review_db:
            raise EvidenceError('Review storage not configured')
        self.review_db.parent.mkdir(parents=True, exist_ok=True)
        receipt = {'decision': decision, 'at': datetime.now(timezone.utc).isoformat(),
                   'candidate_sha': current['repair']['sha'], 'fingerprint': fingerprint,
                   'scope': 'Local review only; no GitLab approval, merge, or deployment'}
        with closing(sqlite3.connect(self.review_db)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS reviews (fingerprint TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            row = db.execute('SELECT payload FROM reviews WHERE fingerprint=?', (fingerprint,)).fetchone()
            if row:
                previous = json.loads(row[0])
                if previous['decision'] != decision:
                    raise EvidenceError('A different decision already exists for this evidence')
                return previous
            db.execute('INSERT INTO reviews VALUES (?,?)', (fingerprint, json.dumps(receipt)))
        return receipt
