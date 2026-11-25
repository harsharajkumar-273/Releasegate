"""Transactional verification queue. Only trusted workers can write verdicts."""
from contextlib import contextmanager, closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from uuid import uuid4

SHA = re.compile(r'[0-9a-f]{40}')


class Conflict(ValueError):
    pass


def open_store(target, **options):
    """A SQLite file path, or a postgresql:// URL for a shared multi-host store."""
    if str(target).startswith(('postgresql://','postgres://')):
        from service.pgstore import PostgresStore
        return PostgresStore(str(target),**options)
    return Store(target,**options)


class Store:
    def row_lock(self, alias=''):
        """Suffix for queue selects. PostgreSQL overrides it so concurrent workers skip
        rows another worker is already claiming instead of waiting on them."""
        return ''

    def __init__(self, path, clock=time.time):
        self.path = str(path)
        self.clock = clock
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS projects (
                  id TEXT PRIMARY KEY, policy TEXT NOT NULL, config TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS pulls (
                  project TEXT, number INTEGER, head TEXT, active INTEGER,
                  PRIMARY KEY(project,number));
                CREATE TABLE IF NOT EXISTS jobs (
                  id TEXT PRIMARY KEY, project TEXT, number INTEGER, head TEXT,
                  base TEXT, policy TEXT, status TEXT, attempts INTEGER DEFAULT 0,
                  token TEXT, lease_until REAL, available REAL, created REAL,
                  updated REAL, report TEXT, error TEXT,
                  UNIQUE(project,number,head,base,policy));
                CREATE TABLE IF NOT EXISTS deliveries (
                  project TEXT, delivery TEXT, digest TEXT, job TEXT,
                  PRIMARY KEY(project,delivery));
                CREATE TABLE IF NOT EXISTS audit (
                  id INTEGER PRIMARY KEY, job TEXT, state TEXT, at REAL, detail TEXT);
                CREATE INDEX IF NOT EXISTS jobs_queue ON jobs(status,available);
                CREATE TABLE IF NOT EXISTS publications (
                  job TEXT PRIMARY KEY, revision INTEGER, dirty INTEGER DEFAULT 1,
                  token TEXT, lease_until REAL DEFAULT 0, available REAL DEFAULT 0,
                  attempts INTEGER DEFAULT 0);
            ''')
            # Existing databases from the first service version stay usable.
            db.execute('BEGIN IMMEDIATE')
            try:
                columns={row['name'] for row in db.execute('PRAGMA table_info(publications)')}
                for name,kind in [('last_error','TEXT'),('last_success_at','REAL'),('last_outcome','TEXT')]:
                    if name not in columns:
                        db.execute('ALTER TABLE publications ADD COLUMN '+name+' '+kind)
                db.commit()
            except BaseException:
                db.rollback();raise
        Path(path).chmod(0o600)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA busy_timeout=10000')
        return db

    @contextmanager
    def transaction(self, serial=True):
        db = self.connect()
        try:
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def event(self, db, job, state, detail=''):
        db.execute('INSERT INTO audit(job,state,at,detail) VALUES(?,?,?,?)',
                   (job, state, self.clock(), detail))
        db.execute('INSERT INTO publications(job,revision) VALUES(?,1) ON CONFLICT(job) DO UPDATE SET revision=publications.revision+1,dirty=1,available=0', (job,))

    def register(self, project, config, policy):
        """Startup-only registration from trusted configuration, never an HTTP body."""
        with self.transaction() as db:
            old = db.execute('SELECT policy FROM projects WHERE id=?', (project,)).fetchone()
            if old and old['policy'] != policy:
                rows = db.execute("SELECT id FROM jobs WHERE project=? AND status!='stale'", (project,)).fetchall()
                for row in rows:
                    self.event(db, row['id'], 'stale', 'trusted policy changed')
                db.execute("UPDATE jobs SET status='stale',token=NULL WHERE project=?", (project,))
            db.execute('INSERT INTO projects VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET policy=excluded.policy,config=excluded.config',
                       (project, policy, json.dumps(config, sort_keys=True)))

    def project(self, project):
        with closing(self.connect()) as db:
            row = db.execute('SELECT * FROM projects WHERE id=?', (project,)).fetchone()
        if not row:
            raise KeyError('Unknown project')
        return {**dict(row), 'config': json.loads(row['config'])}

    def submit(self, project, number, head, base, delivery, payload, active=True):
        if type(number) is not int or not 1 <= number <= 1000000:
            raise ValueError('Invalid pull request')
        if not SHA.fullmatch(head) or not SHA.fullmatch(base):
            raise ValueError('Full commit SHAs required')
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,120}', delivery):
            raise ValueError('Invalid delivery identity')
        digest = hashlib.sha256(project.encode()+b'\0'+str(number).encode()+b'\0'+payload).hexdigest()
        now = self.clock()
        with self.transaction() as db:
            prior = db.execute('SELECT * FROM deliveries WHERE project=? AND delivery=?', (project,delivery)).fetchone()
            if prior:
                if prior['digest'] != digest:
                    raise Conflict('Delivery ID reused with different payload')
                return prior['job'], True
            policy = db.execute('SELECT * FROM projects WHERE id=?', (project,)).fetchone()
            if not policy:
                raise KeyError('Unknown project')
            config = json.loads(policy['config'])
            if base != config['baseline_sha']:
                raise Conflict('Base changed; trusted policy requires operator review')
            if db.execute("SELECT count(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]>=10000:
                raise Conflict('Queue capacity reached')
            outdated = db.execute("SELECT id FROM jobs WHERE project=? AND number=? AND (head!=? OR ?=0) AND status!='stale'",
                                  (project,number,head,int(active))).fetchall()
            for row in outdated:
                self.event(db,row['id'],'stale','pull request head changed or closed')
            db.execute("UPDATE jobs SET status='stale',token=NULL WHERE project=? AND number=? AND (head!=? OR ?=0)",
                       (project,number,head,int(active)))
            db.execute('INSERT INTO pulls VALUES(?,?,?,?) ON CONFLICT(project,number) DO UPDATE SET head=excluded.head,active=excluded.active',
                       (project,number,head,int(active)))
            row = db.execute('SELECT * FROM jobs WHERE project=? AND number=? AND head=? AND base=? AND policy=?',
                             (project,number,head,base,policy['policy'])).fetchone()
            if row:
                job = row['id']
                if active and row['status'] in ('stale','cancelled'):
                    db.execute("UPDATE jobs SET status='queued',token=NULL,report=NULL,error=NULL,attempts=0,available=?,updated=? WHERE id=?",(now,now,job))
                    self.event(db,job,'queued','reopened or returned to prior head; fresh run required')
            else:
                limit = config.get('max_queued', 25)
                if active and db.execute("SELECT count(*) FROM jobs WHERE project=? AND status IN ('queued','running')",
                                         (project,)).fetchone()[0] >= limit:
                    raise Conflict('Project queue capacity reached; retry after queued jobs finish')
                job = uuid4().hex
                state = 'queued' if active else 'stale'
                db.execute('INSERT INTO jobs(id,project,number,head,base,policy,status,available,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)',
                           (job,project,number,head,base,policy['policy'],state,now,now,now))
                self.event(db,job,state)
            db.execute('INSERT INTO deliveries VALUES(?,?,?,?)',(project,delivery,digest,job))
            return job,False

    def claim(self, lease=120, max_attempts=3, policies=None):
        now = self.clock()
        with self.transaction(serial=False) as db:
            expired = db.execute("SELECT * FROM jobs WHERE status='running' AND lease_until<=?"+self.row_lock(),(now,)).fetchall()
            for row in expired:
                state = 'queued' if row['attempts'] < max_attempts else 'infrastructure_failed'
                db.execute('UPDATE jobs SET status=?,token=NULL,available=?,updated=?,error=? WHERE id=?',
                           (state,now,now,'worker lease expired',row['id']))
                self.event(db,row['id'],state,'worker lease expired')
            scope=''
            values=[now]
            if policies is not None:
                if not policies:return None
                scope=' AND ('+' OR '.join('(j.project=? AND j.policy=?)' for _ in policies)+')'
                for project,policy in policies.items():values.extend((project,policy))
            row = db.execute("SELECT j.* FROM jobs j JOIN projects p ON p.id=j.project JOIN pulls r ON r.project=j.project AND r.number=j.number WHERE j.status='queued' AND j.available<=? AND p.policy=j.policy AND r.head=j.head AND r.active=1"+scope+" ORDER BY j.created,j.id LIMIT 1"+self.row_lock('j'),values).fetchone()
            if not row:
                return None
            token = uuid4().hex
            db.execute("UPDATE jobs SET status='running',attempts=attempts+1,token=?,lease_until=?,updated=? WHERE id=?",(token,now+lease,now,row['id']))
            self.event(db,row['id'],'running')
            return {**dict(row),'token':token,'status':'running','attempts':row['attempts']+1}

    def heartbeat(self, job, token, lease=120):
        now=self.clock()
        with self.transaction() as db:
            result=db.execute("UPDATE jobs SET lease_until=?,updated=? WHERE id=? AND token=? AND status='running' AND lease_until>?",(now+lease,now,job,token,now))
            return result.rowcount==1

    def finish(self, job, token, status, report=None, error='', max_attempts=3):
        if status not in ('passed','rejected','infrastructure_failed','needs_verification'):
            raise ValueError('Invalid terminal state')
        if len(json.dumps(report)) > 2_000_000:
            raise ValueError('Evidence exceeds budget')
        now=self.clock()
        with self.transaction() as db:
            row=db.execute("SELECT j.* FROM jobs j JOIN projects p ON p.id=j.project JOIN pulls r ON r.project=j.project AND r.number=j.number WHERE j.id=? AND j.token=? AND j.status='running' AND j.lease_until>? AND p.policy=j.policy AND r.head=j.head AND r.active=1",(job,token,now)).fetchone()
            if not row:
                return False
            if status=='passed':
                config=json.loads(db.execute('SELECT config FROM projects WHERE id=?',(row['project'],)).fetchone()['config'])
                if config.get('target')=='repository':
                    raise ValueError('Repository investigation has no independent execution adapter')
                validation=(report or {}).get('validation',{})
                if (any((report or {}).get(k)!=row[column] for k,column in
                        [('head_sha','head'),('base_sha','base'),('policy','policy')])
                        or validation.get('passed') is not True or validation.get('backend')!='docker'
                        or validation.get('adversarial',{}).get('passed') is not True
                        or not all(validation.get(k,{}).get('source_unchanged') is True
                                   for k in ('before','after','existing_tests','contracts'))
                        or validation.get('before',{}).get('exit_code')!=1
                        or any(validation.get(k,{}).get('exit_code')!=0 for k in ('after','existing_tests','contracts'))):
                    raise ValueError('Cannot accept incomplete or unbound verification evidence')
            if status=='needs_verification' and (any((report or {}).get(k)!=row[column] for k,column in
                    [('head_sha','head'),('base_sha','base'),('policy','policy')]) or
                    (report or {}).get('validation',{}).get('passed') is not False):
                raise ValueError('Investigation evidence must be source-bound and unverified')
            self.event(db,job,status,error[:300])
            state=status
            delay=0
            if status=='infrastructure_failed' and row['attempts']<max_attempts:
                state='queued'
                delay=2**row['attempts']
                self.event(db,job,state,'bounded infrastructure retry')
            db.execute('UPDATE jobs SET status=?,report=?,error=?,token=NULL,available=?,updated=? WHERE id=?',
                       (state,json.dumps(report),error[:300],now+delay,now,job))
            return True

    def cancel(self, job):
        with self.transaction() as db:
            result=db.execute("UPDATE jobs SET status='cancelled',token=NULL WHERE id=? AND status IN ('queued','running')",(job,))
            if result.rowcount:
                self.event(db,job,'cancelled','operator cancellation')
            return result.rowcount==1

    def get(self, job):
        with closing(self.connect()) as db:
            row=db.execute('SELECT * FROM jobs WHERE id=?',(job,)).fetchone()
            if not row:
                raise KeyError('Unknown job')
            result=dict(row)
            result.pop('token',None)
            result['report']=json.loads(result['report']) if result['report'] else None
            result['history']=[dict(r) for r in db.execute('SELECT state,at,detail FROM audit WHERE job=? ORDER BY id',(job,))]
            return result

    def metrics(self):
        with closing(self.connect()) as db:
            states={r['status']:r['count'] for r in db.execute('SELECT status,count(*) AS count FROM jobs GROUP BY status')}
            pending=db.execute('SELECT count(*) FROM publications WHERE dirty=1').fetchone()[0]
        return {'jobs_by_status':states,'pending_status_publications':pending}

    def decision(self, project, number, head, base, active=True):
        p=self.project(project)
        with closing(self.connect()) as db:
            row=db.execute('SELECT id,status FROM jobs WHERE project=? AND number=? AND head=? AND base=? AND policy=?',
                           (project,number,head,base,p['policy'])).fetchone()
        return {'project':project,'pull_request':number,'head_sha':head,'base_sha':base,
                'policy':p['policy'],'merge_allowed':bool(active and row and row['status']=='passed'),
                'status':row['status'] if active and row else 'verification_required',
                'job_id':row['id'] if row else None,
                'scope':'Service decision only; platform enforcement requires a required check integration.'}

    def claim_publication(self):
        now=self.clock()
        with self.transaction() as db:
            row=db.execute('SELECT * FROM publications WHERE dirty=1 AND available<=? AND lease_until<=? ORDER BY available,job LIMIT 1',(now,now)).fetchone()
            if not row:return None
            token=uuid4().hex
            db.execute('UPDATE publications SET token=?,lease_until=? WHERE job=?',(token,now+60,row['job']))
            return {**dict(row),'token':token}

    def publication_status(self, job):
        with closing(self.connect()) as db:
            row=db.execute('SELECT dirty,attempts,available,lease_until,last_error,last_success_at,last_outcome FROM publications WHERE job=?',(job,)).fetchone()
        if row is None:raise KeyError('Unknown publication')
        return {'state':'pending' if row['dirty'] else (row['last_outcome'] or 'delivered'),
                'attempts_since_success':row['attempts'],'retry_at':row['available'],
                'lease_until':row['lease_until'],'last_error':row['last_error'],
                'last_success_at':row['last_success_at']}

    def publication_finished(self, publication, success, error='', outcome='delivered'):
        if outcome not in ('delivered','superseded'):raise ValueError('Invalid delivery outcome')
        with self.transaction() as db:
            if success:
                db.execute('UPDATE publications SET dirty=CASE WHEN revision=? THEN 0 ELSE 1 END,token=NULL,lease_until=0,attempts=0,last_error=NULL,last_outcome=?,last_success_at=CASE WHEN ?=\'delivered\' THEN ? ELSE last_success_at END WHERE job=? AND token=?',
                           (publication['revision'],outcome,outcome,self.clock(),publication['job'],publication['token']))
            else:
                db.execute('UPDATE publications SET token=NULL,lease_until=0,attempts=attempts+1,available=?,last_error=? WHERE job=? AND token=?',
                           (self.clock()+min(300,2**min(publication['attempts']+1,8)),error[:100],publication['job'],publication['token']))
