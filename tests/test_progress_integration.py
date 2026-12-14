"""Regression: --print must not silence progress on the actual packaged yt-dlp."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import json
import tempfile
import threading
import time
import unittest

from grabby.app import App
from grabby.core import ROOT, DEFAULT_OPTIONS, Engine


@unittest.skipUnless((ROOT / 'bin' / 'yt-dlp.exe').exists(), 'Requires the local yt-dlp binary')
class ProgressIntegrationTests(unittest.TestCase):
    def test_progress_arrives_before_download_finishes(self):
        payload = b'progress-test' * 32768

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Length', str(len(payload)))
                self.send_header('Content-Type', 'video/mp4')
                self.end_headers()
                try:
                    for offset in range(0, len(payload), 16384):
                        self.wfile.write(payload[offset:offset + 16384])
                        self.wfile.flush()
                        time.sleep(.1)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        try:
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                url = f'http://127.0.0.1:{server.server_port}/fixture.mp4'
                info = root / 'fixture.json'
                info.write_text(json.dumps(dict(id='progress', title='Progress fixture', extractor='generic',
                    formats=[dict(format_id='mp4', url=url, ext='mp4', vcodec='h264', acodec='aac')])))
                app = App(root)
                app.engine = Engine(ROOT)
                command = app.engine.command
                app.engine.command = lambda u, o, c, dest: command(u, o, c, dest)[:-2] + ['--load-info-json', str(info)]
                samples = []
                try:
                    app.start(url, {**DEFAULT_OPTIONS, 'format':'mp4'})
                    deadline = time.monotonic() + 20
                    while app.thread.is_alive() and time.monotonic() < deadline:
                        snapshot = app.snapshot()
                        if snapshot['status'] == 'running' and snapshot['percent'] is not None:
                            samples.append(snapshot)
                        time.sleep(.05)
                    self.assertFalse(app.thread.is_alive(), 'Download did not complete')
                    self.assertEqual(app.snapshot()['status'], 'success', app.snapshot()['log'])
                    intermediate = {s['percent'] for s in samples if 0 < s['percent'] < 100}
                    self.assertGreaterEqual(len(intermediate), 2, 'No live intermediate progress reached the app')
                    self.assertTrue(any(s['downloaded'] > 0 and s['total'] == len(payload) for s in samples))
                    self.assertTrue(any(s['speed'] and s['speed'] > 0 for s in samples))
                finally:
                    app.cancel()
                    app.thread.join(5)
        finally:
            server.shutdown()
            server.server_close()
            server_thread.join(2)


if __name__ == '__main__':
    unittest.main()
