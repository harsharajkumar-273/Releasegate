"""Differential repair gate for trusted local checkouts, not a code sandbox."""
import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.targets import CHECKOUT, get

IGNORE = {'.git', '__pycache__', '.venv', 'artifacts', '.env'}


def inventory(root):
    if not root.is_dir():
        raise ValueError('Verification source directory does not exist')
    files = {}
    for path in root.rglob('*'):
        if any(part in IGNORE for part in path.relative_to(root).parts):
            continue
        if path.is_symlink():
            raise ValueError('Symlinks are not allowed in repair inputs')
        if path.is_file():
            files[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return files


def run(root, code, timeout=20, backend='local', limit=12000):
    container_name = None
    runtime_directory = None
    try:
        prefix = 'import sys; sys.path.insert(0, sys.argv[1]); '
        if backend == 'docker':
            import uuid
            container_name = 'repair-' + uuid.uuid4().hex
            runtime_directory = tempfile.TemporaryDirectory(prefix='repair-runtime-')
            cidfile = Path(runtime_directory.name) / 'container.id'
            command = ['docker', 'run', '--cidfile', str(cidfile), '--name', container_name, '--rm', '--network=none', '--read-only',
                       '--cap-drop=ALL', '--security-opt=no-new-privileges',
                       '--pids-limit=64', '--memory=256m', '--cpus=1',
                       '--user=65532:65532', '--tmpfs=/tmp:rw,noexec,nosuid,size=16m',
                       '--mount', f'type=bind,source={root},target=/checkout,readonly',
                       '--workdir=/checkout', 'python:3.12-slim', 'python', '-I', '-B',
                       '-c', prefix + code, '/checkout']
        else:
            command = [sys.executable, '-I', '-B', '-c', prefix + code, str(root)]
        import os
        execution_env = {'PATH': os.environ.get('PATH','/usr/bin:/bin')}
        if backend == 'docker':
            # These settings connect the trusted Docker CLI to a CI daemon.
            # They are not container environment variables or candidate mounts.
            for key in ('DOCKER_HOST', 'DOCKER_TLS_VERIFY', 'DOCKER_CERT_PATH'):
                if key in os.environ:
                    execution_env[key] = os.environ[key]
        result = subprocess.run(command, cwd=root, capture_output=True, text=True,
                                timeout=timeout, env=execution_env)
        if backend == 'docker':
            import re
            # The host-side Docker CLI writes this file only after creating the
            # container. Candidate code cannot access it through its mounts.
            if not cidfile.is_file() or not re.fullmatch('[0-9a-f]{64}',cidfile.read_text().strip()):
                return {'exit_code':125,'stdout':'','stderr':'Container execution unavailable before candidate startup'}
        return {'exit_code': result.returncode, 'stdout': result.stdout[-limit:], 'stderr': result.stderr[-12000:]}
    except OSError as exc:
        return {'exit_code': 125, 'stdout': '', 'stderr': f'Execution unavailable: {type(exc).__name__}'}
    except subprocess.TimeoutExpired:
        return {'exit_code': 124, 'stdout': '', 'stderr': 'Validation exceeded time limit'}
    finally:
        if container_name:
            try:
                subprocess.run(['docker', 'rm', '-f', container_name], capture_output=True, timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass
        if runtime_directory is not None:
            runtime_directory.cleanup()


def validate(baseline, candidate, backend='local', target=CHECKOUT):
    baseline, candidate = Path(baseline).resolve(), Path(candidate).resolve()
    before, after = inventory(baseline), inventory(candidate)
    def tree_fingerprint(files):
        return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
    changed = sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))
    permitted = lambda p: p == target.file or (p.startswith('tests/regressions/') and p.endswith('.py') and p not in before)
    forbidden = [p for p in changed if not permitted(p)]
    added_tests = [p for p in changed if p.startswith('tests/regressions/test_') and p.endswith('.py')]
    report = {'target': target.id, 'scope': 'Trusted local validation' if backend == 'local' else 'Read-only container validation', 'backend': backend, 'changed_files': changed, 'forbidden_changes': forbidden, 'passed': False, 'baseline_fingerprint': tree_fingerprint(before), 'candidate_fingerprint': tree_fingerprint(after)}
    if forbidden or not added_tests:
        report['reason'] = 'Protected files changed or no new regression test supplied'
        return report
    # Read literal contract data without importing baseline code on the host.
    import ast
    if target.verifier_path:
        tree = ast.parse((baseline / target.verifier_path).read_text())
        fixture_nodes = [node.value for node in tree.body if isinstance(node, ast.Assign)
                         and any(isinstance(t, ast.Name) and t.id == 'CASES' for t in node.targets)]
        if len(fixture_nodes) != 1:
            raise ValueError('Baseline must define one literal CASES assignment')
        cases = ast.literal_eval(fixture_nodes[0])
        if not isinstance(cases, list) or not 1 <= len(cases) <= 100:
            raise ValueError('Invalid contract fixture count')
        for case in cases:
            if not isinstance(case, dict) or any(type(case.get(key)) is not int for key in (*target.params, 'expected_cents')):
                raise ValueError('Invalid contract fixture')
    else:
        cases = [{**dict(zip(target.params, inputs)), 'expected_cents': expected} for inputs, expected in target.contract_cases]
    def stage(source, code, overlay=False, timeout=20):
        with tempfile.TemporaryDirectory(prefix='repair-stage-') as directory:
            root = Path(directory) / 'checkout'
            shutil.copytree(source, root, ignore=shutil.ignore_patterns(*IGNORE))
            if overlay:
                for path in changed:
                    if path.startswith('tests/regressions/'):
                        target = root / path
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(candidate / path, target)
            initial = inventory(root)
            result = run(root, code, backend=backend, timeout=timeout)
            try:
                result['source_unchanged'] = inventory(root) == initial
            except (ValueError, OSError):
                result['source_unchanged'] = False
            return result

    regression = "import unittest; suite=unittest.defaultTestLoader.discover('tests/regressions'); count=suite.countTestCases(); result=unittest.TextTestRunner(verbosity=2).run(suite); sys.exit(0 if count and result.wasSuccessful() else 1)"
    report['before'] = stage(baseline, regression, overlay=True)
    report['after'] = stage(candidate, regression)
    report['existing_tests'] = stage(candidate, "import unittest; suite=unittest.defaultTestLoader.discover('tests'); result=unittest.TextTestRunner(verbosity=2).run(suite); sys.exit(not result.wasSuccessful())", timeout=120)
    # Exact integer arithmetic oracle, plus per-run unpredictable inputs.
    # These are independent properties, not secret policy or a hostile-code sandbox.
    import random
    rng = random.SystemRandom()
    rows = [tuple(case[key] for key in target.params) for case in cases]
    rows += [tuple(target.sample(rng)) for _ in range(128)]
    inputs = [dict(zip(target.params, row)) for row in rows]
    report['property_cases'] = len(inputs)
    expected = target.expected_batch(rows, backend)
    code = (f'import json; from {target.module} import {target.function} as fn; '
            'print(json.dumps([fn(**row) for row in ' + repr(inputs) + ']))')
    report['contracts'] = stage(candidate, code)
    try:
        actual = json.loads(report['contracts']['stdout'])
        contracts_pass = report['contracts']['exit_code'] == 0 and isinstance(actual, list) and len(actual) == len(expected) and all(target.match(value, wanted) for value, wanted in zip(actual, expected))
    except (ValueError, TypeError):
        contracts_pass = False
    import ast
    # Bind reproduction to the current incident's pricing invariant. Marker-only
    # assertions cannot serve as incident regression evidence.
    incident_assertion = False
    for path in added_tests:
        try:
            tree = ast.parse((candidate / path).read_text())
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'assertEqual' and len(node.args) == 2):
                    continue
                call, expected_node = node.args
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == target.function:
                    if [ast.literal_eval(arg) for arg in call.args] == list(target.incident[0]) and ast.literal_eval(expected_node) == target.incident[1]:
                        incident_assertion = True
        except (ValueError, SyntaxError, TypeError):
            pass
    report['incident_assertion_present'] = incident_assertion
    reproduced = report['before']['exit_code'] == 1 and 'FAIL:' in report['before']['stderr'] and 'ERROR:' not in report['before']['stderr']
    unchanged = all(report[key]['source_unchanged'] for key in ('before', 'after', 'existing_tests', 'contracts'))
    report['passed'] = incident_assertion and reproduced and unchanged and report['after']['exit_code'] == 0 and report['existing_tests']['exit_code'] == 0 and contracts_pass
    report['reason'] = 'Verified differential tests and independent pricing properties' if report['passed'] else 'Source mutation, reproduction, tests, or independent properties failed'
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', required=True)
    parser.add_argument('--candidate', required=True)
    parser.add_argument('--target', default='checkout')
    parser.add_argument('--backend', choices=['docker','local'], default='docker')
    parser.add_argument('--output', default='artifacts/repair-validation.json')
    args = parser.parse_args()
    try:
        report = validate(args.baseline, args.candidate, backend=args.backend, target=get(args.target))
    except (ValueError, OSError) as exc:
        report = {'passed': False, 'reason': str(exc)}
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['passed'] else 1)
