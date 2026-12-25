'use strict';
const Shelf = (() => {
  const colors = {'Classic Neg.':'#a15832','Nostalgic Neg.':'#c79e67','Reala Ace':'#4c9878','Bleach Bypass':'#586577','Forte Chrome':'#b23158','Classic Chrome':'#ed9841','PRO Neg.':'#79937a','ETERNA':'#89708d','ASTIA':'#cf727c',
    Velvia:'#1885bb',PROVIA:'#0e6eaa',ACROS:'#4d4d4c',Monochrome:'#a5a5a6',Sepia:'#957256'};
  const labels = {
    name:['档位名称','Slot name'],filmSimulation:['胶片模拟','Film simulation'],dynamicRange:['动态范围','Dynamic range'],
    monochromaticColor:['黑白调节（暖 / 冷）','B&W adjustment'],grain:['颗粒效果','Grain effect'],colorChrome:['彩色效果','Color Chrome'],
    grainSize:['颗粒大小','Grain size'],colorChromeBlue:['彩色效果蓝色','Color Chrome FX Blue'],
    monochromaticMG:['黑白调节（洋红 / 绿）','Monochrome M/G'],dynamicRangePriority:['动态范围优先级','D Range Priority'],
    whiteBalance:['白平衡','White balance'],wbKelvin:['色温','Color temperature'],wbRed:['红色偏移 R','Red shift'],wbBlue:['蓝色偏移 B','Blue shift'],
    highlight:['高光色调','Highlight'],shadow:['阴影色调','Shadow'],color:['色彩','Color'],sharpness:['锐度','Sharpness'],
    clarity:['清晰度','Clarity'],interframeNR:['帧间降噪','Interframe NR'],filters:['镜头滤镜','Lens filters'],
    areaOptimalDR:['区域优化动态范围','Area Optimal DR'],areaOptimalDRNight:['夜间区域优化动态范围','Area Optimal DR Night'],
    otherBytes:['其他设置字节数','Other settings bytes'],
    noiseReduction:['降噪功能','Noise reduction'],iso:['感光度','ISO'],exposureCompensation:['曝光补偿','Exposure compensation'],
    flash:['闪光灯','Flash'],aspectRatio:['画幅比例','Aspect ratio'],imageQuality:['图像质量','Image quality'],other:['其他','Other']
  };
  const zh = {Small:'小',Large:'大','Auto White Priority':'自动 · 白色优先','Auto Ambience Priority':'自动 · 环境优先',Strong:'强',Weak:'弱',Off:'关',Auto:'自动',Custom:'自定义（需实测）',Daylight:'日光',Shade:'阴影',Incandescent:'白炽灯',
    Underwater:'水下','Fluorescent 1':'荧光灯 1','Fluorescent 2':'荧光灯 2','Fluorescent 3':'荧光灯 3',
    'DR-Auto':'自动 DR','N/A':'未指定',Normal:'标准','On (typically)':'通常开启',Kelvin:'色温'};
  const shooting=['iso','exposureCompensation','flash','aspectRatio','imageQuality','other'];
  function label(k,lang) {
    const bits=k.split('.'), key=bits.pop();
    return (bits.length ? bits.join('.')+' · ':'')+(labels[key]?.[lang==='zh'?0:1]||key);
  }
  function value(k,v,lang) {
    if(v==null || v==='') return '—';
    v=String(v);
    if(lang==='en') return v;
    return zh[v] || v.replace(/^Fluorescent\s?(\d)$/,'荧光灯 $1')
      .replace(/Auto, up to ISO /,'自动，最高 ISO ').replace(/up to ISO /,'最高 ISO ').replace(/Auto, /,'自动，').replace(/ \(typically\)/,'（通常）')
      .replace(' or ',' 或 ').replace(' to ',' 至 ');
  }
  const normalize=s=>String(s||'').normalize('NFKC').toLowerCase().replace(/[\s.\-·]+/g,'');
  function family(v) {
    const key=normalize(v);
    if(key.includes('bleachbypass'))return 'Bleach Bypass';
    return Object.keys(colors).find(k=>key.startsWith(normalize(k)))||v;
  }
  const selectedModel=s=>s.body==='USB'?s.connection?.model||'unavailable':s.body;
  const realaMin={'X-H2S':'7.00','X-H2':'5.00','X-T5':'4.00','X-S20':'3.00'};
  function minimum(r,model){
    return r?.settings.filmSimulation==='Reala Ace'?realaMin[model]:undefined;
  }
  function supports(r,body,firmware){
    if(!body||body==='all')return true;
    const floor=minimum(r,body);
    if(floor&&firmware&&Number.parseFloat(firmware)<Number(floor))return false;
    return (r?.models||[]).includes(body);
  }
  const modelRows=(rows,s)=>rows.filter(r=>supports(r,selectedModel(s),s.body==='USB'?s.connection?.firmware:null));
  const settingsFor=(r,body)=>({...r.settings,...r.modelSettings?.[body]});
  // Compare the actual image settings on both exposures. Recipe names may
  // refer to a film simulation even if it is recreated using another base.
  function xt20(row){
    const frames=[row.settings,row.secondSettings].filter(Boolean);
    const missing=frames.some(s=>family(s.filmSimulation)==='ETERNA');
    const skip=[];
    if(frames.some(s=>['Weak','Strong'].includes(s.colorChrome)))skip.push('colorChrome');
    if(frames.some(s=>Number(s.monochromaticColor||0)!==0))skip.push('monochromaticColor');
    return {kind:missing?'missing':skip.length?'adjust':'ready',skip};
  }
  function filter(rows,s) {
    const q=normalize(s.query);
    const result=modelRows(rows,s).filter(r=>{
      const group=family(r.settings.filmSimulation);
      if(s.view==='favorites' && !s.favorites.includes(r.id))return false;
      if(s.view && !['favorites','all'].includes(s.view) && group!==s.view)return false;
      const mono=['ACROS','Monochrome','Sepia'].includes(group);
      if((s.tone==='color' && mono)||(s.tone==='mono' && !mono))return false;
      if(s.source==='exact' && r.approximate)return false;
      if(s.source==='approx' && !r.approximate)return false;
      if(s.source==='double' && !r.secondSettings)return false;
      if(s.source==='still' && r.groups?.some(g=>['Video','IR'].includes(g)))return false;
      if(s.source?.startsWith('group-') && !r.groups?.includes(s.source.slice(6)))return false;
      if(s.source?.startsWith('xt20-') && s.source!=='xt20-'+xt20(r).kind)return false;
      if(['IV','III','adapted'].includes(s.source)&&s.source!==r.group)return false;
      if(!q)return true;
      return [r.name,r.zh,r.author,...(r.models||[]),r.settings.filmSimulation,r.settings.whiteBalance,value('whiteBalance',r.settings.whiteBalance,'zh'),r.settings.dynamicRange].some(v=>normalize(v).includes(q));
    });
    if(s.sort==='alpha')result.sort((a,b)=>a.name.localeCompare(b.name,'en',{numeric:true}));
    if(s.sort==='date')result.sort((a,b)=>b.date.localeCompare(a.date));
    return result;
  }
  function conflicts(setting,slots,target){
    const mode=v=>/^\d+K$/.test(v)?'kelvin':normalize(v);
    if(!setting.whiteBalance||setting.whiteBalance==='Custom'||setting.wbRed==null||setting.wbBlue==null)return [];
    return slots.filter(x=>x.slot!==target && mode(x.whiteBalance)===mode(setting.whiteBalance)
      && (Number(x.wbRed)!==Number(setting.wbRed)||Number(x.wbBlue)!==Number(setting.wbBlue))).map(x=>x.slot);
  }
  return {family,selectedModel,minimum,settingsFor,supports,modelRows,filter,conflicts,colors,labels,label,value,shooting,xt20};
})();
if (typeof module!=='undefined') module.exports=Shelf;
