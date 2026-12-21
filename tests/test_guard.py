"""Regression checks for the credential guard's documentation handling."""

from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from guard import findings


class GuardTests(unittest.TestCase):
    def test_markdown_examples_do_not_trigger_credential_findings(self):
        doc = b'```json\n{"apiToken": "personal-key"}\n{"apiToken": "client-x-key"}\n```\n'
        self.assertEqual(findings('root/home/user/.agents/skills/example/SKILL.md.tmpl', doc), [])
        code = b'let config = Config { auth_token: self.auth_token, cancel_token: CancellationToken };\n'
        self.assertEqual(findings('root/home/user/.agents/skills/example/rules/example.md.tmpl', code), [])

    def test_markdown_digit_literals_and_config_assignments_still_report(self):
        self.assertIn('literal credential assignment',
                      findings('root/home/user/.agents/skills/example/SKILL.md.tmpl', b'api_key = "abc123456"\n'))
        self.assertIn('literal credential assignment',
                      findings('root/home/user/.config/example/config.json.tmpl', b'{"token": "personal-key"}\n'))


if __name__ == '__main__':
    unittest.main()
