'use strict';
const $ = selector=>document.querySelector(selector);
const h = input=>String(input??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const paths={
 film:'<rect x="2" y="4" width="11" height="17" rx="1.5"/><path d="M5 4V2h6v2M5 21v1h6v-1M2 7h11M2 18h11M13 7h8a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1h-8M16 9h.25M19.5 9h.25M16 16h.25M19.5 16h.25"/>',
 layers:'<path d="m12 3 10 5-10 5L2 8zM2 12l10 5 10-5M2 16l10 5 10-5"/>',
 heart:'<path d="M20.6 5.8a5.5 5.5 0 0 0-7.8 0l-.8.9-.8-.9a5.5 5.5 0 1 0-7.8 7.8L12 22l8.6-8.4a5.5 5.5 0 0 0 0-7.8Z" transform="translate(1,0) scale(.92)"/>',
 camera:'<path d="M3 6h4l1.5-2h7L17 6h4a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2Z"/><circle cx="12" cy="13" r="4"/><path d="M4 9h1"/>',
 search:'<circle cx="10.7" cy="10.7" r="7.5"/><path d="m16.3 16.3 5 5"/>',
 grid:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
 list:'<path d="M7 5h14M7 12h14M7 19h14M2.5 5h.3M2.5 12h.3M2.5 19h.3"/>',
 next:'<path d="m9 5 7 7-7 7"/>',prev:'<path d="m15 5-7 7 7 7"/>',
 close:'<path d="M6 6l12 12M18 6 6 18"/>',down:'<path d="m6 9 6 6 6-6"/>',
 link:'<path d="m9 15 12-12M13 3h8v8M19 14v5a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7a2 2 0 0 1 2-2h5"/>',
 check:'<path d="m4 12 5 5L20 6"/>',reload:'<path d="M20 10a8 8 0 1 0-1 7M20 4v6h-6"/>',
 expand:'<path d="M15 3h6v6M9 21H3v-6M9 3H3v6M15 21h6v-6"/>'
};
function icon(name,size=18){
 return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">${paths[name]}</svg>`;
}
const state={rows:[],favorites:[],lang:'zh',layout:'grid',query:'',tone:'all',source:'all',body:'all',view:'all',sort:'default',
 detail:null,tab:'slots',slot:'C1',chosen:null,shared:true,device:null,connection:{status:'offline',model:''},backups:[],preview:null,busy:'',error:'',success:'',zoom:false};
function t(zh,en){
 const v=state.lang==='zh'?zh:en;
 return onWindows&&typeof v==='string'?v.replaceAll('⌘','Ctrl+').replaceAll('Mac','PC').replaceAll('访达','资源管理器').replaceAll('Finder','File Explorer'):v;
}
const byID=id=>state.rows.find(r=>r.id===id);
const onWindows=!!window.chrome?.webview;
const post=(action,data={})=>(onWindows?window.chrome.webview:window.webkit.messageHandlers.shelf).postMessage({action,...data});
const remember=()=>post('prefs',{favorites:state.favorites,lang:state.lang,layout:state.layout,sort:state.sort,body:state.body});
const picked=(b)=>b?' active':'';
function button(action,body,title='',clazz='',extra=''){
 return `<button type="button" class="${clazz}" data-action="${action}" ${title?'aria-label="'+h(title)+'" title="'+h(title)+'"':''} ${extra}>${body}</button>`;
}
function heart(r) {
 const saved=state.favorites.includes(r.id);
 return button('favorite',icon('heart',21),saved?t('取消收藏','Remove favorite'):t('收藏','Favorite'),'heart'+picked(saved),`data-id="${r.id}" aria-pressed="${saved}"`);
}
const photo=r=>LibraryUI.photo(r);
const options=(list,current)=>list.map(([key,text])=>`<option value="${h(key)}" ${key===current?'selected':''}>${h(text)}</option>`).join('');
const select=(id,items,current,title)=>`<label class="select"><select id="${id}" aria-label="${title}">${options(items,current)}</select>${icon('down',15)}</label>`;
const heading=view=>view==='all'?t('全部配方','All recipes'):view==='favorites'?t('我的收藏','Favorites'):view==='studio'?t('RAW 冲洗','RAW Studio'):h(view);
function sidebar(){
 const counts={},available=Shelf.modelRows(state.rows,state);
 for(const r of available){
   const f=Shelf.family(r.settings.filmSimulation);
   counts[f]=(counts[f]||0)+1;
 }
 const nav=(key,mark,count)=>button('navigate',mark+`<span>${heading(key)}</span><small>${count}</small>`,'','nav'+picked(state.view===key),`data-value="${key}"`);
 $('#side').innerHTML=`<div class="brand">${icon('film',36)}${t('胶片库','FilmShelf')}</div>
 <div class="navigation">
 ${nav('all',icon('layers',21),available.length)}
 ${nav('favorites',icon('heart',21),available.filter(r=>state.favorites.includes(r.id)).length)}
 ${nav('studio',icon('raw',21),onWindows?'Ctrl+3':'⌘3')}
 <h3>${t('胶片模拟','Film simulations')}</h3>
 ${Object.entries(Shelf.colors).filter(([key])=>counts[key]).map(([key,c])=>nav(key,`<i class="dot" style="background:${c}"></i>`,counts[key])).join('')}</div>
 <footer><div id="syncEntry">${LibraryUI.entry()}</div>${Bodies.footer()}
 <div class="lang">${button('language','中','中文',picked(state.lang==='zh'),'data-value="zh"')}${button('language','EN','English',picked(state.lang==='en'),'data-value="en"')}</div></footer>`;
}
function tabs(items,current,action){
 return items.map(([key,label])=>button(action,label,'','tab'+picked(key===current),`data-value="${key}"`)).join('');
}
function header(){
 const cam=state.view==='camera';
 let right=cam?Bodies.toolbar():
 `<div class="headSearch">${Bodies.filterMenu()}<label class="search">${icon('search',20)}<input type="search" id="search" placeholder="${t('搜索配方','Search recipes')}" aria-label="${t('搜索配方','Search recipes')}" value="${h(state.query)}" autocomplete="off" spellcheck="false"></label></div>`;
 let tools=cam?tabs([['slots',t('配方','Recipes')],['backups',t('备份','Backups')]],state.tab,'camtab'):
 tabs([['all',t('全部','All')],['color',t('彩色','Color')],['mono',t('黑白','B&W')]],state.tone,'tone')+`<div class="toolbar">
 ${select('source',[['all',t('全部类型','All types')],['still',t('静态摄影','Still photos')],['double',t('多重曝光','Multi-exposure')],['group-Video',t('视频配方','Video')],['group-IR',t('全光谱红外','Infrared')],...['VI','V','IV','III','II','I','Bayer','GFX','EXR'].map(k=>['group-'+k,/^[IV]+$/.test(k)?'X-Trans '+k:k]),['approx',t('近似适配','Approximations')]].filter(([k])=>k!=='approx'||state.body==='all'),state.source,t('配方类型','Type'))}
 ${select('sort',[['default',t('默认排序','Default order')],['date',t('最新发布','Newest first')],['alpha',t('名称 A–Z','Name A–Z')]],state.sort,t('排序','Sort'))}
 ${button('layout',icon('grid',17),t('网格','Grid'),'square'+picked(state.layout==='grid'),'data-value="grid"')}
 ${button('layout',icon('list',17),t('列表','List'),'square'+picked(state.layout==='list'),'data-value="list"')}</div>`;
 $('#head').innerHTML=`<div class="top"><h1>${cam?t('我的相机','My camera'):heading(state.view)}</h1>${right}</div><div class="line">${tools}</div>`;
}
function gallery(){
 const list=Shelf.filter(state.rows,state);
 if(!list.length){
    $('#content').innerHTML=`<div class="empty">${icon(state.view==='favorites'?'heart':'search',34)}<h2>${state.body==='USB'&&!Bodies.model()?t('请连接一台相机','Connect a camera'):state.view==='favorites'&&!state.favorites.length?t('还没有收藏','No favorites yet'):t('没有匹配的配方','No matches')}</h2>
    ${button('clearFilters',t('查看全部配方','See all recipes'),'','secondary','data-value="all"')}</div>`;
    return;
 }
 $('#content').innerHTML=`<div class="${state.layout}">${list.map(r=>{
    return `<article>${button('detail',`<img loading="lazy" draggable="false" src="${photo(r)}" alt=""><div class="caption"><strong>${h(r.name)}</strong><p>${h(r.zh)} <span>·</span> ${t('基于 ','')}${h(r.settings.filmSimulation)}</p>${Bodies.badge(r)}</div>`,r.name+' · '+r.zh,'tile',`data-id="${r.id}"`)}
    ${heart(r)}</article>`;
 }).join('')}</div><div class="credit">${t('共','')} ${list.length} ${t('套配方','recipes')} · ${state.rows.every(r=>r.original)?t('FilmShelf 原创示例 · 配图为色彩示意','FilmShelf originals · Color illustrations'):t('配方与样片来源','Recipes and images via')+' Fuji X Weekly'}<br>${t('独立项目，与富士及 Fuji X Weekly 无隶属关系。冲洗效果为模拟，写入相机前请先备份。','Independent project, unaffiliated with Fujifilm or Fuji X Weekly. Simulated rendering. Back up before USB writes.')}</div>`;
}
function params(values,keys) {
 return `<dl>${keys.filter(k=>values[k]!=null).map(k=>`<div><dt>${h(Shelf.label(k,state.lang))}</dt><dd>${h(Shelf.value(k,values[k],state.lang))}</dd></div>`).join('')}</dl>`;
}
const controls=Object.keys(Shelf.labels).filter(k=>k!=='name'&&!Shelf.shooting.includes(k));
function detail(){
 const r=byID(state.detail);
 $('main').inert=$('#side').inert=!!(r||state.preview||LibraryUI.open());
 if(!r){$('#overlay').innerHTML='';return}
 if(state.zoom){
    $('#overlay').innerHTML=`<div class="zoom" data-action="zoom"><img src="${LibraryUI.current(r)}" alt="${h(r.name)}">${button('zoom',icon('close',26),t('收起','Close'),'zoomclose')}</div>`;
    return;
 }
 const notes=t(r.notesZH,r.notes);
 const info=(settings,label)=>`<h3>${label}</h3>${params(settings,Bodies.menuKeys(Bodies.activeModel()))}
 ${Shelf.shooting.some(k=>k in settings)?`<h3>${t('拍摄建议 · 手动设置','Shooting notes · Set manually')}</h3>${params(settings,Shelf.shooting)}`:''}`;
 const group=r.approximate?t('近似适配','Approximate'):r.groups.map(g=>/^[IV]+$/.test(g)?'X-Trans '+g:({IR:t('全光谱红外','Full spectrum'),Video:t('视频','Video')})[g]||g).join(' / ');
 const raw=r.settingsRaw?.length?`<details class="sourceParams"><summary>${t('原文参数','Source settings')}</summary><div>${r.settingsRaw.map(h).join('<br>')}</div></details>`:'';
 $('#overlay').innerHTML=`<div class="shade" data-action="close"></div><div class="modal" role="dialog" aria-modal="true" aria-label="${h(r.name)}">
 <div class="modalhead">${button('close',icon('close',20),t('关闭','Close'),'square')}<span>${group}</span><div class="toolbar">${button('language',t('EN','中文'),t('Switch to English','切换为中文'),'square small',`data-value="${t('en','zh')}"`)}${heart(r)}${button('prev',icon('prev',16),t('上一款','Previous'),'square')}${button('next',icon('next',16),t('下一款','Next'),'square')}</div></div>
 <div class="detailbody"><div class="story">${LibraryUI.hero(r)}
 <h2>${h(r.name)}</h2><div class="sub">${h(r.zh)}</div>
 <p>${h(t(r.zhText,r.enText))}</p>${notes.map(n=>`<p class="note">${h(n)}</p>`).join('')}
 ${!r.localPhoto&&r.photoID!==r.id?`<p class="sub">${t('样片与同文主配方共用，仅供参考。','Reference image shared with the main recipe in the same article.')}</p>`:''}
 <small>${h(r.author)} · ${h(r.date)}</small>
 ${r.original?t('原创配方 · 示意图','Original recipe · Illustration'):button('article','Fuji X Weekly '+icon('link',13),t('在浏览器打开原文','Open source in browser'),'source',`data-id="${r.id}"`)}</div>
 <div class="params">${Bodies.explanation(r)}${info(Shelf.settingsFor(r,Bodies.activeModel()),r.secondSettings?t('第一次曝光','First exposure'):t('图像质量设置','Image quality settings'))}
 ${r.secondSettings?info(r.secondSettings,t('第二次曝光 · 手动设置','Second exposure · Manual')):''}${raw}</div></div>
 <div class="modalfoot"><small id="cameraFootnote">${Bodies.footnote(r)}</small>
 ${button('useRecipe',icon('raw')+t('套用到照片','Try on photo'),'','secondary trylook',`data-id="${r.id}"`)}
 ${button('assign',icon('camera')+Bodies.actionLabel(),'','primary',`data-id="${r.id}"${Bodies.canUse(r)?'':' disabled'}`)}</div></div>`;
}
function changeDetail(step){
 const list=state.view==='camera'?state.rows.filter(r=>Shelf.supports(r,Bodies.activeModel(),state.connection.firmware)):
   state.view==='studio'?StudioUI.matches():Shelf.filter(state.rows,state);
 const index=list.findIndex(r=>r.id===state.detail);
 if(list.length){state.detail=list[(index+step+list.length)%list.length].id;detail()}
}

const guide=()=>t('将机身「连接设定 → 连接模式」设为「USB RAW 转换/备份恢复」。使用数据线直连 Mac，打开相机并退出其他相机软件。','Set Connection Setting → Connection Mode to USB RAW CONV./BACKUP RESTORE. Connect directly to the Mac with a data cable, turn on the camera and quit other camera apps.');
function cameraNote(){
 const p=Bodies.profile();
 const fw=p.exact?t(' · 固件 ',' · Firmware ')+p.exact:p.min?t(' · 固件 ≥ ',' · Firmware ≥ ')+p.min:'';
 const type=Bodies.direct()?t('配方档位备份','Recipe bank backup'):t('整机设置备份','Full settings backup');
 return `<b>${Bodies.range()} · ${type}${h(fw)}</b><br>${t('USB 写入为实验功能，写入前会自动备份。若读取值与机内不符，请取消操作。传输时请勿关机或拔线。','Experimental USB transfer. A backup is saved before writing. Cancel if values differ from the camera. Keep power and USB connected.')}`;
}
function slotList(){
 const slots=state.device?.slots||[];
 return `<div class="slots">${Array.from({length:Bodies.count()},(_,i)=>{
  const key='C'+(i+1),s=slots.find(x=>x.slot===key);
  const detail=s?`<strong>${h(s.name||s.filmSimulation)}</strong><small>${h(s.filmSimulation)} · ${h(Shelf.value('whiteBalance',s.whiteBalance,state.lang))}</small>`:
    `<strong>${t('自定义设置','Custom setting')} ${i+1}</strong><small>${t('尚未读取','Not read')}</small>`;
  return button('slot',`<b>${key}</b><div>${detail}</div>${key===state.slot?icon('check',16):''}`,'','slot'+picked(key===state.slot),`data-value="${key}"`);
 }).join('')}</div>`;
}
function assignment(){
 const choice=byID(state.chosen),r=Bodies.eligible(choice)?choice:null, current=state.device?.slots.find(x=>x.slot===state.slot);
 const list=[['',t('选择本地配方','Choose a recipe')],...state.rows.filter(Bodies.eligible).map(r=>[r.id,r.name+'  ·  '+r.zh])];
 let html=`<div class="sectionLine"><h2>${state.slot} <span>${t('配方分配','Recipe assignment')}</span></h2>${button('browseModel',t('查看适用配方','Browse recipes')+icon('next',14),'','source')}</div>${select('choose',list,state.chosen,t('选择配方','Recipe'))}`;
 if(r){
   const v=Shelf.settingsFor(r,Bodies.model()), conflict=Shelf.conflicts(v,state.device?.slots||[],state.slot);
   html+=`<div class="chosen"><img src="${photo(r)}" alt=""><div><strong>${h(r.name)}</strong><p>${h(r.zh)}</p>
   ${button('detail',t('查看参数','See settings'),'','source',`data-id="${r.id}"`)}</div></div>`;
   const canShift=v.whiteBalance&&v.whiteBalance!=='Custom'&&v.wbRed!=null&&v.wbBlue!=null;
   if(canShift&&!Bodies.direct()&&!Bodies.isT3())html+=`<p class="note">${t('白平衡偏移请在相机上手动设置','Set the WB shift manually')} · R ${h(v.wbRed)} / B ${h(v.wbBlue)}</p>`;
   if(canShift&&Bodies.isT3())html+=`<label class="share"><input id="shared" type="checkbox" ${state.shared?'checked':''}>${t('同步此白平衡模式的共享偏移','Include the shared WB shift')} · R ${h(v.wbRed)} / B ${h(v.wbBlue)}</label>
   <p class="sub">${state.shared?t('同一白平衡模式下的其他档位也可能受影响。','Other slots with the same white balance mode may change.'):t('保留机内偏移，成色可能与配方不同。','Retaining camera shifts can alter the look.')}</p>`;
   if(Bodies.isT3()&&conflict.length&&state.shared)html+=`<p class="warning">${t('白平衡偏移将同时影响','Shared shifts will affect')} ${conflict.join(', ')}</p>`;
   if(r.approximate||v.whiteBalance==='Custom'){
     html+=t(r.notesZH,r.notes).map(n=>`<p class="note">${h(n)}</p>`).join('');
   }
   if(r.secondSettings)html+=`<p class="note">${t('仅写入第一次曝光，另一次请手动完成。','Only the first exposure is sent. Set up the second manually.')}</p>`;
   html+=button('preview',t('读取相机并预览更改','Read camera and preview changes')+icon('next',16),'','primary','id="preview"'+(Bodies.writable()?'':' disabled'));
 } else html+=`<p>${t('可以先在配方库打开一款配方，点击「分配到相机」，再选择左侧档位。','You can also open a recipe in the library, click Assign to camera and choose a slot here.')}</p>`;
 if(current)html+=`<h3>${t('机内现有设置','Current camera settings')}</h3>${params(current,['name',...controls])}`;
 return html;
}
function backupList(){
 return `<div class="backupintro"><div><h2>${Bodies.direct()?t('配方档位备份','Recipe bank backups'):t('相机设置备份','Camera settings backups')}</h2><p>${Bodies.direct()?t('仅可恢复同机身、同固件的配方字段。恢复前请核对每个档位的差异。','Only recipe fields from this body and firmware can be restored. Review all bank changes first.'):t('仅供同一机身和固件恢复。恢复会覆盖整份机身设置，请先核对差异。','Restore on the same camera and firmware only. Review changes before restoring the entire configuration.')}</p></div>${button('finder',t('在访达中显示','Show in Finder'),'','secondary')}</div>`+
 (state.backups.length?state.backups.map(name=>{
 const kind=name.split('_')[1];
 const type={before:t('写入前','Before write'),read:t('读取','Read'),verified:t('回读验证','Verified'),check:t('待核对','Check')}[kind];
 return `<div class="backup"><div><strong>${h(name.slice(0,8).replace(/(....)(..)(..)/,'$1-$2-$3'))}　${h(name.slice(9,15).replace(/(..)(..)(..)/,'$1:$2:$3'))}　·　${type}</strong><small>${h(name)}</small></div>${button('restore',t('预览恢复','Preview restore'),'','secondary',`data-file="${h(name)}"`+(Bodies.writable()?'':' disabled'))}</div>`;
 }).join(''):`<div class="empty">${icon('camera',34)}<h2>${t('还没有本地备份','No backups yet')}</h2><p>${t('读取相机后，备份会保存在这台 Mac 上。','Reading the camera saves a backup to this Mac.')}</p></div>`);
}
function camera(){
 let msg='';
 if(state.error)msg=`<div role="alert" class="warning">${h(state.error)}</div>`;
 if(state.success)msg=`<div class="note">${h(state.success)}</div>`;
 msg+=Bodies.panel();
 if(state.tab==='backups'){
   const unavailable=Bodies.model()?t('此机型暂不支持 USB 备份和恢复。','USB backup and restore are unavailable on this model.'):t('连接相机后显示对应备份。','Connect your camera to view matching backups.');
   $('#content').innerHTML=msg+(Bodies.transferable()?backupList():`<div class="waiting"><div>${icon('save',32)}<h2>${unavailable}</h2>${button('finder',t('打开本地备份文件夹','Open backup folder'),'','secondary')}</div></div>`);return;
 }
 if(!Bodies.model()){$('#content').innerHTML=msg+Bodies.noDevice();return}
 if(!Bodies.transferable()){$('#content').innerHTML=msg+Bodies.overview();return}
 $('#content').innerHTML=msg+`<div class="camera-layout">${slotList()}<div class="assign">${assignment()}<p class="sub disclaimer">${cameraNote()}</p></div></div>`;
}
function previewModal(p){
 const restore=state.tab==='backups';
 const title=restore?(Bodies.direct()?t('预览档位恢复','Review bank restore'):t('预览整机恢复','Preview full restore')):state.slot+' · '+h(byID(state.chosen)?.name)+'　'+h(byID(state.chosen)?.zh);
 const notices=t(p.warnings,p.warningsEN)||[];
 const diff=p.changes.map(c=>`<tr><th>${h(Shelf.label(c.field,state.lang))}</th><td>${h(Shelf.value(c.field,c.before,state.lang))}</td><td>${h(Shelf.value(c.field,c.after,state.lang))}</td></tr>`).join('');
 $('#overlay').innerHTML=`<div class="shade"></div><div class="modal review" role="dialog" aria-modal="true"><div class="modalhead">${button('dismiss',icon('close'),t('取消','Cancel'),'square')}<h2>${title}</h2></div>
 <div class="changes"><p>${t('尚未写入。请在 5 分钟内核对以下改动。','Nothing has been written. Review these changes within five minutes.')}</p>
 ${diff?`<table><thead><tr><th>${t('参数','Setting')}</th><th>${t('当前','Current')}</th><th>${t('写入后','Proposed')}</th></tr></thead><tbody>${diff}</tbody></table>`:`<p class="note">${t('设置已一致，无需写入。','No settings need to change.')}</p>`}
 ${notices.map(n=>`<p class="warning">${h(n)}</p>`).join('')}</div>
 <div class="modalfoot">${button('dismiss',t('取消','Cancel'),'','secondary')}
 ${p.token&&diff?button('commit',restore?(Bodies.direct()?t('恢复配方档位…','Restore recipe banks…'):t('恢复整份设置…','Restore all settings…')):t('确认并写入…','Write to camera…'),'','primary'):''}</div></div>`;
}
function render(reset=true){
 document.documentElement.lang=t('zh-Hans','en');
 const top=$('#content').scrollTop;
 document.body.classList.toggle('studio',state.view==='studio');
 if(state.view==='studio')StudioUI.render();
 else {sidebar();header();if(state.view==='camera')camera();else gallery()}
 $('#content').scrollTop=reset?0:top;
 detail();
 if(state.preview)previewModal(state.preview);
}
function usb(action,params={}){
 if(state.busy)return;
 if(!Bodies.transferable())return;
 state.busy=action;state.error='';state.success='';
 const label=action==='commit'?t('正在写入并回读，请勿断开相机…','Writing and verifying. Do not disconnect…'):
  action==='backups'?t('读取备份列表…','Loading backups…'):t('正在读取相机设置…','Reading camera settings…');
 $('#status').textContent=label;$('#status').hidden=false;
 post(action,params);
}
window.usbResult=function(result){
 const action=state.busy;
 state.busy='';$('#status').hidden=true;
 if(result.code==='cancel')return;
 state.preview=null;
 if(!result.ok){
    if(action!=='backups')state.device=null;
    if(result.code==='changed'){
       if(action==='commit')state.error=t('连接发生变化，无法确认写入结果。请重新连接并读取机内设置，勿直接重试。','The connection changed. The write could not be verified. Reconnect and read the camera before trying again.');
       else if(state.tab==='backups'&&Bodies.transferable())usb('backups');
    }else state.error=t(result.error,result.errorEN)||result.error;
 }else if(action==='backups')state.backups=Bodies.transferable()?result.backups:[];
 else {
    state.device=result;
    if(result.firmware)state.connection.firmware=result.firmware;
    if(action==='read'||action==='commit'){
        state.tab='slots';
        state.success=action==='read'?Bodies.range()+t(' 已读取，备份已保存到本机。',' read and backed up on this Mac.'):
         t('已写入，回读核对通过。请在机内重新选择档位并检查参数。','Write verified. Reselect the slot and check the settings on your camera.');
    }else state.preview=result;
 }
 render();
};
function navigate(view,tab='slots'){
 Object.assign(state,{view,tone:'all',source:'all',query:'',detail:null,error:'',success:'',zoom:false,tab});
 render();
}
window.shortcut=function(key){
 if(state.busy||state.preview||StudioUI.blocked()||LibraryUI.open())return;
 if(key==='open'){StudioUI.open(state.detail);return}
 if(key==='find'){
   if(state.view==='studio'&&!state.detail){$('#lookSearch').select();return}
   if(state.view==='camera'||state.detail)navigate('all');
   $('#search').select();return;
 }
 navigate(key);
};
document.addEventListener('click',event=>{
 const el=event.target.closest('[data-action]');
 if(!el||state.busy||LibraryUI.open())return;
 const {action,id,value,file}=el.dataset;
 if(state.preview&&!['dismiss','commit'].includes(action))return;
 if(state.detail&&!el.closest('#overlay'))return;
 switch(action){
 case 'libraryPane':LibraryUI.show();break;
 case 'sample':LibraryUI.move(Number(value));break;
 case 'useRecipe':StudioUI.useRecipe(id);break;
 case 'navigate':navigate(value);break;
 case 'language':state.lang=value;remember();render(false);break;
 case 'tone':state.tone=value;render();break;
 case 'layout':state.layout=value;remember();render();break;
 case 'favorite':
    state.favorites=state.favorites.includes(id)?state.favorites.filter(k=>k!==id):[...state.favorites,id];
    remember();render(false);break;
 case 'detail':state.detail=id;detail();break;
 case 'article':post('article',{id});break;
 case 'next':changeDetail(1);break;
 case 'prev':changeDetail(-1);break;
 case 'close':state.detail=null;detail();break;
 case 'zoom':state.zoom=!state.zoom;detail();break;
 case 'camera':navigate('camera');break;
 case 'rescan':post('rescan');break;
 case 'browseModel':if(Bodies.model()){state.body='USB';remember()}navigate('all');break;
 case 'clearFilters':state.body='all';remember();navigate('all');break;
 case 'assign':if(!Bodies.canUse(byID(id)))break;state.chosen=id;state.shared=true;navigate('camera');break;
 case 'slot':state.slot=value;state.success='';state.error='';render(false);break;
 case 'read':usb('read');break;
 case 'camtab':state.tab=value;state.success=state.error='';render();if(value==='backups')usb('backups');break;
 case 'finder':post('finder');break;
 case 'restore':usb('restorePreview',{backup:file});break;
 case 'preview':usb('preview',{slot:state.slot,id:state.chosen,shared:state.shared});break;
 case 'dismiss':state.preview=null;render(false);break;
 case 'commit':usb('commit',{token:state.preview.token});break;
 }
});
document.addEventListener('change',({target:el})=>{
 if(el.id==='bodyFilter'){
   state.body=el.value;state.source='all';remember();
   if(state.view==='studio'){StudioUI.refreshPicker();return}
   if(!['favorites','all'].includes(state.view))state.view='all';
   render();
 }
 if(el.id==='source'){state.source=el.value;render()}
 if(el.id==='sort'){state.sort=el.value;remember();render()}
 if(el.id==='choose'){state.chosen=el.value;state.shared=true;state.error=state.success='';render(false)}
 if(el.id==='shared'){state.shared=el.checked;render(false)}
});
document.addEventListener('input',({target:el})=>{
 if(el.id==='search'){state.query=el.value;gallery();$('#content').scrollTop=0}
});
document.addEventListener('keydown',e=>{
 if(state.busy||LibraryUI.open())return;
 if(e.key==='Escape'){
   if(state.preview){state.preview=null;render(false)}
   else if(state.zoom){state.zoom=false;detail()}
   else if(state.detail){state.detail=null;detail()}
 }else if(state.detail&&!state.zoom){
   if(e.key==='ArrowLeft')changeDetail(-1);
   if(e.key==='ArrowRight')changeDetail(1);
 }
});
window.libraryUpdated=function(data){
 // Preserve open export dialogs and in-flight camera operations. Their next
 // regular render uses the new catalog without dismissing the active UI.
 applyShelf(data);
 if(state.view==='studio'){
   if(!StudioUI.blocked()&&!state.detail)StudioUI.refreshPicker();
 }else if(!state.preview&&!state.busy)render(false);
 LibraryUI.refresh();
};
window.startShelf=function(data){
 applyShelf(data);
 render();
};
function applyShelf(data){
 if(data.syncStatus)LibraryUI.status(data.syncStatus);
 const picks=['kodachrome-64','kodak-gold-200','kodak-portra-400-v2','cinematic-negative','fujicolor-pro-400h','ilford-hp5-plus','mccurry-kodachrome','vintage-eterna','kodak-vision3-250d'];
 const rank=r=>{const i=picks.indexOf(r.id);return i<0?picks.length:i};
 data.rows.sort((a,b)=>rank(a)-rank(b));
 Object.assign(state,data);
 state.modelCounts={};
 for(const r of state.rows)for(const model of r.models)state.modelCounts[model]=(state.modelCounts[model]||0)+1;
 if(!['all','USB'].includes(state.body)&&!state.modelCounts[state.body])state.body='all';
}

if(onWindows){
 const channel=window.chrome.webview;
 channel.addEventListener('message',e=>{
   const {event,data}=e.data||{};
   if(!['startShelf','cameraChanged','photoEvent','usbResult','shortcut','libraryProgress','libraryUpdated'].includes(event))return;
   if(event!=='startShelf'){window[event](data);return}
   try{
     window.startShelf(data);
     post('rendered',{count:state.rows.length});
   }catch(err){
     post('startupError',{message:String(err.message||err).slice(0,250)});
   }
 });
 document.addEventListener('keydown',e=>{
   if(!e.ctrlKey||e.altKey||e.shiftKey)return;
   const k={1:'all',2:'camera',3:'studio',f:'find',o:'open'}[e.key.toLowerCase()];
   if(k){e.preventDefault();window.shortcut(k)}
 });
 // cameras.js and studio.js are deferred scripts following ui.js. A fast
 // local response must not invoke render() until both have initialized.
 document.addEventListener('DOMContentLoaded',()=>{
   if(typeof Bodies==='undefined'||typeof StudioUI==='undefined'){
     post('startupError',{message:'Missing camera or photo UI module.'});return;
   }
   post('ready');
 },{once:true});
}
