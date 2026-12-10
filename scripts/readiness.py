#!/usr/bin/env python3
import argparse
from contextlib import closing
from functools import partial
import http.client
import json
from pathlib import Path
import subprocess
import sys
import time


COMPONENTS = ('docker', 'easyllama-api', 'router', 'hindsight', 'router-api', 'hindsight-db', 'hindsight-api')


def command_ready(command, timeout):
    try:
        result = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                timeout=timeout, check=False)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def http_status(port, path, timeout, key):
    headers = {'Authorization': 'Bearer ' + key} if key else {}
    with closing(http.client.HTTPConnection('127.0.0.1', port, timeout=timeout)) as connection:
        connection.request('GET', path, headers=headers)
        with connection.getresponse() as response:
            return response.status


def easyllama_api_ready(timeout):
    try:
        return http_status(8080, '/health', timeout, None) == 200
    except (OSError, http.client.HTTPException):
        return False


def hindsight_api_ready(timeout):
    deadline = time.monotonic() + timeout
    banks = '/v1/default/banks'
    try:
        config = json.loads((Path.home() / '.config/hindsight/credentials.json').read_text())
        key = config.get('api_key') if isinstance(config, dict) else None
        if not isinstance(key, str) or not key.strip():
            return False
        for port, path, token, expected in [(8888, banks, key, 200), (8888, banks, None, 401),
                                            (9999, '/api/list', None, 401)]:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or http_status(port, path, min(3, remaining), token) != expected:
                return False
        return True
    except (OSError, ValueError, http.client.HTTPException):
        return False


def probes(component):
    helpers = Path.home() / '.local/lib/dotfiles'
    docker = [
        ['/usr/bin/systemctl', 'is-active', '--quiet', 'docker.service'],
        ['/usr/bin/docker', 'info', '--format', '{{.ServerVersion}}'],
    ]
    router = ['/usr/bin/python3', str(helpers / 'router.py'), 'health']
    database = ['/usr/bin/docker', 'exec', 'hindsight-db', 'pg_isready', '-q',
                '-h', '127.0.0.1', '-U', 'hindsight', '-d', 'hindsight']
    if component == 'easyllama-api':
        return [easyllama_api_ready]
    if component == 'hindsight-api':
        return [hindsight_api_ready]
    commands = {
        'docker': docker,
        'router': [*docker, ['/usr/bin/python3', str(helpers / 'tailscale.py'), 'check']],
        'hindsight': [*docker,
            ['/usr/bin/systemctl', '--user', 'is-active', '--quiet', 'easyllama.service'],
            ['/usr/bin/systemctl', '--user', 'is-active', '--quiet', 'hindsight-db.service'],
            ['/usr/bin/systemctl', '--user', 'is-active', '--quiet', '9router.service'],
            database, router,
        ],
        'router-api': [router],
        'hindsight-db': [database],
    }
    checks = [partial(command_ready, command) for command in commands[component]]
    if component == 'hindsight':
        checks.append(easyllama_api_ready)
    return checks


def wait(component, timeout):
    deadline = time.monotonic() + timeout
    checks = probes(component)
    print('Waiting for ' + component + ' readiness', flush=True)
    while time.monotonic() < deadline:
        for check in checks:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not check(min(10, remaining)):
                break
        else:
            print(component + ' ready')
            return
        time.sleep(min(2, max(0, deadline - time.monotonic())))
    raise TimeoutError(component + ' did not become ready before the deadline')


def main():
    parser = argparse.ArgumentParser(description='Wait for local services without changing them')
    parser.add_argument('action', choices=['wait'])
    parser.add_argument('component', choices=COMPONENTS)
    parser.add_argument('--timeout', type=int, default=180)
    args = parser.parse_args()
    if not 1 <= args.timeout <= 600:
        parser.error('Timeout must be between 1 and 600 seconds')
    try:
        wait(args.component, args.timeout)
    except TimeoutError as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
