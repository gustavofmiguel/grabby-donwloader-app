"""Check, download and install new Grabby versions published on GitHub.

The ZIP comes only from the official repository and must match the published
SHA-256. A running program cannot replace its own files, so the downloaded
version does it: started with APPLY_FLAG, it waits for the old one to close,
swaps the program files and opens the updated app. Any failure restores the
previous version. Settings, history and downloads are never part of the swap.
"""
import ctypes
import errno
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
import zipfile

import psutil

from . import __version__
from .network import latest_release, urlopen
from .startup import writable

REPOSITORY = 'gustavofmiguel/grabby-donwloader-app'
RELEASES_PAGE = f'https://github.com/{REPOSITORY}/releases/latest'
APPLY_FLAG = '--apply-update'
WORK_FOLDER = '.update'
PACKAGE = 'Grabby'
MAX_DOWNLOAD = 1024 ** 3
MAX_UNPACKED = 3 * 1024 ** 3
REQUIRED = ('Grabby.exe', '_internal', 'bin')
USER_DATA = ('config.json', 'history.json', 'downloads')
HIDDEN = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0


class Cancelled(Exception):
    pass


def version_number(text):
    match = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)', str(text).strip())
    if not match:
        raise ValueError('Versão desconhecida.')
    return tuple(map(int, match.groups()))


def release_files(release):
    """Version and URLs of the ZIP and checksum, only from the official repository."""
    version = '.'.join(map(str, version_number(release['tag_name'])))
    name = f'Grabby-{version}-windows-x64.zip'
    prefix = f'https://github.com/{REPOSITORY}/releases/download/'
    urls = {a['name']: a['browser_download_url'] for a in release.get('assets') or []
            if str(a.get('browser_download_url')).startswith(prefix)}
    if name not in urls or name + '.sha256' not in urls:
        raise ValueError('A nova versão ainda não tem um pacote para Windows.')
    return version, urls[name], urls[name + '.sha256']


def unpack(archive, folder):
    """Extract a release ZIP after checking every path and the total size."""
    with zipfile.ZipFile(archive) as package:
        entries = package.infolist()
        if sum(entry.file_size for entry in entries) > MAX_UNPACKED:
            raise ValueError('O pacote da atualização é maior que o esperado.')
        for entry in entries:
            parts = PurePosixPath(entry.filename).parts
            if (not parts or parts[0] != PACKAGE or '..' in parts or re.search(r'[\\:]', entry.orig_filename)
                    or (len(parts) > 1 and parts[1].lower() in USER_DATA)):
                raise ValueError('O pacote da atualização tem um conteúdo inesperado.')
        package.extractall(folder)
    result = Path(folder) / PACKAGE
    if not all((result / name).exists() for name in REQUIRED):
        raise ValueError('O pacote da atualização está incompleto.')
    return result


class Updater:
    """State machine shown in Configurações → Atualizações."""

    def __init__(self, root):
        self.root = Path(root)
        self.work = self.root / WORK_FOLDER
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.release = None
        self.package = None
        self.state = dict(status='idle', version=__version__, latest='', percent=0, downloaded=0, total=0,
                          error='', manual=False)

    def snapshot(self):
        with self.lock:
            return dict(self.state)

    def _set(self, **values):
        with self.lock:
            self.state.update(values)

    def check(self):
        with self.lock:
            if self.state['status'] in ('checking', 'downloading', 'ready', 'installing'):
                return dict(self.state)
            self.state.update(status='checking', error='')
        try:
            release = latest_release(REPOSITORY)
            if version_number(release['tag_name']) > version_number(__version__):
                version, *_ = release_files(release)
                self.release = release
                # Source checkouts and read-only folders cannot be replaced automatically.
                manual = not getattr(sys, 'frozen', False) or not writable(self.root)
                self._set(status='update', latest=version, manual=manual)
            else:
                self._set(status='latest', latest=__version__)
        except (OSError, ValueError, KeyError, TypeError):
            self._set(status='unknown')
        return self.snapshot()

    def download(self):
        with self.lock:
            if self.state['status'] not in ('update', 'error') or not self.release or self.state['manual']:
                raise ValueError('Verifique a versão antes de baixar.')
            self.stop.clear()
            self.state.update(status='downloading', percent=0, downloaded=0, total=0, error='')
        threading.Thread(target=self._download, daemon=True).start()
        return True

    def cancel(self):
        self.stop.set()
        return True

    def _download(self):
        try:
            shutil.rmtree(self.work, ignore_errors=True)
            self.work.mkdir(exist_ok=True)
            _, package_url, checksum_url = release_files(self.release)
            with urlopen(checksum_url) as response:
                expected = response.read(1024).decode('ascii', 'replace').split()[:1]
            if not expected or not re.fullmatch(r'[0-9a-f]{64}', expected[0]):
                raise ValueError('Não foi possível confirmar a autenticidade da atualização.')
            archive = self.work / 'package.zip'
            if self._fetch(package_url, archive) != expected[0]:
                raise ValueError('O arquivo baixado não confere com o publicado e foi descartado.')
            package = unpack(archive, self.work)
            archive.unlink()
            if self.stop.is_set():
                raise Cancelled()
            self.package = package
            self._set(status='ready', percent=100)
        except Cancelled:
            shutil.rmtree(self.work, ignore_errors=True)
            self._set(status='update', percent=0)
        except Exception as exc:
            shutil.rmtree(self.work, ignore_errors=True)
            if isinstance(exc, OSError):
                message = ('Não há espaço suficiente no disco.' if exc.errno == errno.ENOSPC else
                           'O download foi interrompido. Verifique a conexão e tente novamente.')
            else:
                message = str(exc) if isinstance(exc, ValueError) else 'Não foi possível baixar a atualização.'
            self._set(status='error', error=message)

    def _fetch(self, url, target):
        digest = hashlib.sha256()
        with urlopen(url, timeout=30) as response, target.open('wb') as out:
            total = int(response.headers.get('Content-Length') or 0)
            done = 0
            while chunk := response.read(256 * 1024):
                if self.stop.is_set():
                    raise Cancelled()
                done += len(chunk)
                if done > MAX_DOWNLOAD:
                    raise ValueError('O pacote da atualização é maior que o esperado.')
                out.write(chunk)
                digest.update(chunk)
                self._set(downloaded=done, total=total, percent=min(99, done / total * 100) if total else None)
        if total and done != total:
            raise OSError('incomplete')
        return digest.hexdigest()

    def install(self):
        """Put the downloaded version in charge of the swap; the caller then closes the app."""
        with self.lock:
            if self.state['status'] != 'ready' or not self.package:
                raise ValueError('Baixe a atualização antes de instalar.')
            launch(self.package / 'Grabby.exe', APPLY_FLAG, str(os.getpid()))
            self.state['status'] = 'installing'
        return True

    def cleanup(self):
        """Remove leftovers of a finished update; the program that applied it may still be closing."""
        for _ in range(20):
            with self.lock:
                if not self.work.exists() or self.state['status'] in ('downloading', 'ready', 'installing'):
                    return
                shutil.rmtree(self.work, ignore_errors=True)
            time.sleep(1)


def launch(executable, *args):
    # Without the reset, PyInstaller could treat another copy of the app as its own child process.
    subprocess.Popen([str(executable), *args], cwd=Path(executable).parent,
                     env={**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'})


def open_releases():
    return webbrowser.open(RELEASES_PAGE)


def _retry(action, attempts=40):
    # Antivirus scans and closing processes hold files for a moment.
    for attempt in range(attempts):
        try:
            return action()
        except OSError:
            if attempt == attempts - 1:
                raise
            time.sleep(.5)


def _engine_version(folder):
    try:
        result = subprocess.run([str(folder / 'bin' / 'yt-dlp.exe'), '--ignore-config', '--version'],
                                capture_output=True, text=True, timeout=60, creationflags=HIDDEN)
        return tuple(int(n) for n in re.findall(r'\d+', result.stdout)) if result.returncode == 0 else ()
    except (OSError, subprocess.TimeoutExpired):
        return ()


def replace_files(package, target, backup):
    """Swap program files, restoring every one of them if anything fails."""
    moved, created = [], []
    # yt-dlp updates on its own: never replace it with an older one.
    keep_engine = _engine_version(target) > _engine_version(package)
    backup.mkdir()
    try:
        for item in sorted(package.iterdir()):
            if item.name.lower() in USER_DATA:
                continue
            current = target / item.name
            if current.exists():
                _retry(lambda: current.rename(backup / item.name))
                moved.append(item.name)
            created.append(item.name)
            if item.is_dir():
                shutil.copytree(item, current)
            else:
                shutil.copy2(item, current)
        if keep_engine:
            shutil.copy2(backup / 'bin' / 'yt-dlp.exe', target / 'bin' / 'yt-dlp.exe')
    except BaseException:
        for name in created:
            path = target / name
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
        for name in moved:
            _retry(lambda: (backup / name).rename(target / name))
        raise


def apply_update(pid):
    """Entry point of the downloaded version, which runs from <app>/.update/Grabby."""
    package = Path(sys.executable).resolve().parent
    target = package.parent.parent
    if package.name != PACKAGE or package.parent.name != WORK_FOLDER or not (target / 'Grabby.exe').is_file():
        return
    try:
        try:
            psutil.Process(int(pid)).wait(60)
        except psutil.NoSuchProcess:
            pass
        replace_files(package, target, package.parent / 'previous')
    except Exception:
        ctypes.windll.user32.MessageBoxW(
            None, 'Não foi possível instalar a atualização. A versão anterior foi mantida.\n\n'
            'Feche outros programas que usem a pasta do Grabby e tente novamente.', 'Grabby', 0x30)
    launch(target / 'Grabby.exe')
