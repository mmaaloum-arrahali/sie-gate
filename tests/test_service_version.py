"""Version checks use disposable HTTP listeners and state files, never the database."""
import contextlib
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import main as application


class ServiceVersionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='SIE service identity ')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state = self.root / 'runtime_state.json'
        self.addCleanup(patch.stopall)
        patch.object(application, 'STATE', self.state).start()
        patch.object(application, 'LOG', self.root / 'startup.log').start()

    @contextlib.contextmanager
    def service(self, payload=None, status=200, raw=None):
        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_GET(self):
                self.send_response(status)
                self.end_headers()
                self.wfile.write(raw if raw is not None else json.dumps(payload).encode())

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        url = f'http://127.0.0.1:{server.server_port}'
        self.state.write_text(json.dumps({'url': url, 'pid': 12345,
                                          'started_at': '2026-11-16T10:04:48'}), encoding='utf-8')
        try:
            yield url
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=3)

    def identity(self):
        from ipbox.service_version import health_payload
        return health_payload()

    def test_legacy_healthy_service_is_not_silently_reused_or_deleted(self):
        with self.service({'ok': True}) as url:
            original = self.state.read_bytes()
            with self.assertRaisesRegex(RuntimeError, 'ancienne version') as raised:
                application.existing_instance()
            self.assertIn(url, str(raised.exception))
            self.assertIn('12345', str(raised.exception))
            self.assertIn('2026-11-16', str(raised.exception))
            self.assertEqual(self.state.read_bytes(), original)

    def test_matching_service_is_reused(self):
        with self.service(self.identity()) as url:
            self.assertEqual(application.existing_instance(), url)

    def test_changed_build_or_workspace_or_application_is_not_reused(self):
        for field in ('build', 'workspace', 'application', 'protocol'):
            with self.subTest(field=field):
                data = self.identity()
                data[field] = 'different'
                with self.service(data):
                    with self.assertRaises(RuntimeError):
                        application.existing_instance()
                    self.assertTrue(self.state.exists())

    def test_incomplete_capabilities_are_not_reused(self):
        data = self.identity()
        data['capabilities'] = []
        with self.service(data):
            with self.assertRaises(RuntimeError):
                application.existing_instance()

    def test_unreadable_or_failed_health_on_live_listener_does_not_start_second_writer(self):
        for options in ({'raw': b'not-json'}, {'payload': {'error': 'busy'}, 'status': 503}):
            with self.subTest(options=options), self.service(**options):
                original = self.state.read_bytes()
                with self.assertRaisesRegex(RuntimeError, 'ne peut pas être vérifié'):
                    application.existing_instance()
                self.assertEqual(self.state.read_bytes(), original)

    def test_dead_service_state_is_cleaned_on_normal_launch(self):
        with self.service({'ok': True}):
            pass
        self.assertIsNone(application.existing_instance())
        self.assertFalse(self.state.exists())

    def test_launch_check_is_read_only_even_with_dead_state(self):
        with self.service({'ok': True}):
            pass
        original = self.state.read_bytes()
        with patch('sys.argv', ['main.py', '--launch-check']), \
                patch.object(application, 'init_db') as init, \
                patch.object(application, 'prepare_runtime') as prepare, \
                patch.object(application, 'serve') as serve, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(application.main(), 0)
        init.assert_not_called()
        prepare.assert_not_called()
        serve.assert_not_called()
        self.assertEqual(self.state.read_bytes(), original)

    def test_matching_launch_check_does_not_open_or_initialize_anything(self):
        with self.service(self.identity()), \
                patch('sys.argv', ['main.py', '--launch-check']), \
                patch.object(application, 'init_db') as init, \
                patch.object(application, 'prepare_runtime') as prepare, \
                patch.object(application, 'open_browser') as browser, \
                contextlib.redirect_stdout(io.StringIO()):
            original = self.state.read_bytes()
            self.assertEqual(application.main(), 0)
            self.assertEqual(self.state.read_bytes(), original)
        for mutation in (init, prepare, browser):
            mutation.assert_not_called()

    def test_stale_launch_check_fails_before_database_browser_or_state_writes(self):
        with self.service({'ok': True}), \
                patch('sys.argv', ['main.py', '--launch-check']), \
                patch.object(application, 'init_db') as init, \
                patch.object(application, 'prepare_runtime') as prepare, \
                patch.object(application, 'open_browser') as browser, \
                patch.object(application, 'serve') as serve, \
                contextlib.redirect_stdout(io.StringIO()) as output:
            original = self.state.read_bytes()
            self.assertNotEqual(application.main(), 0)
            self.assertEqual(self.state.read_bytes(), original)
        for mutation in (init, prepare, browser, serve):
            mutation.assert_not_called()
        self.assertIn('LANCER_IPBOX.bat', output.getvalue())
        self.assertNotIn('Traceback', output.getvalue())

    def test_stale_normal_launch_never_prepares_or_opens_old_interface(self):
        with self.service({'ok': True}), \
                patch('sys.argv', ['main.py']), \
                patch.object(application, 'prepare_runtime') as prepare, \
                patch.object(application, 'open_browser') as browser, \
                patch.object(application, 'serve') as serve, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertNotEqual(application.main(), 0)
        for mutation in (prepare, browser, serve):
            mutation.assert_not_called()

    def test_runtime_state_cannot_redirect_version_probe_off_machine(self):
        self.state.write_text(json.dumps({'url': 'https://example.com', 'pid': 12}))
        with patch.object(application.urllib.request, 'urlopen') as fetch:
            with self.assertRaises(RuntimeError):
                application.existing_instance()
        fetch.assert_not_called()

    def test_invalid_runtime_url_fails_without_network_or_state_change(self):
        for url in (123, [], None, 'http://127.0.0.1:8765/api/health',
                    'http://127.0.0.1:8765/?another=copy'):
            with self.subTest(url=url):
                self.state.write_text(json.dumps({'url': url}))
                original = self.state.read_bytes()
                with patch.object(application.urllib.request, 'urlopen') as fetch:
                    with self.assertRaises(RuntimeError):
                        application.existing_instance()
                fetch.assert_not_called()
                self.assertEqual(self.state.read_bytes(), original)

    def test_fingerprint_uses_source_content_and_relative_names_not_data(self):
        from ipbox.service_version import source_fingerprint
        (self.root / 'ipbox').mkdir()
        source = self.root / 'ipbox' / 'feature.py'
        source.write_text('VALUE = 1\n')
        (self.root / 'main.py').write_text('print(1)\n')
        before = source_fingerprint(self.root)
        (self.root / 'ipbox.db').write_bytes(b'private changed data')
        self.assertEqual(source_fingerprint(self.root), before)
        source.write_text('VALUE = 2\n')
        self.assertNotEqual(source_fingerprint(self.root), before)

    def test_health_reports_startup_identity_without_recomputing_current_disk(self):
        from ipbox import service_version
        before = service_version.health_payload()
        with patch.object(service_version, 'source_fingerprint', return_value='new-on-disk-build'):
            self.assertEqual(service_version.health_payload(), before)
        before['build'] = 'caller-mutated-value'
        self.assertNotEqual(service_version.health_payload()['build'], before['build'])

    def test_real_health_handler_returns_service_identity_without_database(self):
        from ipbox.server import Handler
        handler = object.__new__(Handler)
        handler.path = '/api/health'
        handler.send_json = lambda data, status=200: (data, status)
        with patch('ipbox.server.rows', side_effect=AssertionError('database access')):
            data, status = handler.do_GET()
        self.assertEqual(status, 200)
        self.assertEqual(data, self.identity())


if __name__ == '__main__':
    unittest.main()
