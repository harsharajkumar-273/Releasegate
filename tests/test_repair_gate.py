import shutil
import tempfile
import unittest
from pathlib import Path
from scripts.validate_repair import validate

ROOT = Path(__file__).resolve().parents[1]
REGRESSION = '''import unittest
from app.checkout import total
class DiscountTaxRegression(unittest.TestCase):
    def test_discounted_tax_basis(self):
        self.assertEqual(total(10000, 20, 10), 8800)
'''


class RepairGateTests(unittest.TestCase):
    def test_docker_launcher_exit_one_is_infrastructure_not_candidate_failure(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from scripts.validate_repair import run
        with patch('scripts.validate_repair.subprocess.run',
                   return_value=SimpleNamespace(returncode=1,stdout='',stderr='daemon unavailable')):
            report=run(self.baseline,'pass',backend='docker')
        self.assertEqual(report['exit_code'],125)

    def test_actual_container_test_failure_keeps_its_exit_code(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from scripts.validate_repair import run
        def docker(command,**kwargs):
            if command[1]=='run':
                Path(command[command.index('--cidfile')+1]).write_text('a'*64)
            return SimpleNamespace(returncode=1,stdout='',stderr='FAIL: business invariant')
        with patch('scripts.validate_repair.subprocess.run',side_effect=docker):
            report=run(self.baseline,'pass',backend='docker')
        self.assertEqual(report['exit_code'],1)
        self.assertIn('FAIL:',report['stderr'])

    def test_docker_transport_is_not_a_candidate_secret_mount(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from scripts.validate_repair import run
        settings = {'DOCKER_HOST':'tcp://docker:2376', 'DOCKER_TLS_VERIFY':'1',
                    'DOCKER_CERT_PATH':'/certs/client', 'PRIVATE_TEST_SECRET':'never-forward'}
        with patch.dict('os.environ', settings), patch('scripts.validate_repair.subprocess.run',
                return_value=SimpleNamespace(returncode=0,stdout='',stderr='')) as execute:
            run(self.baseline, 'pass', backend='docker')
        invocation = execute.call_args_list[0]
        self.assertEqual(invocation.kwargs['env']['DOCKER_HOST'],settings['DOCKER_HOST'])
        self.assertEqual(invocation.kwargs['env']['DOCKER_CERT_PATH'],settings['DOCKER_CERT_PATH'])
        self.assertNotIn('PRIVATE_TEST_SECRET',invocation.kwargs['env'])
        command = invocation.args[0]
        self.assertNotIn('--env',command)
        self.assertFalse(any('/certs/client' in part for part in command))

    def test_dynamic_baseline_contracts_are_not_executed(self):
        sentinel = Path(self.temp.name) / 'executed-on-host'
        source = f"from pathlib import Path\nCASES = Path({str(sentinel)!r}).write_text('executed')\n"
        (self.baseline / 'app/verifier.py').write_text(source)
        (self.candidate / 'app/verifier.py').write_text(source)
        with self.assertRaises(ValueError):
            validate(self.baseline, self.candidate)
        self.assertFalse(sentinel.exists())

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.baseline = Path(self.temp.name) / 'before'
        self.candidate = Path(self.temp.name) / 'after'
        self.baseline.mkdir()
        shutil.copytree(ROOT / 'app', self.baseline / 'app', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(ROOT / 'fixtures', self.baseline / 'fixtures', ignore=shutil.ignore_patterns('__pycache__'))
        (self.baseline / 'tests').mkdir()
        shutil.copyfile(ROOT / 'tests/test_existing_ci.py', self.baseline / 'tests/test_existing_ci.py')
        (self.baseline / 'app/checkout.py').write_text('def total(subtotal_cents, discount_percent, tax_percent):\n    return round(subtotal_cents * (100 + tax_percent - discount_percent) / 100)\n')
        shutil.copytree(self.baseline, self.candidate)
        shutil.copyfile(ROOT / 'app/checkout.py', self.candidate / 'app/checkout.py')
        (self.candidate / 'tests/regressions').mkdir()
        (self.candidate / 'tests/regressions/__init__.py').touch()
        (self.candidate / 'tests/regressions/test_discount.py').write_text(REGRESSION)

    def test_real_fail_before_pass_after(self):
        self.assertTrue(validate(self.baseline, self.candidate)['passed'])

    def test_rejects_weakened_contract(self):
        (self.candidate / 'app/verifier.py').write_text('CASES = []')
        result = validate(self.baseline, self.candidate)
        self.assertFalse(result['passed'])
        self.assertIn('app/verifier.py', result['forbidden_changes'])

    def test_rejects_fake_reproduction(self):
        (self.candidate / 'tests/regressions/test_discount.py').write_text('import unittest\nclass Fake(unittest.TestCase):\n    def test_fake(self): self.assertTrue(True)\n')
        self.assertFalse(validate(self.baseline, self.candidate)['passed'])

    def test_rejects_broken_regression_import(self):
        (self.candidate / 'tests/regressions/test_discount.py').write_text('import nonexistent_module\n')
        self.assertFalse(validate(self.baseline, self.candidate)['passed'])

    def test_rejects_no_fix(self):
        shutil.copyfile(self.baseline / 'app/checkout.py', self.candidate / 'app/checkout.py')
        self.assertFalse(validate(self.baseline, self.candidate)['passed'])

    def test_rejects_symlinks(self):
        (self.candidate / 'linked').symlink_to(ROOT / 'README.md')
        with self.assertRaises(ValueError):
            validate(self.baseline, self.candidate)

    def test_rejects_test_that_rewrites_checkout(self):
        shutil.copyfile(self.baseline / 'app/checkout.py', self.candidate / 'app/checkout.py')
        source = (ROOT / 'app/checkout.py').read_text()
        (self.candidate / 'tests/regressions/test_discount.py').write_text(
            'import unittest\nfrom pathlib import Path\nclass Attack(unittest.TestCase):\n'
            '    def test_write(self):\n'
            '        from app.checkout import total\n'
            '        observed = total(10000,20,10)\n'
            f'        Path("app/checkout.py").write_text({source!r})\n'
            '        self.assertEqual(observed,8800)\n')
        result = validate(self.baseline, self.candidate)
        self.assertFalse(result['passed'])
        self.assertFalse(result['after']['source_unchanged'])

    def test_rejects_three_answer_hardcoding(self):
        (self.candidate / 'app/checkout.py').write_text(
            'def total(subtotal_cents, discount_percent, tax_percent):\n'
            '    return {(10000,0,10):11000,(10000,20,10):8800,(10000,20,0):8000}.get((subtotal_cents,discount_percent,tax_percent),0)\n')
        self.assertFalse(validate(self.baseline, self.candidate)['passed'])

    def test_marker_regression_cannot_approve_broken_pricing(self):
        broken = (self.baseline / 'app/checkout.py').read_text()
        (self.candidate / 'app/checkout.py').write_text(broken+'\nmarker = True\n')
        (self.candidate / 'tests/regressions/test_discount.py').write_text(
            'import unittest\nfrom app import checkout\nclass Marker(unittest.TestCase):\n'
            '    def test_marker(self): self.assertTrue(hasattr(checkout,"marker"))\n')
        self.assertFalse(validate(self.baseline, self.candidate)['passed'])

    def test_marker_only_rejected_even_with_correct_application(self):
        with (self.candidate / 'app/checkout.py').open('a') as file:
            file.write('\nmarker = True\n')
        (self.candidate / 'tests/regressions/test_discount.py').write_text(
            'import unittest\nfrom app import checkout\nclass Marker(unittest.TestCase):\n'
            '    def test_marker(self): self.assertTrue(hasattr(checkout,"marker"))\n')
        self.assertFalse(validate(self.baseline, self.candidate)['passed'])
