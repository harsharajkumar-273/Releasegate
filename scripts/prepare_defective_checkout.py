"""Create a separate defective checkout for real agent repair; no simulated fix."""
import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', help='New directory; must not already exist')
    args = parser.parse_args()
    target = Path(args.destination).resolve()
    if target == ROOT or ROOT in target.parents:
        parser.error('Destination must be outside the source repository')
    shutil.copytree(ROOT, target, ignore=shutil.ignore_patterns('.git', '.env', '.venv', 'artifacts', '__pycache__'))
    shutil.copyfile(ROOT / 'fixtures/defective_checkout.py', target / 'app/checkout.py')
    print(f'Defective source checkout prepared at {target}; no agent execution or repair occurred.')
