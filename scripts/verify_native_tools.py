"""Real Windows/WebView2 bridge smoke test; does not simulate an Explorer gesture.

CDP assigns real local files to an input. A DOM drop carries those File objects
through postMessageWithAdditionalObjects, the native callback, and MediaTools.
No user configuration/history is read or changed. The test window stays hidden.
"""
from pathlib import Path
import base64
import json
import sys
import tempfile
import threading
import time
import traceback

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from PIL import Image
import webview
from main import Bridge, build_html
from grabby.app import App
from grabby.drop import install

def main():
    report = {'ok':False, 'native_webview2':True, 'explorer_gesture':False, 'checks':[]}
    finished = threading.Event()
    validation_started = threading.Event()
    output = ROOT/'output/native-tools-report.json'
    output.parent.mkdir(exist_ok=True)
    
    
    def wait_for(predicate, label, timeout=15):
        deadline = time.monotonic()+timeout
        while time.monotonic()<deadline:
            if predicate():
                return
            time.sleep(.1)
        raise AssertionError('Timeout: '+label)
    
    
    with tempfile.TemporaryDirectory(prefix='grabby-native-') as folder:
        root = Path(folder)
        first = root/'one'/'Foto.png'
        second = root/'two'/'Foto.png'
        for path, color in ((first,'royalblue'), (second,'orange')):
            path.parent.mkdir()
            Image.new('RGB', (320, 240), color).save(path)
        app = App(root)
        html = build_html()
        app.window = window = webview.create_window('Grabby - validation', html=html, js_api=Bridge(app), hidden=True)
    
        def cdp(method, params):
            import System
            tasks = []
            window.native.Invoke(System.Action(lambda:tasks.append(window.native.browser.webview.CoreWebView2.CallDevToolsProtocolMethodAsync(method, json.dumps(params)))))
            return json.loads(str(tasks[0].Result))
    
        def drop(path):
            doc = cdp('DOM.getDocument', {})
            node = cdp('DOM.querySelector', {'nodeId':doc['root']['nodeId'], 'selector':'#native-test-file'})
            cdp('DOM.setFileInputFiles', {'nodeId':node['nodeId'], 'files':[str(path)]})
            window.evaluate_js('''(()=>{const dt=new DataTransfer();dt.items.add(document.getElementById('native-test-file').files[0]);
                document.getElementById('media-drop').dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}));return true;})()''')
            wait_for(lambda:app.media.info and app.media.info['path']==str(path), 'native file path')
            wait_for(lambda:window.evaluate_js("document.getElementById('media-drop').getAttribute('aria-busy')==='false'"), 'drop finishes loading')
    
        def run():
            if validation_started.is_set():
                return
            validation_started.set()
            try:
                from grabby.web_security import install as secure_window
                secure_window(window)
                install(window, app.media)
                report['checks'].append('native receiver installed')
                print('native receiver installed', flush=True)
                window.run_js("const injected=document.createElement('script');injected.textContent='window.untrustedScriptRan=true';document.head.appendChild(injected)")
                print('script injection attempted', flush=True)
                assert not window.evaluate_js('window.untrustedScriptRan === true')
                assert window.evaluate_js("!!document.querySelector('meta[http-equiv=\"Content-Security-Policy\"]')")
                print('CSP assertions passed', flush=True)
                import System
                window.native.Invoke(System.Action(lambda: window.native.browser.webview.CoreWebView2.Navigate('https://example.com/')))
                print('navigation requested', flush=True)
                time.sleep(.2)
                assert window.evaluate_js('location.href') == 'about:blank'
                report['checks'].append('CSP blocks injected scripts; native navigation remains local')
                wait_for(lambda:window.evaluate_js('!!window.pywebview.api.media_start'), 'JS bridge')
                window.evaluate_js("navigate('tools');const f=document.createElement('input');f.type='file';f.id='native-test-file';f.hidden=true;document.body.appendChild(f)")
                for path, action in ((first,'image_convert'), (second,'image_enhance')):
                    drop(path)
                    assert window.evaluate_js("document.getElementById('media-settings').hidden")
                    assert app.media.info['kind']=='image'
                    window.evaluate_js(f"document.querySelector('[data-media-mode=\"{action}\"]').click();document.getElementById('media-run').click()")
                    wait_for(lambda:app.media.snapshot()['status']=='success', 'processing success')
                    wait_for(lambda:window.evaluate_js("document.getElementById('media-settings').hidden && !document.getElementById('media-open').hidden"), 'completion UI')
                    assert Path(app.media.snapshot()['output']).is_file()
                    assert not window.evaluate_js("document.getElementById('media-choose').disabled")
                    report['checks'].append(action+' / '+str(path.parent.name))
                assert len(app.list_history())==2
                report['checks'].append('history has both operations; repeated same-name drops resolve correct paths')
                report['ok']=True
            except Exception:
                report['error']=traceback.format_exc()
            finally:
                finished.set()
                app.media.shutdown()
                output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
                window.destroy()
    
        def timeout():
            if not finished.wait(45):
                report['error']='Native window initialization timed out'
                output.write_text(json.dumps(report, indent=2),encoding='utf-8')
                window.destroy()
    
        window.events.loaded += run
        threading.Thread(target=timeout, daemon=True).start()
        webview.start(gui='edgechromium', private_mode=True)
    print(json.dumps(report, ensure_ascii=True))
    sys.exit(0 if report['ok'] else 1)
    

if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()
    main()
