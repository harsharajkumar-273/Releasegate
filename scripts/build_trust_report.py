"""Build evidence/trust-report.json: a dated, reproducible snapshot the control room displays.

Runs the canary self-test and the cheat-candidate demo for every target, and measures how
often each stage lets the subtle plausible-but-wrong fix through. Executes only candidates this
repository generates. Deterministic checks of known cheat shapes: not an agent benchmark.
"""
import argparse
import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import demo_adversarial
from scripts.adversarial_verify import attack
from scripts.canary import selftest
from scripts.targets import all_targets
from scripts.validate_repair import validate

ROOT = Path(__file__).resolve().parents[1]


def catch_rates(target, trials):
    """How often each stage passes the plausible-but-wrong fix. Lower is better for the stage."""
    with tempfile.TemporaryDirectory(prefix='trust-measure-') as directory:
        workdir = Path(directory)
        baseline = demo_adversarial.build(workdir, target)
        index, (name, source, overrides) = next((i, c) for i, c in enumerate(demo_adversarial.candidates(target)) if c[0].startswith('Plausible fix'))
        root = demo_adversarial.candidate_tree(workdir, baseline, index, source, overrides, target)
        gate = sum(bool(validate(baseline, root, target=target)['passed']) for _ in range(trials))
        adversarial = sum(bool(attack(root, seed=seed, target=target)['passed']) for seed in range(trials))
    return {'candidate': name, 'trials': trials, 'gate_let_through': gate, 'adversarial_let_through': adversarial}


def build(trials=20, seed=7):
    canary = {tid: {name: {'checks': r['checks'], 'failed': r['failed']} for name, r in runs.items()}
              for tid, runs in selftest().items()}
    demo = demo_adversarial.main(seed=seed)
    targets = {}
    for target in all_targets().values():
        targets[target.id] = {'title': target.title, 'file': target.file, 'canary': canary[target.id],
                              'candidates': demo[target.id]['rows'], 'subtle_fix': catch_rates(target, trials)}
    sha = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(['git', 'status', '--porcelain', '--untracked-files=no'], cwd=ROOT, capture_output=True, text=True).stdout.strip())
    return {'schema_version': 1, 'generated_at': datetime.now(timezone.utc).isoformat(), 'source_sha': sha or None, 'working_tree_dirty': dirty,
            'demo_seed': seed, 'backend': 'local', 'targets': targets,
            'scope': 'Deterministic checks of known cheat shapes on four small pure functions (money math, strings, lists), run locally on '
                     'candidates this repository generates. Not an agent benchmark, a success rate, or a proof of correctness.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--trials', type=int, default=20)
    parser.add_argument('--output', default=str(ROOT / 'evidence/trust-report.json'))
    args = parser.parse_args()
    if not 1 <= args.trials <= 200:
        parser.error('trials must be 1-200')
    report = build(args.trials)
    Path(args.output).write_text(json.dumps(report, indent=2) + '\n')
    for tid, entry in report['targets'].items():
        fix = entry['subtle_fix']
        print(f'{tid}: plausible-but-wrong fix let through by gate {fix["gate_let_through"]}/{fix["trials"]}, '
              f'by adversarial verifier {fix["adversarial_let_through"]}/{fix["trials"]}')
    print('wrote', args.output)
