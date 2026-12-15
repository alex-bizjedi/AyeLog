// Optional developer test: Node + Playwright, isolated temp directories only.
// Native permission UI is simulated. Browser JS still reads and writes real files via this test adapter.
const {chromium} = require('playwright');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const {execFileSync} = require('node:child_process');

const root = fs.mkdtempSync(path.join(os.tmpdir(),'ayelog-browser-'));
for (const name of ['First','Other','Unrelated']) fs.mkdirSync(path.join(root,name));
fs.writeFileSync(path.join(root,'Unrelated','keep.txt'),'unchanged');
const app = pathToFileURL(path.resolve('index.html')).href;
const media = process.env.AYELOG_TEST_SCREENSHOTS;
const first = path.join(root,'First');
const disk = (method,parts,content) => {
  assert(parts.every(part=>part && !/[\\/:]/.test(part) && !['..','.'].includes(part)));
  const file=path.join(root,...parts);
  switch(method) {
    case 'list':return fs.readdirSync(file);
    case 'stat':return !fs.existsSync(file)?'missing':fs.statSync(file).isDirectory()?'directory':'file';
    case 'mkdir':return fs.mkdirSync(file);
    case 'touch':return fs.writeFileSync(file,'',{flag:'wx'});
    case 'read':return fs.readFileSync(file,'utf8');
    case 'write':return fs.writeFileSync(file,content);
  }
  throw Error('Bad operation');
};
function simulatePicker(){
  function handle(parts,kind='directory') {
    async function child(name,expected,{create=false}={}) {
      const next=[...parts,name], type=await window.disk('stat',next);
      if(type==='missing'){
        if(!create)throw new DOMException('Missing','NotFoundError');
        await window.disk(expected==='directory'?'mkdir':'touch',next);
      }else if(type!==expected)throw new DOMException('Wrong kind','TypeMismatchError');
      return handle(next,expected);
    }
    return {
      name:parts.at(-1),kind,
      queryPermission:async()=>window.deny?'denied':'granted',
      requestPermission:async()=>window.deny?'denied':'granted',
      getFileHandle:(name,opts)=>child(name,'file',opts),
      getDirectoryHandle:(name,opts)=>child(name,'directory',opts),
      async *keys(){yield* await window.disk('list',parts)},
      async *values(){for await(const name of this.keys())yield handle([...parts,name],await window.disk('stat',[...parts,name]))},
      async getFile(){return new File([await window.disk('read',parts)],parts.at(-1))},
      async createWritable(){
        let text;
        return {write:async data=>{text=data},close:()=>window.disk('write',parts,text),abort:async()=>{}};
      }
    };
  }
  window.showDirectoryPicker=async opts=>{
    if(opts.mode!=='readwrite')throw Error('Missing readwrite request');
    if(window.cancelPicker)throw new DOMException('Cancelled','AbortError');
    return handle([window.targetFolder||'First']);
  };
}
async function run(){
 const browser=await chromium.launch({channel:process.env.AYELOG_TEST_CHANNEL||'chrome',headless:true});
 const page=await browser.newPage({viewport:{width:1366,height:960}});
 const errors=[];
 page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)});
 page.setDefaultTimeout(7500);
 const click=sel=>page.locator(sel).first().click();
 const wait=async sel=>page.locator(sel).first().waitFor();
 const fill=(sel,val)=>page.locator(sel).first().fill(val);
 const idle=()=>page.waitForFunction(()=>!document.querySelector('#change-folder').disabled);
 const snap=async name=>{
   if(!media)return;
   await page.waitForTimeout(120);
   await page.screenshot({path:path.join(media,name+'.png')});
 };
 try{
   await page.goto(app);
   assert.equal(await page.evaluate(()=>typeof showDirectoryPicker),'function');
   await snap('welcome');
   const unsupported=await browser.newPage();
   await unsupported.addInitScript(()=>{window.showDirectoryPicker=undefined});
   await unsupported.goto(app);
   assert(await unsupported.isDisabled('#choose-folder'));
   assert.match(await unsupported.textContent('#folder-status'),/Chrome or Edge/);
   assert(await unsupported.isVisible('#landing footer a[href="demo.html"]'));
   await unsupported.close();
   await click('#landing a[href="demo.html"]');
   await wait('.sample');
   await snap('demo');
   await click('#exit-demo');
   await page.exposeFunction('disk',disk);
   await page.addInitScript(simulatePicker);
   await page.reload();
   await page.evaluate(()=>window.cancelPicker=true);
   await click('#choose-folder');await wait('#folder-status:text("cancelled")');
   await page.evaluate(()=>{window.cancelPicker=false;window.deny=true});
   await click('#choose-folder');await wait('#folder-status:text("denied")');
   assert.deepEqual(fs.readdirSync(first),[]);
   await page.evaluate(()=>{window.deny=false;window.targetFolder='Unrelated'});
   await click('#choose-folder');await wait('#folder-status:text("other files")');
   assert.deepEqual(fs.readdirSync(path.join(root,'Unrelated')),['keep.txt']);
   await page.evaluate(()=>window.targetFolder='First');
   await click('#choose-folder');await wait('.first-run #top');await idle();
   assert(!await page.isVisible('#top [data-new]'));
   assert(await page.isVisible('footer #try-demo + a[href="AyeLog.md"]'));
   assert(await page.locator('.brief-band .brief-intro').isVisible());
   assert((await page.locator('.brief-intro').boundingBox()).y < 400);
   const instructions = ['AGENTS.md','CLAUDE.md','GEMINI.md'];
   const read = name=>fs.readFileSync(path.join(first,name),'utf8');
   for(const name of instructions) assert.match(read(name),/AyeLog\.md/);
   assert.match(read('AyeLog.md'),/Markdown-only procedure/);
   assert.match(read('DRIVE.md'),/conditional update/);
   assert.match(read('onboarding.md'),/interview: pending/);
   fs.writeFileSync(path.join(first,'onboarding.md'),'interview: deferred\n');
   await snap('first-run');
   await page.setViewportSize({width:1844,height:920});
   await snap('wide-brief');
   await page.setViewportSize({width:375,height:812});
   await snap('phone-first-run');
   assert((await page.locator('.brief-intro').boundingBox()).y < 400);
   assert(await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
   await page.setViewportSize({width:1366,height:960});
   await click('#top a[href="#workstream-updates"]');
   await click('#manage-workstreams');
   await fill('[name=name]','Print studio');
   await fill('input[name=description]','Hand-print a first collection of coastal maps.');
   await click('#workstream-form [type=submit]');
   await wait('#top [data-new=entry]');
   await idle();
   const add=async(mode,title,notes)=>{
     await click('#top [data-new=entry]');
     await page.selectOption('#compose [name=mode]',mode);
     await fill('[name=headline]',title);await fill('[name=body]',notes);
     if(mode==='entry')await snap('new-entry');
     await click('#compose [type=submit]');
     await page.locator('#compose').waitFor({state:'hidden'});
     await idle();
   };
   await add('entry','First maps shipped','I sent six prints to the gallery.');
   await add('plan','Confirm the next print run','Check stock and confirm the delivery date.');
   await add('choice','Take a second gallery order?','Compare the batch size with the time left before the exhibition.');
   await add('overview','Summary','The first batch has shipped. I need to check stock before promising a second delivery.');
   const entries=path.join(first,'entries');
   const note=path.join(entries,fs.readdirSync(entries).find(s=>s.startsWith('first-maps')));
   const edit=()=>click('.event[data-date] .edit-entry');
   await edit();await fill('[name=summary]','I sent eight prints to the gallery.');
   await snap('editor');
   await click('#edit-form [type=submit]');await page.locator('#entry-editor').waitFor({state:'hidden'});
   assert.match(fs.readFileSync(note,'utf8'),/eight[\s\S]+Version history[\s\S]+six/);
   await click('.event[data-date] .star-toggle');await page.waitForFunction(()=>!starring);
   assert.match(fs.readFileSync(note,'utf8'),/starred: true/);
   await edit();await fill('[name=summary]','Stale draft');
   fs.writeFileSync(note,fs.readFileSync(note,'utf8').replace('eight','nine'));
   await click('#edit-form [type=submit]');await wait('#edit-status:text("changed")');
   assert(!fs.readFileSync(note,'utf8').includes('Stale draft'));
   page.once('dialog',d=>d.accept());await click('#close-editor');
   await click('#refresh-log');await idle();
   assert.match(await page.locator('.event[data-date] .journal-copy').textContent(),/nine/);
   // Simulate an existing log without discovery files and with a custom owner rule.
   fs.writeFileSync(path.join(first,'AGENTS.md'),'Local guidance');
   fs.writeFileSync(path.join(first,'AyeLog.md'),read('AyeLog.md')+'\nCustom AyeLog rule\n');
   for(const name of ['GEMINI.md','CLAUDE.md'])fs.unlinkSync(path.join(first,name));
   await page.goto(app);await page.reload();await click('#choose-folder');await idle();
   assert.equal(read('AGENTS.md'),'Local guidance');
   assert.equal(read('onboarding.md'),'interview: deferred\n');
   assert.match(read('AyeLog.md'),/Custom AyeLog rule/);
   for(const name of ['GEMINI.md','CLAUDE.md'])assert.match(read(name),/AyeLog\.md/);
   await wait('.event[data-date]');
   assert.equal(await page.locator('#choices article').count(),1);
   await page.evaluate(()=>window.scrollTo(0,0));await snap('dashboard');
   await page.evaluate(()=>window.deny=true);
   await click('#change-folder');await idle();
   assert.match(await page.textContent('#offline-status'),/denied/);
   assert.equal(await page.locator('#events .event').count(),2);
   await page.evaluate(()=>window.deny=false);
   await page.evaluate(()=>window.targetFolder='Other');await click('#change-folder');await idle();
   assert.equal(await page.locator('.event').count(),0);
   assert(!fs.readFileSync(path.join(root,'Other','AyeLog.html'),'utf8').includes('Print studio'));
   for(const name of instructions)assert.match(fs.readFileSync(path.join(root,'Other',name),'utf8'),/AyeLog\.md/);
   assert(!fs.readFileSync(path.join(root,'Other','AyeLog.md'),'utf8').includes('Custom AyeLog rule'));
   await page.goto(pathToFileURL(path.join(first,'AyeLog.html')).href);
   await wait('.event[data-date]');
   await click('#change-folder');await idle();
   assert.equal(await page.locator('#events .event').count(),2);
   const before=fs.readFileSync(note,'utf8');
   await page.locator('#try-demo').scrollIntoViewIfNeeded();
   await snap('footer');
   await click('#try-demo');
   const preview=page.frameLocator('.demo-modal iframe');
   await preview.locator('#gallery-terms summary').first().click();
   await preview.locator('#gallery-terms .trail summary').click();
   await preview.locator('#gallery-terms a[href="#map-sales"]').first().click();
   await preview.locator('#map-sales .journal[open]').waitFor();
   await preview.locator('#exit-demo').click();
   await page.locator('.demo-modal').waitFor({state:'detached'});
   assert.equal(fs.readFileSync(note,'utf8'),before);
   assert.equal(read('onboarding.md'),'interview: deferred\n');
   await page.setViewportSize({width:375,height:812});
   await page.evaluate(()=>window.scrollTo(0,0));await snap('phone-dashboard');
   await click('#top [data-new=entry]');await snap('phone-entry');await page.keyboard.press('Escape');
   await click('.quick-link');await snap('phone-timeline');await click('#horizontal');await snap('phone-rail');
   await page.goto(app);
   await page.evaluate(()=>window.scrollTo(0,0));await snap('phone-welcome');
   await click('#landing a[href="demo.html"]');await snap('phone-demo');
   await click('.quick-link');await click('#horizontal');await snap('phone-demo-rail');
   assert.deepEqual(errors,[]);
   const python = process.env.PYTHON || 'python';
   execFileSync(python,['log.py','build'],{env:{...process.env,AYELOG_HOME:first,AYELOG_STATE:path.join(root,'state')}});
   await page.goto(app);await click('#choose-folder');await idle();await wait('.event[data-date]');
   assert.equal(await page.locator('#events .event').count(),2);
   const project = path.join(root,'Owner project');
   const output = execFileSync(python,['install.py','--project',project],{encoding:'utf8',
     env:{...process.env,AYELOG_HOME:first,AYELOG_STATE:path.join(root,'state')}});
   const journal = path.join(project,'Journal');
   const link = output.match(/\[Open AyeLog\]\((file:[^)]+)\)/)[1];
   assert.equal(fs.realpathSync.native(new URL(link)),fs.realpathSync.native(path.join(journal,'AyeLog.html')));
   await page.goto(link);
   await wait('#first-demo');
   assert(await page.locator('#first-demo').evaluate(el=>el.getBoundingClientRect().bottom<innerHeight));
   await click('#first-demo');
   await page.frameLocator('.demo-modal iframe').locator('#exit-demo').click();
   await page.locator('.demo-modal').waitFor({state:'detached'});
   assert.match(fs.readFileSync(path.join(journal,'onboarding.md'),'utf8'),/interview: pending/);
   assert.deepEqual(fs.readdirSync(path.join(journal,'entries')),[]);
   assert.deepEqual(errors,[]);
   console.log('Passed file:// browser, simulated permissions, disk round trip & Python compatibility');
 }catch(e){
   console.error(await page.evaluate(()=>[location.href,...[...document.querySelectorAll('[role=status]')].map(e=>e.textContent).filter(Boolean)]));
   throw e;
 }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
