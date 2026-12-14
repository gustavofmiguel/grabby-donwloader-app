"""Local download ledger. UI supplies record IDs, never arbitrary file paths."""
import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import uuid


class History:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.path = self.root / 'history.json'
        self.lock = threading.RLock()
        self.warning = ''
        self.records = []
        try:
            if self.path.exists():
                records = json.loads(self.path.read_text(encoding='utf-8'))
                if not isinstance(records, list) or any(not isinstance(r, dict) or not isinstance(r.get('id'), str)
                                                       or not isinstance(r.get('files'), list)
                                                       or not isinstance(r.get('status'), str) for r in records):
                    raise ValueError('Formato inválido')
                self.records = records
        except (OSError, ValueError) as exc:
            self.warning = f'Histórico não pôde ser lido; arquivo preservado: {exc}'

    def _save(self):
        if self.warning:
            raise ValueError(self.warning)
        temporary = self.path.with_suffix('.json.tmp')
        temporary.write_text(json.dumps(self.records, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(temporary, self.path)

    def _store_path(self, path):
        path = Path(path).resolve()
        return str(path.relative_to(self.root)) if path.is_relative_to(self.root) else str(path)

    def resolve(self, value):
        path = Path(value)
        return (path if path.is_absolute() else self.root / path).resolve()

    def add(self, url, options, status, files, error='', destination=None):
        from .core import platform
        media = [f for f in files if not Path(f).stem.endswith(' [audio]')]
        if len(media) > 1:
            title = f'{platform(url)} · Playlist ({len(media)} arquivos)'
        elif files:
            title = Path(files[0]).name
        else:
            title = platform(url) + ' · ' + ('Áudio' if options['mode'] == 'audio' else 'Vídeo')
        with self.lock:
            row = dict(id=uuid.uuid4().hex, created=datetime.now(timezone.utc).isoformat(), url=url, kind='download', operation='download',
                       options=copy.deepcopy(options), status=status, files=[self._store_path(f) for f in files],
                       title=title,
                       platform=platform(url), error=error,
                       destination=self._store_path(destination) if destination else '')
            self.records.insert(0, row)
            self._save()
            return row['id']

    def add_tool(self, info, options, status, files, error='', destination=None):
        with self.lock:
            row = dict(id=uuid.uuid4().hex, created=datetime.now(timezone.utc).isoformat(), kind='tool',
                       operation=options['mode'], media_kind=info['kind'], source_format=info['source_format'],
                       target_format=options['format'], input_path=self._store_path(info['path']),
                       input_name=info['name'], url='', platform='Arquivo local',
                       options=copy.deepcopy(options), status=status, files=[self._store_path(f) for f in files],
                       title=Path(files[0]).name if files else info['name'], error=error,
                       destination=self._store_path(destination) if destination else '')
            self.records.insert(0, row)
            self._save()
            return row['id']

    def get(self, record_id):
        with self.lock:
            for row in self.records:
                if row['id'] == record_id:
                    return copy.deepcopy(row)
        raise ValueError('Registro não encontrado.')

    def list(self):
        with self.lock:
            rows = copy.deepcopy(self.records)
        for row in rows:
            paths = [self.resolve(f) for f in row['files']]
            exists = [p.is_file() for p in paths]
            row['exists'] = bool(exists) and exists[0]
            row['missing'] = row['status'] == 'success' and not row['exists']
            row['partial_missing'] = bool(exists) and any(exists) and not all(exists)
            row['available'] = any(exists)
            row['size'] = 0
            for path, found in zip(paths, exists):
                if found:
                    try:
                        row['size'] += path.stat().st_size
                    except OSError:
                        pass  # File can be moved between the existence check and stat.
            row['paths'] = [str(p) for p in paths]
        return rows

    def remove(self, record_id):
        with self.lock:
            self.get(record_id)
            self.records = [r for r in self.records if r['id'] != record_id]
            self._save()

    def clear(self):
        with self.lock:
            # Also the way out of an unreadable ledger, which is otherwise preserved.
            self.warning = ''
            self.records = []
            self._save()


def recycle_files(paths):
    """Use the Windows Recycle Bin, keeping history and allowing recovery."""
    import ctypes
    from ctypes import wintypes
    if os.name != 'nt':
        raise RuntimeError('A Lixeira está disponível somente no Windows.')

    class SHFILEOPSTRUCT(ctypes.Structure):
        _fields_ = [('hwnd', wintypes.HWND), ('wFunc', wintypes.UINT), ('pFrom', wintypes.LPCWSTR),
                    ('pTo', wintypes.LPCWSTR), ('fFlags', ctypes.c_ushort), ('fAnyOperationsAborted', wintypes.BOOL),
                    ('hNameMappings', ctypes.c_void_p), ('lpszProgressTitle', wintypes.LPCWSTR)]

    existing = [str(p.resolve()) for p in paths if p.is_file()]
    if not existing:
        return
    buffer = ctypes.create_unicode_buffer('\0'.join(existing) + '\0\0')
    operation = SHFILEOPSTRUCT()
    operation.wFunc = 3
    operation.pFrom = ctypes.cast(buffer, wintypes.LPCWSTR)
    # Let Windows show a confirmation if the destination cannot support recycling.
    operation.fFlags = 0x0040 | 0x0004
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(operation))
    if result or operation.fAnyOperationsAborted:
        raise RuntimeError('A exclusão foi cancelada ou o Windows não conseguiu mover o arquivo à Lixeira.')
