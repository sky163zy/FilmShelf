'use strict';
window.webkit={messageHandlers:{shelf:{postMessage:data=>Handset.post(JSON.stringify(data))}}};
const chunks={};
function receive(event,chunk,done){
 (chunks[event]??=[]).push(chunk);
 if(done){
   const text=chunks[event].join('');
   delete chunks[event];
   window[event](JSON.parse(text));
 }
}
paths.save='<path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/>';
paths.raw='';
paths.slider='<path d="M3 7h5m4 0h9M3 17h9m4 0h5"/><circle cx="10" cy="7" r="2"/><circle cx="14" cy="17" r="2"/>';
const desktopText=t;
t=(zh,en)=>{
 const s=desktopText(zh,en);
 if(typeof s!=='string')return s;
 return s.replaceAll('左侧档位','上方档位').replaceAll('bank on the left','bank above')
   .replaceAll('电脑','手机').replaceAll('computer','phone').replaceAll('这台 Mac','这台手机').replaceAll('this Mac','this phone');
};
sidebar=()=>{
 const nav=(id,key,label,action='navigate')=>button(action,icon(key,22)+label,'','bottom'+picked(state.view===id),`data-value="${id}"`);
 $('#side').innerHTML=nav('all','layers',t('胶片库','Library'))+nav('favorites','heart',t('收藏','Favorites'))+
    nav('camera','camera',t('我的相机','Camera'),'camera')+nav('settings','slider',t('设置','Settings'));
};
const changeLanguage=()=>button('language',t('EN','中文'),t('切换语言','Language'),'langSwitch',`data-value="${t('en','zh')}"`);
const desktopHeader=header;
header=()=>{
 if(state.view==='camera'){desktopHeader();return}
 const settings=state.view==='settings';
 const name=settings?t('设置','Settings'):state.view==='all'?t('胶片库','Library'):heading(state.view);
 $('#head').innerHTML=`<div class="top"><h1>${name}</h1>${settings?changeLanguage():Bodies.filterMenu()}</div>`+
 (settings?'':`<div class="searchRow"><label class="search">${icon('search',18)}<input type="search" id="search" placeholder="${t('搜索配方、胶片模拟或作者','Search recipes, film or author')}" value="${h(state.query)}"></label>
 ${button('layout',icon(state.layout==='list'?'grid':'list',18),t('切换布局','Layout'),'square',`data-value="${state.layout==='list'?'grid':'list'}"`)}</div>
 <div class="line">${tabs([['all',t('全部','All')],['color',t('彩色','Color')],['mono',t('黑白','B&W')]],state.tone,'tone')}
 <div class="toolbar">${select('sort',[['default',t('默认排序','Default')],['date',t('最新发布','Newest')],['alpha',t('名称 A–Z','Name A–Z')]],state.sort,t('排序','Sort'))}</div></div>`);
};
const desktopGallery=gallery;
gallery=()=>{
 if(state.view==='settings'){
   $('#content').innerHTML=`<section class="about"><div class="signature">${icon('film',34)}<div>FilmShelf<small>Android · 1.6.0</small></div></div>
   <h3>${t('本地配方','Local library')} · ${state.rows.length}</h3>
   <div id="syncEntry">${LibraryUI.entry()}</div>
   <h3>${t('连接相机','Camera setup')}</h3><p>${guide()}</p>
   <p>${t('手机需支持 USB OTG。授权后可识别相机，请先读取并备份。X-T3、X-T2 和 X-T20 为实验性支持。X-T20 可能忽略档位变更。','USB OTG is required. Grant access, then read and back up. X-T3, X-T2 and X-T20 support is experimental. X-T20 may ignore bank changes.')}</p>
   <h3>${t('数据与来源','Data and credits')}</h3>
   <p>${t('卸载或清除数据会删除手机上的备份、收藏和下载内容。写入前，请先用富士官方工具另存备份。','Uninstalling or clearing data removes local backups, favorites and downloads. Make a separate backup with Fujifilm software first.')}</p>
   <p>${t('独立项目，与富士及 Fuji X Weekly 无隶属关系。第三方配方与照片归原作者所有，仅供个人查阅。配方详情中可查看作者与原文。','Independent of Fujifilm and Fuji X Weekly. Photos and recipes belong to their creators. Personal reference only. See each entry for credits and original links.')}</p></section>`;
   return;
 }
 desktopGallery();
 if(state.view==='all'&&state.rows.every(r=>r.original)&&!state.query){
   $('#content').insertAdjacentHTML('afterbegin',`<div id="syncEntry">${LibraryUI.entry()}</div>`);
 }
};
const desktopCamera=camera;
camera=()=>{
 desktopCamera();
 if(state.connection.status==='permission'){
   $('.cameraInfo').innerHTML=`<h2>${t('需要 USB 授权','USB permission required')}</h2><p>${t('点击「重新识别」，允许 FilmShelf 访问相机。','Tap Rescan and allow FilmShelf to access your camera.')}</p>`;
 }
 if(state.connection.status==='offline'){
   $('.waiting h2').textContent=t('USB 数据线直连','Connect using USB');
   $('.waiting p').textContent=t('手机需支持 OTG。连接后请允许应用访问 USB 设备。','Your phone must support OTG. Allow USB access when prompted.');
 }
 if(!state.device && Bodies.transferable()){
   for(const b of document.querySelectorAll('[data-action=preview],[data-action=restore]'))b.disabled=true;
   $('.cameraInfo').insertAdjacentHTML('beforeend',`<p><b>${t('请先读取并备份，核对 C1–C7 后再预览更改。','Read and back up first. Check C1–C7 before previewing changes.')}</b></p>`);
 }
};
function phoneBack(){
 if(state.busy)return true;
 if(LibraryUI.open()||state.preview||state.detail){document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}));return true}
 if(state.view!=='all'||state.query){navigate('all');return true}
 return false;
}
document.addEventListener('click',e=>{
 if(e.target.closest('[data-action=slot]')&&!state.busy)$('.assign')?.scrollIntoView({block:'start',behavior:'smooth'});
});
post('ready');
