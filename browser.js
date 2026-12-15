// Static pages use browser-granted directory handles. Never store a handle in the dashboard.
const folderApp = (() => {
  const instructions = __INSTRUCTIONS_JSON__;
  const guide = instructions['AyeLog.md'];
  const areas = ['entries','current-position','decisions-ahead'];
  const marker = 'AyeLog.md', directory = 'workstreams.md', output = 'AyeLog.html';
  const uid = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
  const byId = id => document.getElementById(id);
  const supported = window.isSecureContext && typeof window.showDirectoryPicker === 'function';
  const unsupported = 'Folder editing needs desktop Chrome or Edge. Open index.html there, or try the read-only demo here.';
  const reserved = new Set([...document.querySelectorAll('[id]')].filter(el =>
    !el.closest('.log-item, .workstream-card')).map(el=>el.id));
  const folderControls = byId('folder-actions');
  let loaded, busy = false;

  function message(text) {
    if (document.body.classList.contains('landing')) byId('folder-status').textContent = text;
    else {
      offlineStatus.textContent = text;
      offlineTools.hidden = false;
    }
  }

  function explain(error) {
    if (error.name === 'AbortError') return 'Folder selection cancelled. Choose a folder when ready.';
    if (['NotAllowedError','SecurityError'].includes(error.name)) return 'Folder access denied. Select the folder again and allow editing.';
    if (error.name === 'NotFoundError') return 'A log file or folder is missing. Check sync and reconnect.';
    return error.message;
  }

  async function access(dir) {
    const mode = {mode:'readwrite'};
    if (await dir.queryPermission(mode) !== 'granted' && await dir.requestPermission(mode) !== 'granted')
      throw new DOMException('Permission required','NotAllowedError');
  }

  async function optional(dir, name) {
    try { return await dir.getFileHandle(name); }
    catch (error) { if (error.name === 'NotFoundError') return null; throw error; }
  }

  async function createFile(dir, name, text) {
    if (await optional(dir,name)) throw new Error(name + ' already exists. Refresh and review it first.');
    const handle = await dir.getFileHandle(name,{create:true});
    await writeText(handle,'',text);
  }

  async function initialize(dir) {
    const names = new Set();
    for await (const name of dir.keys()) if (!['desktop.ini','.DS_Store'].includes(name)) names.add(name);
    if (!names.size) {
      await createFile(dir,marker,guide);
      await createFile(dir,directory,'# Workstreams\n');
      for (const area of [...areas,'feedback']) await dir.getDirectoryHandle(area,{create:true});
    } else {
      if (!names.has(marker) || names.has('.git'))
        throw new Error('Choose an empty folder or an existing AyeLog folder. This folder contains other files.');
      const instructions = await readText(await dir.getFileHandle(marker));
      if (!/AyeLog/i.test(instructions)) throw new Error('Unrecognized AyeLog.md. Choose a verified log folder.');
      // A stopped first run may have created only the guide or a subset of its empty folders.
      const partial = instructions === guide && [...names].every(name=>[marker,directory,...areas,'feedback'].includes(name));
      if (partial && names.size===1) await createFile(dir,directory,'# Workstreams\n');
      const catalog = parseCatalog(await readText(await dir.getFileHandle(directory)));
      const create = partial && !catalog.items.length;
      for (const area of areas) await dir.getDirectoryHandle(area,{create});
      if (create) await dir.getDirectoryHandle('feedback',{create:true});
    }
  }

  async function addAgentInstructions(dir) {
    // Only populate a validated journal. Owner-maintained instructions take precedence.
    const names = new Set();
    for await (const name of dir.keys()) names.add(name.toLowerCase());
    for (const [name,text] of Object.entries(instructions)) {
      if (!names.has(name.toLowerCase())) await createFile(dir,name,text);
    }
  }

  function parseSources(value) {
    return value.trim().split(/(?=^- )/m).map(row => {
      const match = /^- \*\*(.+?)\*\* (.+)\n((?: {2}\S.*\n?)+)$/.exec(row.trimEnd());
      if (!match) throw new Error('Expected a source with a two-space indented reference.');
      const [,type,label,locator] = match;
      const link = /^\[([^\]]+)\]\((?:<([^>]+)>|([^\s]+))\)$/.exec(label);
      let href = link?.[2] || link?.[3];
      if (href && !/^https?:\/\//i.test(href)) {
        const path = decodeURIComponent(href.split('#')[0]);
        if (!path || /[\\?:]/.test(path) || path.startsWith('/')) throw new Error('Invalid source path.');
        const segments = ['entries'];
        for (const part of path.split('/')) {
          if (part === '..') {
            if (!segments.length) throw new Error('Source outside log folder.');
            segments.pop();
          } else if (part && part !== '.') segments.push(part);
        }
        href = './'+segments.map(encodeURIComponent).join('/') + (href.includes('#') ? '#'+href.split('#')[1] : '');
      }
      return {type,label:link?.[1] || label,href,locator:locator.trim().replace(/\n +/g,' ')};
    });
  }

  function parseItem(folder, key, raw) {
    const overview = folder === 'current-position' && key === 'position-summary';
    const item = parseSource(raw,{folder,overview});
    const meta = item.metadata;
    const allowed = folder === 'entries' ? ['date','when','recorded','workstream','kind','starred','short_title'] : ['date','order','related'];
    const header = item.markdown.split('\n---\n')[0].split('\n').slice(1);
    if (!item.title || !item.summary || header.length !== Object.keys(meta).length ||
        Object.keys(meta).some(k=>!['human_edited',...allowed].includes(k) || !meta[k])) throw new Error('Check the headline, text and metadata.');
    if (item.history.some(version=>!/(Z|[+-]\d\d:\d\d)$/.test(version.saved_at) || !Number.isFinite(Date.parse(version.saved_at))))
      throw new Error('Invalid timestamp in version history.');
    if (item.saved_at && (!/(Z|[+-]\d\d:\d\d)$/.test(item.saved_at) || !Number.isFinite(Date.parse(item.saved_at))))
      throw new Error('Check human_edited time zone.');
    if (folder === 'entries') {
      if (!!item.date === !!item.when || !['Plan','Proposal','Delivery','Decision','Finding'].includes(item.kind)
          || !uid.test(item.workstream) || (item.when && (!['Plan','Proposal'].includes(item.kind) || item.recorded))
          || (item.starred && !['true','false'].includes(item.starred)) || item.short_title.split(/\s+/).length > 4)
        throw new Error('Check timing, category, short title and workstream.');
      const [sort] = referenceTiming(item.when || item.date);
      if (item.date && !sort.startsWith('1|')) throw new Error('Soon and Later apply only to upcoming activities.');
      if (item.recorded) {
        calendarDay(item.recorded);
        if (item.recorded < (/^\d{4}-\d\d$/.test(item.date) ? item.date+'-01' : sort.split('|')[1]))
          throw new Error('Recorded date precedes the event.');
      }
      item.refs = parseSources(item.sources);
    } else {
      if (!/^\d+$/.test(meta.order) || overview !== !!meta.date) throw new Error('Check order and brief date.');
      if (overview) calendarDay(meta.date);
      item.related = meta.related ? meta.related.split(',').map(s=>s.trim()) : [];
    }
    return item;
  }

  async function readModel(dir) {
    if (!await optional(dir,marker)) throw new Error('AyeLog.md is missing. Check folder sync before continuing.');
    const catalog = parseCatalog(await readText(await dir.getFileHandle(directory)));
    const known = new Set(catalog.items.map(item => item.uid));
    const entries = Object.create(null);
    const files = [[directory,catalog.raw]];
    for (const folder of areas) {
      const sub = await dir.getDirectoryHandle(folder);
      for await (const file of sub.values()) {
        if (!/\.md$/i.test(file.name)) continue;
        const key = file.name.slice(0,-3);
        if (file.kind !== 'file' || !file.name.endsWith('.md') || !uid.test(key) || key.startsWith('workstream-') || reserved.has(key) || entries[key])
          throw new Error('Invalid, duplicate or reserved filename: ' + file.name);
        const raw = await readText(file);
        try {
          const item = parseItem(folder,key,raw);
          if (item.workstream && !known.has(item.workstream)) throw new Error('Unknown workstream.');
          entries[key] = {...item,revision:await revisionOf(raw)};
          files.push([folder+'/'+file.name,raw]);
        } catch (error) { throw new Error(file.name+' · '+error.message); }
      }
    }
    for (const [key,item] of Object.entries(entries)) {
      if (item.related?.some(id=>entries[id]?.folder!=='entries')) throw new Error('Check related entries in '+key+'.md');
    }
    catalog.revision = await revisionOf(catalog.raw);
    files.sort(([a],[b])=>a.localeCompare(b));
    return {catalog,entries,stamp:await revisionOf(JSON.stringify(files))};
  }

  const esc = text => String(text).replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  function itemHTML(key,item,entries) {
    // IDs have already passed the strict slug check. Free text is escaped or set via textContent.
    const edit = '<a class="edit-entry" href="#edit:'+key+'" aria-describedby="'+key+'--title">Edit</a>';
    const title = '<h3 class="entry-title" id="'+key+'--title"></h3>';
    const versions = '<p class="human-edited" hidden></p><details class="entry-versions" hidden><summary>Version history</summary><div class="version-list"></div></details>';
    const file = '<p class="entry-file"><a href="'+item.folder+'/'+key+'.md">Open Markdown</a></p>';
    const open = '<article tabindex="-1" id="'+key+'" class="log-item ';
    if (item.folder === 'entries') return open+'event">'+
      '<div class="event-date"></div><div class="event-body"><div class="meta"><span class="kind"></span><span class="event-context"><span class="event-workstream"></span></span>'+
      '<div class="entry-actions"><button type="button" class="star-toggle" aria-pressed="false" aria-label="Star entry"><span aria-hidden="true">☆</span></button>'+edit+'</div></div>'+
      '<details class="journal"><summary><h3 class="short-title"></h3>'+title+'</summary><div class="journal-body"><div class="journal-copy"></div></div></details>'+
      '<div class="item-tools"><details class="evidence" id="'+key+'--evidence" tabindex="-1"><summary>Evidence and sources</summary><div class="evidence-copy"></div><ul class="sources">'+item.refs.map(sourceHTML).join('')+'</ul>'+file+'</details>'+versions+'</div></div></article>';
    let text = '<div class="brief-copy"></div>';
    if (item.related.length) text+='<details class="trail"><summary>Related entries ('+item.related.length+')</summary>'+
      item.related.map(id=>'<a href="#'+id+'">'+esc(entries[id].title)+'</a>').join('')+'</details>';
    text += '<div class="item-tools">'+versions+file+'</div>';
    const body = item.folder === 'decisions-ahead'
      ? '<details class="decision-body"><summary>'+title+'</summary><div class="decision-note">'+text+edit+'</div></details>'
      : '<div class="entry-heading">'+title+edit+'</div>'+(item.overview?'<details id="brief-more"><summary>Read full brief</summary>'+text+'</details>':text);
    return open+'brief-item">'+body+'</article>';
  }

  function sourceHTML(source,link='') {
    const title = source.href ? '<a href="'+esc(source.href)+'" rel="noopener noreferrer">'+esc(source.label)+'</a>' : esc(source.label);
    return '<li><span class="source-type">'+esc(source.type)+'</span> '+title+'<span class="locator">'+esc(source.locator)+'</span>'+link+'</li>';
  }

  function draw(page,model) {
    const {entries,catalog} = model;
    const q = selector=>page.querySelector(selector);
    const rows = Object.entries(entries).sort((a,b)=>Number(a[1].metadata.order||0)-Number(b[1].metadata.order||0));
    const events = rows.filter(([,item])=>item.folder==='entries');
    const cards = rows.filter(([,item])=>item.folder==='current-position' && !item.overview);
    const summary = entries['position-summary'];
    const json = obj=>JSON.stringify(obj).replaceAll('<','\\u003c');
    q('#offline-entries').textContent = json(entries);
    q('#workstream-catalog').textContent = json(catalog);
    const options = catalog.items.map(item=>'<option value="'+item.uid+'">'+esc(item.name)+'</option>').join('');
    for (const selector of ['#workstream','[name=entry_workstream]']) {
      const field = q(selector), previous = field.value;
      field.innerHTML = (selector==='#workstream'?'<option value="">All workstreams</option>':'')+options;
      if (catalog.items.some(row=>row.uid===previous)) field.value=previous;
    }
    const render = ([key,item])=>itemHTML(key,item,entries);
    q('#events').innerHTML = events.map(render).join('');
    q('#choices').innerHTML = rows.filter(([,item])=>item.folder==='decisions-ahead').map(render).join('');
    q('.overview').innerHTML = summary?.overview ? itemHTML('position-summary',summary,entries) :
      '<p>What matters most right now?</p><button class="text-btn" data-new="overview">Set your course</button>';
    q('.status-date').textContent = summary?.overview ? 'As of '+dayLabel(summary.date) : '';
    q('.stream-list').innerHTML = catalog.items.map(({name,uid,description,owner})=>{
      const assigned = events.filter(([,item])=>item.workstream===uid);
      const n = assigned.length;
      const index = cards.findIndex(([id])=>id==='position-'+uid);
      const card = index<0 ? '' : '<div class="workstream-brief">'+render(cards.splice(index,1)[0])+'</div>';
      const recent = assigned.sort((a,b)=>(b[1].date||'').localeCompare(a[1].date||'')).slice(0,4)
        .map(([id,item])=>'<li><a href="#'+id+'">'+esc(item.title)+'</a></li>').join('');
      return '<article class="workstream-card" id="workstream-'+uid+'" tabindex="-1" data-workstream="'+uid+'"><details class="stream"><summary><svg aria-hidden="true"><use href="#journal-icon"/></svg><span class="workstream-heading"><span class="workstream-name">'+esc(name)+'</span><span class="workstream-meta">'+n+(n===1?' entry':' entries')+(owner?' · '+esc(owner):'')+'</span></span></summary><div class="workstream-body"><p class="workstream-desc">'+esc(description)+'</p>'+
        (card || (recent?'<div class="workstream-recent"><ul>'+recent+'</ul></div>':''))+
        (n?'<button type="button" class="filter-workstream" data-filter-workstream="'+uid+'">Filter timeline ('+n+') →</button>':'')+'</div></details></article>';
    }).join('')+cards.map(render).join('');
    q('#source-index .sources').innerHTML = events.map(([key,item])=>item.refs.map(ref=>sourceHTML(ref,'<span class="locator"><a href="#'+key+'--evidence">'+esc(item.title)+'</a></span>')).join('')).join('');
    for (const [key,item] of rows) paintEntry(key,item,page,true);
    const dates = events.filter(([,item])=>item.date).map(([,item])=>referenceTiming(item.date)).sort(([a],[b])=>a.localeCompare(b));
    q('.range').textContent = dates.length ? dates[0][1]+(dates.at(-1)[1]!==dates[0][1]?' to '+dates.at(-1)[1]:'') : '';
    if (page === document) {
      offlineEntries=entries;
      sortTimeline();
      refreshBrief();
      filterSources();
      updateView();
      document.dispatchEvent(new Event('ayelog-loaded'));
    }
  }


  async function publish(dir,model) {
    const file = await optional(dir,output);
    const before = file ? await readText(file) : '';
    if (file && (!before.includes('<meta name="generator" content="AyeLog">') || !before.includes('id="offline-entries"')))
      throw new Error('Unrecognized AyeLog.html left untouched.');
    const page = new DOMParser().parseFromString(originalPage,'text/html');
    page.querySelector('#landing')?.remove();
    page.body.classList.remove('landing');
    page.body.removeAttribute('class');
    draw(page,model);
    const after = '<!doctype html>\n'+page.documentElement.outerHTML;
    if (before === after) return;
    if ((await readModel(dir)).stamp !== model.stamp) throw new Error('Markdown changed. Refresh the log.');
    if (file) await writeText(file,before,after);
    else await createFile(dir,output,after);
  }

  async function display(dir,model,notice) {
    draw(document,model);
    workspace = {logDir:dir};
    loaded = model;
    document.body.classList.remove('landing');
    document.title = 'AyeLog · '+dir.name;
    byId('folder-name').textContent = 'Folder · '+dir.name;
    byId('change-folder').textContent = 'Switch folder';
    byId('refresh-log').hidden = false;
    updateNavHeight();
    message(notice);
    try { await publish(dir,model); }
    catch (error) { message(notice+' Dashboard copy not updated. '+explain(error)); }
  }

  async function run(task) {
    if (busy) throw new Error('A folder operation is still in progress. Try again shortly.');
    busy = true;
    const buttons = [byId('choose-folder'),byId('refresh-log'),byId('change-folder')].filter(Boolean);
    buttons.forEach(button=>button.disabled=true);
    try { return await task(); }
    finally { busy=false; buttons.forEach(button=>button.disabled=false); }
  }

  async function connect(reload=false) {
    if (!supported) { message(unsupported); return; }
    try {
      await run(async()=>{
        const dir = reload ? workspace.logDir : await window.showDirectoryPicker({id:'ayelog',mode:'readwrite'});
        await access(dir);
        if (!reload) await initialize(dir);
        const model = await readModel(dir);
        await addAgentInstructions(dir);
        if (!reload) {
          search.value=kind.value=workstream.value=sourceSearch.value='';
          order.value='newest';
          listPeriodOverrides.clear();
          setLayout(false);
          lastScroll=null;
          history.replaceState(null,'',location.pathname+location.search);
          window.scrollTo(0,0);
        }
        await display(dir,model,reload?'Loaded the latest Markdown.':'Connected to '+dir.name+'.');
        if (!reload && offlineStatus.textContent === 'Connected to '+dir.name+'.') offlineTools.hidden=true;
      });
    } catch (error) { message(explain(error)); }
  }

  async function commit(area,name,before,after) {
    return run(async()=>{
      if (!workspace) throw new Error('Connect a folder first.');
      const dir = workspace.logDir;
      await access(dir);
      const current = await readModel(dir);
      if (current.stamp !== loaded.stamp)
        throw new Error('Markdown changed outside this page. Copy your draft, then refresh and review the changes.');
      const parent = area ? await dir.getDirectoryHandle(area) : dir;
      if (area) {
        const key = name.slice(0,-3);
        if (!uid.test(key) || reserved.has(key) || key.startsWith('workstream-') || (before===null && current.entries[key]))
          throw new Error('An item with that name already exists. Refresh the log.');
        const item = parseItem(area,key,after);
        if (item.workstream && !current.catalog.items.some(row=>row.uid===item.workstream)) throw new Error('Choose a current workstream.');
      }
      if (before===null) await createFile(parent,name,after);
      else if (before!==after) await writeText(await parent.getFileHandle(name),before,after);
      try {
        const next = await readModel(dir);
        const label = {'':'Workstreams','entries':'Entry','current-position':'Brief','decisions-ahead':'Decision'};
        await display(dir,next,label[area]+' saved.');
      } catch (error) { message('Saved '+name+'. Refresh the log. '+explain(error)); }
    });
  }

  async function create(values) {
    const {mode,timing,category,stream,source} = values;
    const title = values.headline.trim(), body = values.body.trim();
    if (!title || !body || /^(## Evidence|### Sources|## Version history)$/m.test(body)) throw new Error('Enter a headline and notes without reserved headings.');
    const overview = mode==='overview';
    const area = overview?'current-position':mode==='choice'?'decisions-ahead':'entries';
    const key = overview?'position-summary':(title.toLowerCase().replace(/[^a-z0-9]+/g,'-').slice(0,45).replace(/^-|-$/g,'') || 'item')+'-'+values.key.slice(0,10);
    let meta = 'human_edited: '+new Date().toISOString()+'\n';
    if (area==='entries') {
      try { referenceTiming(timing.trim()); }
      catch { throw new Error('Use a date, month or quarter such as 2026-06-01, 2026-06 or 2026-Q2.'+(mode==='plan'?' Soon and Later also work.':'')); }
    }
    if (area==='entries') meta += (mode==='plan'?'when':'date')+': '+timing.trim()+'\nkind: '+category+'\nworkstream: '+stream;
    else meta += 'order: 10'+(overview?'\ndate: '+localDay():'');
    const notes = area==='entries'?'\n## Evidence\n\n### Sources\n\n- **Owner** Personal note\n  '+source.trim()+'\n':'';
    await commit(area,key+'.md',null,'---\n'+meta+'\n---\n\n# '+title+'\n\n'+body+'\n'+notes);
    return key;
  }

  if (!editorToken) {
    folderControls.hidden=false;
    const choose = byId('choose-folder');
    if (choose) choose.onclick=()=>connect();
    byId('change-folder').onclick=()=>connect();
    byId('refresh-log').onclick=()=>connect(true);
    if (!supported) {
      message(unsupported);
      if (choose) choose.disabled=true;
      byId('change-folder').disabled=true;
    }
    document.addEventListener('click',async event=>{
      if (!workspace) return;
      const link = event.target.closest('a[href]');
      if (!link || link.getAttribute('href').startsWith('#') || /^https?:/i.test(link.getAttribute('href'))) return;
      event.preventDefault();
      try {
        const parts = link.getAttribute('href').split('#')[0].split('/').filter(p=>p && p!=='.').map(decodeURIComponent);
        let dir = workspace.logDir;
        for (const part of parts.slice(0,-1)) dir=await dir.getDirectoryHandle(part);
        const file = await (await dir.getFileHandle(parts.at(-1))).getFile();
        const url = URL.createObjectURL(new Blob([file],{type:'text/plain;charset=utf-8'}));
        window.open(url,'_blank','noopener,noreferrer');
        setTimeout(()=>URL.revokeObjectURL(url),60000);
      } catch(error) { message(explain(error)); }
    });
  }
  return {connect,commit,create,explain};
})();
