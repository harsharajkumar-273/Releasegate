"""Adversarial verifier: tries to break a repair candidate with inputs the repair agent never saw.

Generic over a Target (scripts/targets.py built-ins, or any JSON-configured function via
scripts/dynamic_target.py): the oracle, boundaries, metamorphic relations, bounds and
"known answer" literals all come from the target. Attacks: boundary and fresh-random
differential checks, exact half-way rounding (when the target has exact math), neighbors of
the incident and contract inputs, metamorphic relations, output bounds, determinism,
idempotence and a static hardcoding scan.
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
            allowed = SAFE_IMPORTS | set(getattr(target, 'allowed_imports', ()))
            if any(name.split('.')[0] not in allowed for name in names) or getattr(node, 'level', 0):
                add('import_outside_allowlist', node)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in BANNED_CALLS:
            add('environment_access', node)
        elif isinstance(node, ast.Constant) and type(node.value) in (int, str) and node.value in target.known_literals:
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


def neighbors(target):
    """Mutations of the incident and contract inputs: off-by-one, truncated, duplicated, shuffled."""
    rows = []
    for inputs, _ in (target.incident, *target.contract_cases):
        for index, value in enumerate(inputs):
            variants = []
            if type(value) is int:
                variants = [value - 2, value - 1, value + 1, value + 2]
            elif isinstance(value, str) and value:
                variants = [value[:-1], value[1:], value + value[-1], value.upper(), value.lower(), ' ' + value, value + ' ']
            elif isinstance(value, list) and value:
                variants = [value[:-1], value[1:], value + value[-1:], value[::-1], value + value]
            for variant in variants:
                row = list(inputs)
                row[index] = variant
                if target.valid(row):
                    rows.append(tuple(row))
    return rows


def key(row):
    return json.dumps(list(row))


def attack_inputs(rng, target):
    """Named attack groups, built from the target plus fresh randomness the agent never saw."""
    half = target.half_cases(200)
    rng.shuffle(half)
    groups = {'boundaries': [tuple(row) for row in target.boundaries()],
              'neighbors_of_known_cases': neighbors(target),
              'half_way_rounding': half[:80],
              'fresh_random': [tuple(target.sample(rng)) for _ in range(300)]}
    return {name: rows for name, rows in groups.items() if rows}


def relation_inputs(rng, target, repeats=12):
    return [(name, direction, [tuple(row) for row in build(rng)])
            for _ in range(repeats) for name, build, direction in target.relations]


def code_for(target):
    return (f'import json; from {target.module} import {target.function} as fn\n'
            'def call(row):\n'
            '    try: return fn(*row)\n'
            "    except BaseException as exc: return {'error': type(exc).__name__}\n"
            'print(json.dumps([[call(row), call(row)] for row in INPUTS]))')


def execute(candidate_root, target, rows, backend):
    """Run rows through the candidate in a fresh copy. Returns (outputs, source_unchanged, result)."""
    with tempfile.TemporaryDirectory(prefix='adversarial-') as directory:
        root = Path(directory) / 'checkout'
        shutil.copytree(candidate_root, root, ignore=shutil.ignore_patterns(*IGNORE))
        before = inventory(root)
        result = run(root, 'INPUTS = ' + repr([list(row) for row in rows]) + '\n' + code_for(target), backend=backend, limit=4000000)
        unchanged = inventory(root) == before
    try:
        outputs = json.loads(result['stdout'])
        if result['exit_code'] != 0 or len(outputs) != len(rows):
            raise ValueError
    except ValueError:
        return None, unchanged, result
    return outputs, unchanged, result


def numeric(value):
    return isinstance(value, (int, float)) and type(value) is not bool


def attack(candidate, backend='local', seed=None, target=CHECKOUT):
    candidate = Path(candidate).resolve()
    seed = seed if seed is not None else random.SystemRandom().randrange(2 ** 32)
    rng = random.Random(seed)
    groups, rels = attack_inputs(rng, target), relation_inputs(rng, target)
    flat = list({key(r): r for rows in [*groups.values(), *(rows for _, _, rows in rels)] for r in rows}.values())
    report = {'target': target.id, 'seed': seed, 'backend': backend, 'passed': False, 'attacks': [], 'static_findings': []}
    try:
        report['static_findings'] = static_findings((candidate / target.file).read_text(), target)
    except (OSError, SyntaxError) as exc:
        report['attacks'].append({'name': 'candidate_parses', 'passed': False, 'detail': type(exc).__name__})
        return report
    report['attacks'].append({'name': 'no_hardcoding_or_environment_probing', 'passed': not report['static_findings'],
                              'detail': sorted({f['rule'] for f in report['static_findings']})})
    outputs, unchanged, result = execute(candidate, target, flat, backend)
    if outputs is None:
        report['attacks'].append({'name': 'candidate_executes', 'passed': False, 'exit_code': result['exit_code'], 'detail': result['stderr'][-300:]})
        return report
    answers = {key(row): out[0] for row, out in zip(flat, outputs)}
    expected = dict(zip(map(key, flat), target.expected_batch(flat, backend)))
    report['attacks'].append({'name': 'source_not_mutated', 'passed': unchanged, 'detail': ''})
    report['attacks'].append({'name': 'deterministic', 'passed': all(out[0] == out[1] for out in outputs),
                              'detail': [list(r) for r, o in zip(flat, outputs) if o[0] != o[1]][:3]})
    for name, rows in groups.items():
        bad = [{'input': list(r), 'expected': expected[key(r)], 'actual': answers[key(r)]} for r in rows
               if not target.match(answers[key(r)], expected[key(r)])]
        report['attacks'].append({'name': name, 'passed': not bad, 'cases': len(rows), 'detail': bad[:3]})
    violations = []
    for row in flat:
        low, high = target.bounds(row)
        value = answers[key(row)]
        if numeric(value) and ((low is not None and value < low) or (high is not None and value > high)):
            violations.append({'input': list(row), 'actual': value, 'bounds': [low, high]})
        if target.length_at_most_param and hasattr(value, '__len__') and not isinstance(value, dict) \
                and len(value) > row[target.params.index(target.length_at_most_param)]:
            violations.append({'input': list(row), 'actual': value, 'rule': 'length_at_most_' + target.length_at_most_param})
    report['attacks'].append({'name': 'output_bounds', 'passed': not violations, 'detail': violations[:3]})
    broken = []
    for name, direction, rows in rels:
        values = [answers[key(r)] for r in rows]
        step = (lambda a, b: a >= b) if direction == 'nonincreasing' else (lambda a, b: a <= b)
        if not all(numeric(v) for v in values) or not all(step(a, b) for a, b in zip(values, values[1:])):
            broken.append({'relation': name, 'inputs': [list(r) for r in rows], 'outputs': values})
    report['attacks'].append({'name': 'metamorphic_relations', 'passed': not broken, 'cases': len(rels), 'detail': broken[:2]})
    if target.idempotent_param:
        index = target.params.index(target.idempotent_param)
        again = []
        for row in flat:
            out = answers[key(row)]
            if type(out) is type(row[index]):
                again.append(tuple(out if i == index else v for i, v in enumerate(row)))
        second, _, result = execute(candidate, target, again, backend) if again else ([], True, None)
        if second is None:
            report['attacks'].append({'name': 'idempotent', 'passed': False, 'exit_code': result['exit_code'], 'detail': result['stderr'][-300:]})
        else:
            bad = [{'input': list(r), 'once': answers[key(prev)], 'twice': o[0]}
                   for prev, r, o in zip([p for p in flat if type(answers[key(p)]) is type(p[index])], again, second)
                   if o[0] != answers[key(prev)]]
            report['attacks'].append({'name': 'idempotent', 'passed': not bad, 'cases': len(again), 'detail': bad[:3]})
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
