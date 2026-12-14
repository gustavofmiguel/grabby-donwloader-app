"""Optional browser QA for the queue, extra download options and stale-engine warning.

Requires Playwright in the developer's Python. Uses a simulated desktop bridge; no network.
"""
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from grabby.core import DEFAULTS
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'output' / 'playwright'
OUT.mkdir(parents=True, exist_ok=True)

BRIDGE = """
window.calls = [];
window.testState = {status:'idle', engine:'2026.08.19', engine_age:94, missing:[], log:'', queue:[], results:[]};
const record = (name, value) => async (...args) => { window.calls.push([name, ...args]); return value(...args); };
window.pywebview = {api: {
  bootstrap: async () => ({config: window.testConfig, warning: '', state: window.testState}),
  snapshot: async () => structuredClone(window.testState),
  media_snapshot: async () => ({status: 'idle', input: null}),
  preview_appearance: async () => ({glass: false, message: 'teste'}),
  save_config: async config => structuredClone(config),
  list_history: async () => [],
  enqueue: record('enqueue', urls => urls.length),
  queue_remove: record('queue_remove', id => window.testState.queue = window.testState.queue.filter(q => q.id !== id)),
  queue_clear: record('queue_clear', () => window.testState.queue = []),
  open_result: record('open_result', () => null),
  cancel: record('cancel', () => true),
}};
document.addEventListener('DOMContentLoaded', () => window.dispatchEvent(new Event('pywebviewready')));
"""


def calls(page, name):
    return [c[1:] for c in page.evaluate('window.calls') if c[0] == name]


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={'width': 1040, 'height': 900})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.add_init_script('window.testConfig=' + json.dumps({**DEFAULTS, 'options': {**DEFAULTS['options'], 'metadata': True}}) + ';')
    page.add_init_script(BRIDGE)
    page.goto((ROOT / 'ui/index.html').as_uri())

    # Stale engine: pill and one-time toast.
    page.wait_for_function("document.getElementById('engine-label').textContent === 'Atualizar motor'")
    assert 'yt-dlp 2026.08.19' in page.locator('#engine-status').get_attribute('title')
    assert 'off' in page.locator('#engine-status').get_attribute('class')
    assert '94 dias' in page.locator('#notice').inner_text()

    # Remembered embed preference; quality still starts at maximum.
    assert page.locator('#metadata').get_attribute('aria-checked') == 'true'
    assert page.locator('#playlist').get_attribute('aria-checked') == 'false'
    page.locator('#playlist').click()
    page.locator('#subtitles').click()
    assert page.locator('#subtitles').get_attribute('aria-checked') == 'true'
    page.get_by_role('button', name='WEBM', exact=True).click()
    assert 'WebM não aceita capa' in page.locator('#metadata-hint').inner_text()
    page.get_by_role('button', name='MKV', exact=True).click()
    page.locator('#audio').click()
    assert page.locator('#subtitles').is_disabled()
    page.locator('#video').click()

    # Pasting several links keeps them separated (a text input would glue them).
    page.locator('#url').focus()
    page.evaluate("""() => {
      const data = new DataTransfer();
      data.setData('text/plain', 'https://youtu.be/aaa\\nhttps://www.tiktok.com/@x/video/1\\nnão é link');
      document.getElementById('url').dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, bubbles: true, cancelable: true}));
    }""")
    assert page.locator('#url').input_value() == 'https://youtu.be/aaa https://www.tiktok.com/@x/video/1'
    assert page.locator('#link-hint').inner_text() == '2 links serão baixados em sequência.'
    page.locator('#download').click()
    page.wait_for_function("window.calls.some(c => c[0] === 'enqueue')")
    urls, options = calls(page, 'enqueue')[0]
    assert urls == ['https://youtu.be/aaa', 'https://www.tiktok.com/@x/video/1'], urls
    assert options['playlist'] and options['subtitles'] and options['metadata'], options
    assert page.locator('#url').input_value() == ''
    assert '2 links adicionados' in page.locator('#notice').inner_text()

    # Running download with two queued links.
    page.evaluate("""Object.assign(window.testState, {status:'running', stage:'Baixando item 2 de 5…', percent:40,
      downloaded:400000, total:1000000, speed:100000, eta:6, job:1, url:'https://youtu.be/aaa',
      queue:[{id:'q1', url:'https://www.tiktok.com/@x/video/1', mode:'video', format:'mkv', playlist:false},
             {id:'q2', url:'https://example.com/longo/'+'x'.repeat(120), mode:'audio', format:'mp3', playlist:true}]})""")
    page.locator('#queue-view').wait_for()
    assert page.locator('#queue-list .queue-item').count() == 2
    assert page.locator('#queue-title').inner_text() == 'Na fila (2)'
    assert page.locator('#download-label').inner_text() == 'Adicionar à fila'
    assert 'Áudio · MP3 · playlist' in page.locator('#queue-list').inner_text()
    assert page.locator('#stage').inner_text() == 'Baixando item 2 de 5…'
    page.screenshot(animations='disabled', path=str(OUT / 'queue-dark.png'))
    page.locator('#queue-list .queue-item').first.get_by_role('button', name='Remover da fila').click()
    page.wait_for_function("document.querySelectorAll('#queue-list .queue-item').length === 1")
    assert calls(page, 'queue_remove') == [['q1']]

    # Job 1 finishes while job 2 runs: notification opens job 1's file.
    page.evaluate("""Object.assign(window.testState, {job:2, url:'https://example.com/2',
      results:[{job:1, url:'https://youtu.be/aaa', status:'success', files:['C:/d/A.mkv','C:/d/B.mkv'], error:'', warning:'Alguns itens falharam'}]})""")
    page.locator('#download-notice').wait_for(state='hidden')  # hidden while a download is active
    page.evaluate("Object.assign(window.testState, {status:'idle', queue:[]})")
    page.locator('#download-notice').wait_for()
    assert '+1 arquivo' in page.locator('#download-notice-file').inner_text()
    page.locator('#open-video').click()
    page.wait_for_function("window.calls.some(c => c[0] === 'open_result')")
    assert calls(page, 'open_result') == [[False, 1]]

    # A failure with more work pending is a toast; the last failure opens the dialog and retries that link.
    page.evaluate("""Object.assign(window.testState, {status:'running', queue:[{id:'q9', url:'https://example.com/9', mode:'video', format:'mkv', playlist:false}],
      results:[...window.testState.results, {job:2, url:'https://example.com/2', status:'error', error:'Falhou A.', files:[], options:{}}]})""")
    page.wait_for_function("document.getElementById('notice').textContent.includes('Seguindo para o próximo')")
    assert not page.locator('#result').evaluate('d => d.open')
    page.evaluate("""Object.assign(window.testState, {status:'error', queue:[],
      results:[...window.testState.results, {job:3, url:'https://example.com/9', status:'error', error:'Falhou B.', files:[], options:{mode:'video', format:'mkv'}}]})""")
    page.wait_for_function("document.getElementById('result').open")
    assert page.locator('#result-message').inner_text() == 'Falhou B.'
    page.locator('#retry').click()
    page.wait_for_function("window.calls.filter(c => c[0] === 'enqueue').length === 2")
    assert calls(page, 'enqueue')[1] == [['https://example.com/9'], {'mode': 'video', 'format': 'mkv'}]

    # Narrow window with a queue: no horizontal overflow.
    page.evaluate("""Object.assign(window.testState, {status:'running', queue:[{id:'n1', url:'https://example.com/'+'y'.repeat(200), mode:'video', format:'mkv', playlist:true}]})""")
    page.set_viewport_size({'width': 420, 'height': 440})
    page.locator('#queue-view').wait_for()
    overflow = page.evaluate("() => { const m = document.querySelector('main'); return m.scrollWidth - m.clientWidth; }")
    assert overflow <= 1, overflow
    page.locator('#queue-view').scroll_into_view_if_needed()
    page.wait_for_timeout(400)  # let the resized layout repaint before capturing
    page.screenshot(animations='disabled', path=str(OUT / 'queue-narrow.png'))

    assert not errors, errors
    browser.close()
print('Queue UI OK: stale engine, embed/playlist toggles, multi-link paste, queue, per-job results, retry, 420x440.')
