"""Restore the official Linux Blender distribution and its opt-in agent bridge."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile

import blender_extensions
from lifecycle import allowed, privileged, run

HERE = Path(__file__).resolve().parent
HOME = Path.home()
APP = Path('/usr/local/blender')
SYSTEM = Path('/usr/bin/blender')
DESKTOP = Path('/usr/share/applications/blender.desktop')
USER = HOME / '.local/bin/blender'
ICON = HOME / '.local/share/icons/hicolor/scalable/apps/blender.svg'
ENTRY = HOME / '.local/share/applications/blender.desktop'
PACK = HOME / '.agents/skills/blender-skills'
LAUNCH = HOME / '.local/bin/blender-agent'
ADDON = HOME / '.local/lib/dotfiles/blender-addon.py'
CODEX = HOME / '.codex/config.toml'
PI = HOME / '.pi/agent/mcp-adapter.json'
RECEIPT = HOME / '.local/state/dotfiles/lifecycle/blender.json'
CHAT = ADDON.with_name('blender_chat.py')
PI_HOOK = HOME / '.pi/agent/extensions/blender-chat.ts'
RUNTIME = {LAUNCH: HERE / 'blender-agent', CHAT: HERE / 'blender_chat.py', PI_HOOK: HERE / 'blender-pi.ts'}
# A sibling PSX-OBJ checkout opts this workstation into local development.
# Copy only the package sources. Keep the project and its assets outside the receipt.
PSX_SOURCE = HERE.parents[1] / 'PSX-OBJ/psx_obj'
PSX_TARGET = HOME / '.config/blender/5.0/scripts/startup/psx_obj'
PSX_SCRIPTS = ('__init__.py', 'document.py', 'formats.py', 'hierarchy.py', 'native.py', 'objects.py', 'preview.py', 'ui.py', 'vram.py')
PSX_ADAPTER = '_bof3.cpython-311-x86_64-linux-gnu.so'
PSX_FILES = (*PSX_SCRIPTS, 'bof3-root.txt', 'LICENSE.txt', 'blender_manifest.toml', 'libpsx_bridge.so', 'payload.json', PSX_ADAPTER)
ROOTS = [APP, SYSTEM, DESKTOP, USER, ICON, ENTRY, PACK, ADDON, *RUNTIME]
ROOTS.extend(PSX_TARGET / name for name in PSX_FILES if PSX_TARGET / name not in RUNTIME)
REV = '7b6c2b12b00c9774d4e504f785db32ce9761f250'
ARCHIVE = 'https://download.blender.org/release/Blender5.0/blender-5.0.1-linux-x64.tar.xz'
SHA = '8019580ee1b7262e505f4196a00237ccf743c88d205b38d34201510676e60b09'
ADDON_SHA = 'cf957619f04998be726da94d8b6407f6ff0802715b7302b85cfd13b96938c6eb'
SYSTEM_ENTRY = """[Desktop Entry]
Name=Blender
Comment=3D modeling, animation, rendering and post-production
Exec=/usr/bin/blender
Icon=/usr/local/blender/blender.svg
Terminal=false
Type=Application
Categories=Graphics;3DGraphics;
"""
SERVER = {'command': str(LAUNCH), 'args': ['mcp']}


def codex_block(home):
    command = json.dumps(str(home / '.local/bin/blender-agent'))
    return f'\n[mcp_servers.blender]\ncommand = {command}\nargs = ["mcp"]\nenv_vars = ["CODEX_THREAD_ID", "XDG_RUNTIME_DIR"]\n'


def require(condition, message):
    if not condition:
        raise ValueError(message)


def client_text(path, text, remove=False):
    block = codex_block(HOME)
    codex = path == CODEX
    data = tomllib.loads(text) if codex else json.loads(text or '{}')
    servers = data.setdefault('mcp_servers' if codex else 'mcpServers', {})
    expected = tomllib.loads(block)['mcp_servers']['blender'] if codex else SERVER
    if 'blender' in servers:
        legacy = block.split('env_vars')[0]
        if codex and servers['blender'] == SERVER and legacy in text:
            return text.replace(legacy, '' if remove else block, 1)
        require(servers['blender'] == expected and (not codex or block in text),
                f'Conflicting Blender server in {path}')
        if not remove:
            return text
        if codex:
            return text.replace(block, '', 1)
        del servers['blender']
    elif remove:
        return text
    elif codex:
        tomllib.loads(text + block)
        return text + block
    else:
        servers['blender'] = SERVER
    return json.dumps(data, indent=2, ensure_ascii=False) + '\n'


def clients(action):
    edits = {}
    for path in (CODEX, PI):
        allowed(path, [path])
        require(not path.is_symlink(), f'Refusing symlink {path}')
        old = path.read_text() if path.exists() else ''
        new = client_text(path, old, action == 'uninstall')
        if old != new:
            require(action != 'check', f'Missing Blender server in {path}')
            edits[path] = (old, new)
    return edits


def apply_clients(edits):
    for path, (old, new) in edits.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        require((path.read_text() if path.exists() else '') == old, f'Concurrent edit to {path}')
        with tempfile.NamedTemporaryFile('w', dir=path.parent, delete=False) as stream:
            stream.write(new)
        os.replace(stream.name, path)


def receipt(action, paths=ROOTS):
    run([sys.executable, HERE / 'lifecycle.py', action, 'blender',
         *[arg for path in paths for arg in ('--path', path)]])


def check_app():
    version = subprocess.check_output([APP / 'blender', '--version'], text=True).splitlines()[0]
    require(version == 'Blender 5.0.1', f'Unexpected Blender version: {version}')
    require(os.access(APP / 'blender-launcher', os.X_OK), 'Missing system launcher')


def distribution(tmp):
    archive = tmp / 'blender.tar.xz'
    mirror = ARCHIVE.replace('download.blender.org', 'ftp.halifax.rwth-aachen.de/blender')
    try:
        run(['curl', '-fLsS', '--connect-timeout', '20', ARCHIVE, '-o', archive])
    except subprocess.CalledProcessError:
        run(['curl', '-fLsS', '--connect-timeout', '20', mirror, '-o', archive])
    with archive.open('rb') as stream:
        require(hashlib.file_digest(stream, 'sha256').hexdigest() == SHA, 'Blender checksum mismatch')
    run(privileged(['mkdir', '-p', APP]))
    run(privileged(['tar', '--no-same-owner', '-xf', archive, '-C', APP, '--strip-components=1']))


def shared_skills(owned):
    """Hand off legacy generated skills to the normal template sync workflow."""
    root = HERE.parent
    manifest = json.loads((root / 'templates/manifest.json').read_text())
    for entry in manifest['files']:
        if not entry['target'].startswith('.agents/skills/blender-skills/'):
            continue
        target = HOME / entry['target']
        allowed(target, [PACK])
        require(not target.is_symlink(), f'Unexpected link: {target}')
        if target.exists() and target not in owned:
            continue
        source = root / entry['source']
        content = source.read_bytes()
        require(hashlib.sha256(content).hexdigest() == entry['sha256'], f'Skill hash drift: {source}')
        require(b'@@DOTFILES:' not in content, f'Render skill through dotfiles first: {source}')
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        target.chmod(int(entry['mode'], 8))
    owned.difference_update([path for path in owned if path.is_relative_to(PACK)])


def addon_source():
    expr = 'import blender_mcp, pathlib; print(pathlib.Path(blender_mcp.__file__).parent / "bundled/addon.py")'
    path = Path(subprocess.check_output(['uv', 'run', '--no-project', '--with', 'mcp-for-blender==2.7.0',
                                         'python', '-c', expr], text=True).strip())
    require(hashlib.sha256(path.read_bytes()).hexdigest() == ADDON_SHA, 'Unexpected Blender add-on')
    return path


def launchers(install, owned, tmp):
    desktop = (APP / 'blender.desktop').read_text().replace('Exec=blender %f', f'Exec={APP}/blender %f')
    files = {SYSTEM: APP / 'blender-launcher', USER: APP / 'blender',
             DESKTOP: SYSTEM_ENTRY.encode(), ENTRY: desktop.encode(), ICON: (APP / 'blender.svg').read_bytes()}
    for path, value in files.items():
        link = isinstance(value, Path)
        if install and not os.path.lexists(path):
            if path == SYSTEM:
                run(privileged(['ln', '-s', value, path]))
            elif path == DESKTOP:
                source = tmp / 'blender.desktop'
                source.write_bytes(value)
                run(privileged(['install', '-Dm644', source, path]))
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                if link:
                    path.symlink_to(value)
                else:
                    path.write_bytes(value)
            owned.add(path)
        if link:
            require(path.is_symlink() and path.readlink() == value, f'Unexpected link at {path}')
        else:
            require(not path.is_symlink() and path.read_bytes() == value, f'Unexpected file at {path}')


def psx_payload():
    if not PSX_SOURCE.is_dir():
        return {}
    for variant in ('bof3', 'standalone'):
        path = PSX_SOURCE.parent / 'dist' / f'psx_obj-0.1.0-linux-x64-{variant}.zip'
        if not path.exists():
            continue
        require(path.is_file() and not path.is_symlink(), f'Invalid package: {path}')
        expected = set(PSX_FILES) - {'bof3-root.txt'}
        if variant == 'standalone':
            expected.remove(PSX_ADAPTER)
        with zipfile.ZipFile(path) as archive:
            require(sorted(archive.namelist()) == sorted(expected), 'Unexpected PSX-OBJ files')
            require(sum(entry.file_size for entry in archive.infolist()) <= 64 << 20, 'Oversized PSX-OBJ')
            files = {name: archive.read(name) for name in expected}
        hashes = {name: hashlib.sha256(data).hexdigest() for name, data in files.items() if name != 'payload.json'}
        require(hashes == json.loads(files['payload.json']), 'Invalid PSX-OBJ payload')
        for name in PSX_SCRIPTS:
            require(files[name] == (PSX_SOURCE / name).read_bytes(), f'Rebuild {path} for changed {name}')
        if variant == 'bof3':
            disc = HERE.parents[1] / 'rebof3-simple/out/extracted'
            files['bof3-root.txt'] = (str(disc) + '\n').encode()
        return files
    return {name: (PSX_SOURCE / name).read_bytes() for name in PSX_SCRIPTS}


def check_psx():
    for name, data in psx_payload().items():
        target = PSX_TARGET / name
        require(not target.is_symlink() and target.read_bytes() == data, f'Outdated module: {target}')


def update_psx(owned, finish):
    files = psx_payload()
    if not files:
        return finish(owned)
    previous = {}
    for name in PSX_FILES:
        path = PSX_TARGET / name
        allowed(path, ROOTS)
        if os.path.lexists(path):
            require(path in owned and path.is_file() and not path.is_symlink(), f'Unmanaged file: {path}')
            previous[path] = path.read_bytes()
    old_receipt = RECEIPT.read_bytes() if RECEIPT.exists() else None
    PSX_TARGET.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=PSX_TARGET) as staging:
        def put(path, data):
            temp = Path(staging) / path.name
            temp.write_bytes(data)
            temp.chmod(0o600)
            temp.replace(path)

        changed = []
        try:
            for name, data in files.items():
                path = PSX_TARGET / name
                if previous.get(path) != data:
                    put(path, data)
                    changed.append(path)
                owned.add(path)
            for path in previous:
                if path.name not in files:
                    path.unlink()
                    changed.append(path)
                    owned.discard(path)
            check_psx()
            finish(owned)
        except BaseException:
            for path in reversed(changed):
                if path in previous:
                    put(path, previous[path])
                else:
                    path.unlink(missing_ok=True)
            if old_receipt is not None:
                RECEIPT.write_bytes(old_receipt)
            elif RECEIPT.exists():
                RECEIPT.unlink()
            raise


def check():
    check_psx()
    check_app()
    launchers(False, None, None)
    require((PACK / 'REVISION').read_text().strip() == REV and len(list(PACK.glob('*/SKILL.md'))) == 95,
            'Missing or outdated Blender skills')
    require(os.access(PACK / 'blender-director/scripts/blender.sh', os.X_OK), 'Missing Blender helper')
    require(os.access(LAUNCH, os.X_OK), 'Missing Blender agent launcher')
    for target, source in RUNTIME.items():
        require(target.read_bytes() == source.read_bytes(), f'Outdated runtime: {target}')
    blender_extensions.restore(APP / 'blender', check=True)
    require(hashlib.sha256(ADDON.read_bytes()).hexdigest() == ADDON_SHA, 'Missing or outdated add-on')
    require(shutil.which('uv'), 'Install uv for Blender MCP')
    clients('check')
    receipt('verify')
    for name in json.loads(RECEIPT.read_text())['files']:
        require(os.path.lexists(name), f'Missing managed file: {name}')
    print('Blender 5.0.1, 95 shared skills and Codex/Pi MCP configuration verified')


def install(tmp, edits):
    owned = set()
    if RECEIPT.exists():
        receipt('verify')
        owned.update(map(Path, json.loads(RECEIPT.read_text())['files']))
    for path in (*RUNTIME, ADDON):
        require(not os.path.lexists(path) or path in owned, f'Unmanaged file: {path}')
    require(shutil.which('uv'), 'Install uv before Blender integration')
    # Lifecycle removal retains empty directories, including the distribution tree.
    present = APP.exists() and any(p.is_symlink() or not p.is_dir() for p in APP.rglob('*'))
    if present:
        check_app()
    for path in (SYSTEM, USER):
        if os.path.lexists(path):
            expected = APP / ('blender-launcher' if path == SYSTEM else 'blender')
            require(path.is_symlink() and path.readlink() == expected, f'Conflicting launcher: {path}')
    addon = addon_source()
    if not present:
        distribution(tmp)
        owned.add(APP)
    check_app()
    launchers(True, owned, tmp)
    blender_extensions.restore(APP / 'blender')
    shared_skills(owned)
    for target, source in {**RUNTIME, ADDON: addon}.items():
        allowed(target, ROOTS)
        require(not source.is_symlink() and not target.is_symlink(), f'Unexpected link: {target}')
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or target.read_bytes() != source.read_bytes():
            shutil.copyfile(source, target)
        target.chmod(0o700 if target == LAUNCH else 0o600)
        owned.add(target)
    apply_clients(edits)
    def finish(paths):
        receipt('record', sorted(paths))
        check()

    update_psx(owned, finish)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['install', 'update', 'check', 'uninstall', 'capture'])
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--verify', action='store_true')
    parser.add_argument('--psx-only', action='store_true')
    args = parser.parse_args()
    require(not args.verify or args.action == 'uninstall', '--verify requires uninstall')
    if args.dry_run:
        print(f'DRY-RUN: {args.action} Blender 5.0.1, shared skills and Codex/Pi MCP')
        return
    require(os.geteuid() != 0, 'Run as the destination user')
    for path in ROOTS:
        allowed(path, ROOTS)
        require(path in (USER, SYSTEM) or not path.is_symlink(), f'Unexpected symlink: {path}')
    if args.psx_only:
        require(args.action in ('check', 'update'), '--psx-only supports check and update')
        require(PSX_SOURCE.is_dir(), 'Missing sibling PSX-OBJ checkout')
        receipt('verify')
        if args.action == 'update':
            owned = set(map(Path, json.loads(RECEIPT.read_text())['files']))
            update_psx(owned, lambda paths: receipt('record', sorted(paths)))
        check_psx()
        receipt('verify')
        return
    if args.action == 'capture':
        blender_extensions.capture(APP / 'blender')
        return
    if args.action == 'check':
        check()
        return
    edits = clients(args.action)
    if args.action == 'uninstall':
        receipt('verify')
        if not args.verify:
            apply_clients(edits)
            receipt('remove')
    else:
        with tempfile.TemporaryDirectory() as tmp:
            install(Path(tmp), edits)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f'Blender setup failed: {error}')
