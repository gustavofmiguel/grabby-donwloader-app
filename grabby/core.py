"""Portable configuration, validated download options and the yt-dlp command line."""
from __future__ import annotations

import copy
from datetime import date
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parent.parent
ASSETS = Path(getattr(sys, '_MEIPASS', ROOT)) / 'ui'
PLATFORM_CATALOG = json.loads((ASSETS / 'platforms.json').read_text(encoding='utf-8'))
DEFAULT_OPTIONS = dict(mode='video', resolution='best', quality='high', format='mp4', watermark=False, separate=False,
                       subtitles=False, metadata=False, playlist=False, audio_lang='')
# Containers where yt-dlp can embed a cover image; WebM is not one of them.
THUMBNAIL_FORMATS = ('mkv', 'mp4', 'mp3', 'm4a', 'best')
SUBTITLE_LANGS = 'pt.*,en.*,-live_chat'
# BCP 47-like codes as yt-dlp reports them (pt, en-US, zh-Hans); '' means the original track.
AUDIO_LANG = re.compile(r'[A-Za-z]{2,3}(?:-[A-Za-z0-9]{1,8}){0,3}')
ENGINE_STALE_DAYS = 60
DEFAULT_APPEARANCE = dict(mode='dark', background='#03010e', accent='#0B6BFF',
                          compact=False, motion=True, scale=100, always_on_top=False)
DEFAULTS = dict(destination='downloads', filename='%(title).150B [%(id)s].%(ext)s', subfolders=False,
                auto_update=False, notify_updates=True,
                options=DEFAULT_OPTIONS, appearance=DEFAULT_APPEARANCE,
                window={'width': 1040, 'height': 760})


def validate_appearance(value):
    a = {**DEFAULT_APPEARANCE, **{k: v for k, v in value.items() if k in DEFAULT_APPEARANCE}}
    if a['mode'] not in ('light', 'dark'):
        raise ValueError('Tema inválido.')
    for key in ('background', 'accent'):
        if not isinstance(a[key], str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', a[key]):
            raise ValueError('Cor inválida.')
    a['scale'] = max(85, min(125, int(a['scale'])))
    for key in ('compact', 'motion', 'always_on_top'):
        a[key] = bool(a[key])
    return a


def validate_url(value):
    value = str(value).strip()
    parsed = urlsplit(value)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('Cole um link HTTP ou HTTPS válido.')
    return value


def platform(url):
    host = (urlsplit(url).hostname or '').lower()
    for entry in PLATFORM_CATALOG:
        if any(host == d or host.endswith('.' + d) for d in entry['domains']):
            return entry['name']
    return 'Outras'


def validate_options(value):
    result = {**DEFAULT_OPTIONS, **{k: v for k, v in value.items() if k in DEFAULT_OPTIONS}}
    for key, allowed in dict(mode=['video', 'audio'], resolution=['best', '2160', '1440', '1080', '720', '480'],
                             quality=['high', 'balanced', 'small']).items():
        if result[key] not in allowed:
            raise ValueError(f'Opção inválida: {key}')
    if result['format'] not in (['best', 'mp3', 'm4a'] if result['mode'] == 'audio' else ['mp4', 'mkv', 'webm']):
        raise ValueError('Formato incompatível com o modo selecionado.')
    for k in ('watermark', 'separate', 'subtitles', 'metadata', 'playlist'):
        result[k] = bool(result[k])
    if not isinstance(result['audio_lang'], str) or (result['audio_lang'] and not AUDIO_LANG.fullmatch(result['audio_lang'])):
        raise ValueError('Faixa de áudio inválida.')
    if result['mode'] == 'audio':
        result['subtitles'] = False
    return result


def audio_tracks(info):
    """Distinct audio languages of a yt-dlp info dict; the original track first.

    YouTube marks the creator's track with language_preference 10 (or "original"
    in the note) and auto-dubs with -1 / "dubbed".
    """
    tracks = {}
    for f in info.get('formats') or []:
        lang = f.get('language')
        if not isinstance(lang, str) or not AUDIO_LANG.fullmatch(lang) or f.get('acodec') == 'none':
            continue
        note = str(f.get('format_note') or '').lower()
        track = tracks.setdefault(lang, dict(lang=lang, original=False, dubbed=False))
        track['original'] |= (f.get('language_preference') or 0) >= 10 or 'original' in note
        track['dubbed'] |= 'dubbed' in note
    return sorted(tracks.values(), key=lambda t: (not t['original'], t['lang'].lower()))


def engine_age(version, today=None):
    """Days since a yt-dlp release (versions are dates: 2026.08.19[.123456])."""
    match = re.match(r'(\d{4})\.(\d{2})\.(\d{2})', str(version).strip())
    if not match:
        return None
    try:
        released = date(*map(int, match.groups()))
    except ValueError:
        return None
    return max(0, ((today or date.today()) - released).days)


class Config:
    def __init__(self, root=ROOT, portable=True):
        self.root = Path(root)
        # Relative folders follow a portable app; otherwise they go to the user's Downloads.
        self.base = self.root if portable else Path.home() / 'Downloads' / 'Grabby'
        self.path = self.root / 'config.json'
        self.warning = ''
        self.data = copy.deepcopy(DEFAULTS)
        if self.path.exists():
            try:
                self.data = self.validate(json.loads(self.path.read_text(encoding='utf-8')))
            except (ValueError, TypeError, OSError, AttributeError, KeyError) as exc:
                self.warning = f'Configuração inválida; usando padrões. Arquivo original preservado. {exc}'

    def validate(self, data):
        c = {**copy.deepcopy(DEFAULTS), **{k: v for k, v in data.items() if k in DEFAULTS}}
        if not isinstance(c['destination'], str) or not c['destination'].strip():
            raise ValueError('Informe uma pasta de destino.')
        template = c['filename']
        if not isinstance(template, str) or not template.strip() or re.search(r'[\\/:*?"<>|\r\n]', template) or '..' in template:
            raise ValueError('Nome do arquivo não pode conter caminhos ou caracteres inválidos.')
        if '%(ext)s' not in template:
            raise ValueError('Inclua %(ext)s no nome do arquivo.')
        c['options'] = validate_options(c['options'])
        c['appearance'] = validate_appearance(c['appearance'])
        c['window'] = {k: max(low, min(high, int(c['window'].get(k, default))))
                       for k, low, high, default in [('width', 420, 3840, 1040), ('height', 440, 2160, 760)]}
        for k in ('subfolders', 'auto_update', 'notify_updates'):
            c[k] = bool(c[k])
        return c

    def save(self, data):
        validated = self.validate(data)
        temporary = self.path.with_suffix('.json.tmp')
        temporary.write_text(json.dumps(validated, indent=2, ensure_ascii=False), encoding='utf-8')
        os.replace(temporary, self.path)
        self.data = validated
        return copy.deepcopy(validated)

    def destination(self, config, url):
        p = Path(config['destination']).expanduser()
        if not p.is_absolute():
            p = self.base / p
        if config['subfolders']:
            p /= platform(url)
        return p.resolve()


class Engine:
    """yt-dlp in the bin folder."""
    def __init__(self, root=ROOT):
        self.bin = Path(root) / 'bin'
        self.exe = self.bin / 'yt-dlp.exe'

    def download(self, app, url, options, config, destination):
        try:
            app._run(self.command(url, options, config, destination), destination)
        except RuntimeError as exc:
            # Playlists exit non-zero when one entry fails; completed files
            # (reported only after the final move) are still valid results.
            if not app.files:
                raise
            app.set_state(warning=f'Alguns itens falharam; {len(app.files)} arquivo(s) concluído(s) foram salvos. '
                                  f'Veja os detalhes. ({exc})')
        if not app.files:
            raise RuntimeError('O motor terminou sem informar um arquivo concluído.')
        return app.files[0]

    def command(self, url, options, config, destination):
        url = validate_url(url)
        o = validate_options(options)
        # --print implies quiet mode: --newline and --progress-template alone do not
        # enable progress output. Force it even while printing after_move records.
        output = config['filename']
        if o['playlist']:
            # Number playlist entries; single videos (no playlist_index) keep the plain name.
            output = '%(playlist_index&{} - |)s' + output
        args = [str(self.exe), '--ignore-config', '--yes-playlist' if o['playlist'] else '--no-playlist',
                '--newline', '--progress',
                '--progress-delta', '0.2', '--no-colors', '--encoding', 'utf-8',
                '--windows-filenames', '--no-overwrites', '--socket-timeout', '20', '--retries', '3',
                '--ffmpeg-location', str(self.bin), '-P', str(destination), '-o', output,
                '--progress-template', 'download:GRABBY_PROGRESS:%(progress)j',
                '--progress-template', 'postprocess:GRABBY_POST:%(progress.status)s',
                '--print', 'after_move:GRABBY_FILE:%(filepath)j',
                # --print implies --quiet, which hides yt-dlp's own "Downloading item N of M".
                '--print', 'before_dl:GRABBY_ITEM:%(playlist_index)s/%(n_entries)s', '--no-simulate']
        if (self.bin / 'deno.exe').exists():
            args += ['--js-runtimes', 'deno:' + str(self.bin / 'deno.exe')]
        if o['playlist']:
            # One unavailable entry must not abort the rest of the playlist.
            args += ['--ignore-errors']
        if o['metadata']:
            args += ['--embed-metadata']
            if o['format'] in THUMBNAIL_FORMATS:
                args += ['--embed-thumbnail']
        if o['subtitles']:
            args += ['--sub-langs', SUBTITLE_LANGS, '--embed-subs']
        if o['mode'] == 'audio':
            lang = f'ba[language={o["audio_lang"]}]/' if o['audio_lang'] else ''
            args += ['-f', lang + 'ba/b', '-x', '--audio-format', o['format'], '--audio-quality',
                     {'high': '0', 'balanced': '160K', 'small': '96K'}[o['quality']]]
        else:
            # Social extractors sometimes omit height; do not discard otherwise playable media.
            height = '' if o['resolution'] == 'best' else f'[height<=?{o["resolution"]}]'
            container = o['format']
            # Choose compatible codecs before remuxing; do not silently produce another container.
            ext = '[ext=webm]' if container == 'webm' else '[ext=mp4]' if container == 'mp4' else ''
            audio = 'ba[ext=webm]' if container == 'webm' else 'ba[ext=m4a]' if container == 'mp4' else 'ba'
            selection = f'bv{height}{ext}+{audio}/b{height}{ext}'
            if container == 'mp4':
                # Without M4A audio or MP4 video, remux the best streams instead of
                # dropping to a low-quality combined file or failing.
                selection = f'bv{height}{ext}+{audio}/bv{height}{ext}+ba/b{height}{ext}/bv{height}+ba/b{height}'
            if o['watermark'] and platform(url) == 'TikTok':
                clean = '[format_note!*=?watermarked]'
                selection = f'bv{height}{ext}{clean}+{audio}/b{height}{ext}{clean}/' + selection
            if o['audio_lang']:
                # Without the chosen language the regular selection (original track) applies.
                track = f'[language={o["audio_lang"]}]'
                selection = f'bv{height}{ext}+{audio}{track}/b{height}{ext}{track}/' + selection
            args += ['-f', selection, '--merge-output-format', container,
                     '--remux-video', container]
            # lang first: a custom -S outranks yt-dlp's default order, and sorting by bitrate
            # alone picks whichever auto-dubbed track happens to be larger than the original.
            args += ['-S', 'lang,' + {'high': 'res,br', 'balanced': 'res,br:2500', 'small': '+size,+br'}[o['quality']]]
        return args + ['--', url]

    def probe_command(self, url):
        """Metadata only (no download), to list a link's audio tracks."""
        args = [str(self.exe), '--ignore-config', '--no-playlist', '--skip-download', '--no-warnings',
                '--no-colors', '--encoding', 'utf-8', '--socket-timeout', '20', '-J']
        if (self.bin / 'deno.exe').exists():
            args += ['--js-runtimes', 'deno:' + str(self.bin / 'deno.exe')]
        return args + ['--', validate_url(url)]


def progress(line):
    if not line.startswith('GRABBY_PROGRESS:'):
        return None
    try:
        p = json.loads(line.split(':', 1)[1])
        done = p.get('downloaded_bytes') or 0
        total = p.get('total_bytes') or p.get('total_bytes_estimate') or 0
        return dict(percent=min(100, done / total * 100) if total else None,
                    downloaded=done, total=total, speed=p.get('speed'), eta=p.get('eta'))
    except (ValueError, TypeError):
        return None
