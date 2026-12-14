"""Receive file objects directly from WebView2, without matching file names."""
import json
import threading
from .web_security import local_document

MARKER = 'GrabbyLocalFiles'


def install(window, media):
    import System

    def load(paths):
        try:
            if len(paths) != 1 or not paths[0]:
                raise ValueError('Arraste um arquivo por vez.')
            info = media.load(paths[0])
            window.run_js('window.grabbyTools.accept(' + json.dumps(info) + ')')
        except Exception as exc:
            window.run_js('window.grabbyTools.fail(' + json.dumps(str(exc)) + ')')

    def bind():
        browser = window.native.browser
        control = browser.webview
        if not hasattr(window, '_grabby_drop_handler'):
            original = browser.on_script_notify

            def received(sender, event):
                if not local_document(event.Source):
                    return
                if event.get_WebMessageAsJson() != json.dumps(MARKER):
                    original(sender, event)
                    return
                # Read COM-backed paths while on the native UI thread.
                try:
                    objects = event.get_AdditionalObjects()
                    paths = [str(item.Path) for item in list(objects)] if objects is not None else []
                except Exception:
                    paths = []
                threading.Thread(target=load, args=(paths,), daemon=True).start()

            control.WebMessageReceived -= original
            control.WebMessageReceived += received
            control.AllowExternalDrop = True
            window._grabby_drop_handler = received

    window.native.Invoke(System.Action(bind))
    window.run_js('window.grabbyTools.setDropReady(true)')
