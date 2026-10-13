"""Deterministic controller evaluation, explicitly not an agent benchmark."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.controller import Controller

rows = []
for trial in range(10):
    for scenario, expected in [('broken', 'rolled_back'), ('healthy', 'verified'), ('insufficient', 'held')]:
        controller = Controller()
        result = controller.release(f'{scenario}-{trial}', scenario)
        rows.append({'trial': trial, 'scenario': scenario, 'expected': expected, 'observed': result['status'], 'passed': result['status'] == expected})
report = {'scope': 'Local deterministic controller; no live cloud or Duo execution', 'trials': rows, 'passed': sum(row['passed'] for row in rows), 'total': len(rows)}
Path('artifacts').mkdir(exist_ok=True)
Path('artifacts/evaluation.json').write_text(json.dumps(report, indent=2))
print(f"Controller checks: {report['passed']}/{report['total']}")
raise SystemExit(0 if report['passed'] == report['total'] else 1)
