(async()=>{
var T=[...document.querySelectorAll('li[role="option"][title]')];
if(!T.length){copy('NO_TABS');return}
var S=m=>new Promise(r=>setTimeout(r,m));
var K=e=>['mousedown','mouseup','click'].forEach(t=>e.dispatchEvent(new MouseEvent(t,{bubbles:true,cancelable:true,view:window})));
var L=()=>{var m={},a=[],ds=[document];
for(var i=0;i<window.frames.length;i++){try{if(window.frames[i].document)ds.push(window.frames[i].document)}catch(e){}}
ds.forEach(d=>d.querySelectorAll('a[href*="outlink/redirect"]').forEach(x=>{
if(x.href&&!m[x.href]){m[x.href]=1;a.push(x.href)}}));return a};
var C=window.__CX={links:[]},rep=[];
for(var i=0;i<T.length;i++){
K(T[i]);await S(window.__CX_D||1500);
var f=L(),add=0;
f.forEach(u=>{if(C.links.indexOf(u)<0){C.links.push(u);add++}});
rep.push((i+1)+':'+f.length+'/'+add)}
var r='tabs'+T.length+' links'+C.links.length+' '+rep.join(' ');
copy(r);return r})()
