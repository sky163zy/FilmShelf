// Isolated UI + native message contract. Never opens a USB device.
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const connection={status:'connected',model:'X-T3',firmware:'5.11'};
const recipe=(id,name,zh)=>({id,name,zh,groups:['IV'],usbXT3:true,models:['X-T3'],
 settings:{filmSimulation:'Classic Chrome',whiteBalance:'Auto',wbRed:'1',wbBlue:'-2'}});
const a=recipe('first','Morning Sun','清晨'),b=recipe('second','Little Blue','蓝调');
function ui(){
 const nodes={},events={},sent=[];
 const context=vm.createContext({document:{
    querySelector(k){return nodes[k]??={scrollTop:0}},documentElement:{},body:{classList:{toggle(){}}},
    addEventListener(k,f){(events[k]??=[]).push(f)}
 },webkit:{messageHandlers:{shelf:{postMessage(m){sent.push({...m})}}}}});
 context.window=context;
 for(const file of ['model','ui','library','cameras']){
    vm.runInContext(fs.readFileSync(path.join(__dirname,'../App/'+file+'.js'),'utf8'),context);
 }
 context.startShelf({view:'camera',connection:{...connection},rows:[a,b],cameras:{IV:['X-T3']},usbProfiles:{'X-T3':{count:7}}});
 const click=(action,value,id)=>events.click.forEach(f=>f({target:{closest:()=>({dataset:{action,value,id}})}}));
 const choose=(r,shared)=>events.change.forEach(f=>f({target:shared==null?{id:'choose',value:r?.id||''}:{id:'shared',checked:shared}}));
 const slots=Array.from({length:7},(_,i)=>({slot:'C'+(i+1),filmSimulation:'Provia',whiteBalance:'Auto'}));
 const result=(values={})=>context.usbResult({ok:true,model:'X-T3',firmware:'5.11',slots:slots.map(s=>({...s})),...values});
 const preview=()=>{click('preview'); result({token:'trial',changes:[{field:'C1.name',before:'',after:a.name}]})};
 const html=()=>nodes['#content'].innerHTML;
 const label=k=>html().split('data-value="'+k+'"')[1].split('</button>')[0].replace(/<[^>]*>/g,' ');
 const selection=()=>html().match(/<select id="choose"[^>]*>(.*?)<\/select>/s)?.[1].match(/option value="([^"]*)" selected>/)?.[1]||'';
 return {click,choose,sent,slots,result,preview,html,label,selection,context,overlay:()=>nodes['#overlay'].innerHTML};
}
test('C1–C7 isolate local choices and WB switches, including clearing one draft',()=>{
 const u=ui();
 u.choose(a);u.choose(a,false);u.click('slot','C2');
 assert.equal(u.selection(),'');
 u.choose(b);u.click('slot','C3');assert.equal(u.selection(),'');
 u.choose(a);u.choose(null);
 assert.match(u.label('C1'),/Morning Sun/);assert.match(u.label('C2'),/待写入/);assert.doesNotMatch(u.label('C3'),/待写入/);
 u.click('slot','C1');assert.equal(u.selection(),a.id);assert.equal(u.sent.length,0);
 u.click('preview');assert.deepEqual(u.sent,[{action:'preview',slot:'C1',id:a.id,shared:false}]);
 u.choose(b);u.result({changes:[{field:'name'}],token:'abc'});
 assert.match(u.overlay(),/C1.*Morning Sun/);assert.doesNotMatch(u.overlay(),/Little Blue/);
});
test('Only an explicit target consumes the library selection',()=>{
 const u=ui();u.choose(a);u.click('assign',null,b.id);
 u.click('slot','C7');assert.equal(u.selection(),b.id);u.click('slot','C1');assert.equal(u.selection(),a.id);
 u.click('slot','C2');assert.equal(u.selection(),'');assert.equal(u.sent.length,0);
});
test('No-op preview, cancelled confirmation and failed verification never claim a write',()=>{
 const u=ui();u.choose(a);u.click('preview');u.result({token:'',changes:[]});
 assert.match(u.label('C1'),/参数一致/);assert.doesNotMatch(u.overlay(),/data-action="commit"/);
 u.click('dismiss');u.choose(b);u.preview();u.click('commit');u.result({ok:false,code:'cancel'});
 assert.match(u.overlay(),/data-action="commit"/);assert.match(u.label('C1'),/待写入/);
 u.click('commit');u.result({verified:false});
 assert.doesNotMatch(u.html(),/已写入|已核对/);assert.match(u.html(),/role="alert"/);
 assert.match(u.label('C1'),/未确认/);
});
test('verified commit only marks the submitted bank, matching camera history is displayed after read',()=>{
 const u=ui();u.choose(a);u.click('slot','C2');u.choose(b);u.click('slot','C1');u.preview();
 u.click('commit');u.result({verified:true,readback:'ok'});
 assert.match(u.label('C1'),/Morning Sun/);assert.match(u.label('C1'),/已核对/);
 assert.match(u.label('C2'),/待写入/);assert.match(u.html(),/role="status"/);
 u.context.cameraChanged({...connection});assert.equal(u.selection(),'');assert.doesNotMatch(u.label('C2'),/待写入/);
 u.slots[0].recipeRef={id:a.id,zh:a.zh,name:a.name};u.click('read');u.result();
 assert.match(u.label('C1'),/Morning Sun/);assert.doesNotMatch(u.label('C2'),/Morning Sun/);
 delete u.slots[0].recipeRef;u.click('read');u.result();assert.doesNotMatch(u.label('C1'),/Morning Sun/);
});
test('camera replacement invalidates a pending reply even for the same model',()=>{
 const u=ui();u.choose(a);u.preview();u.click('commit');u.context.cameraChanged({...connection});
 u.result({verified:true,readback:'ok'});assert.doesNotMatch(u.html(),/已写入|已核对/);assert.equal(u.selection(),'');
});
test('a missing bank or mismatched verified reference never marks the requested recipe successful',()=>{
 for(const slots of [[{slot:'C2'}],[{slot:'C1',recipeRef:{id:b.id,name:b.name,zh:b.zh}}]]){
   const u=ui();u.choose(a);u.preview();u.click('commit');u.result({verified:true,slots});
   assert.match(u.html(),/role="alert"/);assert.doesNotMatch(u.html(),/已写入/);
 }
});
test('a failed write names the target, keeps other drafts and allows a fresh read',()=>{
 const u=ui();u.choose(a);u.click('slot','C4');u.choose(b);u.preview();u.click('commit');
 u.result({ok:false,code:'mismatch',error:'回读结果与预期不符'});
 assert.match(u.html(),/C4 · Little Blue · 蓝调 · 回读结果与预期不符/);
 assert.match(u.label('C4'),/写入未确认/);assert.match(u.label('C1'),/待写入/);
 u.click('read');u.result();assert.match(u.label('C4'),/待写入/);
 u.click('camtab','backups');u.result({backups:[]});u.click('restore');
 u.result({changes:[{field:'C1.name'}],token:'restore'});u.click('commit');u.result({verified:true});
 assert.match(u.html(),/备份已恢复/);assert.doesNotMatch(u.html(),/待写入/);
});

test('USB mode instructions are visible before connecting and when detection fails',()=>{
 const u=ui();
 for(const status of ['disconnected','unknown','connected']){
   u.context.cameraChanged(status==='connected'?{...connection}:{status});
   u.click('language','zh');
   assert.match(u.html(),/USB RAW 转换／备份恢复.*再用数据线直连电脑/);
   u.click('language','en');
   assert.match(u.html(),/USB RAW CONV\.\/BACKUP RESTORE.*USB data cable/);
 }
});
