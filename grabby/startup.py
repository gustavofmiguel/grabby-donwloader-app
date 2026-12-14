"""Checks made before the window opens: data folder, single instance and WebView2."""
import ctypes
from ctypes import wintypes
import hashlib
import os
from pathlib import Path
import uuid
import webbrowser

WEBVIEW2_URL = 'https://developer.microsoft.com/microsoft-edge/webview2/'
# Same runtime channels pywebview looks for.
WEBVIEW2_CLIENTS = ('{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', '{2CD8A007-E189-409D-A2C8-9AF4EF3C72AA}',
                    '{0D50BFEC-CD6A-4F9A-964C-C7416E3ACB10}', '{65C35B14-6C1D-4122-AC46-7148CC9D6497}')
ERROR_ALREADY_EXISTS = 183


def writable(folder):
    probe = Path(folder) / f'.grabby-{uuid.uuid4().hex}.tmp'
    try:
        probe.touch()
        probe.unlink()
        return True
    except OSError:
        return False


def data_folder(root):
    """Settings live beside the app; a read-only folder falls back to the user's profile."""
    root = Path(root)
    if writable(root):
        return root
    folder = Path(os.environ.get('LOCALAPPDATA') or Path.home()) / 'Grabby'
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _kernel():
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel.CreateMutexW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    return kernel


def claim_instance(folder):
    """Handle owned by the first instance using this data folder; None for any other.

    Two instances would overwrite each other's history.json.
    """
    key = hashlib.sha256(str(Path(folder).resolve()).lower().encode('utf-8')).hexdigest()[:32]
    kernel = _kernel()
    handle = kernel.CreateMutexW(None, False, 'Local\\Grabby-' + key)
    if handle and ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        kernel.CloseHandle(handle)
        return None
    return handle or True  # Never block the app because the check itself failed.


def release_instance(handle):
    if handle and handle is not True:
        _kernel().CloseHandle(handle)


def focus_existing():
    """Bring the already open Grabby window forward."""
    user = ctypes.WinDLL('user32')
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [callback, wintypes.LPARAM]
    for name in ('GetWindowTextW', 'GetClassNameW'):
        getattr(user, name).argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.IsIconic.argtypes = user.SetForegroundWindow.argtypes = user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]

    def visit(hwnd, _):
        title, kind = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(128)
        user.GetWindowTextW(hwnd, title, 64)
        user.GetClassNameW(hwnd, kind, 128)
        # The class check skips Explorer windows showing a folder called Grabby.
        if title.value == 'Grabby' and kind.value.startswith('WindowsForms') and user.IsWindowVisible(hwnd):
            if user.IsIconic(hwnd):
                user.ShowWindow(hwnd, 9)
            user.SetForegroundWindow(hwnd)
            return False
        return True

    user.EnumWindows(callback(visit), 0)


def webview2_installed():
    import winreg
    for client in WEBVIEW2_CLIENTS:
        for hive, path in ((winreg.HKEY_CURRENT_USER, 'SOFTWARE\\Microsoft\\EdgeUpdate\\Clients\\'),
                           (winreg.HKEY_LOCAL_MACHINE, 'SOFTWARE\\WOW6432Node\\Microsoft\\EdgeUpdate\\Clients\\')):
            try:
                with winreg.OpenKey(hive, path + client) as key:
                    version = str(winreg.QueryValueEx(key, 'pv')[0])
                if int(version.split('.')[0]) >= 86:
                    return True
            except (OSError, ValueError):
                continue
    return False


def ask_webview2():
    text = ('O Grabby precisa do Microsoft Edge WebView2 Runtime, que não foi encontrado neste computador.\n\n'
            'Deseja abrir a página oficial da Microsoft para instalar? Depois, abra o Grabby novamente.')
    if ctypes.windll.user32.MessageBoxW(None, text, 'Grabby', 0x04 | 0x30) == 6:
        webbrowser.open(WEBVIEW2_URL)
