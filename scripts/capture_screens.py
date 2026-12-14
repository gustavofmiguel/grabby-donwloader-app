"""Design review captures of every screen with a simulated desktop bridge (no network).

Usage: python scripts/capture_screens.py [output-folder]
Requires Playwright in the developer's Python.
"""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from grabby.core import DEFAULTS
from playwright.sync_api import sync_playwright

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'output' / 'design'
OUT.mkdir(parents=True, exist_ok=True)

HISTORY = [
    dict(id='a', kind='download', title='Pôr do sol em Lisboa [x81kd].mkv', platform='YouTube', url='https://youtu.be/x81kd',
         created='2026-11-20T18:12:00Z', status='success', options=dict(mode='video'), available=True, exists=True, size=184_000_000, files=[]),
    dict(id='b', kind='download', title='Receita rápida de pão.mp4', platform='Instagram', url='https://instagram.com/reel/abc',
         created='2026-11-20T15:40:00Z', status='success', options=dict(mode='video'), available=False, missing=True, size=0, files=[]),
    dict(id='c', kind='tool', operation='compress', media_kind='video', source_format='mov', target_format='mp4',
         title='Viagem 2025.mp4', platform='Arquivo local', url='', created='2026-11-19T10:02:00Z', status='success',
         options={}, available=True, exists=True, size=31_000_000, files=[]),
    dict(id='d', kind='download', title='TikTok · Vídeo', platform='TikTok', url='https://tiktok.com/@a/video/1',
         created='2026-11-18T09:00:00Z', status='error', error='Este conteúdo é privado ou exige login. O Grabby baixa somente conteúdo público.',
         options=dict(mode='video'), available=False, size=0, files=[]),
]

BRIDGE = """
window.testState = {status:'idle', engine:'2026.08.19', engine_age:94, missing:[], log:'', queue:[], results:[]};
window.pywebview = {api: {
  bootstrap: async () => ({config: window.testConfig, warning: '', state: window.testState}),
  snapshot: async () => structuredClone(window.testState),
  media_snapshot: async () => ({status: 'idle', input: null}),
  preview_appearance: async () => ({glass: false, message: 'Prévia de teste.'}),
  save_config: async config => structuredClone(config),
  list_history: async () => window.testHistory,
  enqueue: async urls => urls.length, queue_remove: async () => [], queue_clear: async () => [],
  open_result: async () => null, cancel: async () => true, engine_info: async () => ({}),
}};
document.addEventListener('DOMContentLoaded', () => window.dispatchEvent(new Event('pywebviewready')));
"""

RUNNING = """Object.assign(window.testState, {status:'running', stage:'Baixando item 2 de 5…', percent:42,
  downloaded:61000000, total:146000000, speed:4200000, eta:20, job:1, url:'https://youtu.be/x81kd',
  queue:[{id:'q1', url:'https://www.tiktok.com/@chef/video/7311', mode:'video', format:'mkv', playlist:false},
         {id:'q2', url:'https://soundcloud.com/artista/faixa-longa-com-nome-enorme', mode:'audio', format:'mp3', playlist:false}]})"""


def shoot(page, name):
    page.wait_for_timeout(350)
    page.screenshot(animations='disabled', path=str(OUT / f'{name}.png'))


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    for theme in ('dark', 'light'):
        config = {**DEFAULTS, 'appearance': {**DEFAULTS['appearance'], 'mode': theme,
                                             'background': '#101010' if theme == 'dark' else '#f1f2f6'}}
        page = browser.new_page(viewport={'width': 1040, 'height': 760})
        page.add_init_script('window.testConfig=' + json.dumps(config) + ';window.testHistory=' + json.dumps(HISTORY) + ';')
        page.add_init_script(BRIDGE)
        page.goto((ROOT / 'ui/index.html').as_uri())
        page.locator('#engine-label').wait_for()
        page.evaluate("document.getElementById('notice').hidden = true")
        shoot(page, f'{theme}-home')
        page.evaluate(RUNNING)
        page.wait_for_function("!document.getElementById('progress-view').hidden")
        shoot(page, f'{theme}-home-running')
        page.locator('main').evaluate('m => m.scrollTo(0, m.scrollHeight)')
        shoot(page, f'{theme}-home-running-bottom')
        page.evaluate("Object.assign(window.testState, {status:'idle', queue:[]})")
        for target, name in (('tools', 'tools'), ('history', 'history'), ('settings', 'settings')):
            page.locator(f'.nav[data-page="{target}"]').click()
            shoot(page, f'{theme}-{name}')
        for tab in ('folders', 'updates', 'personalization'):
            page.locator(f'[data-tab="{tab}"]').click()
            shoot(page, f'{theme}-settings-{tab}')
        page.locator('.nav[data-page="home"]').click()
        page.set_viewport_size({'width': 420, 'height': 640})
        shoot(page, f'{theme}-narrow-home')
        page.close()
    browser.close()
print('Capturas em', OUT)
