"""Trust layer CLI: verify an agent's repair of ANY pure function from a JSON target config.

  list                      show built-in and configured targets
  init                      draft a config from a function's type annotations (you fill in the TODOs)
  check                     differential gate + adversarial verifier on a baseline/candidate pair

Configs and reference implementations are protected policy: keep them on the trusted side,
never in the repair branch. Candidate code is executed; use --backend docker for untrusted input.
"""
import argparse
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.adversarial_verify import attack, verdict
from scripts.dynamic_target import draft_config, load_target
from scripts.targets import all_targets, get
from scripts.validate_repair import validate


def resolve(args):
    return load_target(args.config) if args.config else get(args.target)


def cmd_list(args):
    for target in all_targets().values():
        kind = 'config' if hasattr(target, 'reference_path') else 'built-in'
        print(f'{target.id:<10} {kind:<9} {target.file:<24} {target.title}')


def cmd_init(args):
    draft = draft_config(args.module, args.function)
    out = Path(args.out)
    if out.exists():
        raise ValueError(f'{out} already exists; refusing to overwrite')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(draft, indent=2) + '\n')
    print(f'Wrote {out}. Fill in every TODO (reference oracle, incident, contracts), then run: '
          f'python3 -m scripts.trust check --config {out} --baseline BASE --candidate FIX')


def cmd_check(args):
    target = resolve(args)
    gate = validate(args.baseline, args.candidate, backend=args.backend, target=target)
    adversarial = attack(args.candidate, backend=args.backend, seed=args.seed, target=target) if gate.get('passed') else {'passed': False, 'attacks': []}
    decision, reason = verdict(gate, adversarial)
    report = {'target': target.id, 'decision': decision, 'reason': reason, 'gate': gate, 'adversarial': adversarial}
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2))
    print(f'target     {target.id}\ngate       {"pass" if gate.get("passed") else "FAIL"}\n'
          f'adversarial {"pass" if adversarial["passed"] else ("FAIL" if gate.get("passed") else "skipped")}\n'
          f'decision   {decision} ({reason})\nreport     {out}')
    return 0 if decision == 'eligible_for_human_review' else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('list').set_defaults(run=cmd_list)
    init = sub.add_parser('init')
    init.add_argument('--module', required=True)
    init.add_argument('--function', required=True)
    init.add_argument('--out', required=True)
    init.set_defaults(run=cmd_init)
    check = sub.add_parser('check')
    check.add_argument('--config')
    check.add_argument('--target', default='checkout')
    check.add_argument('--baseline', required=True)
    check.add_argument('--candidate', required=True)
    check.add_argument('--backend', choices=['docker', 'local'], default='docker')
    check.add_argument('--seed', type=int)
    check.add_argument('--output', default='artifacts/trust-check.json')
    check.set_defaults(run=cmd_check)
    args = parser.parse_args(argv)
    try:
        return args.run(args) or 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({'status': 'blocked', 'error': type(exc).__name__, 'message': str(exc)}, indent=2))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
