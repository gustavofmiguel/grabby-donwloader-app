"""App updates: official source only, verified package, safe swap and rollback."""
import hashlib
import io
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

from grabby import __version__, updater
from grabby.app import App
from grabby.updater import Updater

BASE = f'https://github.com/{updater.REPOSITORY}/releases/download/v9.0.0/'
NAME = 'Grabby-9.0.0-windows-x64.zip'


def release(tag='v9.0.0', base=BASE):
    return dict(tag_name=tag, assets=[dict(name=n, browser_download_url=base + n) for n in (NAME, NAME + '.sha256')])


def package(extra=()):
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w') as z:
        for name in ('Grabby/Grabby.exe', 'Grabby/_internal/a.dll', 'Grabby/bin/yt-dlp.exe', *extra):
            z.writestr(name, b'new')
    return data.getvalue()


class Response(io.BytesIO):
    def __init__(self, content):
        super().__init__(content)
        self.headers = {'Content-Length': str(len(content))}


class UpdaterTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.updater = Updater(self.root)
        self.addCleanup(self.directory.cleanup)

    def check(self, answer):
        with patch('grabby.updater.latest_release', side_effect=[answer]), patch.object(sys, 'frozen', True, create=True):
            return self.updater.check()

    def download(self, data, checksum=None):
        self.assertEqual(self.check(release())['status'], 'update')
        checksum = checksum or hashlib.sha256(data).hexdigest()
        answers = [Response(f'{checksum}  {NAME}'.encode()), Response(data)]
        with patch('grabby.updater.urlopen', side_effect=answers):
            self.updater.download()
            deadline = time.monotonic() + 10
            while self.updater.snapshot()['status'] == 'downloading' and time.monotonic() < deadline:
                time.sleep(.02)
        return self.updater.snapshot()

    def test_check_outcomes(self):
        self.assertEqual(self.check(release('v' + __version__))['status'], 'latest')
        self.assertEqual(self.check(release('v0.0.1'))['status'], 'latest')
        self.assertEqual(self.check(OSError('offline'))['status'], 'unknown')
        self.assertEqual(self.check(release('beta'))['status'], 'unknown')
        state = self.check(release())
        self.assertEqual((state['status'], state['latest'], state['manual']), ('update', '9.0.0', False))

    def test_files_from_another_address_are_refused(self):
        self.assertEqual(self.check(release(base='https://example.com/'))['status'], 'unknown')

    def test_read_only_folder_offers_manual_download(self):
        with patch('grabby.updater.writable', return_value=False):
            self.assertTrue(self.check(release())['manual'])
        with self.assertRaises(ValueError):
            self.updater.download()

    def test_download_verifies_and_prepares(self):
        state = self.download(package())
        self.assertEqual((state['status'], state['percent']), ('ready', 100))
        self.assertEqual((self.updater.package / 'Grabby.exe').read_bytes(), b'new')
        self.assertFalse(list(self.updater.work.glob('*.zip')))

    def test_tampered_package_is_discarded(self):
        state = self.download(package(), checksum='0' * 64)
        self.assertEqual(state['status'], 'error')
        self.assertIn('não confere', state['error'])
        self.assertFalse(self.updater.work.exists())
        with self.assertRaises(ValueError):
            self.updater.install()

    def test_unsafe_paths_and_user_data_are_refused(self):
        for name in ('Grabby/../evil.txt', '../evil.txt', 'Other/file', 'Grabby/C:/x', 'Grabby\\..\\x', 'Grabby/config.json'):
            with self.subTest(name):
                archive = self.root / 'p.zip'
                archive.write_bytes(package([name]))
                # Windows rewrites backslashes when writing; keep the original bytes.
                if '\\' in name:
                    archive.write_bytes(archive.read_bytes().replace(name.replace('\\', '/').encode(), name.encode()))
                with self.assertRaises(ValueError):
                    updater.unpack(archive, self.root / 'out')
                self.assertFalse((self.root / 'out').exists())

    def test_install_waits_for_running_operations(self):
        app = App(self.root)
        app.worker_active = True
        with self.assertRaisesRegex(ValueError, 'Aguarde'):
            app.install_update()


class SwapTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.target = Path(self.directory.name)
        self.package = self.target / '.update' / 'Grabby'
        self.backup = self.target / '.update' / 'previous'
        self.addCleanup(self.directory.cleanup)
        for folder, content in ((self.target, 'old'), (self.package, 'new')):
            for name in ('_internal/a.dll', 'bin/yt-dlp.exe', 'Grabby.exe'):
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                (folder / name).write_text(content)
        (self.target / '_internal/removed.dll').write_text('old')
        for name in ('config.json', 'history.json'):
            (self.target / name).write_text('user')

    def swap(self, versions=((1,), (2,))):
        with patch('grabby.updater._engine_version', side_effect=versions):
            updater.replace_files(self.package, self.target, self.backup)

    def test_replaces_program_and_keeps_user_data(self):
        self.swap()
        self.assertEqual((self.target / 'Grabby.exe').read_text(), 'new')
        self.assertEqual((self.target / 'bin/yt-dlp.exe').read_text(), 'new')
        self.assertFalse((self.target / '_internal/removed.dll').exists())
        self.assertEqual((self.target / 'history.json').read_text(), 'user')
        self.assertEqual((self.target / 'config.json').read_text(), 'user')

    def test_newer_engine_is_not_downgraded(self):
        self.swap(((2026, 12, 30), (2026, 12, 12)))
        self.assertEqual((self.target / 'bin/yt-dlp.exe').read_text(), 'old')
        self.assertEqual((self.target / 'Grabby.exe').read_text(), 'new')

    def test_failure_restores_previous_version(self):
        # Items are swapped in name order; the executable fails after other folders were replaced.
        with patch('grabby.updater.shutil.copy2', side_effect=OSError('disk full')), self.assertRaises(OSError):
            self.swap()
        for name in ('Grabby.exe', '_internal/a.dll', '_internal/removed.dll', 'bin/yt-dlp.exe'):
            self.assertEqual((self.target / name).read_text(), 'old', name)
        self.assertEqual((self.target / 'history.json').read_text(), 'user')


if __name__ == '__main__':
    unittest.main()
