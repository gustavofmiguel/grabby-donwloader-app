"""Native WebView2 menu/clipboard smoke test; preserves a text-only clipboard."""
from pathlib import Path
import json
import sys
import tempfile
import threading
import time
import traceback
ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT))


def main():
    import webview
    from main import Bridge, build_html
    from grabby.app import App
    from grabby.web_security import install
    report={'ok':False,'checks':[]}
    output=ROOT/'output/native-menus.json'
    output.parent.mkdir(parents=True,exist_ok=True)
    finished=threading.Event()
    started=threading.Event()
    def wait_for(fn):
        deadline=time.monotonic()+10
        while time.monotonic()<deadline:
            if fn():
                return
            time.sleep(.05)
        raise AssertionError('Timeout da interação nativa')
    with tempfile.TemporaryDirectory(prefix='grabby-menu-test-') as folder:
        app=App(Path(folder))
        window=app.window=webview.create_window('Grabby menu validation',html=build_html(),js_api=Bridge(app),hidden=True)
        def test():
            if started.is_set():
                return
            started.set()
            original=[]
            restore=False
            try:
                import System
                from System.Windows.Forms import Clipboard
                install(window)
                wait_for(lambda:window.evaluate_js('typeof window.pywebview.api.copy === "function"'))
                window.evaluate_js("document.getElementById('other-platforms').click()")
                assert window.evaluate_js("!document.getElementById('platform-popover').hidden && document.querySelectorAll('#platform-popover li').length===18")
                window.evaluate_js("window.grabbyMenus.close()")
                report['checks'].append('catalog and menu loaded with CSP')
                def snapshot():
                    data=Clipboard.GetDataObject()
                    formats=set(str(f) for f in data.GetFormats(False)) if data else set()
                    safe=formats <= {'UnicodeText','Text','System.String','OEMText','Locale'}
                    original.append((safe, Clipboard.GetText() if safe else None))
                window.native.Invoke(System.Action(snapshot))
                if original[0][0]:
                    restore=True
                else:
                    clipboard={'text':''}
                    app.copy=lambda text: clipboard.update(text=text) or True
                    app.paste=lambda: clipboard['text']
                    report['checks'].append('clipboard values stubbed to preserve non-text Windows clipboard')
                app.copy('https://clips.twitch.tv/NativeMenuTest')
                window.run_js("document.getElementById('url').dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:300,clientY:230}))")
                wait_for(lambda:window.evaluate_js("!document.getElementById('clipboard-menu').hidden"))
                assert window.evaluate_js("document.querySelectorAll('#clipboard-menu [role=menuitem]').length===2")
                window.run_js("document.getElementById('context-paste').click()")
                wait_for(lambda:window.evaluate_js("document.getElementById('link-preview').dataset.platform==='Twitch'"))
                window.evaluate_js("const field=document.getElementById('url');field.focus();field.select();field.dispatchEvent(new MouseEvent('contextmenu',{bubbles:true,cancelable:true,clientX:100,clientY:100}));document.getElementById('context-copy').click()")
                wait_for(lambda:app.paste()=='https://clips.twitch.tv/NativeMenuTest')
                report['checks'].append('WebView2 DOM contextmenu, Python bridge copy/paste and Twitch detection')
                report['ok']=True
            except Exception:
                report['error']=traceback.format_exc()
            finally:
                if restore:
                    def restore_clipboard():
                        if original[0][1]:
                            Clipboard.SetText(original[0][1])
                        else:
                            Clipboard.Clear()
                    window.native.Invoke(System.Action(restore_clipboard))
                finished.set()
                output.write_text(json.dumps(report,indent=2),encoding='utf-8')
                window.destroy()
        def timeout():
            if not finished.wait(40):
                report['error']='Native test timed out'
                output.write_text(json.dumps(report),encoding='utf-8')
                window.destroy()
        window.events.loaded+=test
        threading.Thread(target=timeout,daemon=True).start()
        webview.start(gui='edgechromium',private_mode=True)
    print(json.dumps(report))
    sys.exit(0 if report['ok'] else 1)


if __name__=='__main__':
    main()
