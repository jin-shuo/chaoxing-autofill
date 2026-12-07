(()=>{
var C=function(s){return (s||'').replace(/\s+/g,' ').trim()};
var r=[...document.querySelectorAll('.questionLi')].map(function(q,i){
  var tm=q.querySelector('.TiMu')||q;
  var ab=[...q.querySelectorAll('.answerBg')];
  var c=tm.cloneNode(true);
  c.querySelectorAll('.answerBg').forEach(function(x){x.remove()});
  var s=C(c.innerText).slice(0,180);
  var o=ab.map(function(a){return C(a.innerText).replace(/^[A-H][\s.、:：]*/,'')});
  var ta=q.querySelector('textarea'),f=q.querySelector('iframe');
  var k=(ta&&f)?'essay':(ab.length?'obj':'blank');
  var cur=-1;
  ab.forEach(function(a,j){var sp=a.querySelector('span');
    if(sp&&sp.className.indexOf('check_answer')>-1&&cur<0){cur=j}});
  return{n:i+1,k:k,s:s,o:o,cur:cur};
});
var j=JSON.stringify(r);
try{copy(j)}catch(e){}
return r.length;
})()
