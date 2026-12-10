import base64
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from network import decode_tables


class RouterRestoreTests(unittest.TestCase):
    def test_qwen_target_replaces_only_the_captured_qwen_combo(self):
        tables = dict.fromkeys(('settings', 'providerNodes', 'providerConnections',
                                'apiKeys', 'proxyPools'), [])
        tables['combos'] = [
            {'name': 'qwen-combo', 'models': '["qwen3-chat/bonsai-chat"]'},
            {'name': 'other-combo', 'models': '["other/chat"]'},
        ]
        captured = base64.b64encode(json.dumps(tables).encode()).decode()
        overrides = {'qwen-combo': ['qwen3-chat/qwen3-chat']}
        restored = decode_tables({'format': 2, 'tables': captured, 'combo_models': overrides})
        self.assertEqual(json.loads(restored['combos'][0]['models']), overrides['qwen-combo'])
        self.assertEqual(restored['combos'][1], tables['combos'][1])

    def test_combo_override_cannot_create_or_ambiguously_replace_a_combo(self):
        tables = dict.fromkeys(('settings', 'providerNodes', 'providerConnections',
                                'apiKeys', 'proxyPools'), [])
        record = {'name': 'qwen-combo', 'models': '["qwen3-chat/bonsai-chat"]'}
        for combos in ([], [record, record]):
            with self.subTest(combos=combos):
                tables['combos'] = combos
                captured = base64.b64encode(json.dumps(tables).encode()).decode()
                with self.assertRaises(ValueError):
                    decode_tables({'format': 2, 'tables': captured,
                                   'combo_models': {'qwen-combo': ['qwen3-chat/qwen3-chat']}})
