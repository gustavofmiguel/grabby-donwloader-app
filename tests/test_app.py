import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from grabby.app import App
from grabby.core import DEFAULT_OPTIONS


class AppTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.app = App(self.root)
        self.app.engine.bin.mkdir()
        (self.app.engine.bin / 'ffmpeg.exe').touch()

    def tearDown(self):
        self.app.cancel()
        if self.app.thread:
            self.app.thread.join(3)
        self.directory.cleanup()

    def friendly(self, *lines):
        self.app.logs.clear()
        self.app.logs.extend(lines)
        return self.app._friendly_error()

    def test_friendly_error_ignores_titles_and_progress(self):
        message = self.friendly('[download] Destination: How to login with cookies [abc].mp4',
                                'GRABBY_PROGRESS:{"downloaded_bytes": 14039, "total_bytes": 42900}',
                                'ERROR: unable to download video data: timed out')
        self.assertIn('Verifique a conexão', message)

    def test_friendly_error_classifies_yt_dlp_errors(self):
        self.assertIn('bloqueou', self.friendly('ERROR: unable to download: HTTP Error 403: Forbidden'))
        self.assertIn('bloqueou', self.friendly('ERROR: HTTP Error 429: Too Many Requests'))
        self.assertIn('exige login', self.friendly('ERROR: [instagram] abc: Sign in to confirm'))
        self.assertIn('não reconhecido', self.friendly('ERROR: Unsupported URL: https://example.com'))
        self.assertIn('combinação', self.friendly('ERROR: Requested format is not available'))
        self.assertIn('robôs', self.friendly("ERROR: [youtube] x: Sign in to confirm you're not a bot"))

    def test_history_action_rejects_unknown_action(self):
        record = self.app.history.add('https://example.com/v', dict(DEFAULT_OPTIONS), 'error', [])
        with self.assertRaisesRegex(ValueError, 'desconhecida'):
            self.app.history_action(record, 'explode')

    def fake_download(self, name, exit_code=0, delay=0):
        script = ("import pathlib,json,sys,time;time.sleep(%r);p=pathlib.Path(%r);p.write_bytes(b'ok');"
                  "print('GRABBY_FILE:'+json.dumps(str(p.resolve())),flush=True);sys.exit(%d)") % (delay, name, exit_code)
        return [sys.executable, '-u', '-c', script]

    def test_queue_downloads_links_in_order(self):
        names = iter(['one.mp4', 'two.mp4', 'three.mp4'])
        with patch.object(self.app.engine, 'command', side_effect=lambda *a: self.fake_download(next(names), delay=.2)):
            self.assertEqual(self.app.enqueue(['https://example.com/1', 'https://example.com/2'], DEFAULT_OPTIONS), 2)
            self.app.start('https://example.com/3', DEFAULT_OPTIONS)  # busy: queued, not rejected
            self.wait_for(lambda: not self.app.worker_active)
        results = self.app.snapshot()['results']
        self.assertEqual([r['url'][-1] for r in results], ['1', '2', '3'])
        self.assertEqual([Path(r['files'][0]).name for r in results], ['one.mp4', 'two.mp4', 'three.mp4'])
        self.assertTrue(all(r['status'] == 'success' for r in results))
        self.assertEqual(self.app.snapshot()['queue'], [])

    def test_cancel_skips_only_current_and_cancel_all_empties_queue(self):
        script = "import time\nfor i in range(1000):\n print('tick',flush=True)\n time.sleep(.05)"
        with patch.object(self.app.engine, 'command', return_value=[sys.executable, '-u', '-c', script]):
            self.app.enqueue(['https://example.com/a', 'https://example.com/b', 'https://example.com/c'], DEFAULT_OPTIONS)
            self.wait_for(lambda: self.app.snapshot()['job'] == 1 and len(self.app.logs) >= 1)
            self.app.cancel()
            self.wait_for(lambda: self.app.snapshot()['job'] == 2 and len(self.app.logs) >= 1)
            self.assertEqual(len(self.app.snapshot()['queue']), 1)
            self.app.cancel_all()
            self.wait_for(lambda: not self.app.worker_active)
        statuses = [r['status'] for r in self.app.snapshot()['results']]
        self.assertEqual(statuses, ['cancelled', 'cancelled'])

    def test_queue_remove_and_limit(self):
        with patch.object(self.app.engine, 'command', return_value=[sys.executable, '-c', 'import time;time.sleep(5)']):
            self.app.enqueue(['https://example.com/a', 'https://example.com/b'], DEFAULT_OPTIONS)
            self.wait_for(lambda: self.app.snapshot()['job'] == 1)
            queued = self.app.snapshot()['queue']
            self.assertEqual(queued[0]['url'], 'https://example.com/b')
            self.assertEqual(self.app.queue_remove(queued[0]['id']), [])
            with self.assertRaisesRegex(ValueError, 'até'):
                self.app.enqueue(['https://example.com/x'] * 201, DEFAULT_OPTIONS)
            with self.assertRaises(ValueError):
                self.app.enqueue(['https://example.com/ok', 'ftp://bad'], DEFAULT_OPTIONS)
            self.assertEqual(self.app.snapshot()['queue'], [])  # nothing partially queued
            self.app.cancel_all()

    def test_failed_playlist_entry_keeps_completed_files(self):
        with patch.object(self.app.engine, 'command', return_value=self.fake_download('first.mp4', exit_code=1)):
            self.app.start('https://example.com/list', {**DEFAULT_OPTIONS, 'playlist': True})
            self.wait_for(lambda: not self.app.worker_active)
        state = self.app.snapshot()
        self.assertEqual(state['status'], 'success', state['log'])
        self.assertIn('Alguns itens falharam', state['warning'])

    def test_playlist_item_progress_label(self):
        script = ("import json;print('GRABBY_ITEM:NA/NA');print('GRABBY_ITEM:3/10');"
                  "print('GRABBY_PROGRESS:'+json.dumps({'downloaded_bytes':5,'total_bytes':10}))")
        self.app._run([sys.executable, '-u', '-c', script], self.root)
        self.assertEqual(self.app.snapshot()['stage'], 'Baixando item 3 de 10…')

    def test_open_result_uses_requested_job(self):
        first, second = self.root / 'a.mp4', self.root / 'b.mp4'
        first.write_bytes(b'a')
        second.write_bytes(b'b')
        self.app.results.extend([dict(job=1, status='success', files=[str(first)]),
                                 dict(job=2, status='success', files=[str(second)])])
        with patch('grabby.app.os.startfile', create=True) as opened:
            self.app.open_result(False, 1)
        opened.assert_called_once_with(str(first))

    def test_check_engine_reports_every_outcome(self):
        def check(installed, answer):
            with patch.object(self.app, 'engine_info', return_value=dict(version=installed)), \
                 patch('grabby.app.latest_release', side_effect=[answer]):
                return self.app.check_engine()['status']
        release = lambda tag: dict(tag_name=tag)
        self.assertEqual(check('2026.12.12', release('2026.12.12')), 'latest')
        self.assertEqual(check('2026.08.19', release('2026.12.12')), 'update')
        self.assertEqual(check('2026.12.12.231501', release('2026.12.12')), 'latest')
        self.assertEqual(check('2026.12.12', OSError('offline')), 'unknown')
        self.assertEqual(check('2026.12.12', release('nightly')), 'unknown')
        self.assertEqual(check('Não instalado', release('2026.12.12')), 'missing')

    def test_stale_engine_hint_on_generic_error(self):
        self.app.state['engine_age'] = 120
        self.assertIn('120 dias', self.friendly('ERROR: something unexpected'))
        self.app.state['engine_age'] = 10
        self.assertNotIn('dias', self.friendly('ERROR: something unexpected'))

    def wait_for(self, condition):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if condition():
                return
            time.sleep(.03)
        self.fail('Operação não chegou ao estado esperado')

    def test_real_subprocess_progress_and_output(self):
        target = self.root / 'video.mp4'
        script = "import pathlib,json; p=pathlib.Path('video.mp4');p.write_bytes(b'test');print('GRABBY_PROGRESS:'+json.dumps({'downloaded_bytes':50,'total_bytes':100}));print('GRABBY_FILE:'+json.dumps(str(p.resolve())))"
        self.app._run([sys.executable, '-u', '-c', script], self.root)
        self.assertEqual(self.app.snapshot()['percent'], 50)
        self.assertEqual(self.app.files, [target])

    def test_nonzero_exit_is_failure(self):
        with self.assertRaises(RuntimeError):
            self.app._run([sys.executable, '-c', 'import sys;sys.exit(4)'], self.root)

    def test_missing_engine_is_clear_failure(self):
        self.app.start('https://example.com/video', DEFAULT_OPTIONS)
        self.app.thread.join(5)
        self.assertEqual(self.app.snapshot()['status'], 'error')
        self.assertIn('yt-dlp.exe ausente', self.app.snapshot()['error'])

    def test_completed_worker_requires_existing_file(self):
        def fake_command(*args):
            return [sys.executable, '-u', '-c', "import pathlib,json;p=pathlib.Path('done.mp4');p.write_bytes(b'ok');print('GRABBY_FILE:'+json.dumps(str(p.resolve())))"]
        with patch.object(self.app.engine, 'command', side_effect=fake_command):
            self.app.start('https://example.com/test', DEFAULT_OPTIONS)
            self.app.thread.join(5)
        self.assertEqual(self.app.snapshot()['status'], 'success')
        self.assertTrue(Path(self.app.snapshot()['files'][0]).exists())

    def test_zero_exit_without_file_is_not_success(self):
        with patch.object(self.app.engine, 'command', return_value=[sys.executable, '-c', 'pass']):
            self.app.start('https://example.com/test', DEFAULT_OPTIONS)
            self.app.thread.join(5)
        self.assertEqual(self.app.snapshot()['status'], 'error')

    def test_pause_resume_and_cancel_subprocess(self):
        script = "import time\nfor i in range(1000):\n print('tick',flush=True)\n time.sleep(.05)"
        with patch.object(self.app.engine, 'command', return_value=[sys.executable, '-u', '-c', script]):
            self.app.start('https://example.com/test', DEFAULT_OPTIONS)
            self.wait_for(lambda: len(self.app.logs) >= 2)
            self.app.pause()
            self.assertEqual(self.app.snapshot()['status'], 'paused')
            time.sleep(.1)
            count = len(self.app.logs)
            time.sleep(.15)
            self.assertEqual(len(self.app.logs), count)
            self.app.pause()
            self.wait_for(lambda: len(self.app.logs) > count)
            self.app.pause()
            self.app.cancel()
            self.app.thread.join(5)
        self.assertFalse(self.app.thread.is_alive())
        self.assertEqual(self.app.snapshot()['status'], 'cancelled')

    def test_separate_audio_failure_keeps_video_success(self):
        # bin/ffmpeg.exe is an empty placeholder: extracting the MP3 fails like a video without audio.
        with patch.object(self.app.engine, 'command', return_value=self.fake_download('mute.mp4')):
            self.app.start('https://example.com/v', {**DEFAULT_OPTIONS, 'separate': True})
            self.wait_for(lambda: not self.app.worker_active)
        state = self.app.snapshot()
        self.assertEqual(state['status'], 'success', state['log'])
        self.assertIn('áudio separado', state['warning'])
        self.assertEqual([Path(f).name for f in state['files']], ['mute.mp4'])
        self.assertFalse(list(self.root.rglob('*.mp3')))

    def test_unexpected_worker_error_does_not_lock_queue(self):
        with patch.object(self.app, '_download', side_effect=KeyError('boom')):
            self.app.start('https://example.com/a', DEFAULT_OPTIONS)
            self.wait_for(lambda: not self.app.worker_active)
        self.assertEqual(self.app.snapshot()['status'], 'error')
        with patch.object(self.app.engine, 'command', return_value=self.fake_download('next.mp4')):
            self.app.start('https://example.com/b', DEFAULT_OPTIONS)
            self.wait_for(lambda: not self.app.worker_active)
        self.assertEqual(self.app.snapshot()['status'], 'success')

    def test_history_failure_does_not_stop_worker(self):
        with patch.object(self.app.history, 'add', side_effect=TypeError('bad')), \
             patch.object(self.app.engine, 'command', return_value=self.fake_download('h.mp4')):
            self.app.enqueue(['https://example.com/1', 'https://example.com/2'], DEFAULT_OPTIONS)
            self.wait_for(lambda: not self.app.worker_active)
        self.assertEqual([r['status'] for r in self.app.snapshot()['results']], ['success', 'success'])


if __name__ == '__main__':
    unittest.main()
