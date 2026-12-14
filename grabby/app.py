"""Download queue, processes and the operations exposed to the interface."""
from __future__ import annotations

import copy
from collections import deque
import json
import os
from pathlib import Path
import re
import subprocess
import threading
import uuid

import psutil

from . import __version__
from .core import (ENGINE_STALE_DAYS, ROOT, Config, Engine, audio_tracks, engine_age, progress,
                   validate_options, validate_url, validate_appearance)
from .history import History, recycle_files
from .media import FORMATS, MediaTools
from .network import latest_release
from .updater import Updater

HIDDEN = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0


class Cancelled(Exception):
    pass


MAX_QUEUE = 200
ENGINE_REPOSITORY = 'yt-dlp/yt-dlp'
PLAYLIST_ITEM = re.compile(r'GRABBY_ITEM:(\d+)/(\d+)$')  # NA/NA outside playlists


def _numbers(version):
    return tuple(int(n) for n in re.findall(r'\d+', version))


class App:
    def __init__(self, root=ROOT, data=None):
        data = Path(data or root)
        self.config = Config(data, portable=data == Path(root))
        self.history = History(data)
        self.window_style = None
        self.engine = Engine(root)
        self.media = MediaTools(root, self.history)
        self.updater = Updater(root)
        self.window = None
        self.lock = threading.RLock()
        self.proc = None
        self.suspended = []
        self.stop = threading.Event()
        self.gate = threading.Event()
        self.gate.set()
        self.logs = deque(maxlen=1200)
        self.files = []
        # Pending links; a single worker thread downloads them one at a time.
        self.queue = deque()
        self.results = deque(maxlen=20)
        self.job = 0
        self.worker_active = False
        self.state = dict(status='idle', stage='Pronto para baixar', percent=0, downloaded=0, total=0,
                          speed=None, eta=None, error='', warning='', files=[], engine='Verificando…',
                          engine_age=None, updating=False, job=0, url='', queue=[], results=[])
        self.thread = None
        self.probe = None  # metadata process for the audio track selector

    def set_state(self, **values):
        with self.lock:
            self.state.update(values)

    def snapshot(self):
        with self.lock:
            return {**copy.deepcopy(self.state), 'log': '\n'.join(self.logs), 'app_update': self.updater.snapshot()}

    def bootstrap(self):
        return dict(config=copy.deepcopy(self.config.data), state=self.snapshot(), version=__version__,
                    warning=self.config.warning or self.history.warning)

    def save_config(self, config):
        with self.lock:
            # Keep dimensions received from the actual native resize events.
            config['window'] = self.config.data['window']
            result = self.config.save(config)
        self.preview_appearance(result['appearance'])
        return result

    def preview_appearance(self, appearance):
        validated = validate_appearance(appearance)
        if self.window_style:
            self.window_style.apply(validated)
        return True

    def list_history(self):
        return self.history.list()

    def clear_history(self):
        """Forget every record; downloaded files are never touched."""
        self.history.clear()
        return self.history.list()

    def history_action(self, record_id, action):
        row = self.history.get(record_id)
        paths = [self.history.resolve(p) for p in row['files']]
        if action == 'retry':
            if row.get('kind') == 'tool':
                return self.media.load(self.history.resolve(row['input_path']))
            return self.start(row['url'], row['options'])
        if action == 'remove':
            self.history.remove(record_id)
        elif action == 'delete':
            if self.worker_active or self.media.snapshot()['status'] == 'running':
                raise ValueError('Aguarde o download terminar antes de excluir arquivos.')
            recycle_files(paths)
        elif action == 'folder':
            available = next((p for p in paths if p.is_file()), None)
            if available is None:
                raise ValueError('O arquivo já foi excluído ou movido.')
            subprocess.Popen(['explorer.exe', '/select,', str(available)], creationflags=HIDDEN)
        else:
            raise ValueError('Ação desconhecida.')
        return self.history.list()

    def choose_folder(self):
        import webview
        result = self.window.create_file_dialog(webview.FileDialog.FOLDER)
        return result[0] if result else None

    def copy(self, text):
        if not isinstance(text, str) or len(text) > 1_000_000:
            raise ValueError('Texto inválido para copiar.')
        import System
        from System.Windows.Forms import Clipboard
        if text:
            self.window.native.Invoke(System.Action(lambda: Clipboard.SetText(text)))
        return True

    def paste(self):
        # WinForms clipboard runs on the pywebview UI thread.
        import System
        from System.Windows.Forms import Clipboard
        value = []
        self.window.native.Invoke(System.Action(lambda: value.append(Clipboard.GetText())))
        return value[0] if value else ''

    def minimize(self):
        self.window.minimize()

    def close(self):
        self.cancel_all()
        self.media.cancel()
        self.window.destroy()

    def shutdown(self):
        self.updater.cancel()
        with self.lock:
            self._stop_probe()
        self.cancel_all()
        self.media.shutdown()
        if self.thread:
            self.thread.join(timeout=2)
        with self.lock:
            if not self.config.warning:
                try:
                    self.config.save(self.config.data)
                except OSError:
                    pass  # Closing must not fail because the window size could not be saved.

    def open_result(self, folder=False, job=None):
        # With a queue, the current item may already be another download: open
        # the one whose notification the user clicked.
        with self.lock:
            done = [r for r in self.results if r['status'] == 'success' and r['files']
                    and (job is None or r['job'] == job)]
            if not done:
                raise ValueError('Nenhum arquivo concluído.')
            paths = [Path(p) for p in done[-1]['files']]
        path = next((p for p in paths if p.is_file()), None)
        if path is None:
            raise ValueError('O arquivo foi movido ou removido.')
        if folder:
            subprocess.Popen(['explorer.exe', '/select,', str(path)], creationflags=HIDDEN)
        else:
            os.startfile(str(path))

    def engine_info(self):
        try:
            result = subprocess.run([str(self.engine.exe), '--ignore-config', '--version'], capture_output=True,
                                    text=True, encoding='utf-8', timeout=20, creationflags=HIDDEN)
            version = result.stdout.strip() if result.returncode == 0 else 'Indisponível'
        except (OSError, subprocess.TimeoutExpired):
            version = 'Não instalado'
        missing = [n for n in ('ffmpeg.exe', 'ffprobe.exe', 'deno.exe') if not (self.engine.bin / n).exists()]
        age = engine_age(version)
        self.set_state(engine=version, missing=missing, engine_age=age)
        return dict(version=version, missing=missing, age=age, stale=age is not None and age > ENGINE_STALE_DAYS)

    def check_engine(self):
        """Compare the installed yt-dlp with the latest official release; installs nothing."""
        version = self.engine_info()['version']
        if engine_age(version) is None:
            return dict(status='missing', version=version, latest='')
        try:
            latest = latest_release(ENGINE_REPOSITORY)['tag_name']
            if engine_age(latest) is None:
                raise ValueError('Versão desconhecida.')
        except (OSError, ValueError):
            return dict(status='unknown', version=version, latest='')
        newer = _numbers(latest) > _numbers(version)
        return dict(status='update' if newer else 'latest', version=version, latest=latest)

    def update_engine(self):
        with self.lock:
            if self.worker_active or self.state['updating']:
                raise ValueError('Aguarde a operação atual terminar.')
            self.state.update(updating=True, update_failed=False, engine_message='')
        threading.Thread(target=self._update, daemon=True).start()
        return True

    def _update(self):
        try:
            result = subprocess.run([str(self.engine.exe), '--ignore-config', '-U'], capture_output=True,
                                    text=True, encoding='utf-8', errors='replace', timeout=180, creationflags=HIDDEN)
            with self.lock:
                self.logs.append(result.stdout + result.stderr)
            failed = result.returncode != 0
            self.set_state(update_failed=failed, engine_message='Não foi possível atualizar o motor. Verifique a conexão e tente novamente.'
                           if failed else 'Motor na versão mais recente.')
            self.engine_info()
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.set_state(update_failed=True, engine_message=f'Não foi possível atualizar: {exc}')
        finally:
            self.set_state(updating=False)

    def install_update(self):
        """Close and let the downloaded version replace this one."""
        if self.worker_active or self.state['updating'] or self.media.snapshot()['status'] == 'running':
            raise ValueError('Aguarde a operação atual terminar antes de atualizar o Grabby.')
        self.updater.install()
        threading.Timer(.4, self.close).start()  # Lets this call answer the interface first.
        return True

    def audio_tracks(self, url):
        """Audio languages of one link, original first. Empty when unknown or single-language.

        Only the newest request matters: typing another link stops the previous probe.
        """
        with self.lock:
            args = self.engine.probe_command(url)
            self._stop_probe()
            try:
                proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                        creationflags=HIDDEN)
            except OSError:
                return []
            self.probe = proc
        try:
            out, _ = proc.communicate(timeout=90)
            if proc.returncode:
                return []
            info = json.loads(out.decode('utf-8', 'replace'))
            return audio_tracks(info) if isinstance(info, dict) else []
        except (subprocess.TimeoutExpired, ValueError):
            proc.kill()
            proc.communicate()
            return []
        finally:
            with self.lock:
                if self.probe is proc:
                    self.probe = None

    def _stop_probe(self):
        if self.probe and self.probe.poll() is None:
            try:
                self.probe.kill()
            except OSError:
                pass

    def start(self, url, options):
        """Download now, or queue behind the current download."""
        return self.enqueue([url], options)

    def enqueue(self, urls, options):
        if isinstance(urls, str):
            urls = [urls]
        if not isinstance(urls, list) or not urls:
            raise ValueError('Cole ao menos um link.')
        urls = [validate_url(u) for u in urls]
        options = validate_options(options)
        with self.lock:
            if self.state['updating']:
                raise ValueError('Aguarde a atualização do motor terminar.')
            if len(self.queue) + len(urls) > MAX_QUEUE:
                raise ValueError(f'A fila aceita até {MAX_QUEUE} links.')
            for url in urls:
                self.queue.append(dict(id=uuid.uuid4().hex, url=url, options=copy.deepcopy(options)))
            self._publish_queue()
            if not self.worker_active:
                self.worker_active = True
                self.thread = threading.Thread(target=self._worker, daemon=True)
                self.thread.start()
        return len(urls)

    def queue_remove(self, item_id):
        with self.lock:
            self.queue = deque(item for item in self.queue if item['id'] != item_id)
            self._publish_queue()
        return self.snapshot()['queue']

    def queue_clear(self):
        with self.lock:
            self.queue.clear()
            self._publish_queue()
        return []

    def _publish_queue(self):
        self.state['queue'] = [dict(id=i['id'], url=i['url'], mode=i['options']['mode'],
                                    format=i['options']['format'], playlist=i['options']['playlist'],
                                    audio_lang=i['options']['audio_lang'])
                               for i in self.queue]

    def _worker(self):
        try:
            self._work_queue()
        except BaseException as exc:
            # Normal exits clear worker_active under the lock themselves; an unexpected
            # error must too, or enqueue() would never start another worker.
            with self.lock:
                self.worker_active = False
                self.logs.append(f'Erro interno na fila: {exc!r}')
                self.state.update(status='error', stage='Falha no download',
                                  error='Erro interno ao processar a fila. Veja os detalhes e tente novamente.')
            raise

    def _work_queue(self):
        while True:
            with self.lock:
                if not self.queue:
                    # Cleared under the lock, so enqueue() never misses a finishing worker.
                    self.worker_active = False
                    return
                item = self.queue.popleft()
                self.job += 1
                job = self.job
                config = copy.deepcopy(self.config.data)
                self.stop.clear()
                self.gate.set()
                self.files = []
                self.logs.clear()
                self.state.update(status='running', stage='Analisando link…', percent=None, downloaded=0, total=0,
                                  speed=None, eta=None, error='', warning='', files=[],
                                  job=job, url=item['url'], item='')
                self._publish_queue()
            try:
                self._download(item['url'], item['options'], config)
            except Exception as exc:
                # _download reports its own failures; this is a bug guard so the next link still runs.
                with self.lock:
                    self.logs.append(f'Erro interno: {exc!r}')
                    self.state.update(status='error', stage='Falha no download',
                                      error='Erro interno ao processar este link. Veja os detalhes.')
            finally:
                with self.lock:
                    self.results.append(dict(job=job, url=item['url'], options=item['options'],
                                             status=self.state['status'], error=self.state['error'],
                                             warning=self.state['warning'],
                                             files=[str(p) for p in self.files if p.is_file()]))
                    self.state['results'] = copy.deepcopy(list(self.results))

    def check_cancel(self):
        if self.stop.is_set():
            raise Cancelled()

    def _run(self, args, destination):
        self.check_cancel()
        while True:
            if not self.gate.wait(.1):
                self.check_cancel()
                continue
            self.check_cancel()
            with self.lock:
                if not self.gate.is_set():
                    continue
                self.check_cancel()
                self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                             encoding='utf-8', errors='replace', creationflags=HIDDEN, cwd=destination)
                break
        try:
            for raw in self.proc.stdout:
                self.check_cancel()
                line = raw.strip()
                with self.lock:
                    self.logs.append(line)
                p = progress(line)
                item = PLAYLIST_ITEM.match(line)
                if item:
                    self.set_state(item=f'item {item[1]} de {item[2]}',
                                   stage=f'Baixando item {item[1]} de {item[2]}…')
                elif p:
                    label = self.state.get('item')
                    self.set_state(stage=f'Baixando {label}…' if label else 'Baixando mídia…', **p)
                elif line.startswith('GRABBY_POST:') or line.startswith(('[Merger]', '[ExtractAudio]', '[VideoRemuxer]')):
                    self.set_state(stage='Processando arquivo…', percent=None, speed=None, eta=None)
                elif line.startswith('GRABBY_FILE:'):
                    path = Path(json.loads(line.split(':', 1)[1])).resolve()
                    if path.is_relative_to(destination) and path.is_file() and path not in self.files:
                        self.files.append(path)
            code = self.proc.wait()
            self.check_cancel()
            if code:
                raise RuntimeError(self._friendly_error())
        finally:
            with self.lock:
                if self.proc:
                    if self.proc.poll() is None:
                        self.cancel()
                    self.proc.wait()
                    self.proc.stdout.close()
                self.proc = None

    def _friendly_error(self):
        # Only yt-dlp diagnostics: titles, file names and progress byte counts must
        # not be mistaken for errors (e.g. "login" in a title, "403" inside 14039…).
        with self.lock:
            lines = [line.lower() for line in self.logs]
        errors = [line for line in lines if line.startswith('error:')]
        text = '\n'.join(errors)
        if 'not a bot' in text:
            return 'A plataforma pediu uma verificação contra robôs. Aguarde alguns minutos, atualize o motor ou tente em outra rede.'
        if any(x in text for x in ('login', 'sign in', 'cookies', 'private video', 'empty media response', 'rate-limit reached')):
            return 'Este conteúdo é privado ou exige login. O Grabby baixa somente conteúdo público.'
        if 'requested format' in text:
            return 'Esta combinação não está disponível. Tente outra resolução ou o formato MKV.'
        if 'unsupported url' in text:
            return 'Link não reconhecido pelo motor. Confira o endereço ou atualize o yt-dlp.'
        if re.search(r'\b(403|429)\b', text):
            return 'A plataforma bloqueou a solicitação. Aguarde alguns minutos e tente atualizar o motor.'
        message = 'Não foi possível baixar este link. Verifique a conexão e consulte os detalhes.'
        age = self.state.get('engine_age')
        if age is not None and age > ENGINE_STALE_DAYS:
            message += f' O motor tem {age} dias; atualizá-lo pode resolver.'
        return message

    def _download(self, url, options, config):
        destination = None
        try:
            destination = self.config.destination(config, url)
            destination.mkdir(parents=True, exist_ok=True)
            if not (self.engine.bin / 'ffmpeg.exe').is_file():
                raise RuntimeError('ffmpeg.exe ausente. Instale os motores na pasta bin ao lado do app.')
            try:
                self.engine.download(self, url, options, config, destination)
            except FileNotFoundError as exc:
                raise RuntimeError('yt-dlp.exe ausente. Instale os motores na pasta bin ao lado do app.') from exc
            self.check_cancel()
            if options['mode'] == 'video' and options['separate']:
                videos = list(self.files)  # every playlist entry gets its own MP3
                missing_audio = 0
                for number, video in enumerate(videos, 1):
                    self.check_cancel()
                    self.set_state(stage='Salvando áudio separado…' if len(videos) == 1 else
                                   f'Salvando áudio separado ({number} de {len(videos)})…', percent=None)
                    audio = video.with_name(video.stem + ' [audio].mp3')
                    if audio.exists():
                        audio = audio.with_name(audio.stem + '-' + uuid.uuid4().hex[:6] + '.mp3')
                    temporary_audio = audio.with_suffix('.partial.mp3')
                    try:
                        self._run([str(self.engine.bin / 'ffmpeg.exe'), '-hide_banner', '-nostdin', '-n', '-protocol_whitelist', 'file',
                                   '-format_whitelist', FORMATS, '-i',
                                   str(video), '-vn', '-c:a', 'libmp3lame', '-q:a', '0', str(temporary_audio)], destination)
                        temporary_audio.rename(audio)
                    except (OSError, RuntimeError) as exc:
                        # The video is already saved; a clip without sound must not turn it into a failure.
                        self.check_cancel()
                        missing_audio += 1
                        with self.lock:
                            self.logs.append(f'Áudio separado de {video.name}: {exc}')
                        continue
                    finally:
                        temporary_audio.unlink(missing_ok=True)
                    self.files.append(audio)
                if missing_audio:
                    notice = (f'Não foi possível salvar o áudio separado de {missing_audio} arquivo(s); '
                              'o vídeo pode não ter som. Veja os detalhes.')
                    self.set_state(warning=' '.join(filter(None, [self.state.get('warning'), notice])))
            self.check_cancel()
            self.set_state(status='success', stage='Download concluído', percent=100, files=[str(p) for p in self.files])
        except Cancelled:
            self.set_state(status='cancelled', stage='Download cancelado')
        except Exception as exc:
            with self.lock:
                self.logs.append(str(exc))
            if self.stop.is_set():
                self.set_state(status='cancelled', stage='Download cancelado')
            else:
                self.set_state(status='error', error=str(exc), stage='Falha no download')
        finally:
            try:
                self.history.add(url, options, self.state['status'], [p for p in self.files if p.is_file()],
                                 self.state.get('error', ''), destination)
            except Exception as exc:  # a ledger problem must never stop the queue
                with self.lock:
                    self.logs.append(f'Não foi possível salvar o histórico: {exc}')

    def pause(self):
        with self.lock:
            if self.state['status'] == 'paused':
                self._resume()
                self.state['status'] = 'running'
            elif self.state['status'] == 'running':
                self.gate.clear()
                if self.proc and self.proc.poll() is None:
                    try:
                        parent = psutil.Process(self.proc.pid)
                        parent.suspend()
                        self.suspended = [parent]
                        for child in parent.children(recursive=True):
                            child.suspend()
                            self.suspended.append(child)
                    except psutil.Error:
                        self._resume()
                        raise ValueError('Não foi possível pausar; tente novamente.')
                self.state['status'] = 'paused'
        return self.snapshot()

    def _resume(self):
        for proc in reversed(self.suspended):
            try:
                proc.resume()
            except psutil.Error:
                pass
        self.suspended = []
        self.gate.set()

    def cancel_all(self):
        """Empty the queue and stop the current download (closing the app)."""
        with self.lock:
            self.queue.clear()
            self._publish_queue()
            return self.cancel()

    def cancel(self):
        """Stop only the current download; queued links continue."""
        with self.lock:
            self.stop.set()
            self._resume()
            if self.proc and self.proc.poll() is None:
                try:
                    parent = psutil.Process(self.proc.pid)
                    children = parent.children(recursive=True)
                    for p in children:
                        try:
                            p.kill()
                        except psutil.Error:
                            pass
                    parent.kill()
                except psutil.Error:
                    pass
        return True
