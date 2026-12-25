'use strict';
const Bodies=(()=>{
 const model=()=>state.connection.status==='connected'?state.connection.model:'';
 const isT20=()=>model()==='X-T20';
 const isT3=()=>model()==='X-T3';
 const profile=()=>state.usbProfiles?.[model()];
 const transferable=()=>!!profile();
 const direct=()=>profile()?.kind==='direct';
 const count=()=>profile()?.count||0;
 const range=()=>`C1–C${count()}`;
 const firmware=()=>state.device?.firmware||state.connection.firmware;
 const writable=()=>{
   const fw=firmware();
   if(!transferable()||state.device?.writable===false)return false;
   if(!fw)return true;
   const p=profile();
   return p.exact?fw===p.exact:!p.min||parseFloat(fw)>=parseFloat(p.min);
 };
 const activeModel=()=>state.view==='camera'?model()||Shelf.selectedModel(state):Shelf.selectedModel(state);
 const menuKeys=body=>controls.filter(k=>!state.cameras.III?.includes(body)||!['colorChrome','monochromaticColor'].includes(k));
 const connectedMatch=r=>Shelf.supports(r,model(),firmware());
 const eligible=r=>!!r&&transferable()&&connectedMatch(r)&&(!isT3()||r.usbXT3)&&!r.groups.some(g=>['IR','Video'].includes(g));
 const canUse=r=>model()?(transferable()?eligible(r):connectedMatch(r)):!!r?.models?.length;
 const actionLabel=()=>transferable()?t('分配到相机…','Assign to camera…'):t('在我的相机中查看','View in My camera');
 function footnote(r){
   if(!canUse(r))return model()?t('不适用于已连接的 ','Unavailable for ')+model():t('仅供手动参考。','For reference only.');
   if(isT3())return t('按白平衡模式共享红蓝偏移。','Shifts are shared by WB mode.');
   if(direct())return t('通过 USB 同步自定义配方档位。','USB transfer to a custom recipe bank.');
   if(transferable())return t('白平衡偏移需在机内设置。','Set the WB shift on the camera.');
   return model()?t('请按机内菜单手动设置。','Use the camera menus for manual entry.'):t('连接相机后自动识别机型。','Camera detection starts on connection.');
 }
 function status(){
   switch(state.connection.status){
   case 'connected':return t('USB 已连接','USB connected');
   case 'multiple':return t('已连接多台设备','Multiple devices');
   case 'unknown':return t('USB 型号未识别','Unknown USB model');
   case 'identifying':return t('正在识别型号…','Identifying…');
   default:return t('USB 未连接','USB disconnected');
   }
 }
 function footer(){
   const title=model()?'FUJIFILM '+model():t('我的相机','My camera');
   const fw=state.device?.firmware||state.connection.firmware;
   const caption=status()+(fw?' · '+fw:'');
   return button('camera',icon('camera',22)+`<div><strong>${h(title)}</strong><small>${h(caption)}</small></div>`+icon('next',16),
     title+' · '+caption,'device'+picked(state.view==='camera'),`data-status="${state.connection.status}"`);
 }
 function toolbar(){
   const detect=button('rescan',icon('reload',15)+t('重新识别','Rescan'),'','secondary',state.connection.status==='identifying'?'disabled':'');
   const read=transferable()?button('read',icon('save',16)+t('读取并备份','Read & back up'),'','primary'):'';
   return `<div class="camTools">${detect}${read}</div>`;
 }
 function panel(){
   const fw=state.device?.firmware||state.connection.firmware;
   const family=Object.keys(state.cameras||{}).find(g=>state.cameras[g].includes(model()));
   const kind=family==='Early IV'?'X-Trans CMOS 4':/^[IV]+$/.test(family)?'X-Trans CMOS '+family:
       ({EXR:'EXR-CMOS',Bayer:'Bayer',GFX:t('中画幅','Medium format'),Video:t('电影摄影机','Cinema camera'),IR:t('全光谱','Full spectrum')})[family]||'';
   const label=[kind,fw?t('固件 ','Firmware ')+fw:''].filter(Boolean).join('  ·  ');
   const connected=!!model();
   let title=connected?'FUJIFILM '+model():status();
   let text;
   if(transferable()){
     text=state.device?t('显示上次读取的档位。写入前会重新核对机身和设置。','Showing the last snapshot. Body and settings are rechecked before writing.'):guide();
     if(state.device?.checksumMode==='relative')text=t('两次读取一致。此机身使用实验性增量校验，写入前请用富士官方工具备份并核对各档参数。','Both reads matched. This camera uses experimental relative checksums. Back up with the official tool and check all banks first.');
     if(!writable())text+=t(' 当前固件仅支持读取。',' Read-only on this firmware.');
     if(direct()){
       text+=t(' 读取时会依次切换档位并尝试切回原档，仅备份可读的配方参数。',' Reading cycles through banks and attempts to restore the active bank. Only accessible recipe fields are backed up.');
       if(['X-E5','X-M5','X-T50','X-T30 III'].includes(model()))text+=t(' 请将胶片模拟拨盘调到 C。',' Set the film simulation dial to C.');
     }else if(profile()?.kind==='gen3'){
       text+=t(' 档位格式尚待实机验证，若与机内菜单不符，请勿写入或恢复。',' The bank layout is experimental. Do not write or restore if values differ from camera menus.');
       if(isT20())text+=t(' X-T20 可能忽略自定义设置。',' X-T20 may ignore custom settings.');
     }
   }else if(connected){
     text=t('可在下方查看适用配方，按机内菜单手动设置。此机型暂不支持 USB 档位读写。','View compatible recipes and enter settings manually. USB transfers are unavailable for this model.');
   }else if(state.connection.status==='multiple'){
     text=t('请只保留一台富士相机连接。已暂停档位读写，断开多余设备后会自动识别。','Connect one Fujifilm camera at a time. Slot transfers are paused until extra devices are disconnected.');
   }else if(state.connection.status==='unknown'){
     text=state.connection.reason==='interpreter'?t('缺少内置 USB 组件，请重新安装完整应用。','Bundled USB component missing. Reinstall the complete app.'):
       t('未识别机型，请断开数据线。','Unknown camera. Unplug the USB cable. ')+guide();
   }else if(state.connection.status==='identifying'){
     text=t('正在通过 USB 查询机型，不读取相机设置。','Requesting the camera model over USB. Settings are not accessed.');
   }else{
     text=guide()+t(' 自动识别机型不会读取或改动档位。',' Automatic detection leaves slots untouched.');
   }
   return `<section class="instructions cameraInfo" data-status="${state.connection.status}" aria-live="polite">
     <div class="cameraLine">${icon('camera',22)}<h2>${h(title)}</h2>${connected?`<span>${status()}</span>`:''}<small>${h(label)}</small></div>
     <p>${h(text)}</p></section>`;
 }
 function filterMenu(){
   const groupMap=state.cameras||{};
   const order=['Early IV','III','IV','V','VI','II','I','Bayer','GFX','EXR','IR','Video'];
   const optionGroups=order.filter(family=>groupMap[family]).map(family=>{
     const list=groupMap[family];
     const label=family==='IR'?t('全光谱','Full spectrum'):family==='Video'?t('电影摄影机','Cinema camera'):family==='Early IV'?t('X-Trans IV · 早期','X-Trans IV · Early'):/^[IV]+$/.test(family)?'X-Trans '+family:family;
     return `<optgroup label="${h(label)}">${options(list.map(m=>[m,m+'  ·  '+state.modelCounts[m]]),state.body)}</optgroup>`;
   }).join('');
   const connectedLabel=model()?t('跟随 USB · ','Follow USB · ')+model():t('跟随 USB','Follow USB');
   return `<label class="select filterModel">${icon('camera',16)}<select id="bodyFilter" aria-label="${t('按相机型号筛选','Filter by camera model')}">
     ${options([['all',t('全部机型','All cameras')],['USB',connectedLabel]],state.body)}${optionGroups}</select>${icon('down',15)}</label>`;
 }
 function modelList(r){
   const names=r.models||[], pick=activeModel();
   const first=[...new Set([pick,'X-T3','X-T20','X-T2'])].filter(m=>names.includes(m));
   return [...first,...names.filter(m=>!first.includes(m))];
 }
 function badge(r){
   const names=modelList(r);
   if(!names.length)return `<span class="bodyBadge limited">${r.approximate?t('近似适配','Approximate'):t('特殊条件','Special setup')}</span>`;
   const show=names.slice(0,2);
   return `<span class="bodyBadge" title="${h(names.join(' · '))}">${icon('camera',14)}${h(show.join(' · '))}${names.length>show.length?'<b>+'+(names.length-show.length)+'</b>':''}</span>`;
 }
 function explanation(r){
   const names=modelList(r);
   const lines=[];
   const active=activeModel();
   const floor=Shelf.minimum(r,active);
   if(floor)lines.push(active+t(' 需要固件 ',' requires firmware ')+floor+t(' 或更高版本。',' or later.'));
   const change=menuNote(r,active);
   if(change)lines.push(change);
   else if(r.modelSettings&&Object.keys(r.modelSettings).length){
     const target=Object.keys(r.modelSettings)[0];
     lines.push(t('选择 ','Select ')+target+t(' 可查看对应的机内设置。',' to see its menu values.'));
   }
   const third=(!active||active==='all')?model():active;
   if(r.groups.includes('IR'))lines.push(t('需要全光谱机身和原文指定滤镜。','Requires a full-spectrum camera and the specified filter.'));
   if(r.groups.includes('Video'))lines.push(t('视频专用配方。','Designed for video capture.'));
   if(r.approximate)lines.push(t('近似适配项，仅在全部机型下列出。','Approximation, shown only under All cameras.'));
   if(['X-T2','X-T20'].includes(third)&&Shelf.supports(r,third)){
     lines.push(third+'　DR200 ≥ ISO 400　·　DR400 ≥ ISO 800');
   }else if(r.usbXT3&&['X-T2','X-T20'].includes(third)){
     const info=Shelf.xt20(r);
     if(info.kind==='missing')lines.push(third+t(' 缺少 ETERNA 基础模拟。',' lacks ETERNA.'));
     else if(info.skip.length)lines.push(third+t(' 需略过 ',' · Omit ')+info.skip.map(k=>Shelf.label(k,state.lang)).join(' · '));

   }
   return `<div class="compatible"><h3>${t('支持机型','Supported cameras')}</h3>
    ${names.length?`<div class="modelList">${names.map(m=>`<span class="${m===active?'selected':''}">${h(m)}</span>`).join('')}</div>`:`<small>${t('需手动适配或进一步确认','Requires adjustment or verification')}</small>`}
    ${lines.map(x=>`<p>${h(x)}</p>`).join('')}</div>`;
 }
 function menuNote(r,body){
   const adjusted=r?.modelSettings?.[body];
   if(!adjusted)return '';
   if(body==='GFX 50S II')return t('已按作者建议将阴影加 0.5。','Shadow increased by 0.5 as recommended. ')+r.settings.shadow+' → '+adjusted.shadow;
   if(body==='GFX ETERNA 55')return t('锐度与降噪按档位从 −4…+4 换算到 0…8，建议实拍确认。','Sharpness and noise reduction use corresponding positions on the 0…8 scale. Verify with a test shot.');
   return '';
 }
 function pending(){
   const r=byID(state.pendingRecipe);
   if(!r||!connectedMatch(r)||(!model()&&!Shelf.supports(r,activeModel())))return '';
   return `<div class="pending"><img src="${photo(r)}" alt=""><div><small>${t('已选配方','Selected recipe')}</small>
      <h3>${h(r.name)} · ${h(r.zh)}</h3>${button('detail',t('查看参数','View settings'),'','source',`data-id="${r.id}"`)}</div></div>`;
 }
 function noDevice(){
   return `<div class="waiting">${pending()}<div>${icon('camera',34)}<h2>${t('等待连接相机','Waiting for a camera')}</h2>
     <p>${t('识别机型后，这里会显示该机型的配方和可用操作。','Once identified, available recipes and controls will appear here.')}</p>
     ${button('browseModel',t('浏览胶片库','Browse library'),'','secondary')}</div></div>`;
 }
 function overview(){
   const compatible=state.rows.filter(connectedMatch);
   const selected=compatible.find(r=>r.id===state.pendingRecipe);
   const note=menuNote(selected,model());
   const keys=menuKeys(model());
   const manual=s=>params(s,[...keys,...Shelf.shooting]);
   return `<section class="camRecipes"><div class="sectionLine"><h2>${t('适用配方','Compatible recipes')} · ${compatible.length}</h2>
      ${compatible.length?button('browseModel',t('在胶片库查看','Browse in library')+icon('next',15),'','secondary'):''}</div>
      ${compatible.length?select('choose',[[ '',t('选择配方查看参数','Choose a recipe')],...compatible.map(r=>[r.id,r.name+' · '+r.zh])],state.pendingRecipe,t('选择配方','Recipe')):`<p>${t('当前资料库暂未确认这款机型的适配配方。','No verified matches for this camera.')}</p>`}
      ${selected?pending():''}
      ${note?`<p class="note">${h(note)}</p>`:''}
      ${selected?manual(Shelf.settingsFor(selected,model())):''}
      ${selected?.secondSettings?`<h3>${t('第二次曝光','Second exposure')}</h3>${manual(selected.secondSettings)}`:''}
      </section>`;
 }
 return {model,profile,count,range,direct,transferable,writable,eligible,canUse,menuKeys,connectedMatch,activeModel,isT20,isT3,actionLabel,footnote,footer,toolbar,panel,filterMenu,explanation,badge,overview,pending,noDevice};
})();

// Local edits belong to one bank of this USB connection. A camera snapshot
// is replaced on every read and never borrowed from another bank or device.
const Banks=(()=>{
 const drafts=new Map();
 const current=(key=state.slot)=>state.device?.slots?.find(s=>s.slot===key);
 const draft=(key=state.slot)=>drafts.get(key);
 const incoming=()=>Bodies.eligible(byID(state.pendingRecipe))?byID(state.pendingRecipe):null;
 function choose(id,shared=true){
   if(Bodies.eligible(byID(id)))drafts.set(state.slot,{id,shared,phase:'pending'});
   else drafts.delete(state.slot);
   state.error=state.success='';
 }
 function select(key){
   state.slot=key;
   const next=incoming();
   if(next){choose(next.id);state.pendingRecipe=null}
   state.error=state.success='';
 }
 function target(){
   const d=draft(),r=byID(d?.id);
   if(!Bodies.eligible(r))return null;
   return {slot:state.slot,id:r.id,shared:d.shared,name:r.name,zh:r.zh};
 }
 function mark(target,phase){
   const d=draft(target?.slot);
   if(d&&target&&d.id===target.id)d.phase=phase;
 }
 function verified(target,bank){
   const {id,name,zh}=target;
   // A full label may not fit on the body. The driver can also return it
   // after reconnecting once the complete bank has been checked again.
   bank.recipeRef={id,name,zh};
   drafts.delete(target.slot);
 }
 const reset=()=>drafts.clear();
 return {current,draft,incoming,choose,select,target,mark,verified,reset};
})();
window.cameraChanged=function(connection){
 Banks.reset();
 state.request=null;
 if(Bodies.model())state.pendingRecipe=null;
 const changed=state.connection.model!==connection.model||state.connection.firmware!==connection.firmware;
 state.connection=connection;
 state.slot='C1';
 state.device=null;
 state.preview=null;
 state.backups=[];
 state.error=state.success='';
 if(state.view==='camera'){
   if(changed){state.detail=null;state.zoom=false}
   render(false);
   if(state.tab==='backups'&&Bodies.transferable()&&!state.busy)usb('backups');
 }else{
   if(state.view==='studio'&&state.body==='USB'&&changed){
     if(state.detail){state.detail=null;state.zoom=false;detail()}
     StudioUI.refreshPicker();
   }else if(state.body==='USB'&&changed){
     state.detail=null;state.zoom=false;render(false);return;
   }
   const chooser=$('.filterModel');
   if(chooser)chooser.outerHTML=Bodies.filterMenu();
   // Preserve the search caret, selected filters, scroll position and open photo.
   const footer=$('.device');
   if(footer)footer.outerHTML=Bodies.footer();
   const assign=$('[data-action=assign]');
   if(assign){
     assign.innerHTML=icon('camera')+Bodies.actionLabel();
     const recipe=byID(state.detail);
     assign.disabled=!Bodies.canUse(recipe);
     $('#cameraFootnote').textContent=Bodies.footnote(recipe);
   }
 }
};
