import sys

from grabby import startup, updater
from grabby.core import ASSETS, ROOT
from grabby.app import App


class Bridge:
    """Expose only UI operations, not process/config/window internals to Javascript."""
    def __init__(self, app):
        self._app = app

    def bootstrap(self):
        return self._app.bootstrap()

    def snapshot(self):
        return self._app.snapshot()

    def save_config(self, config):
        return self._app.save_config(config)

    def choose_folder(self):
        return self._app.choose_folder()

    def copy(self, text):
        return self._app.copy(text)

    def paste(self):
        return self._app.paste()

    def start(self, url, options):
        return self._app.start(url, options)

    def audio_tracks(self, url):
        return self._app.audio_tracks(url)

    def enqueue(self, urls, options):
        return self._app.enqueue(urls, options)

    def queue_remove(self, item_id):
        return self._app.queue_remove(item_id)

    def queue_clear(self):
        return self._app.queue_clear()

    def pause(self):
        return self._app.pause()

    def cancel(self):
        return self._app.cancel()

    def cancel_all(self):
        return self._app.cancel_all()

    def engine_info(self):
        return self._app.engine_info()

    def check_engine(self):
        return self._app.check_engine()

    def update_engine(self):
        return self._app.update_engine()

    def check_app(self):
        return self._app.updater.check()

    def download_update(self):
        return self._app.updater.download()

    def cancel_update(self):
        return self._app.updater.cancel()

    def install_update(self):
        return self._app.install_update()

    def open_releases(self):
        return updater.open_releases()

    def open_result(self, folder=False, job=None):
        return self._app.open_result(folder, job)

    def minimize(self):
        self._app.minimize()

    def maximize(self):
        from System.Windows.Forms import FormWindowState
        if self._app.window.native.WindowState == FormWindowState.Maximized:
            self._app.window.restore()
        else:
            self._app.window.maximize()

    def resize_edge(self, edge):
        self._app.window_style.resize_edge(edge)

    def preview_appearance(self, appearance):
        return self._app.preview_appearance(appearance)

    def list_history(self):
        return self._app.list_history()

    def clear_history(self):
        return self._app.clear_history()

    def history_action(self, record_id, action):
        return self._app.history_action(record_id, action)

    def close(self):
        self._app.close()

    def media_choose(self):
        import webview
        files = self._app.window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=False,
            file_types=('Imagens, vídeo e áudio (*.jpg;*.jpeg;*.png;*.webp;*.bmp;*.tiff;*.tif;*.avif;*.gif;*.mp4;*.mkv;*.webm;*.mov;*.avi;*.m4v;*.ts;*.mts;*.mp3;*.m4a;*.wav;*.flac;*.ogg;*.opus)', 'Todos os arquivos (*.*)'))
        return self._app.media.load(files[0]) if files else None

    def media_snapshot(self):
        return self._app.media.snapshot()

    def media_start(self, input_id, options, destination):
        return self._app.media.start(input_id, options, destination)

    def media_cancel(self):
        return self._app.media.cancel()

    def media_open(self, folder=False):
        return self._app.media.open_result(folder)


def build_html():
    import base64
    import secrets
    html = (ASSETS / 'index.html').read_text(encoding='utf-8')
    css = (ASSETS / 'style.css').read_text(encoding='utf-8')
    font = base64.b64encode((ASSETS / 'manrope.woff2').read_bytes()).decode('ascii')
    css = css.replace('url(manrope.woff2)', f'url(data:font/woff2;base64,{font})')
    html = html.replace('<link rel="stylesheet" href="style.css">', '<style>' + css + '</style>')
    html = html.replace('<script src="app.js"></script>', '<script>' + (ASSETS / 'app.js').read_text(encoding='utf-8') + '</script>')
    html = html.replace('<script src="tools.js"></script>', '<script>' + (ASSETS / 'tools.js').read_text(encoding='utf-8') + '</script>')
    for script in ('platforms.js', 'menus.js'):
        html = html.replace('<script src="' + script + '"></script>',
                            '<script>' + (ASSETS / script).read_text(encoding='utf-8') + '</script>')
    nonce = secrets.token_urlsafe(24)
    # pywebview 6.2 uses eval in its trusted bridge. Nonces still block injected
    # script elements; network, frames, objects and forms are independently denied.
    policy = ("default-src 'none'; script-src 'nonce-" + nonce +
              "' 'unsafe-eval'; style-src 'unsafe-inline'; img-src data:; font-src data:; "
              "connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'")
    html = html.replace('<head>', '<head><meta http-equiv="Content-Security-Policy" content="' + policy + '">')
    html = html.replace('<script>', '<script nonce="' + nonce + '">')
    return html


def main():
    import ctypes
    import os
    import webview
    if os.name == 'nt':
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID('Grabby.Desktop')
    data = startup.data_folder(ROOT)
    instance = startup.claim_instance(data)  # Held until the process ends.
    if not instance:
        startup.focus_existing()
        return
    if not startup.webview2_installed():
        startup.ask_webview2()
        return
    app = App(ROOT, data)
    html = build_html()
    dimensions = app.config.data['window']
    app.window = webview.create_window('Grabby', html=html, js_api=Bridge(app), **dimensions,
                                       min_size=(420, 440), resizable=True, frameless=True, easy_drag=False,
                                       background_color=app.config.data['appearance']['background'], text_select=True)
    from grabby.window import WindowStyle
    app.window_style = WindowStyle(app.window)

    def resized(width, height):
        app.window_style.resized()
        from System.Windows.Forms import FormWindowState
        if app.window.native.WindowState == FormWindowState.Normal:
            with app.lock:
                app.config.data['window'] = dict(width=width, height=height)

    app.window.events.resized += resized
    app.window.events.closed += app.shutdown

    def bind_drop():
        from grabby.web_security import install as secure_window
        try:
            secure_window(app.window)
        except Exception:
            app.window.destroy()
            raise
        from grabby.drop import install
        try:
            install(app.window, app.media)
        except Exception:
            app.window.run_js('window.grabbyTools.setDropReady(false)')

    app.window.events.loaded += bind_drop

    def ready():
        if not app.window.events.shown.wait(20):
            return
        app.preview_appearance(app.config.data['appearance'])
        app.engine_info()
        if app.config.data['auto_update']:
            app.update_engine()
        if app.config.data['notify_updates']:
            app.updater.check()
        app.updater.cleanup()

    webview.start(ready, gui='edgechromium', private_mode=True, icon=str(ASSETS / 'grabby.ico'))


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    if len(sys.argv) == 3 and sys.argv[1] == updater.APPLY_FLAG:
        updater.apply_update(sys.argv[2])
    else:
        main()
