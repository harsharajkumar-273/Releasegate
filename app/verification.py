"""Single-flight local verification job. No caller-supplied commands or targets."""
import subprocess
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import Event, Lock, Thread
from uuid import uuid4

ROOT=Path(__file__).resolve().parents[1]


class VerificationJob:
    def __init__(self,execute=None):
        self.lock=Lock()
        self.execute=execute or self.run
        self.current={'status':'idle'}
        self.completed=Event()

    def snapshot(self):
        with self.lock: return deepcopy(self.current)

    def start(self):
        with self.lock:
            if self.current['status']=='running': return deepcopy(self.current)
            self.current={'id':uuid4().hex,'status':'running','started_at':datetime.now(timezone.utc).isoformat()}
            self.completed.clear()
            result=deepcopy(self.current)
        Thread(target=self.finish,daemon=True).start()
        return result

    def run(self):
        result=subprocess.run([sys.executable,str(ROOT/'scripts/verify_published_repair.py')],
                              cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT,timeout=240)
        return result.returncode==0

    def finish(self):
        try:
            passed=self.execute() is True
            message='Published repair evidence refreshed' if passed else 'Verification failed; inspect the validation report before reviewing'
        except Exception:
            passed=False
            message='Verification could not complete; check Docker and network access'
        with self.lock:
            self.current.update(status='passed' if passed else 'failed',message=message,
                                finished_at=datetime.now(timezone.utc).isoformat())
            self.completed.set()
