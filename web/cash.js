'use strict';
(()=>{
 const $=id=>document.getElementById(id),put=(id,text)=>$(id).textContent=text;
 const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n};
 const num=n=>Math.round(n).toLocaleString('ko-KR'),won=n=>num(n)+'원',sign=n=>n>0?'+':'',tone=n=>n>0?'positive':n<0?'negative':'',pct=n=>sign(n)+(n*100).toFixed(1)+'%';
 const when=t=>+t.slice(5,7)+'월 '+ +t.slice(8,10)+'일 '+t.slice(11,16),digits=()=>+$('budget').value.replace(/\D/g,'');
 const WORD={DONE:'체결',PENDING:'체결 대기',SUBMITTING:'확인 중',UNKNOWN:'접수 확인 안 됨',REJECTED:'체결 안 됨'};
 let token,S,busy=false,timer,failed=false,picked='';
 async function call(action='status',extra={}){
   if(busy)return false;
   busy=true;clearTimeout(timer);let ok=false;$('start').disabled=action==='arm';
   try{
     const o={cache:'no-store',credentials:'same-origin',redirect:'error',mode:'same-origin'};
     if(!token)token=(await(await fetch('/api/config',o)).json()).token;
     const r=await fetch('/api/cash',{...o,method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':token},body:JSON.stringify({...extra,action})}),d=await r.json();
     if(r.status===403)token=null;
     if(!r.ok)throw Error(d.error||'다시 확인하세요.');
     if(action!=='status'||failed)$('error').hidden=true;
     failed=false;S=d;show();ok=true;
   }catch(e){
     const down=e instanceof TypeError||e instanceof SyntaxError;if(down){token=null;failed=true}
     $('error').hidden=false;put('error',down?'앱과 연결이 끊겼습니다. 앱이 꺼졌다면 매매도 멈춘 것입니다. 거래소 앱에서 주문 내역을 확인하세요.':e.message);if(action!=='status')$('error').scrollIntoView({block:'center'});
   }finally{busy=false;$('start').disabled=!S?.versions.length&&!S?.team?.ready;timer=setTimeout(call,S?.armed?5000:15000)}
   return ok;
 }
 // Stopping never waits behind a refresh.
 async function act(...a){for(let i=0;busy&&i<200;i++)await new Promise(r=>setTimeout(r,50));return call(...a)}
 function note(){
   const team=$('version').value==='team',v=team?{passed:S.team.passed===S.team.seats}:S.versions.find(v=>v.id===$('version').value),top=v?.passed?S.most:S.unproven;$('followLine').hidden=!team;
   $('versionNote').classList.toggle('warn',!!v&&!v.passed);
   put('versionNote',team?`초파리 ${S.team.seats}마리가 의견을 모아 정합니다. 시험 세 번을 통과한 초파리는 ${S.team.passed}마리이고 나머지는 임시입니다. ${v.passed?'모두 통과해':'모두 통과하기 전이라'} ${won(top)}까지 맡길 수 있습니다.`:!v?'먼저 10분 시험장에서 시험해 판을 만드세요.':`처음 보는 기간 ${pct(v.gain)}, 그냥 보유 ${pct(v.hold)}. `+(v.old?'금요일 주문 계산을 고치기 전의 성적이라 지금 기준으로는 다르게 나옵니다. 새로 시험한 판이나 8마리 팀을 쓰세요. ':'')+(v.passed?`채점을 통과했습니다. ${won(top)}까지 맡길 수 있습니다.`:`채점을 통과하지 못한 판입니다. 우연히 나온 성적일 수 있어 ${won(top)}까지만 맡길 수 있습니다.`));
   put('stopNote',`${won(digits()*$('stop').value/100)}쯤 잃으면 새 주문을 멈춥니다.`);
 }
 function show(){
   const b=S.book,u=S.upbit,t=S.toss;
   put('upbit',u.connected?'연결됨 · '+won(u.krw||0):'연결 안 됨');$('upbit').className=u.connected?'on':'';$('upbitBox').hidden=u.connected;$('disconnect').hidden=!u.connected||S.armed;
   put('toss',t.connected?'연결됨 '+t.mask+(t.krw==null?'':' · '+won(t.krw)+(t.usd?' · $'+t.usd.toLocaleString('ko-KR'):'')):'연결 안 됨');$('toss').className=t.connected?'on':'';$('tossDoor').querySelector('b').textContent=t.connected?'토스증권 연결 관리':'토스증권 연결하기';
   const eight=S.team?.ready,ids=(eight?'team'+S.team.passed+',':'')+S.versions.map(v=>v.id).join();
   if($('version').dataset.ids!==ids){
     const first=!$('version').dataset.ids;$('version').dataset.ids=ids;picked=$('version').value||S.use;
     $('version').replaceChildren(...(eight?[Object.assign(el('option',`초파리 ${S.team.seats}마리 팀 · 시험 통과 ${S.team.passed}마리`),{value:'team'})]:[]),...(S.versions.length?S.versions.map(v=>{const o=el('option',v.n+'판 '+pct(v.gain)+(v.old?' · 옛 계산':v.passed?' · 통과':' · 통과 못 함'));o.value=v.id;return o}):eight?[]:[el('option','만든 판이 없습니다')]));
     if(picked==='team'&&eight||S.versions.some(v=>v.id===picked))$('version').value=picked;if(eight&&first)$('version').value='team';      // the eight are what this page is for; an older version stays one choice away
   }
   const any=!!S.versions.length||eight;$('needVersion').hidden=any;$('ready').hidden=!any;for(const n of $('ready').querySelectorAll('input,select,button'))n.disabled=!any;
   note();$('arm').hidden=S.armed;
   put('state',S.locked?'잠김':S.armed?'실제 돈으로 매매 중':'꺼짐');$('state').className='pill'+(S.armed?' on':'');
   put('message',S.message||(S.armed?'':b?.stopped?b.stopped.why:b?'앱을 다시 켰거나 아직 시작하지 않았습니다. 매매는 꺼져 있습니다.':'계좌를 연결하고 금액을 정하면 시작할 수 있습니다.'));
   $('book').hidden=!b;$('halt').hidden=!S.armed;$('sell').hidden=!b?.held.length;
   if(!b)return;
   put('equity',won(b.equity));put('profit',sign(b.profit)+won(b.profit)+' ('+sign(b.profit)+b.rate.toFixed(2)+'%)');$('profit').className=tone(b.profit);
   put('given',won(b.budget));put('spent',won(b.spent));put('free',won(b.free));put('today',sign(b.today)+won(b.today));$('today').className=tone(b.today);
   put('note',(b.checked?'마지막 확인 '+when(b.checked)+' · ':'')+(b.team?`${b.team.length}마리 팀(통과 ${b.team.filter(f=>f.passed).length})`:b.n+'판')+' · '+b.note);
   const row=(a,s,c,cls,bad)=>{const d=el('div','','line'),l=el('span',a);l.append(el('small',s,bad?'bad':''));d.append(l,el('b',c,cls));return d};
   $('held').replaceChildren(...(b.held.length?[el('h3','앱이 산 것')]:[]),...b.held.map(h=>row(h.name,'산 금액 '+won(h.cost),won(h.value)+' · '+sign(h.value-h.cost)+won(h.value-h.cost),tone(h.value-h.cost))));
   $('log').replaceChildren(...(b.orders.length?[el('h3','주문 기록')]:[]),...b.orders.map(o=>{
     const d=row(o.name,when(o.at)+' · '+WORD[o.status]+(o.why?' · '+o.why:''),(o.side==='BUY'?'매수 ':'매도 ')+won(o.money)+(o.profit==null?'':' · '+sign(o.profit)+won(o.profit)),o.profit==null?'':tone(o.profit),['UNKNOWN','REJECTED'].includes(o.status));
     if(['UNKNOWN','SUBMITTING'].includes(o.status)&&o.old&&!S.armed){const x=el('button','거래소에서 체결 안 된 것을 확인함');x.type='button';x.onclick=()=>{if(confirm('거래소 앱의 주문 내역에 이 주문이 없는 것을 직접 확인했나요? 체결된 주문을 지우면 장부가 틀어집니다.'))act('settle',{id:o.id,confirm:'체결되지 않음'})};d.firstChild.append(x)}
     return d}));
 }
 $('keys').onsubmit=async e=>{e.preventDefault();const p={access:$('access').value,secret:$('secret').value};$('access').value=$('secret').value='';for(const id of ['access','secret'])$(id).dispatchEvent(new Event('input'));if(await act('connect',p))$('upbitBox').open=false};
 $('disconnect').onclick=()=>act('disconnect');
 $('version').onchange=note;$('stop').onchange=note;
 $('budget').oninput=()=>{const v=$('budget').value.replace(/\D/g,'');$('budget').value=v?num(+v):'';note()};
 $('amounts').onclick=e=>{if(e.target.value){$('budget').value=num(+e.target.value);note()}};
 $('arm').onsubmit=async e=>{e.preventDefault();if(await act('arm',{version:$('version').value,budget:digits(),stop:+$('stop').value,follow:$('follow').checked,confirm:$('phrase').value.trim()}))$('phrase').value=''};
 $('halt').onclick=()=>act('stop');
 $('sell').onclick=()=>{if(confirm('매매를 멈추고, 앱이 산 것을 지금 값에 모두 팔까요?'))act('sellall',{confirm:'모두 팔기'})};
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)call()});
 call();
})();
