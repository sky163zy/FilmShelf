'use strict';

Object.assign(paths,{
 raw:'<rect x="2.5" y="3.5" width="19" height="17" rx="2.5"/><circle cx="8" cy="9" r="1.8"/><path d="m3 17 5-4 3 2 5-6 5 6"/>',
 open:'<path d="M3 18V6a1 1 0 0 1 1-1h6l2 2h7a1 1 0 0 1 1 1v2M3 18l3-7h16l-3 8H4Z"/>',
 save:'<path d="M12 3v12m-5-5 5 5 5-5M3 15v4a1 1 0 0 0 1 1h16a1 1 0 0 0 1-1v-4"/>',
 compare:'<path d="M12 3v18M8 9l-3 3 3 3m8-6 3 3-3 3"/>',
 info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5v.2"/>'
});

const StudioUI=(()=>{
 let files=new PhotoSet();
 let selected='', query='', favoritesOnly=false, compare='after', point=50;
 let serial=0, pair=null, dialog='', uniform=true, scope='checked';
 const sizes={mode:'original',edge:2048,w:1920,h:1080,quality:92};
 const current=()=>{
   const prior=byID(files.active?.recipe||selected);
   if(prior&&(files.active||Shelf.supports(prior,Shelf.selectedModel(state))))return prior;
   return Shelf.modelRows(state.rows,state)[0]||prior||state.rows[0];
 };
 const jpeg=src=>'data:image/jpeg;base64,'+src;
 const disabled=should=>should?' disabled':'';
 const blocked=()=>!!dialog;
 const visible=()=>state.view==='studio';
 const nameOf=r=>h(r.name)+' · '+h(r.zh);
 const scrollTo=(el)=>el?.scrollIntoView({block:'nearest',inline:'nearest'});
 const matches=()=>Shelf.filter(state.rows,{query,body:state.body,connection:state.connection,view:favoritesOnly?'favorites':'all',favorites:state.favorites,sort:state.sort});

 function recipes(reveal=false){
   const rows=matches(), key=current().id;
   $('#lookList').innerHTML=rows.map(r=>button('pickLook',
       `<img draggable="false" loading="lazy" src="${photo(r)}" alt=""><span><strong>${h(r.name)}</strong><small>${h(r.zh)}</small></span>`,
       r.name+' · '+r.zh,'look'+picked(key===r.id),`data-id="${r.id}" aria-pressed="${key===r.id}"`)).join('')||
       `<p class="noLooks">${t('没有匹配的配方','No matching recipes')}</p>`;
   $('#lookCount').textContent=rows.length;
   if(reveal)scrollTo($('.look.active'));
 }
 function side(){
   $('#side').innerHTML=`<div class="backRow">
      ${button('navigate',icon('prev',16)+t('配方库','Library'),'','backLibrary','data-value="all"')}
      ${button('language',t('EN','中'),t('Switch to English','切换为中文'),'square',`data-value="${t('en','zh')}"`)}
   </div>
   <div class="lookBar"><h2>${t('选择配方','Recipes')} <small id="lookCount"></small></h2>
      ${button('onlyFavorites',icon('heart',19),t('只看收藏','Favorites only'),'heart'+picked(favoritesOnly),`aria-pressed="${favoritesOnly}"`)}
   </div>
   ${Bodies.filterMenu()}
   <label class="search">${icon('search',17)}<input type="search" id="lookSearch" value="${h(query)}" placeholder="${t('搜索配方','Search recipes')}" aria-label="${t('搜索配方','Search recipes')}" autocomplete="off" spellcheck="false"></label>
   <div id="lookList"></div>`;
   recipes(true);
 }
 function head(){
   const p=files.active;
   $('#head').innerHTML=`<div class="top">
    <h1>${heading('studio')}</h1>
    <div class="rawActions">${button('importPhotos',icon('open')+t(p?'添加照片':'打开照片',p?'Add photos':'Open photos'),t('可多选 · ⌘O','Select multiple · ⌘O'),'secondary')}
    ${button('exportPhotos',icon('save')+t('导出 JPEG','Export JPEG'),'','primary',disabled(!p))}</div></div>`;
 }
 function caption(){
   const r=current();
   return `<div class="applied"><i class="dot" style="background:${Shelf.colors[Shelf.family(r.settings.filmSimulation)]||'#838583'}"></i>
     <span title="${nameOf(r)}">${nameOf(r)}</span>${button('detail',icon('info',17),t('查看配方','View recipe'),'info',`data-id="${r.id}"`)}
     <small>${r.groups.includes('IR')?t('仅模拟色调，不含红外滤镜效果','Color preview only · infrared filter required'):r.secondSettings?t('仅模拟第一次曝光','First exposure only'):t('本地模拟，色彩与机内直出有差异','Local simulation · colors differ from in-camera JPEGs')}</small></div>`;
 }
 function welcome(){
   const available=Shelf.modelRows(state.rows,state);
   const examples=[available[2]||current(),available[6]||current(),current()];
   return `<div class="studioIntro">
      <div class="prints" aria-hidden="true">${examples.map(r=>`<img src="${photo(r)}" alt="" draggable="false">`).join('')}</div>
      <h2>${t('用你的照片试试配方','Try a recipe on your photos')}</h2>
      <p>${t('一次可打开多张富士 RAF，滑动对比效果，批量导出 JPEG。','Open Fujifilm RAF files, compare looks and export JPEGs in a batch.')}</p>
      ${button('importPhotos',icon('open',20)+t('选择照片','Choose photos')+(onWindows?'<kbd>Ctrl+O</kbd>':'<kbd>⌘O</kbd>'),'','primary')}
      <small>RAF &nbsp;·&nbsp; JPEG &nbsp;·&nbsp; PNG &nbsp;·&nbsp; ${onWindows?'':'HEIC &nbsp;·&nbsp; '}TIFF</small>
    </div>${caption()}`;
 }
 const modes=()=>[['before',t('原图','Original')],['split',t('滑动对比','Compare')],['after',t('配方效果','Recipe')]];
 function comparison(){
   $('#modes').innerHTML=modes().map(([key,label])=>button('compare',(key==='split'?icon('compare',15):'')+label,
     key==='before'?t('系统解码，未套用配方','System decode without recipe'):'','segment'+picked(compare===key),`data-value="${key}" aria-pressed="${compare===key}"`)).join('');
   if(!$('#viewPair'))return;
   $('#viewPair').dataset.mode=compare;
   $('#viewPair').style.setProperty('--split',point+'%');
 }
 function fit(){
   const well=$('#rawStage'), canvas=$('#viewPair');
   if(!well||!canvas||!pair?.width)return;
   const scale=Math.min(well.clientWidth/pair.width,well.clientHeight/pair.height);
   canvas.style.width=Math.round(pair.width*scale)+'px';
   canvas.style.height=Math.round(pair.height*scale)+'px';
 }
 const observer=new ResizeObserver(fit);
 function preview(){
   const p=files.active;
   if(!p||!visible())return;
   const stage=$('#rawStage');
   $('#sourceSize').textContent=p.width?`${p.width} × ${p.height}`:'';
   if(!pair){
     stage.innerHTML=`<div class="working"><span></span>${t('正在冲洗照片…','Developing photo…')}</div>`;
   }else if(pair.zh){
     stage.innerHTML=`<div class="problem">${icon('raw',32)}<p>${h(t(pair.zh,pair.en))}</p>${button('retryPhoto',icon('reload',14)+t('重试','Try again'),'','secondary')}</div>`;
   }else{
     stage.innerHTML=`<div id="viewPair">
       <img id="beforeImage" alt="${t('原图','Original')}" draggable="false"><img id="afterImage" alt="${t('配方效果','Recipe')}" draggable="false">
       <span class="splitOnly originalLabel">${t('原图','Original')}</span><span class="splitOnly effectLabel">${t('配方效果','Recipe')}</span>
       <div class="splitOnly divider">${icon('compare',26)}</div>
       <input class="splitOnly" id="splitPoint" type="range" min="0" max="100" step="0.1" value="${point}" aria-label="${t('滑动对比原图和配方','Compare original and recipe')}">
     </div>`;
     $('#beforeImage').src=jpeg(pair.original);
     $('#afterImage').src=jpeg(pair.processed);
     fit();
   }
   comparison();
 }
 function request(){
   pair=null;
   serial++;
   if(!files.active)return;
   const {id,recipe}=files.active;
   post('photoPreview',{id,recipe,serial});
 }
 function strip(reveal=true){
   const reel=$('#reel');
   if(!reel)return;
   const n=files.checked.length,total=files.photos.length;
   $('#batchBar').innerHTML=`<label><input type="checkbox" id="checkAll" ${n===total?'checked':''}>${t('全选','All')}</label>
      <small>${t(`已选 ${n} / ${total} 张`,`${n} / ${total} selected`)}</small>
      ${button('applyChecked',t('将当前配方应用到勾选照片','Apply current recipe to checked'),'','batchApply',disabled(!n))}
      ${button('removeOne',t('移除当前','Remove current'),t('保留原文件','Keep original file'),'removeOne')}
      ${button('clearPhotos',t('清空列表','Clear list'),t('保留所有原文件','Keep original files'))}`;
   $('#checkAll').indeterminate=n>0&&n<total;
   const left=reel.scrollLeft;
   reel.innerHTML=files.photos.map((p,i)=>{
      const r=byID(p.recipe);
      const alt=`${p.name} · ${r.name} · ${r.zh}`;
      return `<div class="frame${picked(p===files.active)}">
       ${button('selectPhoto',`<img class="thumb" alt="" draggable="false" ${p.src?`src="${jpeg(p.src)}"`:'hidden'}><span>${h(r.name)}</span>`,alt,'',`data-value="${p.id}"`)}
       <input type="checkbox" class="include" data-id="${p.id}" aria-label="${h(t('勾选 ','Include ')+p.name)}" ${p.checked?'checked':''}>
       <b>${i+1}</b></div>`;
   }).join('');
   reel.scrollLeft=left;
   if(reveal)scrollTo($('.frame.active'));
 }
 function workspace(){
   head();
   observer.disconnect();
   const p=files.active;
   const left=$('#reel')?.scrollLeft||0;
   if(!p){$('#content').innerHTML=welcome();return}
   $('#content').innerHTML=`<div class="rawBar"><strong title="${h(p.name)}">${h(p.name)}</strong><small id="sourceSize"></small><div id="modes"></div></div>
    <div id="rawStage"></div>${caption()}
    <div id="batchBar"></div><div id="reel"></div>`;
   observer.observe($('#rawStage'));
   preview();
   strip(false);
   $('#reel').scrollLeft=left;
   scrollTo($('.frame.active'));
 }
 function render(){side();workspace()}
 function useRecipe(id){
   selected=id;
   files.apply(id);
   if(compare==='before')compare='after';
   query=''; favoritesOnly=false;
   request();navigate('studio');
 }
 function open(id){
   if(id)useRecipe(id);
   post('photoOpen');
 }
 function pick(id){
   if(id===current().id)return;
   selected=id;
   files.apply(id);
   if(compare==='before')compare='after';
   request();workspace();
   const old=$('.look.active');
   old?.classList.remove('active');
   old?.setAttribute('aria-pressed','false');
   const look=$(`.look[data-id="${id}"]`);
   look?.classList.add('active');
   look?.setAttribute('aria-pressed','true');
 }
 function choosePhoto(id){
   if(id===files.active?.id)return;
   files.select(id);request();workspace();recipes(true);
 }

 function modal(title,body,footer,kind){
   dialog=kind;
   $('main').inert=$('#side').inert=true;
   $('#overlay').innerHTML=`<div class="shade"></div><div class="modal exportPanel" role="dialog" aria-modal="true" aria-label="${title}">
    <div class="modalhead">${icon('save',21)}<h2>${title}</h2></div>
    <div class="exportBody">${body}</div><div class="modalfoot">${footer}</div></div>`;
 }
 function closeDialog(){
   dialog='';
   $('#overlay').innerHTML='';
   $('main').inert=$('#side').inert=false;
 }
 function sizeOptions(){
   const num=(id,value,label)=>`<label class="pixel">${label}<input id="${id}" type="number" min="1" max="65535" step="1" value="${value}" aria-label="${label}"><span>px</span></label>`;
   $('#pixels').innerHTML=sizes.mode==='edge'?num('longEdge',sizes.edge,t('长边','Long edge'))+
      [4096,2048,1600,1080].map(n=>button('edgePreset',String(n),'','quickSize',`data-value="${n}"`)).join(''):
      sizes.mode==='box'?num('maxWidth',sizes.w,t('最大宽度','Max width'))+num('maxHeight',sizes.h,t('最大高度','Max height')):'';
 }
 function exportOptions(){
   const items=files.plan(scope,uniform);
   $('#sameRecipe').disabled=scope==='current';
   $('#uniformRow').hidden=scope==='current';
   const valid=k=>Number.isInteger(k)&&k>=1&&k<=65535;
   const sizeOK=sizes.mode==='original'||(sizes.mode==='edge'?valid(sizes.edge):valid(sizes.w)&&valid(sizes.h));
   const sample=files.active;
   const limit={edge:0,maxWidth:0,maxHeight:0};
   if(sizes.mode==='edge')limit.edge=sizes.edge;
   if(sizes.mode==='box'){limit.maxWidth=sizes.w;limit.maxHeight=sizes.h}
   const showSize=sample.width&&items.some(i=>i.id===sample.id);
   const hint=showSize?t('当前照片约 ','Current photo ≈ ')+dimensions(sample.width,sample.height,limit.edge,limit.maxWidth,limit.maxHeight).join(' × ')+' px · ':'';
   $('#dimHint').textContent=sizeOK?hint+t('保持比例，不放大','Fit proportionally, no upscaling'):t('尺寸需为 1 到 65535 的整数','Use whole numbers from 1 to 65535');
   $('#qualityNumber').textContent=sizes.quality;
   const looks=new Set(items.map(it=>it.recipe));
   $('#planName').textContent=looks.size===1?byID(items[0].recipe).name+' · '+byID(items[0].recipe).zh:t(`使用各自的配方，共 ${looks.size} 套`,`Keep individual recipes (${looks.size})`);
   $('#multiNote').hidden=!items.some(it=>byID(it.recipe).secondSettings);
   const go=$('[data-action=savePhotos]');
   go.disabled=!sizeOK||!items.length||!valid(sizes.quality)||sizes.quality>100;
   go.textContent=t(`选择文件夹并导出 ${items.length} 张…`,`Export ${items.length} to folder…`);
   return {items,quality:sizes.quality,...limit};
 }
 function showOptions(){
   const n=files.checked.length;
   scope=n>0&&(n>1||!files.active.checked)?'checked':'current';
   uniform=true;
   modal(t('导出 JPEG','Export JPEG'),`<div class="exportLine">
    <b>${t('照片','Photos')}</b>${select('exportScope',[['current',t('当前照片','Current photo')],...(n?[['checked',t(`已勾选的 ${n} 张照片`,`Checked photos (${n})`)]]:[])],scope,t('导出范围','Export scope'))}</div>
    <label id="uniformRow"><input type="checkbox" id="sameRecipe" checked>${t('统一使用当前配方','Use the current recipe for all')}</label>
    <p id="planName"></p><small id="multiNote">${t('多重曝光配方仅模拟第一次曝光。','Multiple exposures use the first recipe only.')}</small>
    <div class="exportLine dimensions"><b>${t('尺寸','Size')}</b>${select('sizeMode',[['original',t('原始尺寸','Original dimensions')],['edge',t('指定长边','Long edge')],['box',t('限定宽高','Fit within width and height')]],sizes.mode,t('输出尺寸','Output size'))}</div>
    <div id="pixels"></div><small id="dimHint"></small>
    <label class="exportLine" for="quality"><b>${t('质量','Quality')}</b><input type="range" min="1" max="100" id="quality" value="${sizes.quality}"><output id="qualityNumber"></output></label>
    <p class="saveNote">${t('另存为 sRGB JPEG。保留原文件，同名自动编号。','Save sRGB JPEGs. Keep originals and number duplicates automatically.')}</p>
    <p id="invalidExport" hidden>${t('无法导出，请检查所选照片和尺寸。','Check the selected photos and dimensions.')}</p>`,
    button('cancelExport',t('取消','Cancel'),'','secondary')+button('savePhotos','','','primary'),'options');
   sizeOptions();exportOptions();
 }
 function progress(e){
   modal(t('正在导出 JPEG','Exporting JPEGs'),`<progress max="${e.total}" value="0"></progress><div class="progressInfo"><span></span><b>0 / ${e.total}</b></div>`,
     button('stopExport',t('停止导出','Stop export'),'','secondary'),'running');
 }
 function result(e){
   const label=e.cancelled?t('已停止导出','Export stopped'):e.errors.length?t('导出结束，部分照片未保存','Export finished with errors'):t('导出完成','Export complete');
   modal(label,`<div id="exportResult"><p>${t(`已保存 ${e.saved} 张照片到「${h(e.folder)}」`,`Saved ${e.saved} photo(s) in “${h(e.folder)}”`)}</p>
      ${e.errors.map(f=>`<p class="problemRow"><b>${h(f.name)}</b><br>${h(f.error)}</p>`).join('')}</div>`,
      (e.saved?button('revealPhotos',t('在访达中显示','Show in Finder'),'','secondary'):'')+button('cancelExport',t('完成','Done'),'','primary'),'done');
 }
 window.photoEvent=function(e){
   switch(e.type){
   case 'add':
     if(dialog)closeDialog();
     state.preview=null;
     files.add(e.photos,current().id);
     request();navigate('studio');break;
   case 'thumb':{
     const row=files.photos.find(p=>p.id===e.id);
     if(!row)return;
     row.src=e.src;
     const img=$(`[data-action=selectPhoto][data-value="${e.id}"] .thumb`);
     if(img){img.src=jpeg(e.src);img.hidden=false}
     break;
   }
   case 'preview':
     if(e.serial!==serial||files.active?.id!==e.id)return;
     pair=e;
     if(e.width)Object.assign(files.active,{width:e.width,height:e.height});
     preview();
     if(dialog==='options')exportOptions();
     break;
   case 'dismissFolder':dialog='options';exportOptions();break;
   case 'invalid':dialog='options';exportOptions();$('#invalidExport').hidden=false;break;
   case 'start':progress(e);break;
   case 'progress':
     if(dialog!=='running')return;
     $('progress').value=e.completed;
     $('.progressInfo span').textContent=e.name;
     $('.progressInfo b').textContent=`${e.completed} / ${e.total}`;break;
   case 'done':result(e);break;
   }
 };
 document.addEventListener('click',e=>{
   const el=e.target.closest('[data-action]');
   if(!el||!visible()||state.detail||state.busy||el.disabled)return;
   const {action,id,value}=el.dataset;
   if(dialog&&!el.closest('#overlay'))return;
   switch(action){
     case 'importPhotos':open();break;
     case 'onlyFavorites':favoritesOnly=!favoritesOnly;side();break;
     case 'pickLook':pick(id);break;
     case 'selectPhoto':choosePhoto(value);break;
     case 'retryPhoto':request();preview();break;
     case 'compare':compare=value;comparison();break;
     case 'applyChecked':
       files.applyChecked();strip(false);
       $('.batchApply').textContent=t(`已应用到 ${files.checked.length} 张照片`,`Applied to ${files.checked.length} photos`);
       break;
     case 'removeOne':case 'clearPhotos':{
       selected=current().id;
       const ids=action==='clearPhotos'?files.photos.map(p=>p.id):[files.active.id];
       post('photoRemove',{ids});
       if(action==='clearPhotos')files=new PhotoSet();else files.remove(files.active.id);
       request();render();break;
     }
     case 'exportPhotos':showOptions();break;
     case 'edgePreset':sizes.edge=Number(value);$('#longEdge').value=value;exportOptions();break;
     case 'cancelExport':closeDialog();break;
     case 'savePhotos':{
       if(dialog!=='options')return;
       const parameters=exportOptions();
       if(!el.disabled){dialog='choosing';el.disabled=true;post('photoExport',parameters)}
       break;
     }
     case 'stopExport':
       post('photoCancel');el.textContent=t('正在停止…','Stopping…');el.disabled=true;break;
     case 'revealPhotos':post('photoReveal');break;
   }
 });
 document.addEventListener('input',({target:el})=>{
   if(!visible())return;
   switch(el.id){
     case 'lookSearch':query=el.value;recipes();$('#lookList').scrollTop=0;break;
     case 'splitPoint':point=+el.value;$('#viewPair').style.setProperty('--split',point+'%');break;
     case 'longEdge':case 'maxWidth':case 'maxHeight':case 'quality':
       sizes[({longEdge:'edge',maxWidth:'w',maxHeight:'h',quality:'quality'})[el.id]]=el.valueAsNumber;exportOptions();break;
   }
 });
 document.addEventListener('change',({target:el})=>{
   if(!visible())return;
   if(el.matches('.include')){files.include(el.dataset.id,el.checked);strip(false)}
   if(el.id==='checkAll'){files.photos.forEach(p=>p.checked=el.checked);strip(false)}
   if(el.id==='sizeMode'){sizes.mode=el.value;sizeOptions();exportOptions()}
   if(el.id==='exportScope'){scope=el.value;exportOptions()}
   if(el.id==='sameRecipe'){uniform=el.checked;exportOptions()}
 });
 document.addEventListener('keydown',e=>{
   if(!visible()||state.detail||state.busy)return;
   if(e.key==='Escape'&&['options','done'].includes(dialog)){closeDialog();return}
   if(dialog||!files.active||e.target.matches('input,select'))return;
   if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
     const i=files.photos.indexOf(files.active)+(e.key==='ArrowRight'?1:-1);
     if(files.photos[i])choosePhoto(files.photos[i].id);
   }
 });
 function refreshPicker(){
   recipes(true);
   if(!files.active&&!dialog)workspace();
 }
 return {render,useRecipe,open,blocked,matches,refreshPicker};
})();
