'use strict';
window.grabbyTools = (() => {
  const get = id => document.getElementById('media-' + id);
  const labels = {convert:'Converter vídeo',audio:'Extrair áudio',compress:'Reduzir tamanho',image_convert:'Converter imagem',image_compress:'Reduzir tamanho',image_enhance:'Melhorar imagem'};
  const done = {convert:'Conversão concluída',audio:'Extração de áudio concluída',compress:'Redução de tamanho concluída',image_convert:'Conversão de imagem concluída',image_compress:'Redução de imagem concluída',image_enhance:'Melhoria de imagem concluída'};
  let input=null,mode=null,running=false,loading=false,connected=false,polling=false,dropReady=false,last={},historyId='',handledJob=null;
  const sizes=n=>(n/1048576).toLocaleString('pt-BR',{maximumFractionDigits:1})+' MB';
  const duration=n=>[Math.floor(n/3600),Math.floor(n/60)%60,Math.round(n)%60].map(v=>String(v).padStart(2,'0')).join(':');
  const isImage=()=>input?.kind==='image';
  const canonical=s=>({jpeg:'jpg',tif:'tiff',m4v:'mp4',wave:'wav'}[s]||s);
  const sourceFormat=()=>canonical(input?.source_format||input?.name.split('.').pop().toLowerCase()||'');
  const call=(name,...args)=>{
    if(!window.pywebview)throw new Error('Abra o Grabby.exe para usar arquivos locais.');
    return window.pywebview.api['media_'+name](...args);
  };
  function message(text,bad=false){get('feedback').hidden=!text;get('feedback').textContent=text;get('feedback').classList.toggle('is-error',bad);}
  function controls(){
    const locked=running||loading;
    get('choose').disabled=locked;get('folder').disabled=locked||!input;
    get('fields').disabled=locked;
    get('run').disabled=locked||!input||!mode;
    get('drop').classList.toggle('is-busy',locked);
    get('drop').setAttribute('aria-busy',String(locked));
    document.querySelectorAll('[data-media-mode]').forEach(b=>b.disabled=locked);
  }
  function setLoading(value){loading=value;get('drop').classList.remove('drag-over');if(value)message('Analisando arquivo…');controls();}
  function fail(e){loading=false;get('drop').classList.remove('drag-over');message(e?.message||String(e),true);controls();}
  const action=fn=>async(...args)=>{try{await fn(...args);}catch(e){fail(e);}};
  function accept(info){
    if(!info){setLoading(false);message('');return;}
    input=info;mode=null;loading=false;running=false;last={};historyId='';
    get('file').hidden=false;get('name').textContent=info.name;get('name').title=info.path;
    get('drop').classList.remove('has-file','drag-over','is-busy');
    get('drop').querySelector('h2').textContent='Solte seu próximo arquivo aqui';
    get('meta').textContent=isImage()?`${info.image.width} × ${info.image.height} · ${sizes(info.size)} · ${sourceFormat().toUpperCase()}`:`${duration(info.duration)} · ${sizes(info.size)} · ${info.video?info.video.width+' × '+info.video.height:'Somente áudio'} · ${sourceFormat().toUpperCase()}`;
    get('preview').hidden=!isImage();get('file-icon').hidden=isImage();
    if(isImage())get('preview').src=info.image.preview;
    get('destination').value=info.destination;get('destination').title=info.destination;
    get('track').replaceChildren(...info.audio.map((s,i)=>new Option(`Faixa ${i+1} · ${s.codec.toUpperCase()} · ${s.channels} canais`,s.index)));
    if(!info.audio.length)get('track').add(new Option('Sem áudio','-1'));
    get('start').value='';get('end').value='';
    get('job').hidden=true;get('settings').hidden=true;get('modes').hidden=false;
    const modes=isImage()?['image_convert','image_compress','image_enhance']:info.video?['convert','audio','compress']:['audio'];
    const hints={convert:'Escolha um novo formato.',audio:info.video?'Salve só a faixa de som.':'Converta para outro formato de áudio.',compress:'Ajuste qualidade e resolução.',image_convert:'JPG, PNG, WebP e outros.',image_compress:'Ajuste tamanho e qualidade.',image_enhance:'Nitidez, contraste e menos ruído.'};
    document.querySelectorAll('[data-media-mode]').forEach((b,i)=>{
      const value=modes[i];b.hidden=!value;b.dataset.mediaMode=value||'';b.classList.remove('on');b.setAttribute('aria-pressed','false');
      if(value){b.querySelector('strong').textContent=labels[value];b.querySelector('.s').textContent=hints[value];
        b.querySelector('use').setAttribute('href','#i-'+({convert:'video',audio:'audio',compress:'sliders',image_convert:'image',image_compress:'sliders',image_enhance:'palette'}[value]));
        if(value==='audio'&&!info.audio.length)b.hidden=true;}
    });
    message('Escolha abaixo o que deseja fazer com este arquivo.');controls();
    if(!document.getElementById('tools').hidden)get('modes').scrollIntoView({block:'nearest'});
  }
  function selectMode(value){
    if(!input||running||loading||!value)return;
    mode=value;
    const image=isImage(),audio=mode==='audio';
    document.querySelectorAll('[data-media-mode]').forEach(b=>{const on=b.dataset.mediaMode===mode;b.classList.toggle('on',on);b.setAttribute('aria-pressed',String(on));});
    let formats=image?['jpg','png','webp','tiff','bmp']:audio?['mp3','m4a','wav','flac','opus']:['mp4','mkv','webm','mov'];
    if(['convert','audio','image_convert'].includes(mode))formats=formats.filter(f=>f!==sourceFormat());
    get('format').replaceChildren(...formats.map(f=>new Option(f.toUpperCase(),f)));
    if(image){const preferred=mode==='image_compress'?'webp':mode==='image_enhance'?'png':formats[0];get('format').value=preferred;}
    get('quality-field').hidden=image||audio;get('bitrate-field').hidden=image;
    get('video-options').hidden=image||audio;get('advanced').hidden=image;get('image-options').hidden=!image;
    get('enhance-options').hidden=mode!=='image_enhance';
    get('quality').value=mode==='compress'?'28':'20';get('resolution').value=mode==='compress'?'720':'original';
    get('codec').value='h264';get('bitrate').value='320';
    get('image-quality').value=mode==='image_compress'?'75':'95';get('image-max').value=mode==='image_compress'?'1920':'0';
    get('settings-title').textContent=labels[mode];get('run').lastElementChild.textContent=labels[mode];
    get('hint').textContent={convert:'Gera uma nova cópia em outro formato.',audio:'Extrai ou converte o som para o formato escolhido.',compress:'A redução depende do original. Ajuste a qualidade e a resolução em Mais opções.',image_convert:'Escolha um formato diferente do original.',image_compress:'Reduz dimensões e ajusta a compressão. O tamanho final depende da imagem.',image_enhance:'Ajustes locais para melhorar a aparência. Não recupera detalhes que não existem na imagem.'}[mode];
    get('settings').hidden=false;
    get('settings').classList.remove('settings-reveal');void get('settings').offsetWidth;get('settings').classList.add('settings-reveal');
    updateOptions();controls();message('');get('settings').scrollIntoView({block:'nearest',behavior:'smooth'});
  }
  function updateOptions(){
    if(!mode)return;
    const ext=get('format').value;
    if(isImage()){
      get('image-quality').disabled=!['jpg','webp'].includes(ext);
      get('image-note').textContent=['jpg','bmp'].includes(ext)?'Áreas transparentes ficarão brancas neste formato.':['png','tiff'].includes(ext)?'Compressão sem perdas. Para reduzir mais, diminua as dimensões.':'WebP preserva transparência. Qualidade 100 usa compressão sem perdas.';
      get('output-summary').textContent=sourceFormat().toUpperCase()+' → '+ext.toUpperCase();return;
    }
    for(const o of get('codec').options)o.disabled=ext==='webm'?o.value!=='vp9':ext!=='mkv'&&o.value==='vp9';
    if(ext==='webm')get('codec').value='vp9';else if(get('codec').selectedOptions[0]?.disabled)get('codec').value='h264';
    get('codec').disabled=ext==='webm';const mute=mode!=='audio'&&get('mute').checked;
    get('track').disabled=!input.audio.length||mute;get('normalize').disabled=!input.audio.length||mute;
    get('bitrate').disabled=['wav','flac'].includes(ext)||mute||!input.audio.length;
    get('output-summary').textContent=sourceFormat().toUpperCase()+' → '+ext.toUpperCase();
  }
  function options(){return {mode,format:get('format').value,crf:Number(get('quality').value),bitrate:get('bitrate').value,
    start:get('start').value.trim(),end:get('end').value.trim(),resolution:get('resolution').value,fps:get('fps').value,
    codec:get('codec').value,preset:get('preset').value,rotation:get('rotation').value,track:Number(get('track').value),
    mute:get('mute').checked,normalize:get('normalize').checked,image_quality:Number(get('image-quality').value),
    image_max:Number(get('image-max').value),strength:get('strength').value,sharpen:get('sharpen').checked,
    contrast:get('contrast').checked,denoise:get('denoise').checked};}
  function render(state){
    const prior=last.status,completed=['success','error','cancelled'].includes(state.status)&&state.job!=null&&state.job!==handledJob;
    last=state;running=state.status==='running';controls();
    get('job').hidden=state.status==='idle';get('nav-status').hidden=!running;get('nav-status').textContent=Math.floor(state.percent||0)+'%';
    if(state.status==='idle')return;
    const success=state.status==='success',failed=state.status==='error';
    get('stage').textContent=success?(done[state.operation||mode]||'Operação concluída'):failed?'Não foi possível processar':running?'Processando arquivo…':'Processamento cancelado';
    get('percent').textContent=Math.floor(state.percent||0)+'%';get('percent').hidden=!running;
    get('bar').style.width=(state.percent||0)+'%';get('progress').setAttribute('aria-valuenow',state.percent||0);get('progress').hidden=!running;
    get('cancel').hidden=!running;get('next').hidden=running;get('open').hidden=get('open-folder').hidden=!success;
    get('open').textContent=state.operation?.startsWith('image_')?'Abrir imagem':/\.(mp3|m4a|wav|flac|opus)$/i.test(state.output||'')?'Abrir áudio':'Abrir vídeo';
    get('log').textContent=state.log||'Nenhum detalhe adicional.';
    if(running)get('job-meta').textContent=state.eta==null?'Preparando…':'Restante: '+duration(state.eta);
    else if(success){const diff=state.original_size?(1-state.size/state.original_size)*100:0;get('job-meta').textContent=`${(state.source_format||sourceFormat()).toUpperCase()} → ${(state.target_format||'').toUpperCase()} · ${sizes(state.original_size)} → ${sizes(state.size)} · ${Math.abs(diff).toFixed(1)}% ${diff>=0?'menor':'maior'}`;}
    else get('job-meta').textContent=failed?state.error:'O original foi preservado. Envie outro arquivo quando quiser.';
    if(prior!=='running'&&running&&!document.getElementById('tools').hidden)get('job').scrollIntoView({block:'nearest'});
    if(completed){
      handledJob=state.job;get('settings').hidden=true;mode=null;
      document.querySelectorAll('[data-media-mode]').forEach(b=>{b.classList.remove('on');b.setAttribute('aria-pressed','false');});
      get('drop').classList.remove('is-busy','drag-over','has-file');
      get('drop').querySelector('h2').textContent='Solte seu próximo arquivo aqui';
      if(failed)get('log-details').open=true;
      else if(success)toast(get('stage').textContent+'.');
      if(!document.getElementById('tools').hidden)get('drop').scrollIntoView({block:'start',behavior:'smooth'});
      controls();
    }
    if(state.history_id&&state.history_id!==historyId){historyId=state.history_id;loadHistory().catch(error);}
  }
  async function poll(){if(!connected||polling)return;polling=true;try{const state=await call('snapshot');if(!loading&&state.input&&state.input.id!==input?.id)accept(state.input);render(state);}catch(e){fail(e);}finally{polling=false;}}
  get('choose').onclick=action(async()=>{setLoading(true);accept(await call('choose'));});
  get('folder').onclick=action(async()=>{const folder=await window.pywebview.api.choose_folder();if(folder){get('destination').value=folder;get('destination').title=folder;}});
  get('run').onclick=action(async()=>{if(!input||!mode||running||loading)return;running=true;controls();message('');get('log-details').open=false;try{await call('start',input.id,options(),get('destination').value);await poll();}catch(e){running=false;controls();throw e;}});
  get('cancel').onclick=action(async()=>{await call('cancel');await poll();});
  get('open').onclick=action(()=>call('open',false));get('open-folder').onclick=action(()=>call('open',true));
  get('next').onclick=()=>get('drop').scrollIntoView({block:'start',behavior:'smooth'});
  document.querySelectorAll('[data-media-mode]').forEach(b=>b.onclick=()=>selectMode(b.dataset.mediaMode));
  ['format','codec','mute'].forEach(id=>get(id).onchange=updateOptions);
  document.addEventListener('dragover',e=>{
    e.preventDefault();
    if(!document.getElementById('tools').hidden&&!running&&!loading){e.dataTransfer.dropEffect='copy';get('drop').classList.add('drag-over');}
  });
  document.addEventListener('dragleave',e=>{if(!e.relatedTarget)get('drop').classList.remove('drag-over');});
  document.addEventListener('drop',e=>{
    e.preventDefault();get('drop').classList.remove('drag-over');
    if(document.getElementById('tools').hidden)return;
    if(running||loading){message('Aguarde a operação atual terminar.',true);return;}
    const files=Array.from(e.dataTransfer?.files||[]);
    if(files.length!==1){fail('Arraste um arquivo por vez.');return;}
    if(!dropReady||!window.chrome?.webview?.postMessageWithAdditionalObjects){fail('Arraste indisponível neste ambiente. Abra o Grabby.exe atualizado ou use Selecionar arquivo.');return;}
    setLoading(true);
    try{window.chrome.webview.postMessageWithAdditionalObjects('GrabbyLocalFiles',files);}catch(e){fail(e);}
  });
  window.addEventListener('pywebviewready',()=>{connected=true;poll();setInterval(poll,650);});
  controls();
  return {accept,fail,loading:setLoading,setDropReady:value=>{dropReady=value;}};
})();
