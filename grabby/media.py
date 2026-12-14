"""Local media workspace: probe, validated conversion plans and cancellable jobs."""
from collections import deque
import copy
import json
import math
import os
from pathlib import Path
import subprocess
import threading
import time
import uuid

from .core import ROOT
from . import images

HIDDEN = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
PROTOCOLS = 'file,pipe'
# Real media containers only: playlist formats (HLS, DASH, concat) can make FFmpeg open other files.
FORMATS = ('mov,matroska,webm,avi,mpegts,mpeg,mp3,aac,ogg,flac,wav,w64,aiff,asf,flv,ac3,eac3,amr,caf,ape,wv,tta,'
           'mxf,dv,rm,m4v,h264,hevc')


def timestamp(value):
    """Accept seconds or HH:MM:SS without forwarding user text to FFmpeg."""
    if value in ('', None):
        return 0.0
    parts = str(value).strip().split(':')
    if len(parts) > 3:
        raise ValueError('Use segundos ou HH:MM:SS no trecho.')
    try:
        numbers = [float(p) for p in parts]
    except ValueError:
        raise ValueError('Tempo inválido. Use segundos ou HH:MM:SS.') from None
    if any(not math.isfinite(n) or n < 0 for n in numbers) or any(n >= 60 for n in numbers[1:]):
        raise ValueError('Tempo inválido.')
    result = 0.0
    for n in numbers:
        result = result * 60 + n
    return result


def plan(info, value, executable, target):
    """Return an argument list, duration and extension; never execute a shell."""
    mode = value.get('mode', 'convert')
    if mode not in ('convert', 'compress', 'audio'):
        raise ValueError('Ferramenta inválida.')
    audio = mode == 'audio'
    ext = value.get('format', 'mp3' if audio else 'mp4')
    if ext not in (('mp3', 'm4a', 'wav', 'flac', 'opus') if audio else ('mp4', 'mkv', 'webm', 'mov')):
        raise ValueError('Formato incompatível com a ferramenta.')
    if mode in ('convert', 'audio') and images.canonical(ext) == info.get('source_format'):
        raise ValueError('Escolha um formato diferente do original.')
    if audio and not info['audio']:
        raise ValueError('Este arquivo não tem uma faixa de áudio.')
    if not audio and not info['video']:
        raise ValueError('Escolha um arquivo com vídeo para esta ferramenta.')
    start, end = timestamp(value.get('start')), timestamp(value.get('end'))
    duration = info['duration']
    if start >= duration or (end and (end <= start or end > duration + .1)):
        raise ValueError('O trecho deve estar dentro da duração do arquivo, com fim maior que início.')
    duration = (end or duration) - start
    args = [str(executable), '-hide_banner', '-nostdin', '-n', '-loglevel', 'warning',
            '-progress', 'pipe:1', '-stats_period', '0.25', '-nostats',
            '-protocol_whitelist', PROTOCOLS, '-format_whitelist', FORMATS, '-i', info['path']]
    if start:
        args += ['-ss', str(start)]
    args += ['-t', str(duration)]
    bitrate = str(value.get('bitrate', '192'))
    if bitrate not in ('96', '128', '192', '256', '320'):
        raise ValueError('Taxa de áudio inválida.')
    tracks = [s['index'] for s in info['audio']]
    track = int(value.get('track', tracks[0] if tracks else -1))
    if tracks and track not in tracks:
        raise ValueError('Faixa de áudio inválida.')
    mute = bool(value.get('mute', False)) and not audio
    filters = []
    if audio:
        args += ['-map', f'0:{track}', '-vn']
    else:
        args += ['-map', '0:V:0']
        if tracks and not mute:
            args += ['-map', f'0:{track}']
        else:
            args += ['-an']
        codec = value.get('codec', 'h264')
        if ext == 'webm':
            codec = 'vp9'
        if codec not in ('h264', 'h265', 'vp9') or (codec == 'vp9' and ext not in ('webm', 'mkv')):
            raise ValueError('Codec incompatível com o formato.')
        crf = int(value.get('crf', 28 if mode == 'compress' else 23))
        if not 16 <= crf <= 40:
            raise ValueError('Qualidade deve ficar entre 16 e 40.')
        preset = value.get('preset', 'fast')
        if preset not in ('veryfast', 'fast', 'medium', 'slow'):
            raise ValueError('Velocidade de conversão inválida.')
        args += ['-c:v', {'h264': 'libx264', 'h265': 'libx265', 'vp9': 'libvpx-vp9'}[codec], '-crf', str(crf)]
        if codec == 'vp9':
            args += ['-b:v', '0', '-deadline', 'good', '-cpu-used', {'veryfast':'5','fast':'4','medium':'2','slow':'1'}[preset]]
        else:
            args += ['-preset', preset]
        if codec == 'h265' and ext in ('mp4', 'mov'):
            args += ['-tag:v', 'hvc1']
        rotation = str(value.get('rotation', '0'))
        if rotation not in ('0', '90', '180', '270'):
            raise ValueError('Rotação inválida.')
        if rotation != '0':
            filters += {'90':['transpose=1'], '180':['hflip','vflip'], '270':['transpose=2']}[rotation]
        size = str(value.get('resolution', '720' if mode == 'compress' else 'original'))
        if size not in ('original', '2160', '1440', '1080', '720', '480'):
            raise ValueError('Resolução inválida.')
        # Fit either orientation without upscaling; encoders require even dimensions.
        if size != 'original':
            short = int(size)
            long = round(short * 16 / 9)
            filters += [f"scale=w='if(gte(iw,ih),min(iw,{long}),min(iw,{short}))':h='if(gte(iw,ih),min(ih,{short}),min(ih,{long}))':force_original_aspect_ratio=decrease:force_divisible_by=2"]
        else:
            filters += ['scale=trunc(iw/2)*2:trunc(ih/2)*2']
        fps = str(value.get('fps', 'original'))
        if fps not in ('original', '24', '25', '30', '50', '60'):
            raise ValueError('Taxa de quadros inválida.')
        if fps != 'original':
            filters += ['fps=' + fps]
        args += ['-vf', ','.join(filters), '-pix_fmt', 'yuv420p']
    if tracks and not mute:
        acodec = {'mp3':'libmp3lame', 'm4a':'aac', 'wav':'pcm_s16le', 'flac':'flac', 'opus':'libopus', 'webm':'libopus'}.get(ext, 'aac')
        args += ['-c:a', acodec]
        if acodec not in ('pcm_s16le', 'flac'):
            args += ['-b:a', bitrate + 'k']
        if acodec == 'libopus':
            args += ['-ar', '48000']
        if value.get('normalize', False):
            args += ['-af', 'loudnorm=I=-16:TP=-1.5:LRA=11']
    args += ['-map_metadata', '-1', '-map_chapters', '-1', '-sn', '-dn']
    if ext in ('mp4', 'mov', 'm4a'):
        args += ['-movflags', '+faststart']
    return args + [str(target)], duration, ext


class MediaTools:
    def __init__(self, root=ROOT, history=None):
        self.bin = Path(root) / 'bin'
        self.history = history
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.thread = None
        self.proc = None
        self.loading = False
        self.job = 0  # lets the UI notice each completion, even one it never saw running
        self.info = None
        self.logs = deque(maxlen=250)
        self.state = dict(status='idle', percent=0, speed='', eta=None, output='', error='')

    def snapshot(self):
        with self.lock:
            return {**copy.deepcopy(self.state), 'input': copy.deepcopy(self.info), 'loading': self.loading,
                    'log': '\n'.join(self.logs)}

    def probe(self, path):
        path = Path(path).resolve(strict=True)
        if not path.is_file():
            raise ValueError('Selecione uma imagem, vídeo ou áudio.')
        picture = images.inspect_image(path)
        if picture:
            return dict(id=uuid.uuid4().hex, kind='image', source_format=picture['format'],
                        path=str(path), name=path.name, size=path.stat().st_size, duration=0,
                        video=None, audio=[], image=picture, destination=str(path.parent / 'Grabby'))
        try:
            result = subprocess.run([str(self.bin / 'ffprobe.exe'), '-v', 'error', '-protocol_whitelist', PROTOCOLS,
                                     '-format_whitelist', FORMATS,
                                     '-show_format', '-show_streams', '-of', 'json', str(path)],
                                    capture_output=True, encoding='utf-8', errors='replace', timeout=30, creationflags=HIDDEN)
        except FileNotFoundError:
            raise ValueError('FFprobe ausente. Confira a pasta bin do app.') from None
        except subprocess.TimeoutExpired:
            raise ValueError('A análise demorou demais. Verifique o arquivo e tente novamente.') from None
        if result.returncode:
            raise ValueError('Não foi possível ler esta mídia. O arquivo pode estar incompleto ou não ser compatível.')
        data = json.loads(result.stdout)
        streams = data.get('streams', [])
        video = next((s for s in streams if s.get('codec_type') == 'video' and not s.get('disposition', {}).get('attached_pic')), None)
        audio = [dict(index=s['index'], codec=s.get('codec_name', ''), channels=s.get('channels', 0),
                      language=s.get('tags', {}).get('language', '')) for s in streams if s.get('codec_type') == 'audio']
        duration = float(data.get('format', {}).get('duration') or (video or {}).get('duration') or 0)
        if not math.isfinite(duration) or duration <= 0 or not (video or audio):
            raise ValueError('Escolha uma mídia com duração válida e uma faixa de vídeo ou áudio.')
        containers = data.get('format', {}).get('format_name', '').split(',')
        suffix = images.canonical(path.suffix)
        aliases = {'mkv':'matroska', 'opus':'ogg', 'm4a':'mov'}
        source_format = suffix if aliases.get(suffix, suffix) in containers else containers[0]
        if source_format == 'mov' and suffix not in ('mov', 'm4a'):
            source_format = 'mp4' if video else 'm4a'
        source_format = {'matroska':'mkv'}.get(source_format, source_format)
        return dict(id=uuid.uuid4().hex, kind='video' if video else 'audio', source_format=source_format,
                    path=str(path), name=path.name, size=path.stat().st_size,
                    duration=duration, video=dict(width=video['width'], height=video['height'], codec=video.get('codec_name', '')) if video else None,
                    audio=audio, destination=str(path.parent / 'Grabby'))

    def load(self, path):
        with self.lock:
            if self.loading or (self.thread and self.thread.is_alive()):
                raise ValueError('Aguarde a operação atual antes de trocar o arquivo.')
            self.loading = True
        try:
            info = self.probe(path)
            with self.lock:
                self.info = info
                self.state = dict(status='idle', percent=0, speed='', eta=None, output='', error='')
                self.logs.clear()
            return info
        finally:
            with self.lock:
                self.loading = False

    def start(self, input_id, options, destination=''):
        with self.lock:
            if self.loading or (self.thread and self.thread.is_alive()):
                raise ValueError('Aguarde a operação atual.')
            if not self.info or input_id != self.info['id']:
                raise ValueError('Selecione novamente o arquivo.')
            info = copy.deepcopy(self.info)
            if not Path(info['path']).is_file():
                raise ValueError('O arquivo original foi movido ou excluído.')
            is_image = info.get('kind') == 'image'
            if not is_image and not (self.bin / 'ffmpeg.exe').is_file():
                raise ValueError('FFmpeg ausente. Confira a pasta bin do app.')
            if is_image:
                ext, _, _, _ = images.validate(info, options)
                duration = 0
            else:
                _, duration, ext = plan(info, options, self.bin / 'ffmpeg.exe', 'placeholder')
            folder = Path(destination or info['destination']).expanduser().resolve()
            folder.mkdir(parents=True, exist_ok=True)
            labels = {'audio':'audio', 'compress':'compacto', 'convert':'convertido',
                      'image_convert':'convertida', 'image_compress':'compacta', 'image_enhance':'melhorada'}
            name = Path(info['path']).stem[:100] + ' [' + labels[options.get('mode', 'convert')] + '] ' + uuid.uuid4().hex[:8]
            target = folder / (name + '.' + ext)
            partial = folder / (name + '.partial.' + ext)
            args = None if is_image else plan(info, options, self.bin / 'ffmpeg.exe', partial)[0]
            self.stop.clear()
            self.logs.clear()
            self.job += 1
            self.state = dict(status='running', percent=0, speed='', eta=None, output='', error='', job=self.job,
                              operation=options.get('mode'), source_format=info['source_format'], target_format=ext)
            self.thread = threading.Thread(target=self._execute, args=(args, duration, partial, target, info, copy.deepcopy(options)), daemon=True)
            self.thread.start()
        return True

    def _execute(self, args, duration, partial, target, info, options):
        if args is not None:
            self._work(args, duration, partial, target, info['size'])
        else:
            def check():
                if self.stop.is_set():
                    raise InterruptedError('Processamento cancelado.')

            def progress(value):
                with self.lock:
                    self.state['percent'] = value

            try:
                images.process(info, options, partial, progress, check)
                with self.lock:
                    check()
                    partial.rename(target)
                    self.state.update(status='success', percent=100, output=str(target), size=target.stat().st_size,
                                      original_size=info['size'], eta=0)
            except Exception as exc:
                with self.lock:
                    self.logs.append(str(exc))
                    self.state.update(status='cancelled' if self.stop.is_set() else 'error', error='' if self.stop.is_set() else str(exc))
            finally:
                try:
                    partial.unlink(missing_ok=True)
                except OSError as exc:
                    with self.lock:
                        self.logs.append(str(exc))
        if self.history:
            try:
                state = self.snapshot()
                key = self.history.add_tool(info, options, state['status'],
                    [target] if state['status'] == 'success' else [], state.get('error', ''), target.parent)
                with self.lock:
                    self.state['history_id'] = key
            except (OSError, ValueError) as exc:
                with self.lock:
                    self.logs.append(f'Não foi possível salvar o histórico: {exc}')

    def _work(self, args, duration, partial, target, original_size):
        started = time.monotonic()
        try:
            with self.lock:
                if self.stop.is_set():
                    return
                self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                             encoding='utf-8', errors='replace', creationflags=HIDDEN)
                proc = self.proc
            for raw in proc.stdout:
                line = raw.strip()
                with self.lock:
                    if line.startswith('out_time_us='):
                        try:
                            seconds = max(0, float(line.split('=', 1)[1]) / 1_000_000)
                            self.state['percent'] = min(99, seconds / duration * 100)
                            elapsed = time.monotonic() - started
                            self.state['eta'] = max(0, (duration-seconds)*elapsed/seconds) if seconds else None
                        except ValueError:
                            pass
                    elif line.startswith('speed='):
                        self.state['speed'] = line.split('=', 1)[1].strip()
                    elif '=' not in line or line.startswith(('Error', '[')):
                        self.logs.append(line)
            code = proc.wait()
            with self.lock:
                if self.stop.is_set():
                    self.state.update(status='cancelled', error='', eta=None)
                elif code:
                    self.state.update(status='error', error='Não foi possível processar o arquivo. Confira os detalhes e tente outro formato.', eta=None)
                elif not partial.is_file() or partial.stat().st_size == 0:
                    raise RuntimeError('O FFmpeg não gerou um arquivo válido.')
                else:
                    partial.rename(target)
                    size = target.stat().st_size
                    self.state.update(status='success', percent=100, output=str(target), size=size,
                                      original_size=original_size, eta=0, speed='')
        except Exception as exc:
            with self.lock:
                self.logs.append(str(exc))
                self.state.update(status='cancelled' if self.stop.is_set() else 'error', error='' if self.stop.is_set() else str(exc))
        finally:
            with self.lock:
                if self.proc:
                    if self.proc.poll() is None:
                        self.proc.kill()
                    self.proc.wait()
                    self.proc.stdout.close()
                self.proc = None
                if self.stop.is_set() and self.state['status'] == 'running':
                    self.state.update(status='cancelled')
            try:
                partial.unlink(missing_ok=True)
            except OSError as exc:
                with self.lock:
                    self.logs.append(f'Não foi possível remover o arquivo parcial: {exc}')

    def cancel(self):
        with self.lock:
            self.stop.set()
            if self.proc and self.proc.poll() is None:
                self.proc.kill()
        return True

    def shutdown(self):
        self.cancel()
        if self.thread:
            self.thread.join(5)

    def open_result(self, folder=False):
        with self.lock:
            path = Path(self.state.get('output') or '')
            if self.state['status'] != 'success' or not path.is_file():
                raise ValueError('O arquivo de saída não está disponível.')
        if folder:
            subprocess.Popen(['explorer.exe', '/select,', str(path)], creationflags=HIDDEN)
        else:
            os.startfile(str(path))
