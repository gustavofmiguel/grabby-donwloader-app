import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from grabby.core import Config, DEFAULTS, DEFAULT_OPTIONS, validate_appearance
from grabby.history import History
from grabby.app import App


class HistoryTests(unittest.TestCase):
    def test_deleted_file_remains_in_history_and_can_be_restored(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            media = root / 'video.mp4'
            media.write_bytes(b'video')
            h = History(root)
            key = h.add('https://instagram.com/reel/abc', DEFAULT_OPTIONS, 'success', [media])
            self.assertEqual(h.get(key)['files'], ['video.mp4'])
            self.assertTrue(History(root).list()[0]['exists'])
            media.unlink()
            self.assertTrue(h.list()[0]['missing'])
            self.assertEqual(h.get(key)['url'], 'https://instagram.com/reel/abc')
            media.write_bytes(b'restored')
            self.assertFalse(h.list()[0]['missing'])
            h.remove(key)
            self.assertTrue(media.exists())
            self.assertEqual(History(root).list(), [])

    def test_error_is_not_marked_as_deleted(self):
        with tempfile.TemporaryDirectory() as directory:
            h = History(directory)
            h.add('https://example.com/v', DEFAULT_OPTIONS, 'error', [], 'Login necessário')
            self.assertFalse(h.list()[0]['missing'])

    def test_partial_missing(self):
        with tempfile.TemporaryDirectory() as directory:
            video, audio = Path(directory)/'v.mp4', Path(directory)/'v.mp3'
            video.touch()
            audio.touch()
            h = History(directory)
            h.add('https://example.com/v', DEFAULT_OPTIONS, 'success', [video, audio])
            audio.unlink()
            self.assertTrue(h.list()[0]['partial_missing'])
            self.assertTrue(h.list()[0]['available'])

    def test_playlist_title_counts_media_not_separate_audio(self):
        with tempfile.TemporaryDirectory() as d:
            h = History(d)
            files = [Path(d) / n for n in ('1 - A.mkv', '1 - A [audio].mp3', '2 - B.mkv')]
            h.add('https://youtube.com/playlist?list=x', DEFAULT_OPTIONS, 'success', files)
            single = [Path(d) / n for n in ('A.mkv', 'A [audio].mp3')]
            h.add('https://youtube.com/watch?v=a', DEFAULT_OPTIONS, 'success', single)
            self.assertEqual(h.records[1]['title'], 'YouTube · Playlist (2 arquivos)')
            self.assertEqual(h.records[0]['title'], 'A.mkv')

    def test_unknown_record_cannot_delete_arbitrary_path(self):
        with tempfile.TemporaryDirectory() as directory:
            app = App(directory)
            with patch('grabby.app.recycle_files') as recycle, self.assertRaises(ValueError):
                app.history_action('C:/Windows/test', 'delete')
            recycle.assert_not_called()

    def test_retry_uses_recorded_url_and_options(self):
        with tempfile.TemporaryDirectory() as directory:
            app = App(directory)
            options = {**DEFAULT_OPTIONS, 'mode': 'audio', 'format': 'm4a'}
            key = app.history.add('https://youtube.com/watch?v=a', options, 'success', [])
            with patch.object(app, 'start') as start:
                app.history_action(key, 'retry')
            start.assert_called_once_with('https://youtube.com/watch?v=a', options)

    def test_migrate_old_settings_and_validate_theme(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Config(directory)
            old = copy.deepcopy(DEFAULTS)
            del old['appearance']
            del old['window']
            result = config.save(old)
            self.assertEqual(result['appearance']['mode'], 'dark')
            self.assertEqual(result['window']['width'], 1040)
            result['appearance'].update(mode='light', background='#fafafa', scale=110)
            config.save(result)
            self.assertEqual(Config(directory).data['appearance']['scale'], 110)
        with self.assertRaises(ValueError):
            validate_appearance({'accent': 'url(http://bad)'})


class MalformedHistoryTests(unittest.TestCase):
    def test_record_without_status_is_reported_not_crashing(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'history.json').write_text('[{"id": "a", "files": []}]')
            h = History(directory)
            self.assertTrue(h.warning)
            self.assertEqual(h.list(), [])


if __name__ == '__main__':
    unittest.main()
