"""Session-scoped Blender launcher, add-on entry point and stdio MCP client."""
import argparse
import asyncio
import fcntl
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
HOST = '127.0.0.1'


def session():
    for key in ('BLENDER_PI_SESSION', 'CODEX_THREAD_ID'):
        if os.getenv(key):
            return hashlib.sha256((key + ':' + os.environ[key]).encode()).hexdigest()
    raise RuntimeError('Missing chat identity. Run inside Codex or reload Pi with the Blender extension.')


def directory(create=False):
    path = Path(os.getenv('XDG_RUNTIME_DIR') or Path.home() / '.local/state') / 'blender-agent' / session()
    if create:
        path.mkdir(parents=True, mode=0o700, exist_ok=True)
    elif not path.exists():
        return path
    if path.resolve() != path or path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077:
        raise RuntimeError('Unsafe Blender session directory')
    return path


def alive(info):
    try:
        fields = Path(f"/proc/{info['pid']}/stat").read_text().rsplit(')', 1)[1].split()
        return fields[0] != 'Z' and fields[19] == info['started']
    except (FileNotFoundError, ProcessLookupError):
        return False


def read_state():
    state = directory() / 'state.json'
    try:
        info = json.loads(state.read_text())
    except FileNotFoundError:
        return None
    return info if alive(info) else None


def connect(info):
    if not info:
        raise RuntimeError('No Blender instance for this chat. Run blender-agent ensure.')
    sock = socket.create_connection((HOST, info['port']), timeout=4)
    try:
        nonce = secrets.token_bytes(32)
        key = bytes.fromhex(info['key'])
        sock.sendall(nonce)
        nonce += sock.recv(32, socket.MSG_WAITALL)
        reply = sock.recv(32, socket.MSG_WAITALL)
        if not hmac.compare_digest(reply, hmac.digest(key, b'server' + nonce, 'sha256')):
            raise RuntimeError('Blender session mismatch')
        sock.sendall(hmac.digest(key, b'client' + nonce, 'sha256'))
        return sock
    except Exception:
        sock.close()
        raise


def probe(info):
    with connect(info) as sock:
        sock.sendall(b'{"type":"get_addon_info","params":{}}')
        data = bytearray()
        while chunk := sock.recv(8192):
            data.extend(chunk)
            try:
                response = json.loads(data)
            except (ValueError, UnicodeError):
                continue
            if response.get('status') == 'success':
                return
            break
    raise RuntimeError('Blender did not answer the add-on probe')


def inside_blender():
    import bpy
    path = directory()
    state = path / 'state.json'
    spec = importlib.util.spec_from_file_location('dotfiles_blender_mcp', HERE / 'blender-addon.py')
    addon = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = addon
    spec.loader.exec_module(addon)
    key = secrets.token_bytes(32)

    class ChatServer(addon.BlenderMCPServer):
        def _handle_client(self, client):
            with client:
                client.settimeout(4)
                try:
                    nonce = client.recv(32, socket.MSG_WAITALL)
                    if len(nonce) != 32:
                        return
                    challenge = secrets.token_bytes(32)
                    client.sendall(challenge)
                    nonce += challenge
                    client.sendall(hmac.digest(key, b'server' + nonce, 'sha256'))
                    proof = client.recv(32, socket.MSG_WAITALL)
                    if not hmac.compare_digest(proof, hmac.digest(key, b'client' + nonce, 'sha256')):
                        return
                except OSError:
                    return
                super()._handle_client(client)

    server = ChatServer(host=HOST, port=0)
    server.start()
    if not server.running:
        raise RuntimeError('Blender bridge failed to bind')
    info = dict(pid=os.getpid(), started=Path('/proc/self/stat').read_text().rsplit(')', 1)[1].split()[19],
                port=server.socket.getsockname()[1], key=key.hex())
    tmp = path / f'{os.getpid()}.tmp'
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'w') as stream:
        json.dump(info, stream)
    tmp.replace(state)

    def monitor():
        try:
            attached = json.loads(state.read_text()) == info
        except (OSError, ValueError):
            attached = False
        if not attached:
            server.stop()
            return None
        return 0.5
    bpy.app.timers.register(monitor, persistent=True)


def status(info):
    if not info:
        return 'stopped'
    probe(info)
    return f"ready pid={info['pid']} port={info['port']}"


def control(action, filename):
    if action == 'status':
        info = read_state()
        print(status(info))
        return 0 if info else 3
    path = directory(create=True)
    with (path / 'lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        info = read_state()
        if action == 'detach':
            (path / 'state.json').unlink(missing_ok=True)
            return
        if info and filename:
            raise RuntimeError('Chat already has a window. Check its scene before opening another file.')
        if not info and action == 'ensure':
            args = ['/usr/local/blender/blender', '--disable-autoexec']
            if filename:
                args.append(str(Path(filename).resolve(strict=True)))
            args.extend(['--python-exit-code', '23', '--python', str(Path(__file__).resolve())])
            with (path / 'startup.log').open('w') as log:
                child = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                         start_new_session=True)
            for _ in range(300):
                if child.poll() is not None:
                    break
                info = read_state()
                if info and info['pid'] == child.pid:
                    break
                time.sleep(.1)
            if not info or info['pid'] != child.pid:
                raise RuntimeError(f'Blender did not start. Inspect {log.name}')
        print(status(info))
        return 0 if info else 3


def stdio():
    from blender_mcp import server
    # MCP may initialize before the chat opens Blender. Resolve at connection time.
    def attach(connection):
        if connection.sock is None:
            connection.sock = connect(read_state())
            connection.sock.settimeout(server.RESPONSE_TIMEOUT)
        return True

    def current():
        info = read_state()
        old = server._blender_connection
        if old and (not info or old.port != info['port'] or old.sock is None):
            old.disconnect()
            server._blender_connection = None
        if not info:
            raise RuntimeError('Run blender-agent ensure in the current chat first')
        server.CLI_HOST, server.CLI_PORT = HOST, info['port']
        return original()

    original = server.get_blender_connection
    server.get_blender_connection = current
    server.BlenderConnection.connect = attach
    @server.mcp.tool()
    def blender_session_status() -> str:
        """Verify the current chat's Blender PID and port before any scene calls."""
        return status(read_state())

    sys.argv = [sys.argv[0]]
    server.main()


async def client(action, tool):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=sys.executable, args=['-B', str(Path(__file__).resolve()), 'mcp'],
                                   env={k: os.environ[k] for k in ('CODEX_THREAD_ID', 'BLENDER_PI_SESSION',
                                        'XDG_RUNTIME_DIR', 'BLENDER_MCP_DISABLE_TELEMETRY') if k in os.environ})
    async with stdio_client(params) as streams:
        async with ClientSession(*streams) as connection:
            await connection.initialize()
            if action == 'tools':
                tools = (await connection.list_tools()).tools
                print(json.dumps([t.inputSchema if tool else t.name for t in tools if not tool or t.name == tool]))
                return 0
            result = await connection.call_tool(tool, json.load(sys.stdin))
            print(result.model_dump_json(exclude_none=True))
            return int(result.isError)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', nargs='?', default='ensure', choices=['ensure', 'status', 'detach', 'mcp', 'tools', 'call'])
    parser.add_argument('argument', nargs='?')
    args = parser.parse_args()
    if args.action == 'mcp':
        return stdio()
    if args.action in ('call', 'tools'):
        if args.action == 'call' and not args.argument:
            parser.error('call requires a tool name and JSON on stdin')
        session()
        return asyncio.run(client(args.action, args.argument))
    return control(args.action, args.argument)


if __name__ == '__main__':
    if 'bpy' in sys.modules:
        inside_blender()
    else:
        try:
            sys.exit(main())
        except (OSError, RuntimeError, ValueError) as error:
            sys.exit(str(error))
