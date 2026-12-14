"""Offline browser QA. Real native WebView2 bridge is checked separately."""
from pathlib import Path
import json
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from grabby.core import DEFAULTS
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT/'output/playwright'
OUT.mkdir(parents=True, exist_ok=True)

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={'width':1040,'height':820})
    errors = []
    page.on('pageerror', lambda e: errors.append(str(e)))
    page.add_init_script('window.testConfig='+json.dumps(DEFAULTS)+';')
    page.add_init_script('''
      window.mediaInfo={id:'one',kind:'video',source_format:'mp4',path:'C:/Videos/Viagem.mp4',name:'Viagem pelo litoral.mp4',size:80000000,
        duration:120,video:{width:1920,height:1080,codec:'h264'},audio:[{index:1,codec:'aac',channels:2,language:'por'}],destination:'C:/Videos/Grabby'};
      window.mediaState={status:'idle',input:null,percent:0};
      window.calls=[];window.drops=[];window.records=[
        {id:'download',kind:'download',operation:'download',title:'Download.mp4',platform:'YouTube',created:'2026-10-24T12:00:00Z',status:'success',url:'https://example.com/video',options:{mode:'video'},available:true,exists:true,size:1000,files:[]},
        {id:'tool',kind:'tool',operation:'image_convert',source_format:'png',target_format:'jpg',title:'Foto.jpg',created:'2026-10-24T12:00:00Z',status:'success',url:'',options:{mode:'image_convert'},available:true,exists:true,size:1000,files:[]}
      ];
      window.pywebview={api:{
        bootstrap:async()=>({config:window.testConfig,warning:''}),
        snapshot:async()=>({status:'idle',engine:'teste',log:''}),
        media_snapshot:async()=>structuredClone(window.mediaState),
        media_choose:async()=>{window.mediaState={status:'idle',input:window.mediaInfo};return window.mediaInfo;},
        media_start:async(id,options,destination)=>{window.job={id,options,destination};Object.assign(window.mediaState,{status:'running',job:(window.mediaState.job||0)+1,operation:options.mode,source_format:window.mediaState.input.source_format,target_format:options.format,percent:12,speed:'2.1x',eta:42});},
        media_cancel:async()=>{window.mediaState.status='cancelled'},
        media_open:async folder=>window.calls.push(folder),
        choose_folder:async()=> 'C:/Exports',list_history:async()=>window.records,
        save_config:async c=>c,preview_appearance:async()=>({glass:false,message:'Teste'})
      }};
      window.chrome=window.chrome||{};
      window.chrome.webview={postMessageWithAdditionalObjects:(marker,files)=>{
        window.drops.push({marker,names:files.map(f=>f.name)});
        window.mediaState={status:'idle',input:window.nextDrop};
        setTimeout(()=>window.grabbyTools.accept(window.nextDrop),20);
      }};
      document.addEventListener('DOMContentLoaded',()=>{window.dispatchEvent(new Event('pywebviewready'));window.grabbyTools.setDropReady(true)});
    ''')
    page.goto((ROOT/'ui/index.html').as_uri())
    page.get_by_role('button',name='Ferramentas',exact=True).click()
    assert page.locator('#media-settings').is_hidden()
    assert page.locator('#media-modes').is_hidden()
    page.screenshot(animations='disabled',path=str(OUT/'tools-empty-dark.png'))
    page.locator('#media-choose').click()
    page.locator('#media-file').wait_for(state='visible')
    assert page.locator('#media-settings').is_hidden()
    assert page.locator('[data-media-mode][aria-pressed="true"]').count()==0
    page.locator('[data-media-mode="convert"]').click()
    assert 'mp4' not in page.locator('#media-format option').evaluate_all('(xs)=>xs.map(x=>x.value)')
    assert page.locator('#media-settings').evaluate('(e)=>getComputedStyle(e).animationName')=='settings-in'
    page.locator('[data-media-mode="compress"]').click()
    assert page.locator('#media-quality').input_value()=='28'
    assert page.locator('#media-resolution').input_value()=='720'
    page.locator('.media-advanced summary').click()
    page.locator('#media-format').select_option('webm')
    assert page.locator('#media-codec').input_value()=='vp9'
    assert page.locator('#media-codec').is_disabled()
    page.locator('#media-format').select_option('mp4')
    page.locator('#media-start').fill('00:00:10')
    page.locator('#media-end').fill('00:01:20')
    page.locator('#media-folder').click()
    page.locator('#media-run').click()
    page.locator('#media-job').wait_for(state='visible',timeout=5000)
    assert page.evaluate('window.job.options.start')=='00:00:10'
    assert page.locator('#media-choose').is_disabled()
    assert page.locator('#media-format').is_disabled()
    page.evaluate("Object.assign(window.mediaState,{percent:64,speed:'2.1x',eta:20})")
    page.wait_for_function("document.getElementById('media-percent').textContent==='64%'")
    page.screenshot(animations='disabled',path=str(OUT/'tools-working-dark.png'))
    page.evaluate("Object.assign(window.mediaState,{status:'success',percent:100,size:30000000,original_size:80000000,output:'C:/Exports/Viagem.mp4',history_id:'video-result'})")
    page.locator('#media-open').wait_for(state='visible')
    page.locator('#media-open').click()
    page.locator('#media-open-folder').click()
    assert page.evaluate('window.calls')==[False,True]
    assert page.locator('#media-settings').is_hidden()
    assert not page.locator('#media-drop').evaluate('(e)=>e.classList.contains("has-file")')

    # Real DOM drop events after completion, using the exact desktop message path.
    def drop_image(key):
        page.evaluate('''key=>{
          window.nextDrop={id:key,kind:'image',source_format:'png',path:'C:/Fotos/Foto.png',name:'Foto.png',size:1000000,duration:0,video:null,audio:[],destination:'C:/Fotos/Grabby',image:{width:1200,height:800,alpha:true,preview:'data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80"><rect width="120" height="80" fill="skyblue"/></svg>'}};
          const dt=new DataTransfer();dt.items.add(new File(['fixture'],'Foto.png',{type:'image/png'}));
          document.getElementById('media-drop').dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}));
        }''', key)
        page.wait_for_function('document.getElementById("media-name").textContent==="Foto.png" && document.getElementById("media-drop").getAttribute("aria-busy")==="false"')

    drop_image('image-one')
    assert page.locator('#media-settings').is_hidden()
    assert page.locator('[data-media-mode][aria-pressed="true"]').count()==0
    assert page.locator('[data-media-mode="image_enhance"]').is_visible()
    page.screenshot(animations='disabled',path=str(OUT/'tools-image-actions.png'))
    page.locator('[data-media-mode="image_convert"]').click()
    assert 'png' not in page.locator('#media-format option').evaluate_all('(xs)=>xs.map(x=>x.value)')
    page.locator('[data-media-mode="image_enhance"]').click()
    assert page.locator('#media-enhance-options').is_visible()
    assert page.locator('#media-advanced').is_hidden()
    assert page.locator('#media-image-quality').is_disabled()
    page.locator('#media-run').scroll_into_view_if_needed()
    page.screenshot(animations='disabled',path=str(OUT/'tools-image-enhance-dark.png'))
    page.locator('#media-run').click()
    page.evaluate("Object.assign(window.mediaState,{status:'success',percent:100,size:800000,original_size:1000000,output:'C:/Fotos/Grabby/Foto.png',history_id:'image-result'})")
    page.wait_for_function("document.getElementById('media-stage').textContent==='Melhoria de imagem concluída'")
    assert page.locator('#media-open').inner_text()=='Abrir imagem'
    drop_image('image-two')
    assert page.evaluate('window.drops.length')==2
    assert page.evaluate('window.drops.every(d=>d.marker==="GrabbyLocalFiles"&&d.names[0]==="Foto.png")')
    assert page.locator('#media-settings').is_hidden()
    page.locator('[data-page="settings"]').click()
    assert page.locator('[data-tab="presets"]').count()==0
    page.get_by_role('button',name='Claro',exact=True).click()
    page.locator('[data-page="tools"]').click()
    page.set_viewport_size({'width':420,'height':440})
    page.locator('[data-media-mode="image_compress"]').click()
    page.locator('#media-run').scroll_into_view_if_needed()
    assert page.locator('.workspace').evaluate('(e)=>e.scrollWidth<=e.clientWidth')
    page.screenshot(animations='disabled',path=str(OUT/'tools-image-narrow-light.png'))
    page.locator('#media-run').click()
    page.locator('#media-cancel').click()
    page.wait_for_function("document.getElementById('media-stage').textContent==='Processamento cancelado'")
    page.locator('.nav[data-page="history"]').click()
    assert page.locator('#history-list .download-tag').count()==0  # downloads are identified by the platform mark
    assert page.locator('#history-list .tool-tag').count()==1
    assert 'PNG → JPG' in page.locator('#history-list').inner_text()
    page.locator('#history-filter').select_option('tools')
    assert page.locator('#history-list .history-row').count()==1
    page.screenshot(animations='disabled',path=str(OUT/'tools-history-light.png'))
    assert not errors,errors
    print('Tools UI OK: file -> action -> animated settings; same-format exclusion; completion; repeated drops; image/video options; history tags; light/dark and 420x440 layout.')
    browser.close()
