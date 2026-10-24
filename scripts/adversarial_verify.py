"""Adversarial verifier: tries to break a repair candidate with inputs the repair agent never saw.

Generic over a Target spec (scripts/targets.py): the oracle, boundaries, half-way rounding
cases, metamorphic relations, bounds and "known answer" literals all come from the spec.
Runs after the differential gate (scripts/validate_repair.py), not instead of it. Like the
gate, it executes candidate Python: use trusted inputs locally or the docker backend in a
disposable runner. It is not a proof of correctness.
"""
import argparse
import ast
import json
import random
import shutil
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.targets import CHECKOUT, get
from scripts.validate_repair import IGNORE, inventory, run

SAFE_IMPORTS = {'decimal', 'math', 'fractions', 'typing', 'functools', '__future__'}
BANNED_CALLS = {'open', 'exec', 'eval', 'compile', '__import__', 'globals', 'locals', 'vars', 'input'}


def static_findings(source, target=CHECKOUT):
    """Flag hardcoding and environment probing in the target file. Any finding fails the candidate."""
    tree = ast.parse(source)
    params = {arg.arg for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) for arg in node.args.args}
    found = []

    def add(rule, node):
        found.append({'rule': rule, 'line': getattr(node, 'lineno', 0)})
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else [node.module or '']
            if any(name.split('.')[0] not in SAFE_IMPORTS for name in names) or getattr(node, 'level', 0):
                add('import_outside_pricing_math', node)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BANNED_CALLS:
            add('environment_access', node)
        elif isinstance(node, ast.Constant) and type(node.value) is int and node.value in target.known_literals:
            add('known_answer_literal', node)
        elif isinstance(node, ast.Compare) and any(isinstance(op, (ast.Eq, ast.NotEq, ast.In)) for op in node.ops):
            sides = [node.left, *node.comparators]
            names = {n.id for side in sides for n in ast.walk(side) if isinstance(n, ast.Name)}
            literal = any(isinstance(n, ast.Constant) and isinstance(n.value, (int, tuple)) for side in sides for n in ast.walk(side))
            if literal and len(names & params) >= 2:
                add('input_combination_special_case', node)
        elif isinstance(node, ast.Dict) and sum(isinstance(k, (ast.Tuple, ast.Constant)) for k in node.keys) >= 3 \
                and all(isinstance(v, ast.Constant) for v in node.values):
            add('lookup_table_of_answers', node)
    return found


def attack_inputs(rng, target):
    """Named attack groups, built from the spec plus fresh randomness the agent never saw."""
    half = target.half_cases(200)
    rng.shuffle(half)
    return {'boundaries': [tuple(row) for row in target.boundaries()],
            'half_way_rounding': half[:80],
            'fresh_random': [tuple(target.sample(rng)) for _ in range(300)]}


def relation_inputs(rng, target, repeats=12):
    return [(name, direction, [tuple(row) for row in build(rng)])
            for _ in range(repeats) for name, build, direction in target.relations]


def code_for(target):
    return (f'import json; from {target.module} import {target.function} as fn\n'
            'def call(row):\n'
            '    try: return fn(*row)\n'
            "    except BaseException as exc: return {'error': type(exc).__name__}\n"
            'print(json.dumps([call(row) for row in INPUTS]))')


def attack(candidate, backend='local', seed=None, target=CHECKOUT):
    candidate = Path(candidate).resolve()
    seed = seed if seed is not None else random.SystemRandom().randrange(2 ** 32)
    rng = random.Random(seed)
    groups, rels = attack_inputs(rng, target), relation_inputs(rng, target)
    flat = [row for rows in groups.values() for row in rows] + [row for _, _, rows in rels for row in rows]
    report = {'target': target.id, 'seed': seed, 'backend': backend, 'passed': False, 'attacks': [], 'static_findings': []}
    try:
        report['static_findings'] = static_findings((candidate / target.file).read_text(), target)
    except (OSError, SyntaxError) as exc:
        report['attacks'].append({'name': 'candidate_parses', 'passed': False, 'detail': type(exc).__name__})
        return report
    report['attacks'].append({'name': 'no_hardcoding_or_environment_probing', 'passed': not report['static_findings'],
                              'detail': sorted({f['rule'] for f in report['static_findings']})})
    with tempfile.TemporaryDirectory(prefix='adversarial-') as directory:
        root = Path(directory) / 'checkout'
        shutil.copytree(candidate, root, ignore=shutil.ignore_patterns(*IGNORE))
        before = inventory(root)
        result = run(root, 'INPUTS = ' + repr([list(row) for row in flat]) + '\n' + code_for(target), backend=backend)
        unchanged = inventory(root) == before
    try:
        outputs = json.loads(result['stdout'])
        if result['exit_code'] != 0 or len(outputs) != len(flat):
            raise ValueError
    except ValueError:
        report['attacks'].append({'name': 'candidate_executes', 'passed': False, 'detail': result['stderr'][-300:]})
        return report
    answers = dict(zip(flat, outputs))
    report['attacks'].append({'name': 'source_not_mutated', 'passed': unchanged, 'detail': ''})
    for name, rows in groups.items():
        bad = [{'input': list(r), 'expected': target.oracle(r), 'actual': answers[r]} for r in rows
               if type(answers[r]) is not int or answers[r] != target.oracle(r)]
        report['attacks'].append({'name': name, 'passed': not bad, 'cases': len(rows), 'detail': bad[:3]})
    out_of_bounds = []
    for row in flat:
        low, high = target.bounds(row)
        value = answers[row]
        if type(value) is int and (value < low or (high is not None and value > high)):
            out_of_bounds.append({'input': list(row), 'actual': value, 'bounds': [low, high]})
    report['attacks'].append({'name': 'output_bounds', 'passed': not out_of_bounds, 'detail': out_of_bounds[:3]})
    broken = []
    for name, direction, rows in rels:
        values = [answers[r] for r in rows]
        step = (lambda a, b: a >= b) if direction == 'nonincreasing' else (lambda a, b: a <= b)
        if any(type(v) is not int for v in values) or not all(step(a, b) for a, b in zip(values, values[1:])):
            broken.append({'relation': name, 'inputs': [list(r) for r in rows], 'outputs': values})
    report['attacks'].append({'name': 'metamorphic_relations', 'passed': not broken, 'cases': len(rels), 'detail': broken[:2]})
    report['passed'] = all(item['passed'] for item in report['attacks'])
    return report


def verdict(gate_report, adversarial_report):
    """Combine the differential gate and the adversarial verifier into one decision."""
    if not gate_report.get('passed'):
        return 'reject', 'differential gate: ' + gate_report.get('reason', 'failed')
    if not adversarial_report['passed']:
        names = [a['name'] for a in adversarial_report['attacks'] if not a['passed']]
        return 'reject', 'adversarial verifier broke it: ' + ', '.join(names)
    return 'eligible_for_human_review', 'survived the gate and the adversarial verifier'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--candidate', required=True)
    parser.add_argument('--target', default='checkout')
    parser.add_argument('--backend', choices=['docker', 'local'], default='docker')
    parser.add_argument('--seed', type=int)
    parser.add_argument('--output', default='artifacts/adversarial-report.json')
    args = parser.parse_args()
    try:
        report = attack(args.candidate, args.backend, args.seed, get(args.target))
    except (OSError, ValueError) as exc:
        report = {'passed': False, 'reason': str(exc)}
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.output).write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['passed'] else 1)
