'use strict';
(()=>{
 const strip=$('platform-strip');
 strip.append(el('span','Funciona com','s platforms-label'));
 for(const brand of PLATFORMS.filter(p=>p.featured)){
  const item=el('span','','platform-chip');item.dataset.platform=brand.name;item.title=brand.name;item.append(platformBadge(brand.name),el('span',brand.name,'platform-name'));strip.append(item);
 }
 const more=button('',()=>togglePlatforms(),'platform-more');
 more.id='other-platforms';more.title='Outras redes';more.setAttribute('aria-label','Outras redes');
 more.setAttribute('aria-expanded','false');more.setAttribute('aria-controls','platform-popover');
 const dots=document.createElementNS('http://www.w3.org/2000/svg','svg');
 dots.setAttribute('viewBox','0 0 24 24');dots.setAttribute('aria-hidden','true');
 for(const x of [5,12,19]){const circle=document.createElementNS(dots.namespaceURI,'circle');circle.setAttribute('cx',x);circle.setAttribute('cy','12');circle.setAttribute('r','1.7');dots.append(circle);}
 more.append(dots);strip.append(more);
 const panel=el('section','','floating-panel platform-popover');panel.id='platform-popover';panel.hidden=true;
 panel.setAttribute('aria-label','Outras redes disponíveis');
 panel.append(el('strong','Outras redes','popover-heading'));
 const list=el('ul','','platform-catalog');
 for(const brand of PLATFORMS.filter(p=>!p.featured)){
  const item=el('li');item.dataset.platform=brand.name;item.append(platformBadge(brand.name),el('span',brand.name));
  if(brand.note)item.title=brand.note;
  list.append(item);
 }
 panel.append(list,el('p','O acesso depende do link e da plataforma.','s popover-note'));
 document.body.append(panel);

 const context=el('div','','floating-panel clipboard-menu');context.id='clipboard-menu';context.hidden=true;
 context.setAttribute('role','menu');context.setAttribute('aria-label','Copiar e colar');
 let clipboardState=null,pendingSelection=null;
 const copy=button('Copiar',()=>clipboardAction('copy'),'clipboard-action');
 const paste=button('Colar',()=>clipboardAction('paste'),'clipboard-action');
 copy.id='context-copy';paste.id='context-paste';
 for(const [item,key] of [[copy,'Ctrl+C'],[paste,'Ctrl+V']]){item.setAttribute('role','menuitem');item.append(el('span',key,'shortcut'));context.append(item);}
 document.body.append(context);

 async function readClipboard(){
  if(typeof window.pywebview?.api?.paste==='function')return api('paste');
  return navigator.clipboard.readText();
 }
 async function writeClipboard(text){
  if(typeof window.pywebview?.api?.copy==='function')return api('copy',text);
  return navigator.clipboard.writeText(text);
 }
 function position(menu,x,y,anchor=false){
  menu.style.maxHeight=Math.max(80,innerHeight-16)+'px';menu.hidden=false;
  const rect=menu.getBoundingClientRect();
  const left=Math.max(8,Math.min(x,innerWidth-rect.width-8));
  let top=y;
  if(top+rect.height>innerHeight-8)top=anchor?more.getBoundingClientRect().top-rect.height-7:innerHeight-rect.height-8;
  menu.style.left=left+'px';menu.style.top=Math.max(8,top)+'px';
 }
 function closePlatforms(){panel.hidden=true;more.setAttribute('aria-expanded','false');}
 function closeContext(){context.hidden=true;}
 function close(){closePlatforms();closeContext();}
 function togglePlatforms(){
  const opening=panel.hidden;close();
  if(opening){const rect=more.getBoundingClientRect();position(panel,rect.right-330,rect.bottom+8,true);more.setAttribute('aria-expanded','true');}
 }
 function textTarget(node){
  const input=node instanceof Element?node.closest('input,textarea'):null;
  return input&&(input.tagName==='TEXTAREA'||['text','url','search','tel','email'].includes(input.type))?input:null;
 }
 function showContext(event){
  event.preventDefault();closePlatforms();
  const target=textTarget(event.target);
  const saved=pendingSelection?.target===target&&pendingSelection.value===target?.value?pendingSelection:null;pendingSelection=null;
  const start=saved?.start??target?.selectionStart??0,end=saved?.end??target?.selectionEnd??0;
  const text=target?target.value.slice(start,end):String(window.getSelection()||'');
  clipboardState={target,start,end,text};
  copy.disabled=!text;paste.disabled=!target||target.disabled||target.readOnly;
  position(context,event.clientX,event.clientY);
  const first=[copy,paste].find(b=>!b.disabled);if(first)first.focus({preventScroll:true});
 }
 async function clipboardAction(kind){
  const saved=clipboardState;closeContext();if(!saved)return;
  if(kind==='copy'){if(saved.text)await writeClipboard(saved.text);saved.target?.focus({preventScroll:true});return;}
  const target=saved.target;if(!target||!target.isConnected||target.disabled||target.readOnly)return;
  const text=await readClipboard();
  target.focus({preventScroll:true});
  if(target.selectionStart!==null){target.setSelectionRange(saved.start,saved.end);target.setRangeText(text,saved.start,saved.end,'end');}
  else target.value=text;
  target.dispatchEvent(new Event('input',{bubbles:true}));
  target.dispatchEvent(new Event('change',{bubbles:true}));
 }
 context.addEventListener('mousedown',e=>e.preventDefault());
 document.addEventListener('contextmenu',showContext);
 document.addEventListener('pointerdown',e=>{
  const target=textTarget(e.target);pendingSelection=e.button===2&&target&&target.selectionEnd>target.selectionStart?{target,start:target.selectionStart,end:target.selectionEnd,value:target.value}:null;
  if(!panel.contains(e.target)&&!more.contains(e.target))closePlatforms();
  if(!context.contains(e.target))closeContext();
 });
 document.addEventListener('keydown',e=>{
  if(e.key==='ContextMenu'||e.shiftKey&&e.key==='F10'){
   const target=document.activeElement,rect=target.getBoundingClientRect();
   showContext({preventDefault:()=>e.preventDefault(),target,clientX:rect.left+12,clientY:rect.bottom+4});return;
  }
  if(e.key==='Escape'&&(!context.hidden||!panel.hidden)){
   e.preventDefault();const target=!context.hidden?clipboardState?.target:more;close();target?.focus({preventScroll:true});return;
  }
  if(!context.hidden&&['ArrowDown','ArrowUp','Home','End'].includes(e.key)){
   e.preventDefault();const enabled=[copy,paste].filter(b=>!b.disabled);if(!enabled.length)return;
   let i=enabled.indexOf(document.activeElement);i=e.key==='Home'?0:e.key==='End'?enabled.length-1:(i+(e.key==='ArrowDown'?1:-1)+enabled.length)%enabled.length;enabled[i].focus();
  }
  if(e.key==='Tab')close();
 });
 document.querySelector('.workspace').addEventListener('scroll',close,{passive:true});
 window.addEventListener('resize',close);
 window.grabbyMenus={readClipboard,close};
 detect();
})();
