'use strict';

const $ = id => document.getElementById(id);

const appearanceDefaults = {
  mode: 'dark', background: '#03010e', accent: '#0B6BFF',
  compact: false, motion: true, scale: 100, always_on_top: false,
};
const optionDefaults = {
  mode: 'video', resolution: 'best', quality: 'high', format: 'mp4', watermark: false, separate: false,
  subtitles: false, metadata: false, playlist: false, audio_lang: '',
};
// Toggles on the download card; subtitles/metadata are remembered between sessions.
const TOGGLES = ['watermark', 'separate', 'playlist', 'subtitles', 'metadata'];
const REMEMBERED = ['subtitles', 'metadata'];
const ENGINE_STALE_DAYS = 60;

let config = {
  destination: 'downloads', filename: '%(title).150B [%(id)s].%(ext)s', subfolders: false,
  auto_update: false, notify_updates: true, appearance: {...appearanceDefaults},
};
let current = {...optionDefaults};
let state = {};
let version = '';
let history = [];
let page = 'home';
let tab = 'themes';
let ready = false;
let busy = false;
let polling = false;
let deleteId = null;
let toastTimer;
let themeTimer;
let historyClock = 0;
let lastJob = 0;          // last finished queue job already shown to the user
let noticeJob = null;     // job opened by the "download concluído" notification
let failed = null;        // last failed result, for "Tentar de novo"
let queueKey = '';
let staleWarned = false;
let engineCheck = null;   // last answer of "Verificar versão"
let engineCheckKey = '';
let appUpdateKey = '';
let updateNotified = '';  // version already announced in this session
let tracks = [];          // audio languages of the link in the field (original first)
let tracksUrl = '';       // link those tracks belong to
let probeTimer;
let probeSeq = 0;
// Sites that may carry several audio languages; social clips are not probed (avoids extra requests).
const PROBE_PLATFORMS = ['YouTube', 'Vimeo', 'Dailymotion', 'TED', 'Bilibili', 'Rumble', 'Twitch', 'Kick', 'PeerTube', ''];

const api = async (name, ...args) => {
  if (!window.pywebview) throw new Error('Abra o Grabby.exe para usar os recursos locais.');
  return window.pywebview.api[name](...args);
};

// ---------- DOM helpers ----------

function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.classList.add('i');
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS(svg.namespaceURI, 'use');
  use.setAttribute('href', '#i-' + name);
  svg.append(use);
  return svg;
}

function el(tag, text = '', cls = '') {
  const n = document.createElement(tag);
  n.textContent = text;
  if (cls) n.className = cls;
  return n;
}

function platformOf(url) {
  let host = '';
  try { host = new URL(url).hostname.toLowerCase(); } catch {}
  return PLATFORMS.find(p => p.domains.some(d => host === d || host.endsWith('.' + d)))?.name || '';
}

function platformBadge(name, large = false) {
  const brand = PLATFORMS.find(p => p.name === name);
  if (!brand) {
    const badge = el('span', '', 'ti cyan' + (large ? ' large' : ''));
    badge.append(icon('video'));
    return badge;
  }
  const badge = el('span', '', 'platform-icon ' + brand.slug + (large ? ' large' : ''));
  if (brand.path || brand.image) {
    badge.style.background = brand.color;
    badge.style.color = brand.foreground;
    if (brand.image) {
      const img = el('img');
      img.src = brand.image;
      img.alt = '';
      img.className = 'catalog-mark';
      badge.append(img);
    } else {
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      const path = document.createElementNS(svg.namespaceURI, 'path');
      svg.setAttribute('viewBox', '0 0 24 24');
      svg.setAttribute('class', 'brand-mark catalog-mark');
      svg.setAttribute('aria-hidden', 'true');
      path.setAttribute('d', brand.path);
      svg.append(path);
      badge.append(svg);
    }
  } else {
    const svg = icon('video');
    svg.setAttribute('class', 'brand-mark');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.firstElementChild.setAttribute('href', '#brand-' + brand.slug);
    badge.append(svg);
  }
  return badge;
}

function toast(message) {
  $('notice').textContent = message;
  $('notice').hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => $('notice').hidden = true, 7500);
}

function error(e) {
  const message = e?.message || String(e);
  toast(message);
  $('settings-status').textContent = message;
}

function action(fn) {
  return async (...args) => {
    try { return await fn(...args); } catch (e) { error(e); }
  };
}

function bind(id, fn) { $(id).addEventListener('click', action(fn)); }

function button(text, fn, cls = 'secondary', symbol) {
  const b = el('button', '', cls);
  if (symbol) b.append(icon(symbol));
  b.append(document.createTextNode(text));
  b.onclick = action(fn);
  return b;
}

function card(title, symbol = 'settings') {
  const c = el('section', '', 'glass card');
  const h = el('h2');
  const badge = el('span', '', 'ti ' + ({themes: 'purple', folder: 'cyan', engine: 'orange'}[symbol] || 'blue'));
  badge.append(icon(symbol));
  h.append(badge, document.createTextNode(title));
  c.append(h);
  return c;
}

function field(title, id, value, placeholder = '') {
  const l = el('label', '', 'form-field');
  const i = el('input');
  i.id = id;
  i.value = value;
  i.placeholder = placeholder;
  l.append(el('span', title), i);
  return l;
}

function check(title, id, value) {
  const l = el('label', '', 'check-field');
  const i = el('input');
  i.type = 'checkbox';
  i.id = id;
  i.checked = value;
  l.append(i, el('span', title));
  return l;
}

function range(title, id, value, min, max, unit) {
  const l = el('label', '', 'range-field');
  const row = el('span', '', 'range-label');
  const out = el('output', value + unit);
  const input = el('input');
  out.htmlFor = id;
  input.id = id;
  input.type = 'range';
  input.min = min;
  input.max = max;
  input.value = value;
  input.oninput = () => out.textContent = input.value + unit;
  row.append(el('span', title), out);
  l.append(row, input);
  return l;
}

function selected(id, value) { $(id).setAttribute('aria-checked', String(value)); }

const mb = n => (n / 1048576).toLocaleString('pt-BR', {maximumFractionDigits: 1}) + ' MB';

function empty(title, description, symbol = 'download') {
  const n = el('div', '', 'empty-state');
  n.append(icon(symbol), el('strong', title), el('p', description, 's'));
  return n;
}

// Every http(s) link in a pasted text; one per line, space or comma.
function extractUrls(text) {
  return [...new Set(String(text).split(/[\s,;]+/).filter(t => /^https?:\/\/\S+$/i.test(t)))];
}

const isActive = () => ['running', 'paused'].includes(state.status);

// ---------- Download options ----------

function renderOptions() {
  for (const m of ['video', 'audio']) {
    $(m).classList.toggle('on', current.mode === m);
    $(m).setAttribute('aria-pressed', String(current.mode === m));
  }
  const resolutions = [['best', 'Melhor'], ['2160', '4K'], ['1440', '1440p'], ['1080', '1080p'], ['720', '720p'], ['480', '480p']];
  $('resolution-options').replaceChildren(...resolutions.map(([v, t]) => {
    const b = button(t, () => { current.resolution = v; renderOptions(); }, v === current.resolution ? 'on' : '');
    b.disabled = current.mode === 'audio';
    b.setAttribute('aria-pressed', String(v === current.resolution));
    return b;
  }));
  const formats = current.mode === 'video' ? ['mp4', 'mkv', 'webm'] : ['best', 'mp3', 'm4a'];
  $('format-options').replaceChildren(...formats.map(v => {
    const b = button(v === 'best' ? 'Original' : v.toUpperCase(), () => {
      current.format = v;
      if (v === 'best') current.quality = 'high';
      renderOptions();
    }, v === current.format ? 'on' : '');
    b.setAttribute('aria-pressed', String(v === current.format));
    return b;
  }));
  $('quality').value = current.quality;
  $('quality').disabled = current.mode === 'audio' && current.format === 'best';
  $('quality').title = $('quality').disabled ? 'Original preserva a melhor faixa. Escolha MP3 ou M4A para reduzir a qualidade.' : '';
  for (const id of TOGGLES) selected(id, current[id]);
  $('separate').disabled = current.mode === 'audio';
  $('subtitles').disabled = current.mode === 'audio';
  $('subtitles-hint').textContent = current.mode === 'audio' ? 'Disponível somente para vídeo' : 'Português e inglês, quando disponíveis';
  $('metadata-hint').textContent = current.format === 'webm'
    ? 'WebM não aceita capa; salva só os metadados'
    : 'Título, artista, capítulos e miniatura';
  detect();
}

function options() {
  return {
    ...current,
    watermark: !$('watermark').disabled && current.watermark,
    separate: current.mode === 'video' && current.separate,
    subtitles: current.mode === 'video' && current.subtitles,
  };
}

// ---------- Audio track ----------

const languageNames = (() => {
  try { return new Intl.DisplayNames(['pt-BR'], {type: 'language'}); } catch { return null; }
})();

function languageName(code) {
  let name = code;
  try { name = languageNames?.of(code) || code; } catch {}
  return name.charAt(0).toLocaleUpperCase('pt-BR') + name.slice(1);
}

function renderTracks() {
  const row = $('audio-track-row');
  row.hidden = tracks.length < 2;
  if (row.hidden) return;
  const select = $('audio-track');
  const entries = tracks.map(t => [t.original ? '' : t.lang,
    languageName(t.lang) + (t.original ? ' (original)' : t.dubbed ? ' (dublado)' : '')]);
  // Without a marked original, '' keeps the platform's default track.
  if (!tracks.some(t => t.original)) entries.unshift(['', 'Padrão do vídeo']);
  select.replaceChildren(...entries.map(([value, label]) => {
    const o = el('option', label);
    o.value = value;
    return o;
  }));
  if (!entries.some(([value]) => value === current.audio_lang)) current.audio_lang = '';
  select.value = current.audio_lang;
  const chosen = tracks.find(t => t.lang === current.audio_lang);
  $('audio-track-hint').textContent = chosen?.dubbed
    ? 'Dublagem automática da plataforma; pode soar diferente do original.'
    : tracks.length + ' idiomas disponíveis neste vídeo.';
}

// Lists the audio languages of a single link; the selector only appears when there is a choice.
function scheduleProbe(urls) {
  const url = urls.length === 1 ? urls[0] : '';
  if (!ready || url === tracksUrl) return;
  tracksUrl = url;
  tracks = [];
  current.audio_lang = '';
  renderTracks();
  clearTimeout(probeTimer);
  const seq = ++probeSeq;
  if (!url || !PROBE_PLATFORMS.includes(platformOf(url))) return;
  probeTimer = setTimeout(async () => {
    try {
      const found = await api('audio_tracks', url);
      if (seq !== probeSeq) return;  // the link changed meanwhile
      tracks = Array.isArray(found) ? found : [];
      renderTracks();
    } catch {
      // Detection is a convenience: without it the original track is downloaded.
    }
  }, 600);
}

function detect() {
  const urls = extractUrls($('url').value);
  scheduleProbe(urls);
  const found = platformOf(urls[0] || $('url').value.trim());
  document.querySelectorAll('[data-platform]').forEach(n => n.classList.toggle('on', n.dataset.platform === found));
  // The field's own icon becomes the detected platform: the strongest cue that the link was understood.
  const preview = $('link-preview');
  if (preview.dataset.platform !== found) {
    preview.dataset.platform = found;
    preview.replaceChildren(found ? platformBadge(found) : icon('link'));
    preview.classList.toggle('found', !!found);
  }
  // The hint only appears when it says something the field doesn't.
  const hint = urls.length > 1 ? urls.length + ' links serão baixados em sequência.'
    : found === 'Instagram' || found === 'Facebook' ? 'Somente conteúdo público do ' + found + ' pode ser baixado.'
    : '';
  $('link-hint').textContent = hint;
  $('link-hint').hidden = !hint;
  $('watermark').disabled = found !== 'TikTok' || current.mode === 'audio';
  $('watermark-hint').textContent = found === 'TikTok' ? 'Melhor esforço, conforme a mídia disponível' : 'Quando a plataforma oferecer';
}

function updateDownloadButton() {
  $('download').disabled = busy || !!state.updating;
  $('download-label').textContent = isActive() ? 'Adicionar à fila' : 'Baixar';
}

// ---------- Settings ----------

function refreshConfig() {
  $('destination').textContent = config.destination;
  $('destination').title = config.destination;
}

function captureSettings() {
  if ($('folder-input')) {
    config.destination = $('folder-input').value;
    config.filename = $('filename-input').value;
    config.subfolders = $('subfolders').checked;
  }
  if ($('auto-update')) config.auto_update = $('auto-update').checked;
  if ($('notify-updates')) config.notify_updates = $('notify-updates').checked;
}

function navigate(next) {
  window.grabbyMenus?.close();
  captureSettings();
  page = next;
  for (const id of ['home', 'tools', 'history', 'settings']) $(id).hidden = id !== next;
  document.querySelectorAll('.nav').forEach(n => n.classList.toggle('on', n.dataset.page === next));
  if (next === 'settings') renderSettings();
  if (next === 'history') loadHistory().catch(error);
  refreshConfig();
}

async function chooseFolder() {
  const folder = await api('choose_folder');
  if (folder) {
    config.destination = folder;
    refreshConfig();
    if ($('folder-input')) $('folder-input').value = folder;
  }
}

function applyTheme() {
  const a = config.appearance;
  const r = document.documentElement;
  r.dataset.theme = a.mode;
  const rgb = h => [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16)).join(',');
  r.style.setProperty('--bg-rgb', rgb(a.background));
  r.style.setProperty('--accent', a.accent);
  r.style.setProperty('--accent-rgb', rgb(a.accent));
  r.style.setProperty('--font-scale', String(a.scale / 100));
  r.classList.toggle('compact', a.compact);
  r.classList.toggle('no-motion', !a.motion);
  clearTimeout(themeTimer);
  if (ready) {
    themeTimer = setTimeout(() => api('preview_appearance', {...a}).catch(error), 180);
  }
}

function colorPicker(title, key, colors) {
  const wrap = el('div');
  const row = el('div', '', 'color-row');
  wrap.append(el('span', title, 'field-label'));
  for (const color of colors) {
    const on = config.appearance[key].toLowerCase() === color.toLowerCase();
    const b = button('', () => { config.appearance[key] = color; applyTheme(); renderSettings(); }, 'swatch' + (on ? ' on' : ''));
    b.style.background = color;
    b.title = color;
    b.setAttribute('aria-label', title + ' ' + color);
    row.append(b);
  }
  const input = el('input');
  input.type = 'color';
  input.value = config.appearance[key];
  input.setAttribute('aria-label', title + ' personalizada');
  input.oninput = () => { config.appearance[key] = input.value; applyTheme(); };
  row.append(input);
  wrap.append(row);
  return wrap;
}

function engineStale() {
  return state.engine_age != null && state.engine_age > ENGINE_STALE_DAYS;
}

function renderFoldersTab(p) {
  const c = card('Pastas e nomes dos arquivos', 'folder');
  c.append(
    el('p', 'Caminhos relativos acompanham o app portátil.', 's'),
    field('Pasta padrão', 'folder-input', config.destination),
    button('Escolher pasta', chooseFolder, 'secondary', 'folder'),
    field('Nome do arquivo', 'filename-input', config.filename),
    el('p', 'Campos: %(title)s = título, %(id)s = identificador e %(ext)s = extensão. Itens de playlist recebem o número na frente.', 's'),
    check('Criar subpasta por plataforma', 'subfolders', config.subfolders),
  );
  p.append(c);
}

// Colored answer of a version check: green = up to date, yellow = needs attention.
function statusBox(tone, symbol, title, text) {
  const row = el('div', '', 'version-result ' + tone);
  const copy = el('div', '', 'grow');
  if (title) copy.append(el('strong', title));
  if (text) copy.append(el('p', text, 's'));
  row.append(icon(symbol), copy);
  return row;
}

function versionPanel(id) {
  const box = el('div', '', 'version-check');
  box.id = id;
  return box;
}

function fillVersionPanel(box, version, busyNow, ...content) {
  box.setAttribute('aria-busy', String(busyNow));
  box.replaceChildren(el('p', 'Versão instalada', 's'), el('strong', version, 'version-number'), ...content);
}

function verifyButton(checking, fn, disabled = checking) {
  const b = button(checking ? 'Verificando…' : 'Verificar versão', fn, 'secondary', 'retry');
  b.disabled = disabled;
  return b;
}

function versionActions(...buttons) {
  const actions = el('div', '', 'version-actions');
  actions.append(...buttons);
  return actions;
}

// ---------- App updates ----------

function progressView(update) {
  const wrap = el('div', '', 'version-progress');
  const track = el('div', '', 'progress-track');
  const bar = el('i');
  const unknown = update.percent == null;
  track.setAttribute('role', 'progressbar');
  track.setAttribute('aria-label', 'Download da nova versão');
  track.setAttribute('aria-valuemin', '0');
  track.setAttribute('aria-valuemax', '100');
  if (!unknown) track.setAttribute('aria-valuenow', Math.floor(update.percent));
  track.classList.toggle('indeterminate', unknown);
  bar.style.width = (unknown ? 30 : update.percent) + '%';
  track.append(bar);
  wrap.append(track, el('p', (unknown ? '' : Math.floor(update.percent) + '% · ') + mb(update.downloaded)
    + (update.total ? ' de ' + mb(update.total) : ''), 's'));
  return wrap;
}

function renderAppUpdate(force = false) {
  const update = state.app_update || {status: 'idle', version};
  const status = update.status;
  const pending = ['update', 'ready'].includes(status);
  $('settings-badge').hidden = !pending;
  if (pending && update.latest !== updateNotified) {
    updateNotified = update.latest;
    if (tab !== 'updates' || page !== 'settings') {
      toast(`Nova versão do Grabby disponível: ${update.latest}. Veja em Configurações → Atualizações.`);
    }
  }
  const box = $('app-update');
  const key = JSON.stringify(update);
  if (!box || (!force && key === appUpdateKey)) return;
  appUpdateKey = key;
  const [tone, symbol, title, text] = {
    idle: ['', 'download', '', 'Clique em Verificar versão para saber se há uma mais nova.'],
    checking: ['', 'retry', 'Verificando…', 'Consultando a versão mais recente.'],
    latest: ['ok', 'check', 'Já está atualizado', 'Você tem a versão mais recente do Grabby.'],
    update: ['warn', 'download', 'Nova versão disponível: ' + update.latest, update.manual
      ? 'Baixe o ZIP na página oficial e extraia por cima da pasta atual.'
      : 'Seus downloads, histórico e configurações serão mantidos.'],
    unknown: ['warn', 'alert', 'Não foi possível verificar', 'Confira sua conexão com a internet e tente novamente.'],
    downloading: ['', 'download', 'Baixando a versão ' + update.latest + '…', 'Você pode continuar usando o Grabby.'],
    ready: ['ok', 'check', 'Versão ' + update.latest + ' pronta para instalar', 'O Grabby será fechado e aberto novamente.'],
    installing: ['', 'retry', 'Instalando…', 'O Grabby vai reabrir em instantes.'],
    error: ['warn', 'alert', 'A atualização não foi baixada', update.error],
  }[status];
  const content = [statusBox(tone, symbol, title, text)];
  const run = name => async () => { await api(name); await poll(); };
  const news = () => button('Ver novidades', () => api('open_releases'), 'secondary', 'globe');
  if (status === 'downloading') {
    content.push(progressView(update), versionActions(button('Cancelar', run('cancel_update'), 'secondary', 'close')));
  } else if (status === 'ready') {
    content.push(versionActions(button('Reiniciar e instalar', run('install_update'), 'primary', 'retry')));
  } else if (status === 'update' && update.manual) {
    content.push(versionActions(button('Abrir página de download', () => api('open_releases'), 'primary', 'globe')));
  } else if (status === 'update') {
    content.push(versionActions(button('Atualizar para ' + update.latest, run('download_update'), 'primary', 'download'), news()));
  } else if (status === 'error') {
    content.push(versionActions(button('Tentar novamente', run('download_update'), 'primary', 'download'), news()));
  } else if (status !== 'installing') {
    content.push(versionActions(verifyButton(status === 'checking', checkApp)));
  }
  fillVersionPanel(box, update.version || version, ['checking', 'downloading', 'installing'].includes(status), ...content);
}

async function checkApp() {
  state.app_update = {...state.app_update, status: 'checking'};
  renderAppUpdate();
  state.app_update = await api('check_app');
  renderAppUpdate(true);
}

// ---------- Engine updates ----------

function renderEngineCheck(force = false) {
  const box = $('engine-check');
  if (!box) return;
  const installed = state.engine || 'Verificando…';
  // An update finished after the check: what was "new" is now installed.
  if (engineCheck?.status === 'update' && engineCheck.latest === installed) engineCheck = {status: 'latest', latest: installed};
  const view = state.updating ? 'updating' : state.update_failed ? 'failed' : engineCheck?.status || (engineStale() ? 'stale' : 'idle');
  const latest = engineCheck?.latest;
  const key = [view, installed, latest, state.engine_age].join('|');
  if (!force && key === engineCheckKey) return;
  engineCheckKey = key;
  const [tone, symbol, title, text] = {
    idle: ['', 'engine', '', 'Clique em Verificar versão para saber se há uma mais nova.'],
    checking: ['', 'retry', 'Verificando…', 'Consultando a versão mais recente.'],
    latest: ['ok', 'check', 'Já está atualizado', 'Você tem a versão mais recente do motor.'],
    update: ['warn', 'download', 'Nova versão disponível: ' + latest, 'Atualize para evitar falhas nos downloads.'],
    stale: ['warn', 'alert', 'Esta versão pode estar desatualizada', `Lançada há ${state.engine_age} dias. Verifique se há uma mais nova.`],
    unknown: ['warn', 'alert', 'Não foi possível verificar', 'Confira sua conexão com a internet e tente novamente.'],
    missing: ['warn', 'alert', 'Motor não encontrado', 'Extraia o ZIP do Grabby novamente, com a pasta bin.'],
    updating: ['', 'download', 'Atualizando…', 'Aguarde; isso pode levar alguns instantes.'],
    failed: ['warn', 'alert', 'A atualização falhou', state.engine_message || 'Tente novamente.'],
  }[view];
  const actions = [verifyButton(view === 'checking', checkEngine, ['checking', 'updating'].includes(view))];
  if (view === 'update' || view === 'failed') {
    actions.push(button(view === 'update' ? 'Atualizar para ' + latest : 'Tentar atualizar', async () => {
      await api('update_engine');
      await poll();
    }, 'primary', 'download'));
  }
  fillVersionPanel(box, view === 'missing' ? 'Nenhuma' : installed, ['checking', 'updating'].includes(view),
    statusBox(tone, symbol, title, text), versionActions(...actions));
}

async function checkEngine() {
  engineCheck = {status: 'checking'};
  state.update_failed = false;
  renderEngineCheck();
  try {
    engineCheck = await api('check_engine');
    state.engine = engineCheck.version;
  } catch {
    engineCheck = {status: 'unknown'};
  }
  renderEngineCheck(true);
}

function renderUpdatesTab(p) {
  const grid = el('div', '', 'settings-grid');
  const app = card('Grabby', 'download');
  const engine = card('Motor de download', 'engine');
  app.append(
    el('p', 'O aplicativo e suas ferramentas.', 's'),
    versionPanel('app-update'),
    check('Avisar quando houver nova versão', 'notify-updates', config.notify_updates),
    el('p', 'Ao abrir, o Grabby consulta a página oficial no GitHub. Nada é baixado sem você pedir.', 's'),
  );
  engine.append(
    el('p', 'yt-dlp, o programa que faz os downloads.', 's'),
    versionPanel('engine-check'),
    check('Atualizar motor ao abrir', 'auto-update', config.auto_update),
    el('p', 'FFmpeg prepara vídeo e áudio. Deno atende os desafios JavaScript do YouTube.', 's'),
  );
  if (state.missing?.length) engine.append(el('p', 'Ausentes: ' + state.missing.join(', '), 's'));
  grid.append(app, engine);
  p.append(grid);
  renderAppUpdate(true);
  renderEngineCheck(true);
}

function renderThemesTab(p) {
  const grid = el('div', '', 'settings-grid');
  const theme = card('Aparência', 'palette');
  const choices = el('div', '', 'theme-choices');
  for (const [mode, title] of [['dark', 'Escuro'], ['light', 'Claro']]) {
    const b = button('', () => {
      const a = config.appearance;
      const wasDefault = ['#03010e', '#f1f2f6'].includes(a.background.toLowerCase());
      a.mode = mode;
      if (wasDefault) a.background = mode === 'dark' ? '#03010e' : '#f1f2f6';
      applyTheme();
      renderSettings();
    }, 'theme-choice' + (config.appearance.mode === mode ? ' on' : ''));
    const preview = el('span', '', 'theme-preview ' + (mode === 'light' ? 'light' : ''));
    const side = el('span', '', 'mock-side');
    const main = el('span', '', 'mock-main');
    main.append(el('i'), el('i'), el('i'));
    preview.append(side, main);
    b.append(preview, el('span', title));
    b.setAttribute('aria-pressed', String(mode === config.appearance.mode));
    choices.append(b);
  }
  theme.append(
    choices,
    colorPicker('Cor do fundo', 'background', ['#03010e', '#101010', '#182238', '#25212c', '#f1f2f6']),
    colorPicker('Cor de destaque', 'accent', ['#0B6BFF', '#8e5cf7', '#1d9b68', '#db4c83', '#bc6817']),
    button('Restaurar aparência', () => {
      config.appearance = {...appearanceDefaults};
      applyTheme();
      renderSettings();
    }, 'text-button', 'retry'),
  );
  grid.append(theme);
  p.append(grid);
  applyTheme();
}

function renderPersonalizationTab(p) {
  const c = card('Personalização', 'sliders');
  c.append(
    range('Tamanho dos textos', 'font-scale', config.appearance.scale, 85, 125, '%'),
    check('Espaçamento compacto', 'compact', config.appearance.compact),
    check('Animações suaves', 'motion', config.appearance.motion),
    check('Manter janela sempre no topo', 'always-on-top', config.appearance.always_on_top),
    el('p', 'Arraste qualquer borda para redimensionar. A janela lembra o último tamanho. Em tamanhos menores, role com o mouse, touchpad ou teclado; as barras de rolagem ficam ocultas.', 's'),
  );
  p.append(c);
  $('font-scale').addEventListener('input', () => {
    config.appearance.scale = Number($('font-scale').value);
    applyTheme();
  });
  for (const [id, k] of [['compact', 'compact'], ['motion', 'motion'], ['always-on-top', 'always_on_top']]) {
    $(id).onchange = () => { config.appearance[k] = $(id).checked; applyTheme(); };
  }
}

function renderSettings() {
  const p = $('settings-panel');
  p.replaceChildren();
  document.querySelectorAll('[data-tab]').forEach(n => n.classList.toggle('on', n.dataset.tab === tab));
  if (tab === 'folders') renderFoldersTab(p);
  else if (tab === 'updates') renderUpdatesTab(p);
  else if (tab === 'themes') renderThemesTab(p);
  else renderPersonalizationTab(p);
}

async function save() {
  captureSettings();
  config.options = options();
  config = await api('save_config', config);
  refreshConfig();
  $('settings-status').textContent = 'Alterações salvas.';
  toast('Preferências salvas.');
}

// ---------- History ----------

const operationLabels = {
  convert: 'Conversão de vídeo', audio: 'Extração de áudio', compress: 'Redução de vídeo',
  image_convert: 'Conversão de imagem', image_compress: 'Redução de imagem', image_enhance: 'Melhoria de imagem',
};

function historyRow(row) {
  const tool = row.kind === 'tool';
  const n = el('article', '', 'download-item history-row' + (row.missing ? ' missing' : ''));
  const info = el('div', '', 'file-info');
  const text = el('div', '', 'grow');
  const title = el('strong', row.title, 'file-title');
  const badge = tool ? el('span', '', 'ti purple large') : platformBadge(row.platform, true);
  if (tool) badge.append(icon(row.media_kind === 'image' ? 'palette' : row.operation === 'audio' ? 'audio' : 'sliders'));
  title.title = row.title;
  const date = new Date(row.created).toLocaleString('pt-BR', {day: '2-digit', month: '2-digit', year: '2-digit', hour: '2-digit', minute: '2-digit'});
  // Only local operations get a tag: the platform mark already identifies a download.
  const tags = el('div', '', 'history-tags');
  if (tool) {
    tags.append(el('span', operationLabels[row.operation] || 'Ferramenta', 'history-tag tool-tag'),
      el('span', (row.source_format || '').toUpperCase() + ' → ' + (row.target_format || '').toUpperCase(), 'history-format'));
  }
  const status = row.status === 'error' ? 'Falhou' : row.status === 'cancelled' ? 'Cancelado' : row.available ? mb(row.size) : 'Concluído';
  text.append(title, ...(tool ? [tags] : []), el('p', (tool ? 'Arquivo local' : row.platform) + ' · ' + date + ' · ' + status, 's'));
  if (row.missing) text.append(el('span', 'Arquivo excluído ou movido', 'missing-badge'));
  else if (row.partial_missing) text.append(el('span', 'Parte dos arquivos não está disponível', 'missing-badge'));
  if (row.error) text.append(el('p', row.error, 's'));
  info.append(badge, text);

  const actions = el('div', '', 'row-actions');
  const retry = async () => {
    if (tool) {
      const data = await api('history_action', row.id, 'retry');
      navigate('tools');
      window.grabbyTools.accept(data);
    } else {
      current = {...optionDefaults, ...row.options};
      tracksUrl = row.url;  // keep the recorded track instead of resetting it for a "new" link
      $('url').value = row.url;
      renderOptions();
      navigate('home');
      await download();
    }
  };
  const remove = () => {
    deleteId = row.id;
    $('delete-description').textContent = row.title;
    $('confirm-delete').disabled = !row.available;
    $('delete-dialog').showModal();
  };
  for (const [symbol, label, fn, disabled] of [
    ['folder', 'Abrir pasta', () => api('history_action', row.id, 'folder'), !row.available],
    ['retry', tool ? 'Processar novamente' : 'Baixar novamente', retry, false],
    ['trash', 'Excluir registro ou arquivo', remove, false],
  ]) {
    const b = button('', fn, 'icon-button ghost', symbol);
    b.title = label;
    b.setAttribute('aria-label', label);
    b.disabled = disabled;
    actions.append(b);
  }
  n.append(info, actions);
  return n;
}

// Compact line for the Baixar page; the full card with every action lives in Histórico.
function recentRow(row) {
  const n = el('article', '', 'recent-row' + (row.missing ? ' missing' : '') + (row.status === 'error' ? ' failed' : ''));
  const text = el('div', '', 'grow');
  const title = el('strong', row.title);
  title.title = row.title;
  const status = row.status === 'error' ? 'Falhou' : row.status === 'cancelled' ? 'Cancelado'
    : row.missing ? 'Arquivo removido' : row.available ? mb(row.size) : 'Concluído';
  const when = new Date(row.created).toLocaleString('pt-BR', {day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit'});
  text.append(title, el('p', status + ' · ' + when, 's'));
  const open = button('', () => api('history_action', row.id, 'folder'), 'icon-button ghost', 'folder');
  open.title = 'Abrir pasta';
  open.setAttribute('aria-label', 'Abrir pasta de ' + row.title);
  open.disabled = !row.available;
  n.append(platformBadge(row.platform), text, open);
  return n;
}

function renderHistory() {
  const term = $('history-search').value.toLowerCase();
  const filter = $('history-filter').value;
  const filtered = history.filter(r => {
    const haystack = (r.title + ' ' + r.platform + ' ' + r.url + ' ' + (operationLabels[r.operation] || 'Download') + ' '
      + (r.source_format || '') + ' ' + (r.target_format || '')).toLowerCase();
    return haystack.includes(term) && (
      filter === 'all'
      || filter === 'downloads' && r.kind !== 'tool'
      || filter === 'tools' && r.kind === 'tool'
      || filter === 'available' && r.available
      || filter === 'missing' && r.missing
      || filter === 'error' && r.status === 'error');
  });
  $('history-list').replaceChildren(...(filtered.length ? filtered.map(historyRow) : [
    empty('Nenhum registro', history.length ? 'Nenhuma atividade corresponde ao filtro.' : 'Downloads e arquivos processados aparecerão aqui.', 'history'),
  ]));
  const downloads = history.filter(r => r.kind !== 'tool');
  $('recent-list').replaceChildren(...(downloads.length ? downloads.slice(0, 4).map(recentRow) : [
    empty('Nenhum download ainda', 'Cole um link acima e clique em Baixar.'),
  ]));
  $('history-count').textContent = history.length;
  $('clear-history').disabled = !history.length;
  $('download-count').textContent = downloads.length ? downloads.length + ' registros' : '';
}

async function loadHistory() {
  if (!ready) { renderHistory(); return; }
  history = await api('list_history');
  renderHistory();
}

// ---------- Downloads and queue ----------

async function download() {
  if (busy) return;
  busy = true;
  updateDownloadButton();
  try {
    const raw = $('url').value.trim();
    const urls = extractUrls(raw);
    const wasActive = isActive();
    captureSettings();
    config.options = options();
    await api('save_config', config);
    // Invalid text still goes to Python so the user gets its validation message.
    const count = await api('enqueue', urls.length ? urls : [raw], options());
    $('result').close();
    $('url').value = '';
    detect();
    navigate('home');
    if (wasActive || count > 1) toast(count > 1 ? count + ' links adicionados à fila.' : 'Link adicionado à fila.');
    await poll();
  } finally {
    busy = false;
    updateDownloadButton();
  }
}

function describeOptions(o) {
  const parts = [o.mode === 'audio' ? 'Áudio' : 'Vídeo', o.format === 'best' ? 'Original' : o.format.toUpperCase()];
  if (o.audio_lang) parts.push('áudio ' + languageName(o.audio_lang).toLocaleLowerCase('pt-BR'));
  if (o.playlist) parts.push('playlist');
  return parts.join(' · ');
}

function renderQueue() {
  const queue = state.queue || [];
  const key = queue.map(q => q.id).join(',');
  if (key === queueKey) return;  // avoid rebuilding (and losing hover/focus) on every poll
  queueKey = key;
  $('queue-view').hidden = !queue.length;
  $('queue-title').textContent = 'Na fila (' + queue.length + ')';
  $('queue-list').replaceChildren(...queue.map((item, index) => {
    const row = el('div', '', 'download-item queue-item');
    const text = el('div', '', 'grow');
    const title = el('strong', item.url);
    title.title = item.url;
    text.append(title, el('p', describeOptions(item), 's'));
    const remove = button('', async () => { state.queue = await api('queue_remove', item.id); renderQueue(); }, 'icon-button', 'close');
    remove.title = 'Remover da fila';
    remove.setAttribute('aria-label', 'Remover da fila');
    row.append(el('span', String(index + 1), 'queue-position'), platformBadge(platformOf(item.url)), text, remove);
    return row;
  }));
}

function showSuccess(r) {
  const files = r.files || [];
  const filename = (files[0] || 'Arquivo salvo').split(/[\\/]/).pop();
  noticeJob = r.job;
  $('download-notice-file').textContent = filename + (files.length > 1 ? ' · +' + (files.length - 1) + ' arquivo(s)' : '');
  $('download-notice-file').title = files.join('\n');
  const audio = /\.(mp3|m4a|aac|flac|ogg|opus|wav)$/i.test(filename);
  $('open-video').replaceChildren(icon(audio ? 'audio' : 'play'), document.createTextNode(audio ? 'Abrir áudio' : 'Abrir vídeo'));
  $('download-notice').hidden = false;
  if (r.warning) toast(r.warning);
}

function showFailure(r) {
  failed = r;
  $('download-notice').hidden = true;
  $('result-icon').replaceChildren(icon('alert'));
  $('result-icon').classList.add('error');
  $('result-title').textContent = 'Não foi possível baixar';
  $('result-message').textContent = r.error;
  $('error-actions').hidden = false;
  $('log').hidden = true;
  if (!$('result').open) $('result').showModal();
}

// Results arrive per queue job, so quick successive downloads are never missed.
async function handleResults() {
  const fresh = (state.results || []).filter(r => r.job > lastJob);
  if (!fresh.length) return;
  lastJob = Math.max(...fresh.map(r => r.job));
  const more = isActive() || (state.queue || []).length > 0;
  for (const r of fresh) {
    if (r.status === 'success') showSuccess(r);
    else if (r.status === 'error') {
      // Don't block the rest of the queue with a dialog; report the failure and move on.
      if (more) { failed = r; toast('Falha em ' + r.url + ': ' + r.error + ' Seguindo para o próximo link.'); }
      else showFailure(r);
    } else if (r.status === 'cancelled') {
      toast('Download cancelado. Partes do yt-dlp preservadas.' + (more ? ' Seguindo para o próximo link.' : ''));
    }
  }
  await loadHistory();
}

function renderEngine() {
  const missing = state.engine === 'Não instalado';
  const stale = engineStale();
  $('engine-label').textContent = state.updating ? 'Atualizando motor…'
    : missing ? 'Motor não instalado'
    : stale ? 'Atualizar motor'
    : state.engine && state.engine !== 'Verificando…' ? 'Motor pronto' : 'Verificando motor…';
  $('engine-status').classList.toggle('off', missing || state.updating || stale);
  $('engine-status').title = (state.engine ? 'yt-dlp ' + state.engine : '')
    + (stale ? ` · lançado há ${state.engine_age} dias` : '') + ' · abrir configurações do motor';
  if (stale && !staleWarned) {
    staleWarned = true;
    toast(`O yt-dlp instalado tem ${state.engine_age} dias e pode falhar em algumas plataformas. Atualize em Configurações → Atualizações.`);
  }
}

function renderProgress() {
  const active = isActive();
  $('progress-view').hidden = !active;
  if (!active) return;
  $('download-notice').hidden = true;
  $('progress-url').textContent = state.url || '';
  const found = platformOf(state.url || '');
  const badge = platformBadge(found, true);
  $('current-platform').className = badge.className;
  $('current-platform').style.cssText = badge.style.cssText;
  $('current-platform').replaceChildren(...badge.childNodes);
  $('stage').textContent = state.status === 'paused' ? 'Download pausado' : state.stage;
  $('percent').textContent = state.percent == null ? '…' : Math.floor(state.percent) + '%';
  $('bar').style.width = (state.percent ?? 30) + '%';
  $('bar').parentElement.classList.toggle('indeterminate', state.percent == null && state.status !== 'paused');
  if (state.percent == null) $('bar').parentElement.removeAttribute('aria-valuenow');
  else $('bar').parentElement.setAttribute('aria-valuenow', state.percent);
  $('bytes').textContent = mb(state.downloaded) + (state.total ? ' / ' + mb(state.total) : '');
  $('speed').textContent = state.speed ? mb(state.speed) + '/s' : '—';
  $('eta').textContent = state.eta == null ? 'Calculando…' : Math.ceil(state.eta) + ' s';
  const paused = state.status === 'paused';
  $('pause').replaceChildren(icon(paused ? 'play' : 'pause'), document.createTextNode(paused ? 'Continuar' : 'Pausar'));
}

async function poll() {
  if (!ready || polling) return;
  polling = true;
  try {
    state = await api('snapshot');
    renderEngine();
    renderEngineCheck();
    renderAppUpdate();
    updateDownloadButton();
    renderProgress();
    renderQueue();
    $('log').textContent = state.log || '';
    await handleResults();
    if (state.updating) $('settings-status').textContent = 'Atualizando motor…';
    else if ($('settings-status').textContent === 'Atualizando motor…') $('settings-status').textContent = state.engine_message || '';
    else if (state.engine_message) {
      $('settings-status').textContent = state.engine_message;
      if ($('result').open && failed) $('result-message').textContent = failed.error + ' ' + state.engine_message;
    }
    if (Date.now() - historyClock > 5000) {
      historyClock = Date.now();
      await loadHistory();
    }
  } catch (e) {
    error(e);
  } finally {
    polling = false;
  }
}

async function retryFailed() {
  if (!failed) return download();
  await api('enqueue', [failed.url], failed.options);
  $('result').close();
  await poll();
}

// ---------- Event wiring ----------

for (const m of ['video', 'audio']) {
  bind(m, () => {
    if (current.mode !== m) {
      current.mode = m;
      current.format = m === 'video' ? 'mp4' : 'best';
      current.resolution = 'best';
      current.quality = 'high';
      renderOptions();
    }
  });
}
for (const id of TOGGLES) {
  bind(id, () => {
    current[id] = !current[id];
    if (id === 'metadata' || id === 'subtitles') renderOptions();
    else selected(id, current[id]);
  });
}
$('quality').onchange = () => current.quality = $('quality').value;
$('audio-track').onchange = () => { current.audio_lang = $('audio-track').value; renderTracks(); };

bind('paste', async () => {
  const text = await window.grabbyMenus.readClipboard();
  const urls = extractUrls(text);
  $('url').value = urls.length ? urls.join(' ') : text;
  detect();
});
bind('folder', chooseFolder);
bind('download', download);
bind('retry', retryFailed);
bind('pause', () => api('pause'));
bind('cancel', () => api('cancel'));
bind('queue-clear', async () => {
  state.queue = await api('queue_clear');
  renderQueue();
  toast('Fila limpa. O download atual continua.');
});
bind('minimize', () => api('minimize'));
bind('maximize', () => api('maximize'));
bind('close', () => api('close'));
$('drag-title').ondblclick = action(() => api('maximize'));

bind('dismiss-download', () => $('download-notice').hidden = true);
bind('open-video', () => api('open_result', false, noticeJob));
bind('open-folder', () => api('open_result', true, noticeJob));
bind('dismiss', () => $('result').close());
bind('details', () => { $('log').hidden = !$('log').hidden; });
bind('error-update', async () => { await api('update_engine'); toast('Atualizando motor…'); });
bind('save-settings', save);
bind('engine-status', () => { tab = 'updates'; navigate('settings'); });

for (const b of document.querySelectorAll('[data-page]')) b.onclick = () => navigate(b.dataset.page);
for (const b of document.querySelectorAll('[data-tab]')) {
  b.onclick = () => { captureSettings(); tab = b.dataset.tab; renderSettings(); };
}
for (const edge of document.querySelectorAll('[data-edge]')) {
  edge.onpointerdown = action(e => {
    if (e.button === 0) {
      e.preventDefault();
      return api('resize_edge', edge.dataset.edge);
    }
  });
}

$('url').oninput = detect;
// A text input drops line breaks on paste, which would glue several links together.
$('url').addEventListener('paste', e => {
  const urls = extractUrls(e.clipboardData?.getData('text') || '');
  if (urls.length < 2) return;
  e.preventDefault();
  const input = $('url');
  const before = input.value.slice(0, input.selectionStart);
  const after = input.value.slice(input.selectionEnd);
  input.value = [before.trim(), urls.join(' '), after.trim()].filter(Boolean).join(' ');
  detect();
});
$('url').onkeydown = action(e => {
  if (e.key === 'Enter' && !$('download').disabled) return download();
});
$('history-search').oninput = renderHistory;
$('history-filter').onchange = renderHistory;
bind('clear-history', () => $('clear-dialog').showModal());
bind('cancel-clear', () => $('clear-dialog').close());
bind('confirm-clear', async () => {
  history = await api('clear_history');
  $('clear-dialog').close();
  renderHistory();
  toast('Histórico apagado. Os arquivos foram preservados.');
});

bind('cancel-delete', () => $('delete-dialog').close());
bind('confirm-delete', async () => {
  await api('history_action', deleteId, 'delete');
  $('delete-dialog').close();
  await loadHistory();
  toast('Arquivos enviados à Lixeira.');
});
bind('remove-record', async () => {
  await api('history_action', deleteId, 'remove');
  $('delete-dialog').close();
  await loadHistory();
  toast('Registro removido. Arquivos preservados.');
});

window.addEventListener('pywebviewready', action(async () => {
  const data = await api('bootstrap');
  config = data.config;
  version = data.version || '';
  config.appearance = {...appearanceDefaults, ...config.appearance};
  // Quality always starts at maximum; only the embed preferences are remembered.
  current = {...optionDefaults};
  for (const k of REMEMBERED) current[k] = !!config.options?.[k];
  // Results from before this window opened are not notified again.
  lastJob = Math.max(0, ...(data.state?.results || []).map(r => r.job));
  ready = true;
  renderOptions();
  refreshConfig();
  applyTheme();
  await loadHistory();
  await poll();
  if (data.warning) toast(data.warning);
  setInterval(poll, 650);
}));
window.addEventListener('focus', () => { if (ready) loadHistory().catch(error); });

renderOptions();
refreshConfig();
renderHistory();
applyTheme();
