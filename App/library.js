'use strict';
const LibraryUI=(()=>{
 const pane=()=>$('#libraryPane');
 const entry=()=>button('libraryPane',icon('layers',19)+'<span>'+t('导入与导出','Import & export')+'<small>JSON · CSV</small></span>'+icon('next',14),'','syncLink');
 let opened=false, working=false, job={}, scope='all', format='json', single='';
 function photo(r){
   if(r.original && /^shelf-[a-z0-9-]+$/.test(r.photoID))return 'photos/'+r.photoID+'.jpg';
   const c=Shelf.colors[Shelf.family(r.settings.filmSimulation)]||'#527a6c';
   return 'data:image/svg+xml,'+encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 200"><rect width="300" height="200" fill="#f2ebe0"/><circle cx="215" cy="61" r="36" fill="${c}"/><path d="M0 120 Q60 45 150 125T300 90V200H0" fill="${c}" opacity=".6"/><path d="M0 151Q120 196 206 133T300 126V200H0" fill="#183733" opacity=".8"/></svg>`);
 }
 function hero(r){
   return `<button class="hero" data-action="zoom"><img src="${photo(r)}" alt="${h(r.name)}">${icon('expand',17)}</button>`;
 }
 function selected(key){
   return state.rows.filter(r=>key==='all'||key==='single'&&r.id===single||
      key==='favorites'&&state.favorites.includes(r.id)||key==='local'&&r.imported||key==='examples'&&r.original);
 }
 function outcome(){
    if(working)return t('正在处理文件…','Working…');
    if(job.phase==='saved')return t(`已导出 ${job.count} 套配方。`,`Exported ${job.count} recipes.`);
    if(job.phase==='added')return t(`已添加 ${job.count} 套，跳过 ${job.skipped} 套重复配方。`,`Added ${job.count}. Skipped ${job.skipped} duplicates.`);
    if(job.phase==='error'){
       const info={storage:t('本地库异常，请先备份并检查文件。','Check local storage before importing.'),
         count:t('配方总数不能超过 1000 套。','The library limit is 1,000 recipes.'),
         size:t('文件为空或超过 4 MiB。','File is empty or over 4 MiB.'),
         columns:t('请检查表头和列数。','Check column names and count.'),
         models:t('机型名称无法识别，请核对机型筛选列表。','Check camera names against the filter list.')}[job.field];
       return `<span class="syncWarn">${job.index?t('第 '+job.index+' 条 · ','Row '+job.index+' · '):''}${info||t('操作失败，请检查格式、文件权限和空间。','Check file format, permissions and disk space.')} ${h(job.field||'')}</span>`;
    }
    return t('相同配方自动跳过，同名但参数不同的配方会分别保存。','Duplicates are skipped. Different versions keep their own entries.');
 }
 function refresh(){
   if(!opened)return;
   const scopes=[['all',t('全部配方','All recipes')],['favorites',t('我的收藏','Favorites')],['local',t('已导入','Imported')],['examples',t('原创示例','Examples')]];
   if(single)scopes.unshift(['single',t('当前配方','This recipe')]);
   const count=selected(scope).length;
   pane().innerHTML=`<div class="shade" data-file="close"></div>
   <section class="modal syncModal" role="dialog" aria-modal="true" aria-labelledby="ioTitle">
    <div class="modalhead"><h2 id="ioTitle">${t('导入与导出','Import & export')}</h2><button class="square" data-file="close" aria-label="${t('关闭','Close')}">${icon('close')}</button></div>
    <div class="syncBody">
     <h3>${t('从文件添加配方','Import from file')}</h3>
     <p>${t('支持 UTF-8 的 JSON 和 CSV，最大 4 MiB。可先导出原创示例作为模板。','UTF-8 JSON or CSV, up to 4 MiB. Export examples for a template.')}</p>
     <button class="secondary filePick" data-file="import">${t('选择配方文件…','Choose file…')}</button>
     <div id="syncLive" role="status">${outcome()}</div>
     <h3>${t('导出配方','Export recipes')}</h3>
     <div class="fileOptions">${select('ioScope',scopes.map(([k,v])=>[k,v+' · '+selected(k).length]),scope,t('范围','Scope'))}
     ${select('ioFormat',[['json','JSON'],['csv','CSV']],format,t('格式','Format'))}</div>
     <small>${t('仅交换文字和参数，不含图片、收藏状态或相机备份。请仅使用有权处理的资料。','Text and settings only. No photos, favorites or camera backups. Use only authorized material.')}</small>
    </div><div class="modalfoot"><button class="secondary" data-file="close">${t('完成','Done')}</button>
     <button class="primary" data-file="export" ${count?'':'disabled'}>${t(`导出 ${count} 套…`,`Export ${count}…`)}</button></div></section>`;
   if(working)pane().querySelectorAll('button,select').forEach(b=>b.disabled=true);
 }
 function show(id=''){
    single=id;scope=single?'single':'all';job=state.storageError?{phase:'error',field:'storage'}:{};
    opened=true;pane().hidden=false;
    $('main').inert=$('#side').inert=$('#overlay').inert=true;
    refresh();pane().querySelector('.filePick').focus();
 }
 function hide(){
    if(working)return;
    opened=false;pane().hidden=true;pane().innerHTML='';
    $('#overlay').inert=false;
    $('main').inert=$('#side').inert=!!(state.detail||state.preview);
    $(state.detail?'[data-action=shareRecipe]':'.syncLink')?.focus();
 }
 document.addEventListener('change',e=>{
    if(e.target.id==='ioScope'){scope=e.target.value;refresh()}
    if(e.target.id==='ioFormat')format=e.target.value;
 });
 document.addEventListener('click',e=>{
    const op=e.target.closest('[data-file]')?.dataset.file;
    if(!op||!opened||working)return;
    if(op==='close'){hide();return}
    working=true;refresh();
    if(op==='import')post('recipeImport');
    else post('recipeExport',{format,ids:selected(scope).map(r=>r.id)});
 });
 document.addEventListener('keydown',e=>{if(opened&&e.key==='Escape'){e.preventDefault();hide()}});
 window.libraryProgress=data=>{working=false;job=data;refresh()};
 return {entry,show,refresh,open:()=>opened,photo,hero,current:photo};
})();
