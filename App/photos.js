'use strict';
class PhotoSet {
 constructor(){this.photos=[];this.selectedID=null}
 get active(){return this.photos.find(p=>p.id===this.selectedID)}
 get checked(){return this.photos.filter(p=>p.checked)}
 add(rows,recipe){
   const known=new Set(this.photos.map(p=>p.id));
   for(const item of rows){
     if(known.has(item.id))continue;
     known.add(item.id);
     this.photos.push({...item,recipe,checked:true});
   }
   if(rows.length)this.select(rows[0].id);
 }
 select(id){if(this.photos.some(p=>p.id===id))this.selectedID=id}
 apply(recipe){if(this.active)this.active.recipe=recipe}
 include(id,checked){
   const item=this.photos.find(p=>p.id===id);
   if(item)item.checked=checked;
 }
 applyChecked(){
   const recipe=this.active?.recipe;
   if(recipe)for(const item of this.checked)item.recipe=recipe;
 }
 plan(scope,uniform){
   if(!this.active)return [];
   const current=this.active.recipe;
   return (scope==='current'?[this.active]:this.checked).map(p=>({id:p.id,recipe:uniform?current:p.recipe}));
 }
 remove(id){
   const i=this.photos.findIndex(p=>p.id===id);
   if(i<0)return;
   this.photos.splice(i,1);
   if(id===this.selectedID)this.selectedID=this.photos[Math.min(i,this.photos.length-1)]?.id;
 }
}

// The native exporter uses an integer long edge and rounds the short side.
function dimensions(width,height,edge,maxWidth=0,maxHeight=0){
 const full=Math.max(width,height);
 const target=Math.max(1,Math.min(full,edge||full,maxWidth?Math.floor(full*maxWidth/width):full,maxHeight?Math.floor(full*maxHeight/height):full));
 return [width,height].map(x=>Math.max(1,Math.round(x*target/full)));
}
if(typeof module!=='undefined')module.exports={PhotoSet,dimensions};
