"""Exercise Blender setup without network, desktop access or system writes."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from snapshot import reason
import blender_chat as chat
import blender_extensions as extensions


class BlenderTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict(os.environ, HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        spec = importlib.util.spec_from_file_location('blender', ROOT / 'scripts/blender.py')
        b = self.b = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(b)
        b.APP = self.home / 'app'
        b.SYSTEM = self.home / 'system-link'
        b.DESKTOP = self.home / 'system.desktop'
        b.ROOTS[:3] = [b.APP, b.SYSTEM, b.DESKTOP]
        b.privileged = lambda args: args
        b.CODEX.parent.mkdir()
        b.PI.parent.mkdir(parents=True)
        self.original = '[mcp_servers.other]\ncommand = "other"\n'
        b.CODEX.write_text(self.original)
        b.PI.write_text('{"mcpServers":{"other":{"command":"other"}}}')

    def test_config_merge_and_removal(self):
        b = self.b
        b.apply_clients(b.clients('install'))
        self.assertEqual(b.clients('update'), {})
        self.assertEqual(tomllib.loads(b.CODEX.read_text())['mcp_servers']['blender'],
                         {**b.SERVER, 'env_vars': ['CODEX_THREAD_ID', 'XDG_RUNTIME_DIR']})
        self.assertEqual(json.loads(b.PI.read_text())['mcpServers']['blender'], b.SERVER)
        b.apply_clients(b.clients('uninstall'))
        self.assertEqual(b.CODEX.read_text(), self.original)
        self.assertEqual(json.loads(b.PI.read_text())['mcpServers'], {'other': {'command': 'other'}})

    def test_conflict_preserves_clients(self):
        b = self.b
        b.PI.write_text('{"mcpServers":{"blender":{"command":"existing"}}}')
        for action in ('install', 'uninstall'):
            with self.assertRaises(ValueError):
                b.clients(action)
        self.assertEqual(b.CODEX.read_text(), self.original)

    def test_snapshot_exclusions(self):
        self.assertIsNone(reason(Path('.agents/skills/blender-skills'), is_dir=True))
        self.assertIsNone(reason(Path('.agents/skills/blender-skills/LICENSE')))
        for path in ('.config/blender', '.local/share/applications/blender.desktop'):
            self.assertTrue(reason(Path(path)))

    def test_existing_distribution_and_modified_skill(self):
        b = self.b
        b.APP.mkdir()
        for name in ('blender', 'blender-launcher'):
            exe = b.APP / name
            exe.write_text('#!/bin/sh\necho "Blender 5.0.1"\n')
            exe.chmod(0o755)
        (b.APP / 'blender.desktop').write_text('Exec=blender %f\n')
        (b.APP / 'blender.svg').write_text('icon')
        b.USER.parent.mkdir(parents=True)
        b.USER.symlink_to(b.APP / 'blender')
        addon = self.home / 'addon'
        addon.write_bytes(b'addon')
        b.ADDON_SHA = hashlib.sha256(addon.read_bytes()).hexdigest()
        b.addon_source = lambda: addon
        with patch.object(b.shutil, 'which', return_value='/bin/true'), patch.object(extensions, 'restore'):
            for action in ('install', 'update'):
                b.install(self.home, b.clients(action))
        skill = b.PACK / 'blender-director/SKILL.md'
        if b.PSX_SOURCE.is_dir():
            payload = b.psx_payload()
            for name in b.PSX_SCRIPTS:
                self.assertEqual(payload[name], (b.PSX_SOURCE / name).read_bytes())
            for name, data in payload.items():
                self.assertEqual((b.PSX_TARGET / name).read_bytes(), data)
            if b.PSX_ADAPTER in payload:
                self.assertEqual(payload['bof3-root.txt'].decode().strip(),
                                 str(b.HERE.parents[1] / 'rebof3-simple/out/extracted'))
        skill.write_text('edited')
        b.shared_skills(set())
        self.assertEqual(skill.read_text(), 'edited')
        original = b.CHAT.read_bytes()
        b.CHAT.write_text('edited')
        with self.assertRaises(subprocess.CalledProcessError):
            b.receipt('verify')
        b.CHAT.write_bytes(original)
        with patch.object(sys, 'argv', ['blender.py', 'uninstall']):
            b.main()
        self.assertTrue(b.USER.is_symlink())
        self.assertFalse((b.PSX_TARGET / '__init__.py').exists())
        self.assertTrue((b.APP / 'blender').exists())
        self.assertFalse(b.SYSTEM.is_symlink())
        self.assertEqual(skill.read_text(), 'edited')
        self.assertFalse(b.PI_HOOK.exists())
        self.assertEqual(b.CODEX.read_text(), self.original)

    def test_identity_and_read_only_status(self):
        with patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.home)}, clear=True):
            with self.assertRaises(RuntimeError):
                chat.read_state()
            os.environ['CODEX_THREAD_ID'] = 'same'
            codex = chat.directory()
            self.assertEqual(chat.control('status', None), 3)
            self.assertFalse(codex.exists())
            os.environ['BLENDER_PI_SESSION'] = 'same'
            pi = chat.directory(create=True)
            self.assertNotEqual(pi, codex)
            self.assertEqual(pi.stat().st_mode & 0o777, 0o700)
            os.environ['BLENDER_PI_SESSION'] = 'another'
            self.assertNotEqual(pi, chat.directory())

    def test_stale_process_and_existing_window(self):
        self.assertFalse(chat.alive(dict(pid=os.getpid(), started='invalid')))
        with patch.dict(os.environ, {'XDG_RUNTIME_DIR': str(self.home), 'CODEX_THREAD_ID': 'example'}):
            with patch.object(chat, 'read_state', return_value={'pid': 10, 'port': 30000}), \
                    patch.object(chat, 'probe', side_effect=TimeoutError), patch.object(chat.subprocess, 'Popen') as spawn:
                with self.assertRaises(TimeoutError):
                    chat.control('ensure', None)
                spawn.assert_not_called()

    def test_extension_capture_is_limited_to_catalog_metadata(self):
        repo = self.home / 'blender_org'
        (repo / 'example').mkdir(parents=True)
        (repo / 'example/blender_manifest.toml').write_text('id="example"\nversion="1.0.0"\ntype="add-on"')
        (repo / '.blender_ext').mkdir()
        item = dict(id='example', version='1.0.0', archive_hash='sha256:' + 'a'*64, other='ignored')
        (repo / '.blender_ext/index.json').write_text(json.dumps({'data': [item]}))
        settings = self.home / 'settings.json'
        with patch.object(extensions, 'REPO', repo), patch.object(extensions, 'SETTINGS', settings), \
                patch.object(extensions, 'enabled', return_value={extensions.PREFIX+'example'}):
            extensions.capture('blender')
            self.assertEqual(json.loads(settings.read_text())['extensions'],
                             [dict(id='example', version='1.0.0', enabled=True, sha256='a'*64)])
            extensions.restore('blender', check=True)

    def test_dry_run(self):
        for action in ('install', 'update', 'check', 'uninstall'):
            subprocess.run(['bash', ROOT / 'scripts/blender.sh', action, '--dry-run'], check=True)
        self.assertFalse(self.b.RECEIPT.exists())
        self.assertEqual(self.b.CODEX.read_text(), self.original)
