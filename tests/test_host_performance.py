"""Host performance is opt-in and ordered before the AI stack."""

from pathlib import Path
import subprocess
import unittest


ROOT = Path(__file__).resolve().parents[1]


def preview(*args):
    return subprocess.check_output(
        ['bash', 'bootstrap.sh', *args, '--dry-run'], cwd=ROOT, text=True,
        stderr=subprocess.STDOUT,
    )


class HostPerformanceTests(unittest.TestCase):
    def test_opt_in(self):
        self.assertNotIn('host-performance.sh', preview('install'))
        plan = preview('install', '--profile', 'minimal', '--with-host-performance')
        self.assertEqual(plan.count('host-performance.sh install'), 1)

    def test_standalone_and_order(self):
        self.assertIn('host-performance.sh check', preview('check', '--only', 'host-performance'))
        plan = preview('update', '--only', 'easyllama,host-performance')
        self.assertLess(plan.index('host-performance.sh update'), plan.index('easyllama.sh update'))

    def test_removal_preflight(self):
        plan = preview('uninstall', '--only', 'host-performance,easyllama')
        self.assertIn('host-performance.sh uninstall --verify', plan)
        self.assertLess(plan.rindex('easyllama.sh uninstall'), plan.rindex('host-performance.sh uninstall'))
