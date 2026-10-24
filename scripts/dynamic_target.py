"""Config-driven targets: point the trust layer at any pure function with a JSON file.

A config names the function, describes each parameter's domain (int, float, bool, str,
choice, list), points at a trusted reference implementation (the oracle), and gives the
incident assertion and contracts. Inputs are generated from the domains; expected outputs
come from running the reference in the same sandbox runner the candidate uses. No engine
code changes per function.

Configs and reference files are protected policy: load them from the trusted validator side,
never from a repair branch. The function under test must be pure and deterministic, take
JSON-representable arguments and return a JSON-representable value.
"""
import ast
import importlib.util
import json
import random
import shutil
import string
import tempfile
from pathlib import Path

KINDS = ('int', 'float', 'bool', 'str', 'choice', 'list')
MAX_CONFIG_BYTES = 100000


class Domain:
    """One parameter's input domain: sampling, edge values and membership."""

    def __init__(self, spec):
        if not isinstance(spec, dict) or spec.get('type') not in KINDS or not isinstance(spec.get('name'), str):
            raise ValueError(f'Invalid parameter spec: {spec!r}')
        self.name, self.kind = spec['name'], spec['type']
        self.extra_edges = list(spec.get('edges', []))
        if self.kind == 'int':
            self.lo, self.hi = spec.get('min', 0), spec.get('max', 1000)
            if type(self.lo) is not int or type(self.hi) is not int or self.lo > self.hi:
                raise ValueError(f'Invalid int range for {self.name}')
        elif self.kind == 'float':
            self.lo, self.hi = float(spec.get('min', 0.0)), float(spec.get('max', 1000.0))
            if self.lo > self.hi:
                raise ValueError(f'Invalid float range for {self.name}')
        elif self.kind == 'str':
            self.alphabet = spec.get('alphabet', string.ascii_letters + string.digits + ' -_')
            self.max_len = spec.get('max_len', 20)
            if not isinstance(self.alphabet, str) or not self.alphabet or type(self.max_len) is not int or not 0 <= self.max_len <= 200:
                raise ValueError(f'Invalid string spec for {self.name}')
        elif self.kind == 'choice':
            self.values = spec.get('values')
            if not isinstance(self.values, list) or not self.values:
                raise ValueError(f'Invalid choices for {self.name}')
        elif self.kind == 'list':
            self.element = Domain({**spec.get('element', {}), 'name': self.name + '[]'})
            self.max_len = spec.get('max_len', 8)
            if type(self.max_len) is not int or not 0 <= self.max_len <= 100:
                raise ValueError(f'Invalid list spec for {self.name}')

    def sample(self, rng):
        kind = self.kind
        if kind == 'int':
            return rng.choice(self.edges()) if rng.random() < 0.15 else rng.randint(self.lo, self.hi)
        if kind == 'float':
            return round(rng.uniform(self.lo, self.hi), 6)
        if kind == 'bool':
            return rng.random() < 0.5
        if kind == 'choice':
            return rng.choice(self.values)
        if kind == 'str':
            return ''.join(rng.choice(self.alphabet) for _ in range(rng.randint(0, self.max_len)))
        pool = [self.element.sample(rng) for _ in range(3)]
        return [rng.choice(pool) if rng.random() < 0.7 else self.element.sample(rng) for _ in range(rng.randint(0, self.max_len))]

    def edges(self):
        """Built-in edge values plus any the config author knows matter (the `edges` key)."""
        found = self._builtin_edges()
        found += [v for v in self.extra_edges if self.contains(v) and v not in found]
        return found

    def _builtin_edges(self):
        kind = self.kind
        if kind == 'int':
            raw = [self.lo, self.lo + 1, self.hi - 1, self.hi, 0, 1, -1, (self.lo + self.hi) // 2]
            return sorted({v for v in raw if self.lo <= v <= self.hi})
        if kind == 'float':
            raw = [self.lo, self.hi, 0.0, 1.0, (self.lo + self.hi) / 2, self.lo + 1e-6]
            return sorted({v for v in raw if self.lo <= v <= self.hi})
        if kind == 'bool':
            return [False, True]
        if kind == 'choice':
            return list(self.values)
        if kind == 'str':
            found = ['', self.alphabet[0]]
            if self.max_len:
                found.append(self.alphabet[0] * self.max_len)
            for sep in (' ', '-', '_'):
                if sep in self.alphabet:
                    found += [f'a{sep}{sep}b', f'{sep}a{sep}', f'{sep}{sep}']
            found += [c for c in self.alphabet if not c.isascii()] + ['a' + c for c in self.alphabet if not c.isascii()]
            return [v for v in dict.fromkeys(found) if len(v) <= self.max_len and all(c in self.alphabet for c in v)]
        edge = self.element.edges()
        x, y = edge[0], edge[-1]
        found = [[], [x], [x, x], [x, y], [y, x, y]]
        if self.max_len:
            found.append([x] * self.max_len)
        return [v for v in found if len(v) <= self.max_len]

    def contains(self, value):
        kind = self.kind
        if kind == 'int':
            return type(value) is int and self.lo <= value <= self.hi
        if kind == 'float':
            return isinstance(value, (int, float)) and type(value) is not bool and self.lo <= value <= self.hi
        if kind == 'bool':
            return type(value) is bool
        if kind == 'choice':
            return value in self.values
        if kind == 'str':
            return isinstance(value, str) and len(value) <= self.max_len and all(c in self.alphabet for c in value)
        return isinstance(value, list) and len(value) <= self.max_len and all(self.element.contains(v) for v in value)


def _load_function(path, name):
    spec = importlib.util.spec_from_file_location('trust_reference_' + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, name)


def _jsonable(value):
    return json.loads(json.dumps(value))


class ConfigTarget:
    """Duck-typed twin of scripts.targets.Target, built from a trusted JSON config."""

    def __init__(self, config, base):
        base = Path(base)
        for key in ('id', 'title', 'file', 'function', 'params', 'reference', 'incident', 'contracts'):
            if key not in config:
                raise ValueError(f'Config is missing {key!r}')
        if not str(config['reference'].get('file', '')).endswith('.py') or 'TODO' in json.dumps(config):
            raise ValueError('Config still has TODO placeholders; fill in reference, incident and contracts')
        self.id, self.title, self.file, self.function = config['id'], config['title'], config['file'], config['function']
        if not self.file.endswith('.py') or self.file.startswith('/') or '..' in self.file:
            raise ValueError('file must be a relative .py path')
        self.domains = [Domain(spec) for spec in config['params']]
        self.params = tuple(domain.name for domain in self.domains)
        self.verifier_path = None
        self.defect_shapes = ()
        self.float_tol = config.get('float_tol', 0)
        self.idempotent_param = config.get('idempotent_param')
        self.length_at_most_param = config.get('length_at_most_param')
        self.endpoint = config.get('endpoint')
        self.allowed_imports = frozenset(config.get('allowed_imports', []))
        self._bounds = config.get('bounds') or {}
        self._relations = config.get('relations') or []
        for name in (self.idempotent_param, self.length_at_most_param):
            if name is not None and name not in self.params:
                raise ValueError(f'Unknown parameter {name!r}')
        self.reference_path = (base / config['reference']['file']).resolve()
        self.reference_function = config['reference'].get('function', self.function)
        if not self.reference_path.is_file() or self.reference_path.stat().st_size > MAX_CONFIG_BYTES:
            raise ValueError('Reference file missing or too large')
        self._reference_source = self.reference_path.read_text()
        arguments = [a.arg for node in ast.parse(self._reference_source).body
                     if isinstance(node, ast.FunctionDef) and node.name == self.reference_function for a in node.args.args]
        if tuple(arguments) != self.params:
            raise ValueError(f'Reference parameters {arguments} do not match config params {list(self.params)}')
        self._fn = None
        incident = config['incident']
        self.incident = (tuple(incident['inputs']), incident['expected'])
        self.contract_cases = tuple((tuple(c['inputs']), c['expected']) for c in config['contracts'])
        for inputs, expected in (self.incident, *self.contract_cases):
            if len(inputs) != len(self.params) or not self.valid(inputs):
                raise ValueError(f'Config case outside the declared domain: {inputs!r}')
            if not self.match(self.oracle(inputs), expected):
                raise ValueError(f'Reference disagrees with the config for {inputs!r}: the spec is inconsistent')
        for relation in self._relations:
            index = self.params.index(relation['param']) if relation.get('param') in self.params else -1
            if index < 0 or self.domains[index].kind not in ('int', 'float') or relation.get('direction') not in ('nondecreasing', 'nonincreasing'):
                raise ValueError(f'Invalid relation {relation!r}')
        literals = set(config.get('known_literals', []))
        for _, expected in (self.incident, *self.contract_cases):
            if type(expected) is int and abs(expected) >= 100 or isinstance(expected, str) and len(expected) >= 4:
                literals.add(expected)
        self.known_literals = frozenset(literals)
        baseline = config.get('baseline') or {}
        self.defect_source = (base / baseline['defective']).read_text() if baseline.get('defective') else None
        self.plausible_source = (base / baseline['plausible_wrong']).read_text() if baseline.get('plausible_wrong') else None
        self.defect_path = (base / baseline['defective']).resolve() if baseline.get('defective') else None

    # -- Target interface -------------------------------------------------------------
    @property
    def module(self):
        return self.file[:-3].replace('/', '.')

    @property
    def signature(self):
        return f'def {self.function}({", ".join(self.params)}):\n'

    def valid(self, inputs):
        return len(inputs) == len(self.domains) and all(d.contains(v) for d, v in zip(self.domains, inputs))

    def sample(self, rng):
        return tuple(d.sample(rng) for d in self.domains)

    def boundaries(self):
        """One-at-a-time edge values around a typical row, plus fixed pseudo-random edge mixes."""
        rng = random.Random(0)
        typical = [d.edges()[len(d.edges()) // 2] for d in self.domains]
        rows = [tuple(typical)]
        for i, domain in enumerate(self.domains):
            for edge in domain.edges():
                row = list(typical)
                row[i] = edge
                rows.append(tuple(row))
        for _ in range(120):
            rows.append(tuple(rng.choice(d.edges()) for d in self.domains))
        seen, unique = set(), []
        for row in rows:
            key = json.dumps(row)
            if key not in seen and self.valid(row):
                seen.add(key)
                unique.append(row)
        return unique

    def half_cases(self, limit=40):
        return []

    def scan_grid(self):
        return iter(())

    @property
    def relations(self):
        def builder(index):
            domain = self.domains[index]

            def build(rng):
                row = list(self.sample(rng))
                values = sorted({domain.sample(rng) for _ in range(12)})[:6]
                if len(values) < 2:
                    values = domain.edges()[:6]
                return [tuple(row[:index] + [v] + row[index + 1:]) for v in values]
            return build
        return tuple((f"{r['direction']}_in_{r['param']}", builder(self.params.index(r['param'])), r['direction'])
                     for r in self._relations)

    def bounds(self, inputs):
        high = self._bounds.get('max')
        if isinstance(high, str):
            high = inputs[self.params.index(high)]
        return (self._bounds.get('min'), high)

    def match(self, actual, expected):
        if self.float_tol and all(isinstance(v, (int, float)) and type(v) is not bool for v in (actual, expected)):
            return abs(actual - expected) <= self.float_tol
        return type(actual) is type(expected) and actual == expected

    def oracle(self, inputs):
        """Trusted, host-side single call (used by the canary). Errors compare by exception type."""
        if self._fn is None:
            self._fn = _load_function(self.reference_path, self.reference_function)
        try:
            return _jsonable(self._fn(*json.loads(json.dumps(list(inputs)))))
        except Exception as exc:
            return {'error': type(exc).__name__}

    def expected_batch(self, rows, backend='local'):
        """Run the reference in the same sandbox runner as the candidate, in its own invocation."""
        from scripts.validate_repair import run
        with tempfile.TemporaryDirectory(prefix='trust-reference-') as directory:
            root = Path(directory) / 'reference'
            root.mkdir()
            (root / 'trust_reference.py').write_text(self._reference_source)
            code = ('import json\nfrom trust_reference import ' + self.reference_function + ' as fn\n'
                    'INPUTS = ' + repr([list(row) for row in rows]) + '\n'
                    'def call(row):\n'
                    '    try: return fn(*row)\n'
                    "    except BaseException as exc: return {'error': type(exc).__name__}\n"
                    'print(json.dumps([call(row) for row in INPUTS]))')
            result = run(root, code, backend=backend, limit=4000000)
        try:
            values = json.loads(result['stdout'])
            if result['exit_code'] != 0 or len(values) != len(rows):
                raise ValueError
        except ValueError:
            raise RuntimeError('Reference implementation failed in the sandbox: ' + result['stderr'][-300:]) from None
        return values


def load_target(path):
    path = Path(path)
    if path.stat().st_size > MAX_CONFIG_BYTES:
        raise ValueError('Config exceeds size limit')
    return ConfigTarget(json.loads(path.read_text()), path.parent)


def draft_config(module_path, function):
    """Draft a config from a function's type annotations. The author fills in the TODO fields."""
    tree = ast.parse(Path(module_path).read_text())
    node = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == function), None)
    if node is None:
        raise ValueError(f'{function} not found in {module_path}')

    def simple(base, name):
        extra = {'int': {'min': 0, 'max': 1000}, 'float': {'min': 0.0, 'max': 1000.0}, 'str': {'max_len': 20}}.get(base)
        if base == 'bool':
            return {'name': name, 'type': 'bool'}
        if extra is None:
            return {'name': name, 'type': 'int', 'min': 0, 'max': 1000, '_todo': f'could not map annotation {base!r}'}
        return {'name': name, 'type': base, **extra}

    def domain(annotation, name):
        text = ast.unparse(annotation) if annotation is not None else 'int'
        base = text.split('[')[0].lower()
        if base in ('list', 'sequence'):
            inner = text[text.index('[') + 1:-1].lower() if '[' in text else 'int'
            return {'name': name, 'type': 'list', 'max_len': 8,
                    'element': {k: v for k, v in simple(inner, 'x').items() if k != 'name'}}
        return simple(base, name)
    return {'id': function, 'title': 'TODO title', 'file': str(module_path), 'function': function,
            'params': [domain(a.annotation, a.arg) for a in node.args.args],
            'reference': {'file': 'TODO reference.py (trusted, independently written oracle)'},
            'incident': {'inputs': 'TODO', 'expected': 'TODO'},
            'contracts': ['TODO at least one {"inputs": [...], "expected": ...}']}
