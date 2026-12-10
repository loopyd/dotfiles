import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, call, patch


SPEC = importlib.util.spec_from_file_location(
    'readiness', Path(__file__).resolve().parents[1] / 'scripts/readiness.py'
)
readiness = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(readiness)


class ReadinessTests(unittest.TestCase):
    def test_easyllama_post_start_probe_checks_local_proxy(self):
        with patch.object(readiness, 'http_status', return_value=200) as status:
            probe, = readiness.probes('easyllama-api')
            self.assertTrue(probe(5))
        status.assert_called_once_with(8080, '/health', 5, None)

    def test_easyllama_probe_rejects_an_unready_proxy(self):
        with patch.object(readiness, 'http_status', return_value=503):
            probe, = readiness.probes('easyllama-api')
            self.assertFalse(probe(5))

    def test_postgresql_probe_uses_app_tcp_endpoint(self):
        with patch.object(readiness, 'command_ready', return_value=True) as run:
            probe, = readiness.probes('hindsight-db')
            self.assertTrue(probe(5))
        run.assert_called_once_with([
            '/usr/bin/docker', 'exec', 'hindsight-db', 'pg_isready', '-q',
            '-h', '127.0.0.1', '-U', 'hindsight', '-d', 'hindsight',
        ], 5)

    def test_router_post_start_probe_checks_authenticated_model_discovery(self):
        with patch.object(readiness, 'command_ready', return_value=True) as run:
            probe, = readiness.probes('router-api')
            self.assertTrue(probe(5))
        command, timeout = run.call_args.args
        self.assertEqual(command, ['/usr/bin/python3',
                                   str(Path.home() / '.local/lib/dotfiles/router.py'), 'health'])
        self.assertEqual(timeout, 5)

    def test_hindsight_probe_checks_api_authentication_and_dashboard(self):
        with patch.object(Path, 'read_text', return_value='{"api_key":"test-key"}'), \
             patch.object(readiness, 'http_status', side_effect=[200, 401, 401]) as status:
            self.assertTrue(readiness.hindsight_api_ready(10))
        self.assertEqual(status.call_args_list, [
            call(8888, '/v1/default/banks', 3, 'test-key'),
            call(8888, '/v1/default/banks', 3, None),
            call(9999, '/api/list', 3, None),
        ])

    def test_hindsight_does_not_accept_redirects_or_missing_dashboard(self):
        for responses in ([302], [200, 401, 503]):
            with self.subTest(responses=responses), \
                 patch.object(Path, 'read_text', return_value='{"api_key":"test-key"}'), \
                 patch.object(readiness, 'http_status', side_effect=responses):
                self.assertFalse(readiness.hindsight_api_ready(10))

    def test_wait_retries_a_failed_probe(self):
        with patch.object(readiness, 'probes') as probes, patch.object(readiness.time, 'sleep'):
            probe = Mock(side_effect=[False, True])
            probes.return_value = [probe]
            readiness.wait('router-api', 10)
        self.assertEqual(probe.call_count, 2)
