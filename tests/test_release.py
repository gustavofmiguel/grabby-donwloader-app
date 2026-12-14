"""Regressions found while preparing the public release."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from grabby import startup
from grabby.app import App
from grabby.core import Config, DEFAULTS, DEFAULT_OPTIONS, Engine, ROOT, validate_appearance
from grabby.history import History
from grabby.media import MediaTools


class DefaultsTests(unittest.TestCase):
    def test_starts_in_mp4_with_opaque_default_theme(self):
        self.assertEqual(DEFAULT_OPTIONS['format'], 'mp4')
        self.assertEqual(DEFAULTS['appearance']['background'], '#03010e')
        # Settings saved by older versions still load; transparency is dropped.
        migrated = validate_appearance({'glass': True, 'transparency': 36, 'mode': 'dark'})
        self.assertNotIn('transparency', migrated)
        self.assertNotIn('glass', migrated)

    def test_mp4_falls_back_instead_of_failing_or_losing_quality(self):
        args = Engine('C:/x').command('https://youtu.be/a', DEFAULT_OPTIONS, DEFAULTS, Path('C:/d'))
        self.assertEqual(args[args.index('-f') + 1],
                         'bv[ext=mp4]+ba[ext=m4a]/bv[ext=mp4]+ba/b[ext=mp4]/bv+ba/b')
        self.assertEqual(args[args.index('--remux-video') + 1], 'mp4')


class ClearHistoryTests(unittest.TestCase):
    def test_clear_removes_records_and_keeps_files(self):
        with tempfile.TemporaryDirectory() as directory:
            media = Path(directory) / 'video.mp4'
            media.write_bytes(b'video')
            app = App(directory)
            app.history.add('https://youtu.be/a', DEFAULT_OPTIONS, 'success', [media])
            self.assertEqual(app.clear_history(), [])
            self.assertTrue(media.exists())
            self.assertEqual(History(directory).list(), [])

    def test_clear_recovers_unreadable_history(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'history.json').write_text('{broken')
            history = History(directory)
            self.assertTrue(history.warning)
            history.clear()
            history.add('https://youtu.be/a', DEFAULT_OPTIONS, 'success', [])
            self.assertEqual(len(History(directory).list()), 1)


class DataFolderTests(unittest.TestCase):
    def test_portable_when_writable_otherwise_user_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            root, local = Path(directory) / 'app', Path(directory) / 'local'
            root.mkdir()
            self.assertEqual(startup.data_folder(root), root)
            self.assertEqual(list(root.iterdir()), [])
            with patch('grabby.startup.writable', return_value=False), patch.dict(os.environ, LOCALAPPDATA=str(local)):
                data = startup.data_folder(root)
            self.assertEqual(data, local / 'Grabby')
            app = App(root, data)
            self.assertEqual(app.engine.bin, root / 'bin')
            app.save_config(dict(app.config.data))
            self.assertTrue((data / 'config.json').is_file())
            # Relative folders must not end up hidden inside AppData.
            self.assertTrue(app.config.destination(app.config.data, 'https://youtu.be/a')
                            .is_relative_to((Path.home() / 'Downloads').resolve()))

    def test_portable_relative_destination_is_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Config(directory)
            self.assertEqual(config.destination(config.data, 'https://youtu.be/a'), (Path(directory) / 'downloads').resolve())


@unittest.skipUnless(os.name == 'nt', 'Windows')
class SingleInstanceTests(unittest.TestCase):
    def test_second_instance_of_same_folder_is_detected(self):
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
            first = startup.claim_instance(one)
            self.assertTrue(first)
            self.assertIsNone(startup.claim_instance(one))
            other = startup.claim_instance(two)
            self.assertTrue(other)
            startup.release_instance(first)
            startup.release_instance(other)


@unittest.skipUnless((ROOT / 'bin/ffprobe.exe').is_file(), 'motores ausentes')
class PlaylistInjectionTests(unittest.TestCase):
    def test_disguised_playlists_cannot_open_other_files(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            secret = root / 'other.ts'
            subprocess.run([str(ROOT / 'bin/ffmpeg.exe'), '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=d=1:s=160x90',
                            '-c:v', 'libx264', str(secret)], check=True)
            uri = secret.as_posix()
            fakes = {
                'a.m3u8': f'#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\n{uri}\n#EXT-X-ENDLIST\n',
                'b.mp4': 'ffconcat version 1.0\nfile other.ts\nduration 1\n',
                'c.mp4': '<?xml version="1.0"?><MPD xmlns="urn:mpeg:dash:schema:mpd:2011" type="static" '
                         'mediaPresentationDuration="PT1S" profiles="urn:mpeg:dash:profile:isoff-on-demand:2011"><Period>'
                         '<AdaptationSet mimeType="video/mp2t"><Representation id="1" bandwidth="1000">'
                         f'<BaseURL>file:{uri}</BaseURL></Representation></AdaptationSet></Period></MPD>',
            }
            tools = MediaTools(ROOT)
            for name, content in fakes.items():
                (root / name).write_text(content)
                with self.subTest(name), self.assertRaisesRegex(ValueError, 'ler esta mídia'):
                    tools.probe(root / name)
            self.assertEqual(tools.probe(secret)['kind'], 'video')


class EngineLockTests(unittest.TestCase):
    def test_every_engine_ships_with_a_license(self):
        lock = json.loads((ROOT / 'engines.lock.json').read_text(encoding='utf-8'))
        names = {item['name'] for item in lock['licenses']}
        self.assertTrue({'yt-dlp-LICENSE.txt', 'yt-dlp-THIRD_PARTY_LICENSES.txt', 'deno-LICENSE.txt'} <= names)
        self.assertTrue(all(len(item['sha256']) == 64 for item in lock['licenses']))


if __name__ == '__main__':
    unittest.main()
