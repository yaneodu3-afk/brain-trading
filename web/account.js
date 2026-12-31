'use strict';
(()=>{
 const $=id=>document.getElementById(id),put=(id,text)=>$(id).textContent=text;
 const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n};
 const number=n=>n.toLocaleString('ko-KR'),won=n=>number(n)+'원',sign=n=>n>0?'+':'';
 const digits=v=>v.replace(/[^\d]/g,''),day=t=>+t.slice(5,7)+'.'+ +t.slice(8,10),clock=t=>day(t)+' '+t.slice(11,16);
 let token,state,timer,busy=false,mode='put',failed=false;
 const LEAD={pending:'주문을 내고 체결을 기다립니다.',held:'이미 산 종목입니다.',rule:'자료는 모두 있지만 사는 조건을 채우지 못했습니다.',
   data:'확인할 자료가 모자랍니다. 다음 점검에서 다시 찾습니다.',locked:'지금 구조로는 자료를 구할 수 없어 사지 못합니다.'};
 function show(s){
   state=s;
   $('closed').hidden=s.open;$('opened').hidden=!s.open;
   if(!s.open)return;
   put('owner',s.name);put('number','모의 '+s.number);put('equity',won(s.equity));
   const p=$('profit'),gain=el('b',sign(s.profit)+won(s.profit)+' ('+sign(s.profit)+s.rate.toFixed(s.rate&&Math.abs(s.rate)<.01?3:2)+'%)',s.profit>0?'positive':s.profit<0?'negative':'');
   p.replaceChildren(gain,document.createTextNode('넣은 돈 '+won(s.put)+' 기준'));
   $('rows').replaceChildren(...s.book.map(r=>{
     const tr=el('tr'),text=el('td');text.append(el('b',r.kind),document.createTextNode(r.text));text.title=r.kind+' '+r.text;
     tr.append(el('td',day(r.at)),text,el('td',sign(r.move)+number(r.move)),el('td',number(r.balance)));return tr;
   }));
   $('older').hidden=s.entries<=s.book.length;put('older','최근 '+s.book.length+'줄만 보여 줍니다. 전체 '+s.entries+'줄');
   put('phase',s.paused?'투자 멈춤':s.working?'종목 살펴보는 중':'투자하는 중');
   put('control',s.paused?'다시 투자':'투자 멈추기');
   put('note',s.working&&s.progress?s.progress:s.note);
   put('checked',s.checked?'마지막 확인 '+clock(s.checked)+' · '+s.checks+'번째':'첫 확인을 기다립니다. 처음에는 자료를 모으느라 몇 분 걸릴 수 있습니다.');
   put('free','지금 뺄 수 있는 금액 '+won(s.free)+(s.reserved?' · 주문에 잡힌 돈 '+won(s.reserved):''));
   const held=s.held.map(h=>{const n=el('div','','own'),l=el('div',h.name);l.append(el('small',number(h.qty)+'주 · '+day(h.day)+' 종가'));n.append(l,el('b',won(h.value)));return n});
   if(s.pending)held.push(el('p',s.pending.name+' '+number(s.pending.qty)+'주를 '+(s.pending.side==='BUY'?'사려고':'팔려고')+' 다음 종가를 기다립니다.'));
   $('held').replaceChildren(...(held.length?held:[el('p','아직 산 주식이 없습니다. 조건에 맞는 종목이 없으면 현금으로 둡니다.')]));
   $('whyBox').hidden=!s.groups.length;
   put('room',s.limit==null?'최신 거시경제 지표를 확인할 때까지 새로 사지 않습니다.':s.room?'아직 '+won(s.room)+'까지 더 살 수 있습니다. 조건을 채운 종목이 없어 기다립니다.':s.limit?'이번에 살 수 있는 한도를 다 썼습니다.':'거시경제 위험 때문에 지금은 새로 사지 않습니다.');
   const open=new Set([...$('groups').querySelectorAll('details[open]')].map(d=>d.dataset.kind));
   $('groups').replaceChildren(...s.groups.map(g=>{
     const d=el('details'),h=el('summary',g.title),ul=el('ul');d.dataset.kind=g.kind;d.open=open.has(g.kind);h.append(el('b',g.rows.length+'곳'));
     for(const r of g.rows){const li=el('li');li.append(el('b',r.name+' '+r.done+'/'+r.steps+'단계'),document.createTextNode(r.text));ul.append(li)}
     d.append(h,el('p',LEAD[g.kind],'small'),ul);return d;
   }));
   $('close').disabled=!s.paused;
 }
 async function call(action='status',extra={}){
   if(busy)return false;
   busy=true;clearTimeout(timer);
   for(const id of ['openButton','moveButton','control'])$(id).disabled=true;
   let ok=false;
   try{
     if(location.hostname!=='127.0.0.1'||window.top!==window.self)throw Error('이 Mac의 전용 앱을 사용하세요.');
     const options={cache:'no-store',credentials:'same-origin',redirect:'error',mode:'same-origin'};
     if(!token)token=(await(await fetch('/api/config',options)).json()).token;
     const body={...extra,action};
     if(!['status','open'].includes(action))body.id=state.id;
     const r=await fetch('/api/account',{...options,method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':token},body:JSON.stringify(body)});
     const s=await r.json();
     if(r.status===403)token=null;
     if(!r.ok)throw Error(s.error||'다시 확인하세요.');
     // Keep what the person asked for on screen: a background refresh only clears its own error.
     if(action!=='status'||failed)$('error').hidden=true;
     failed=false;show(s);ok=true;
   }catch(e){
     const down=e instanceof TypeError||e instanceof SyntaxError;
     if(down){token=null;failed=true}
     $('error').hidden=false;put('error',down?'앱이 꺼져 있습니다. 브레인 트레이딩을 다시 열면 이어집니다.':e.message);
   }finally{
     busy=false;
     for(const id of ['openButton','moveButton','control'])$(id).disabled=false;
     timer=setTimeout(()=>call(),!token||state?.working||(state?.open&&!state.paused&&!state.checks)?5000:30000);
   }
   return ok;
 }
 // A click must not disappear behind a background refresh.
 async function act(action,extra){for(let i=0;busy&&i<100;i++)await new Promise(r=>setTimeout(r,100));return call(action,extra)}
 function choose(next){
   mode=next;
   for(const id of ['put','take'])$(id).setAttribute('aria-pressed',id===mode);
   put('moveButton',mode==='put'?'모의 돈 넣기':'모의 돈 빼기');
 }
 for(const id of ['first','amount'])$(id).oninput=()=>{const v=digits($(id).value);$(id).value=v?number(+v):''};
 for(const box of document.querySelectorAll('.quick'))box.onclick=e=>{if(e.target.value)$(box.dataset.for).value=number(+e.target.value)};
 $('put').onclick=()=>choose('put');$('take').onclick=()=>choose('take');
 $('openForm').onsubmit=e=>{e.preventDefault();act('open',{name:$('name').value,amount:+digits($('first').value)}).then(ok=>ok&&scrollTo(0,0))};
 $('moveForm').onsubmit=e=>{e.preventDefault();act(mode,{amount:+digits($('amount').value)})};
 $('control').onclick=()=>act(state.paused?'resume':'pause');
 $('close').onclick=()=>act('close',{confirm:'모의 계좌 해지'}).then(ok=>{if(ok){$('closing').open=false;scrollTo(0,0)}});
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)call()});
 call();
})();
