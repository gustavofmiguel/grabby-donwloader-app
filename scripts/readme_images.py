"""Build the README images in docs/ from the real interface, with sample data and no network.

Requires Playwright in the developer's Python.
"""
import base64
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from grabby.core import DEFAULTS
from playwright.sync_api import sync_playwright

DOCS = ROOT / 'docs'
DOCS.mkdir(exist_ok=True)


def record(number, title, platform, size, mode='video'):
    return dict(id=str(number), title=title, platform=platform, url='https://example.com/',
                created=f'2026-12-12T{18 - number}:12:00Z', status='success', options=dict(mode=mode),
                available=True, exists=True, size=size, files=[])


HISTORY = [record(1, 'Pôr do sol em Lisboa.mp4', 'YouTube', 84e6), record(2, 'Receita rápida de pão.mp4', 'Instagram', 12e6),
           record(3, 'Trilha na serra.mp4', 'TikTok', 9e6), record(4, 'Entrevista completa.mp3', 'YouTube', 41e6, 'audio')]
UPDATE = dict(status='update', version='1.0.0', latest='1.1.0', percent=0, downloaded=0, total=0, error='', manual=False)
VIDEO = dict(id='v', kind='video', source_format='mov', path='C:/Videos/Viagem.mov', name='Viagem.mov', size=182_000_000,
             duration=94, video=dict(width=1920, height=1080, fps=30, codec='h264'),
             audio=[dict(index=1, codec='aac', channels=2, language='por')], destination='C:/Videos/Grabby')
BRIDGE = """
window.testState = {status:'idle', engine:'2026.12.12', engine_age:0, missing:[], log:'', queue:[], results:[]};
window.mediaState = {status:'idle', input:null};
window.pywebview = {api: {
  bootstrap: async () => ({config: window.testConfig, warning: ''}),
  snapshot: async () => structuredClone(window.testState),
  media_snapshot: async () => structuredClone(window.mediaState),
  preview_appearance: async () => ({}),
  list_history: async () => window.testHistory,
  media_choose: async () => (window.mediaState.input = window.testVideo),
}};
document.addEventListener('DOMContentLoaded', () => window.dispatchEvent(new Event('pywebviewready')));
"""
STYLE = """
@font-face{font-family:Manrope;src:url(%FONT%);font-weight:200 800}
*{box-sizing:border-box;margin:0}
body{font-family:Manrope;color:#fff;background:transparent}
.stage{position:relative;overflow:hidden;background:#128a5b}
.window{position:absolute;display:block;border-radius:18px;box-shadow:0 24px 60px #04331f8c}
h1{font-weight:800;letter-spacing:-.045em;line-height:1}
"""


def data_url(content, kind):
    return f'data:{kind};base64,' + base64.b64encode(content).decode()


def open_app(browser, mode='dark', height=790):
    page = browser.new_page(viewport=dict(width=1040, height=height), device_scale_factor=2)
    appearance = {**DEFAULTS['appearance'], 'mode': mode}
    if mode == 'light':
        appearance['background'] = '#f1f2f6'
    for name, value in dict(testConfig={**DEFAULTS, 'appearance': appearance}, testHistory=HISTORY, testVideo=VIDEO).items():
        page.add_init_script(f'window.{name}={json.dumps(value)};')
    page.add_init_script(BRIDGE)
    page.goto((ROOT / 'ui/index.html').as_uri())
    page.get_by_text('Motor pronto', exact=True).wait_for()
    page.wait_for_timeout(700)
    return page


def shot(target):
    return data_url(target.screenshot(animations='disabled'), 'image/png')


with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    style = STYLE.replace('%FONT%', data_url((ROOT / 'ui/manrope.woff2').read_bytes(), 'font/woff2'))
    logo = data_url((ROOT / 'brand/grabby.svg').read_bytes(), 'image/svg+xml')

    def compose(name, width, height, body, radius=24):
        page = browser.new_page(viewport=dict(width=width, height=height), device_scale_factor=2)
        page.set_content(f'<style>{style}.stage{{width:{width}px;height:{height}px;border-radius:{radius}px}}</style>'
                         f'<div class="stage">{body}</div>')
        page.wait_for_timeout(300)
        page.evaluate('document.fonts.ready')
        page.screenshot(path=str(DOCS / f'{name}.png'), omit_background=True)
        page.close()

    def framed(name, picture, width=1040, height=620, inner=900, top=56):
        compose(name, width, height, f'<img class="window" src="{picture}" style="width:{inner}px;left:{(width - inner) // 2}px;top:{top}px">')

    app = open_app(browser)
    home = shot(app)
    compose('capa', 1280, 600, f'''
      <img src="{logo}" width="84" style="position:absolute;left:64px;top:64px">
      <h1 style="position:absolute;left:62px;top:196px;font-size:76px">Cole o link.<br>Fique com<br>o vídeo.</h1>
      <p style="position:absolute;left:66px;top:462px;width:390px;font-size:22px;line-height:1.45;font-weight:500">
        Grabby baixa vídeos e músicas da internet direto para o seu Windows.</p>
      <img class="window" src="{home}" style="width:860px;left:540px;top:64px">''', 28)
    compose('botao-baixar', 340, 76, '''<div style="position:absolute;inset:0;display:flex;align-items:center;justify-content:center;
      gap:14px;background:#0b6bff;font-size:22px;font-weight:800;letter-spacing:-.02em">
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round"
      stroke-linejoin="round"><path d="M12 4v11M7 11l5 5 5-5M5 20h14"/></svg>Baixar para Windows</div>''', 18)

    # The three moments of a download, cropped from the app.
    app.get_by_role('textbox', name='Link do vídeo').fill('https://www.youtube.com/watch?v=lisboa')
    app.wait_for_timeout(500)
    link = shot(app.locator('.link-card'))
    options = shot(app.locator('#home .card').first)
    app.evaluate("""Object.assign(window.testState, {status:'running', stage:'Baixando mídia…', percent:64,
      downloaded:54000000, total:84000000, speed:8200000, eta:4, job:1, url:'https://youtu.be/lisboa'})""")
    app.locator('#progress-view').wait_for(state='visible')
    app.wait_for_timeout(900)
    progress = shot(app.locator('#progress-view'))
    for name, picture, place in (('passo-1', link, 'width:1080px;left:40px;top:116px;border-radius:30px'), ('passo-2', options, 'width:470px;left:65px;top:44px;border-radius:25px'),
                                 ('passo-3', progress, 'width:520px;left:40px;top:86px;border-radius:27px')):
        compose(name, 600, 400, f'<img class="window" src="{picture}" style="{place}">', 28)
    app.close()

    app = open_app(browser)
    app.locator('.nav[data-page="tools"]').click()
    app.locator('#media-choose').click()
    app.locator('[data-media-mode="compress"]').click()
    app.wait_for_timeout(900)
    framed('ferramentas', shot(app))
    app.evaluate('u => Object.assign(window.testState, {app_update: u})', UPDATE)
    app.locator('.nav[data-page="settings"]').click()
    app.locator('[data-tab="updates"]').click()
    app.get_by_text('Nova versão disponível: 1.1.0').wait_for()
    app.evaluate("document.querySelectorAll('.toast,#toast,#notice').forEach(e => e.style.display = 'none')")
    framed('atualizacoes', shot(app))
    app.close()

    light = open_app(browser, 'light')
    bright = shot(light)
    compose('temas', 1040, 620, f'''<img class="window" src="{home}" style="width:760px;left:48px;top:56px">
      <img class="window" src="{bright}" style="width:760px;left:420px;top:150px">''')
    browser.close()
print('Imagens em', DOCS)
