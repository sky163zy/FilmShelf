'use strict';
const LibraryUI=(()=>{
 let job={}, expanded=false, allPhotos=false, selected='', page=0;
 const pane=()=>$('#libraryPane');
 const active=()=>['directory','recipes','photos','saving','stopping'].includes(job.phase);
 const photoURL=id=>(window.Handset?'/sample/':onWindows?'https://pictures.invalid/':'filmshelf://sample/')+id+'.jpg';
 const placeholder="data:image/svg+xml,"+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="420" height="280"><rect width="100%" height="100%" fill="#e7ece8"/><g fill="none" stroke="#9daea3" stroke-width="4"><rect x="178" y="115" rx="5" width="64" height="50"/><path d="M180 155l14-16 12 11 11-14 22 23"/><circle cx="200" cy="129" r="4"/></g></svg>');
 function photo(r){
   if(r.missingPhoto||!/^[A-Za-z0-9_-]+$/.test(r.photoID))return placeholder;
   return r.localPhoto?photoURL(r.photoID):`photos/${r.photoID}.jpg`;
 }
 const samples=r=>(r.samples||[]).filter(k=>/^[a-f0-9]{32}$/.test(k));
 function current(r){
   if(r.id!==selected){selected=r.id;page=0}
   const id=samples(r)[page-1];
   return id?photoURL(id):photo(r);
 }
 function hero(r){
   const count=samples(r).length+1;
   if(r.missingPhoto)return `<div class="noPhoto">${t('暂缺样片，可稍后更新','Sample unavailable. Retry the update later.')}</div>`;
   return `<button class="hero" data-action="zoom"><img src="${current(r)}" alt="${h(r.name)}">${icon('expand',17)}</button>`+
      (count>1?`<div class="sampleNav">${button('sample',icon('prev',14),t('上一张','Previous photo'),'square','data-value="-1"')}<small>${t('原文样片','Article photos')} &nbsp; ${page+1} / ${count}</small>${button('sample',icon('next',14),t('下一张','Next photo'),'square','data-value="1"')}</div>`:'');
 }
 function move(step){
   const r=byID(state.detail);
   if(!r)return;
   const count=samples(r).length+1;
   page=(page+step+count)%count;
   $('.hero img').src=current(r);
   $('.sampleNav small').textContent=t('原文样片','Article photos')+'   '+(page+1)+' / '+count;
 }
 const stamp=()=>state.updated?new Date(state.updated).toLocaleDateString(t('zh-CN','en-US')):'';
 function stage(){
   return ({directory:t('检查公开目录','Checking indexes'),recipes:t('配方与样片','Recipes and photos'),
     photos:t('下载文中样片','Article photos'),saving:t('保存到本机','Saving locally'),
     stopping:t('正在暂停','Pausing')})[job.phase]||'';
 }
 const detailCount=()=>job.total?`${job.current} / ${job.total}`:'';
 function entry(){
   const ready=state.updated||job.phase==='done';
   const label=active()?stage():job.phase==='cancelled'?t('继续下载','Resume download'):
       job.phase==='error'?t('重新获取','Retry download'):ready?t('检查更新','Check for updates'):t('获取公开配方','Get recipes');
   return button('libraryPane',icon('reload',19)+`<span>${label}<small>${active()?detailCount():'Fuji X Weekly'}</small></span>`+icon('next',14),'','syncLink');
 }
 function outcome(){
   if(active())return `<b>${stage()}<span>${detailCount()}</span></b><progress ${job.total?`value="${job.current}" max="${job.total}"`:''}></progress>
     <small>${h(job.name||'')}${job.downloaded?` · ${t('已下载样片','Images saved')} ${job.downloaded}`:''}</small>`;
   if(job.phase==='error')return `<p class="syncWarn">${h(t(job.zh,job.en))}</p>`;
   if(job.phase==='cancelled')return t('已暂停。下次获取会复用已保存的文章和样片。','Paused. Saved articles and images will be reused.');
   if(job.phase==='done'){
     const more=job.failed||job.missing;
     return `<b>${more?t('已保存可用内容','Available items saved'):t('配方库已更新','Library updated')}</b>
       <p>${t(`网站配方 ${job.count} 套，新增 ${job.added} 套，更新 ${job.changed} 套。新下载 ${job.downloaded} 张样片。`,
         `${job.count} recipes from the site, ${job.added} added, ${job.changed} updated. ${job.downloaded} photos downloaded.`)}</p>`+
       (more?`<p class="syncWarn">${t(`暂缺 ${job.failed} 篇文章、${job.missing} 项样片。稍后可重试。`,`${job.failed} articles and ${job.missing} photo requests unavailable. Retry later.`)}</p>`:'')+
       (job.skipped?`<small>${t('已跳过非公开参数文章','Skipped restricted articles')} · ${job.skipped}</small>`:'');
   }
   return state.updated?t('最近更新','Last update')+' · '+stamp():t('首次获取需要几分钟，可在后台继续浏览。','The first download takes several minutes. You can keep browsing.');
 }
 function refresh(){
   const mount=$('#syncEntry');
   if(mount)mount.innerHTML=entry();
   if(!expanded)return;
   const live=$('#syncLive');
   if(live&&active()&&job.phase!=='stopping'&&$('#pauseFetch')){
     live.innerHTML=outcome();return;
   }
   const ready=state.updated||job.phase==='done';
   const title=ready?t('更新公开配方','Update recipes'):t('获取公开配方','Get public recipes');
   const start=job.phase==='cancelled'?t('继续下载','Resume'):job.phase==='error'||job.failed||job.missing?
      t('重试','Retry'):ready?t('增量更新','Check for updates'):t('一键获取','Download all');
   pane().innerHTML=`<div class="shade" data-sync="hide"></div><section class="modal syncModal" role="dialog" aria-modal="true" aria-labelledby="syncTitle">
    <div class="modalhead">${icon('reload',21)}<h2 id="syncTitle">${title}</h2><button class="square" data-sync="hide" aria-label="${t('关闭','Close')}">${icon('close',18)}</button></div>
    <div class="syncBody"><h3>Fuji X Weekly</h3>
    <p>${t('将公开配方、拍摄参数和代表样片保存在这台电脑上。后续只获取新增、变动或缺失的内容。','Save public recipes, settings and sample photos to this computer. Later updates fetch new, modified or missing content.')}</p>
    <label><input type="checkbox" id="allSamples" ${allPhotos?'checked':''} ${active()?'disabled':''}>${t('同时下载文中全部可识别样片','Include all identifiable article photos')}</label>
    <small>${t('额外样片会占用更多空间，下载时间可能超过一小时。','Additional photos require more storage and may take over an hour.')}</small>
    <div id="syncLive" role="status">${outcome()}</div>
    <small>${t('仅供个人离线查阅。署名和原文链接见配方详情。请尊重作者权益，未经许可请勿转载。','For personal offline use. Credits and source links appear in recipe details. Respect creators’ rights and do not redistribute without permission.')}</small>
    </div><div class="modalfoot">${active()?`<button id="pauseFetch" class="secondary" data-sync="pause" ${job.phase==='stopping'?'disabled':''}>${t('暂停','Pause')}</button>
      <button class="primary" data-sync="hide">${t('后台下载','Continue in background')}</button>`:
      `<button class="secondary" data-sync="hide">${job.phase==='done'?t('完成','Done'):t('取消','Cancel')}</button><button class="primary" data-sync="start">${start}</button>`}</div></section>`;
 }
 function status(data){job=data;refresh()}
 function show(){
   expanded=true;pane().hidden=false;
   $('main').inert=$('#side').inert=true;refresh();$('#libraryPane .primary')?.focus();
 }
 function hide(){
   expanded=false;pane().hidden=true;pane().innerHTML='';
   $('main').inert=$('#side').inert=false;
   $('.syncLink')?.focus();
 }
 document.addEventListener('change',e=>{if(e.target.id==='allSamples')allPhotos=e.target.checked});
 document.addEventListener('click',e=>{
    const op=e.target.closest('[data-sync]')?.dataset.sync;
    if(!op||!expanded)return;
    if(op==='hide')hide();
    if(op==='pause'&&active()){status({phase:'stopping'});post('libraryCancel')}
    if(op==='start'&&!active()){
        status({phase:'directory'});post('librarySync',{allPhotos});
    }
 });
 document.addEventListener('keydown',e=>{if(expanded&&e.key==='Escape'){e.preventDefault();hide()}});
 return {entry,show,status,refresh,open:()=>expanded,photo,hero,current,move};
})();
window.libraryProgress=LibraryUI.status;
