"""Optional browser QA (requires Playwright in the developer's Python). No network."""
from pathlib import Path
import sys
import json
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from grabby.core import DEFAULTS
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'output' / 'playwright'
OUT.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={'width': 1040, 'height': 820})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.add_init_script('window.testConfig=' + json.dumps(DEFAULTS) + ';')
    page.add_init_script("""
        window.savedConfig = null;
        window.cleared = 0;
        window.testState = {status:'idle',engine:'teste local',missing:[],log:''};
        window.pywebview = {api: {
          bootstrap: async()=>({config:window.testConfig,warning:''}),
          snapshot: async()=>window.testState,
          media_snapshot: async()=>({status:'idle',input:null}),
          preview_appearance: async()=>({glass:false,message:'Prévia de teste; efeito nativo não exercitado.'}),
          save_config: async config=>(window.savedConfig=structuredClone(config)),
          check_engine: async()=>{await new Promise(r=>setTimeout(r,300)); return window.checkResult;},
          update_engine: async()=>{window.testState.updating=true; return true;},
          check_app: async()=>{await new Promise(r=>setTimeout(r,300)); return window.testState.app_update=window.appResult;},
          download_update: async()=>{Object.assign(window.testState.app_update,{status:'downloading',percent:0}); return true;},
          cancel_update: async()=>{window.testState.app_update.status='update'; return true;},
          install_update: async()=>{window.testState.app_update.status='installing'; return true;},
          clear_history: async()=>{window.cleared++; return [];},
          list_history: async()=>window.cleared ? [] : [
            {id:'available',title:'Vídeo de teste.mp4',platform:'YouTube',url:'https://example.com/a',created:'2026-10-17T12:00:00Z',status:'success',options:{mode:'video'},available:true,exists:true,size:1234567,files:[]},
            {id:'missing',title:'Reel excluído.mp4',platform:'Instagram',url:'https://example.com/b',created:'2026-10-17T13:00:00Z',status:'success',options:{mode:'video'},available:false,exists:false,missing:true,size:0,files:[]}
          ]
        }};
        document.addEventListener('DOMContentLoaded',()=>window.dispatchEvent(new Event('pywebviewready')));
    """)
    page.goto((ROOT/'ui/index.html').as_uri())
    page.get_by_text('Motor pronto', exact=True).wait_for()
    assert page.locator('#resolution-options button[aria-pressed="true"]').inner_text()=='Melhor'
    assert page.locator('#format-options button[aria-pressed="true"]').inner_text()=='MP4'
    assert page.locator('#quality').input_value()=='high'
    page.locator('#audio').click()
    assert page.locator('#format-options button[aria-pressed="true"]').inner_text()=='Original'
    assert page.locator('#quality').is_disabled()
    page.get_by_role('button',name='MP3',exact=True).click()
    page.locator('#quality').select_option('small')
    page.locator('#video').click()
    assert page.locator('#quality').input_value()=='high'
    print(page.locator('main').aria_snapshot()[:450].encode('ascii', 'backslashreplace').decode())
    page.screenshot(animations='disabled',path=str(OUT/'home-dark.png'))
    page.get_by_role('textbox', name='Link do vídeo').fill('https://www.instagram.com/reels/test/')
    for percent in [15, 47, 82]:
        page.evaluate('''percent => Object.assign(window.testState, {
          status:'running', stage:'Baixando mídia…', percent, downloaded:percent*10000,
          total:1000000, speed:250000, eta:4
        })''', percent)
        page.wait_for_function('(p)=>document.getElementById("percent").textContent===p+"%"', arg=percent)
        assert page.locator('#bar').evaluate('(e)=>e.style.width') == f'{percent}%'
    page.screenshot(animations='disabled',path=str(OUT/'progress-instagram.png'))
    page.evaluate("Object.assign(window.testState,{status:'idle'})")
    page.locator('#progress-view').wait_for(state='hidden')
    page.get_by_role('button', name='Configurações', exact=True).click()
    page.get_by_role('button', name='Claro', exact=True).click()
    page.get_by_role('button', name='Salvar alterações', exact=True).click()
    assert page.evaluate('window.savedConfig.appearance.mode') == 'light'
    page.screenshot(animations='disabled',path=str(OUT/'themes-light.png'))
    assert page.locator('[data-tab]').count() == 4 and 'cookie' not in page.content().lower()
    page.locator('[data-tab="updates"]').click()
    box = page.locator('#engine-check')
    for result, expected in [({'status':'latest','version':'2026.12.12','latest':'2026.12.12'}, 'Já está atualizado'),
                             ({'status':'unknown','version':'2026.12.12','latest':''}, 'Não foi possível verificar'),
                             ({'status':'update','version':'2026.08.19','latest':'2026.12.12'}, 'Nova versão disponível: 2026.12.12')]:
        page.evaluate('r=>{window.checkResult=r;window.testState.engine=r.version;}', result)
        box.get_by_role('button', name='Verificar versão').click()
        assert box.get_by_role('button', name='Verificando…').is_disabled()
        box.get_by_text(expected).wait_for()
        assert result['version'] in box.inner_text()
        page.wait_for_timeout(800)  # survives the periodic refresh
        assert expected in box.inner_text()
        page.screenshot(animations='disabled',path=str(OUT/('engine-'+result['status']+'.png')))
    box.get_by_role('button', name='Atualizar para 2026.12.12').click()
    box.get_by_text('Atualizando…').wait_for()
    page.evaluate("Object.assign(window.testState,{updating:false,engine:'2026.12.12'})")
    box.get_by_text('Já está atualizado').wait_for()

    app = page.locator('#app-update')
    base = dict(version='1.0.0', latest='1.0.0', percent=0, downloaded=0, total=0, error='', manual=False)

    def check_app(**values):
        page.evaluate('r=>{window.appResult=r;}', {**base, **values})
        app.get_by_role('button', name='Verificar versão').click()
        assert app.get_by_role('button', name='Verificando…').is_disabled()

    check_app(status='latest')
    app.get_by_text('Já está atualizado').wait_for()
    assert page.locator('#settings-badge').is_hidden()
    page.screenshot(animations='disabled',path=str(OUT/'app-latest.png'))
    check_app(status='unknown')
    app.get_by_text('Não foi possível verificar').wait_for()
    check_app(status='update', latest='1.1.0')
    app.get_by_text('Nova versão disponível: 1.1.0').wait_for()
    page.locator('#settings-badge').wait_for(state='visible')
    page.screenshot(animations='disabled',path=str(OUT/'app-update.png'))
    app.get_by_role('button', name='Atualizar para 1.1.0').click()
    page.evaluate("Object.assign(window.testState.app_update,{percent:42.5,downloaded:71000000,total:167000000})")
    app.get_by_text('42%').wait_for()
    assert app.get_by_role('progressbar').get_attribute('aria-valuenow') == '42'
    page.screenshot(animations='disabled',path=str(OUT/'app-downloading.png'))
    app.get_by_role('button', name='Cancelar').click()
    app.get_by_role('button', name='Atualizar para 1.1.0').click()
    page.evaluate("Object.assign(window.testState.app_update,{status:'ready',percent:100})")
    app.get_by_role('button', name='Reiniciar e instalar').click()
    app.get_by_text('Instalando…').wait_for()
    page.get_by_role('button', name='Histórico', exact=False).first.click()
    page.get_by_label('Filtrar histórico').select_option('missing')
    assert page.locator('#history-list .history-row').count() == 1
    assert page.locator('#history-list').get_by_label('Abrir pasta').is_disabled()
    assert page.locator('#history-list').get_by_label('Baixar novamente').is_enabled()
    page.screenshot(animations='disabled',path=str(OUT/'history-light.png'))
    assert page.locator('#refresh-history').count() == 0
    page.locator('#clear-history').click()
    page.locator('#cancel-clear').click()
    assert page.evaluate('window.cleared') == 0
    page.locator('#clear-history').click()
    page.screenshot(animations='disabled',path=str(OUT/'clear-history-light.png'))
    page.locator('#confirm-clear').click()
    page.wait_for_function('window.cleared === 1')
    page.wait_for_function("document.getElementById('history-count').textContent === '0'")
    assert page.locator('#clear-history').is_disabled()
    page.set_viewport_size({'width':420,'height':440})
    page.get_by_role('button', name='Baixar', exact=True).first.click()
    assert page.locator('.workspace').evaluate('(e)=>e.scrollHeight>e.clientHeight')
    assert page.locator('.workspace').evaluate('(e)=>e.scrollWidth<=e.clientWidth')
    page.locator('.workspace').evaluate('(e)=>e.scrollTop=e.scrollHeight')
    page.get_by_role('button',name='Alterar',exact=True).wait_for(state='visible')
    page.screenshot(animations='disabled',path=str(OUT/'narrow-light.png'))
    assert not errors, errors
    print('UI OK: navigation, saved light theme, missing files, actions, 420x440 scroll without horizontal overflow.')
    browser.close()
