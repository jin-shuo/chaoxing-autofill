(function(){var A=window.__ANS,H='ABCDEFGH';
if(!A){copy('NO_ANS');return}
var q=[...document.querySelectorAll('.questionLi')],K=Object.keys(A),bad=[],ok=0;
var has=s=>s.className.indexOf('check_answer')>-1;
var tap=s=>['mousedown','mouseup','click'].forEach(t=>s.dispatchEvent(new MouseEvent(t,{bubbles:true,cancelable:true,view:window})));
K.forEach(k=>{var qi=q[+k-1];if(!qi){bad.push(k+':NOQ');return}
var ab=[...qi.querySelectorAll('.answerBg')],t=A[k];
ab.forEach((x,j)=>{var s=x.querySelector('span');if(!s)return;
if(has(s)!==(t.indexOf(H[j])>-1))tap(s)})});
K.forEach(k=>{var qi=q[+k-1];if(!qi)return;
var ab=[...qi.querySelectorAll('.answerBg')],t=A[k],g='';
ab.forEach((x,j)=>{var s=x.querySelector('span');if(s&&has(s))g+=H[j]});
var ac=ab.filter(x=>x.getAttribute('aria-checked')=='true').length;
if(g===t&&ac===t.length){ok++}else{bad.push(k+':'+t+'>'+g+'@'+ac)}});
var r='Q'+q.length+' ans'+K.length+' ok'+ok+' bad'+bad.length
+(bad.length?' !'+bad.join(','):'');
copy(r);return r})()
