"""Capture and restore only Blender.org extension selections."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib

SETTINGS = Path(__file__).resolve().parents[1] / 'templates/blender.json'
REPO = Path.home() / '.config/blender/5.0/extensions/blender_org'
PREFIX = 'bl_ext.blender_org.'


def enabled(binary):
    expr = ('import bpy,json; print("DOTFILES_EXTENSIONS=" + json.dumps('
            '[a.module for a in bpy.context.preferences.addons if a.module.startswith("bl_ext.blender_org.")]))')
    output = subprocess.check_output([binary, '-b', '--disable-autoexec', '--python-exit-code', '1',
                                      '--python-expr', expr], text=True)
    line = next(line for line in output.splitlines() if line.startswith('DOTFILES_EXTENSIONS='))
    return set(json.loads(line.split('=', 1)[1]))


def validate(item):
    if not (re.fullmatch(r'[a-z][a-z0-9_]*', item['id']) and
            re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', item['version']) and
            re.fullmatch(r'[a-f0-9]{64}', item['sha256']) and
            type(item['enabled']) is bool):
        raise ValueError('Invalid Blender extension selection')


def capture(binary):
    active = enabled(binary)
    selected = []
    manifests = sorted(REPO.glob('*/blender_manifest.toml'))
    if not manifests:
        raise ValueError('No Blender.org extensions found, keeping existing selections')
    index = json.loads((REPO / '.blender_ext/index.json').read_text())['data']
    for path in manifests:
        meta = tomllib.loads(path.read_text())
        if meta['type'] != 'add-on':
            continue
        name, version = meta['id'], meta['version']
        matches = [i for i in index if i['id'] == name and i['version'] == version]
        if len(matches) != 1:
            raise ValueError(f'Need one matching catalog entry for {name} {version}')
        item = dict(id=name, version=version, enabled=PREFIX + name in active,
                    sha256=matches[0]['archive_hash'].removeprefix('sha256:'))
        validate(item)
        selected.append(item)
    if not selected:
        raise ValueError('No add-ons found')
    SETTINGS.write_text(json.dumps({'extensions': selected}, indent=2) + '\n')


def restore(binary, check=False):
    active = enabled(binary)
    for item in json.loads(SETTINGS.read_text())['extensions']:
        validate(item)
        name, version, digest = item['id'], item['version'], item['sha256']
        manifest = REPO / name / 'blender_manifest.toml'
        if not check and not manifest.exists():
            if manifest.parent.exists() or manifest.parent.is_symlink():
                raise ValueError(f'Unexpected extension directory for {name}')
            url = f'https://extensions.blender.org/download/sha256:{digest}/add-on-{name}-v{version}.zip'
            with tempfile.TemporaryDirectory() as tmp:
                archive = Path(tmp) / (name + '.zip')
                subprocess.run(['curl', '-fsSL', url, '-o', archive], check=True)
                if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
                    raise ValueError(f'Extension checksum mismatch for {name}')
                subprocess.run([binary, '--command', 'extension', 'install-file', '-r', 'blender_org', archive],
                               check=True)
        meta = tomllib.loads(manifest.read_text())
        if meta['id'] != name or meta['version'] != version:
            raise ValueError(f'Expected {name} {version}. Review installed version before replacing it.')
        if (PREFIX + name in active) != item['enabled']:
            if not check:
                op = 'addon_enable' if item['enabled'] else 'addon_disable'
                expr = (f'import bpy; bpy.ops.preferences.{op}(module="{PREFIX}{name}"); '
                        'bpy.ops.wm.save_userpref()')
                subprocess.run([binary, '-b', '--disable-autoexec', '--python-exit-code', '1',
                                '--python-expr', expr], check=True)
                active = enabled(binary)
            if (PREFIX + name in active) != item['enabled']:
                raise ValueError(f'Unexpected enabled state for {name}')
