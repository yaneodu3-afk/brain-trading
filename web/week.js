'use strict';
(()=>{
 const $=id=>document.getElementById(id),put=(id,value)=>$(id).textContent=value;
 const el=(tag,text,cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n};
 const number=n=>n.toLocaleString('ko-KR'),won=n=>number(n)+'원';
 const stamp=d=>d.slice(0,16).replace('T',' '), plus=n=>n>0?'+':'';
 const fmt=(v,kr)=>kr?won(Math.round(v)):'$'+v.toFixed(2);
 const side=o=>(o.side==='BUY'?'매수':'매도')+' '+number(o.qty)+'주';
 let token,state,timer,busy;
 const LEAD={pending:'체결을 기다리는 주문이 있습니다.',held:'이미 산 종목입니다.',rule:'자료는 모두 있지만 매수 조건을 채우지 못했습니다.',
   data:'투자 원칙을 확인할 자료가 모자랍니다. 다음 점검에서 다시 찾습니다.',locked:'지금 설정으로는 자료를 구할 수 없어 점검을 반복해도 사지 못합니다.'};
 function reasons(s){
   const w=s.why;$('why').hidden=$('basis').hidden=!w;
   if(!w)return;
   put('basis',w.basis+(w.days.length?' · 장중 가격은 반영하지 않습니다':''));
   put('whyValue',w.value);
   $('whyNext').replaceChildren(...w.updates.map(u=>el('p',(w.updates.length>1?(u.market==='KR'?'국내 · ':'미국 · '):'')+u.text)));
   $('stockBar').style.width=w.stock+'%';$('stockBar').hidden=!w.stock;
   $('split').setAttribute('aria-label','주식 '+w.stock+'%, 현금 '+w.cash+'%');
   put('stockShare','주식 '+w.stock+'%');put('cashShare','현금 '+w.cash+'%');put('stockWon',won(s.value));put('cashWon',won(s.cash));
   const parts=[];
   if(w.stock)parts.push('보유 주식이 10% 움직이면 전체 평가액은 약 '+(w.stock/10).toFixed(1)+'% 움직입니다.');
   if(w.limit!=null)parts.push(w.room?'매수 한도는 아직 '+won(w.room)+' 남아 있습니다. 돈이 모자라서가 아니라 조건을 채운 종목이 없어 현금으로 두고 있습니다.':
     w.limit?'이번 매수 한도를 모두 썼습니다.':'거시경제 위험 때문에 지금은 새로 사지 않습니다.');
   else parts.push('최신 거시경제 지표를 확인할 때까지 새로 사지 않습니다.');
   put('whyCash',s.finished?'7일이 끝나 새로 사지 않습니다.':parts.join(' '));
   const open=new Set([...$('whyGroups').querySelectorAll('details[open]')].map(d=>d.dataset.kind)),first=!$('whyGroups').childElementCount;
   $('whyGroups').replaceChildren(...w.groups.map(g=>{
     const d=el('details','',g.kind),head=el('summary',g.title);
     d.dataset.kind=g.kind;d.open=first?g.kind==='locked':open.has(g.kind);
     head.append(el('b',g.rows.length+'곳'));d.append(head,el('p',LEAD[g.kind]));
     for(const r of g.rows){
       const n=el('div','','item');n.append(el('strong',r.name),el('small',r.done+'/'+r.steps+'단계'),el('div',r.text));d.append(n);
     }
     return d;
   }));
   if(!w.groups.length)$('whyGroups').append(el('p','아직 후보를 고르는 중입니다.'));
 }
 function show(s){
   state=s;
   const on=s.open&&!s.paused,ctl=$('control');
   put('phase',!s.open?'시작 전':s.finished?'7일 종료':s.paused?'일시 중지':s.working?'분석 중':'진행 중');
   $('phase').classList.toggle('on',on);
   document.querySelector('trading-hands').toggleAttribute('moving',on);
   put('note',!s.open?'초파리가 국내와 미국 기업을 직접 고릅니다. 시작 후 7일간 공개 종가로 모의 매매합니다.':s.working?s.progress:s.note);
   ctl.hidden=!!s.finished;
   ctl.disabled=false;
   ctl.classList.toggle('secondary',on);
   ctl.textContent=!s.open?'가상 2,000만 원으로 시작':on?'모의투자 일시 중지':'남은 기간 재개';
   if(!s.open)return;
   for(const key of ['clock','funds','history'])$(key).hidden=false;
   put('flies','초파리 '+s.flies+'마리');
   put('type',s.finished?'최종 평가액':'가상 계좌 평가액');
   put('nav',won(s.equity));
   put('pnl',plus(s.profit)+won(s.profit)+' ('+plus(s.profit)+s.rate.toFixed(s.rate&&Math.abs(s.rate)<.01?3:2)+'%)');
   $('pnl').className=s.profit>0?'positive':s.profit<0?'negative':'';
   reasons(s);
   $('elapsed').value=s.finished?100:Math.max(0,Math.min(100,100*(Date.now()-Date.parse(s.opened))/(Date.parse(s.ends)-Date.parse(s.opened))));
   put('from','시작 '+stamp(s.opened));put('until','종료 '+stamp(s.ends));
   put('tick','한국 시간 · '+(s.checked?'마지막 평가 '+stamp(s.checked)+' · '+s.checks+'회':'첫 평가 대기'));
   for(const k of ['amount','cash','value','spent','reserved'])put(k,won(s[k]));
   $('holdings').replaceChildren(...Object.entries(s.held).map(([k,v])=>el('span',k+' '+number(v)+'주')));
   const orders=$('orders');orders.replaceChildren();
   const instrument=key=>s.rows.find(row=>row.symbol===key);
   if(s.pending){
     const p=s.pending;
     const row=instrument(p.symbol),ticket=el('div','','trade');
     ticket.append(el('b',(row?.name||p.symbol)+' '+side(p)+' · 미체결'),
       el('p','가상 지정가 '+fmt(+p.price,row?.market==='KR')+' · 다음 거래일 종가 대기'),
       el('p',p.reason));
     orders.append(ticket);
   }
   for(const o of s.orders){
     const n=el('div','','trade');
     n.append(el('b',(instrument(o.symbol)?.name||o.symbol)+' '+side(o)+' · '+won(o.net)),el('p',o.day+' · '+o.reason));orders.append(n);
   }
   if(!orders.childElementCount)orders.append(el('p','아직 모의 주문이 없습니다.'));
   for(const region of ['KR','US']){
     const d=s.counts[region];
     put(region.toLowerCase(),d?.total?number(d.total)+'개':'조회 중');
   }
   put('size',s.rows.length?s.rows.length+'개':'선별 중');
   if(s.rows.length){
     const m=s.macro;
     put('regime',m.live?m.regime+' · 총 매수 한도 '+won(Math.floor(s.amount*m.exposure)):'거시경제 지표 확인 중');
     put('macro',m.live?(m.risk?.join(' · ')||'현재 거시 위험 신호 없음'):(m.missing||[]).join(' · '));
     const n=s.rows.filter(x=>x.done===x.steps).length;
     put('coverage',n+'개 기업 단계 검토 완료 · 자료가 부족한 종목은 보류합니다. 후보 선정과 매수 판단은 따로 표시합니다.');
   }
   $('rows').replaceChildren(...s.rows.map(x=>{
     const n=el('article','','trade'),top=el('div','','pair'),title=el('b',x.name+' ');
     title.append(el('small',x.symbol));
     top.append(title,el('b',x.done+'/'+x.steps+' · '+x.action,'tag'+(x.done===x.steps?' ready':'')));
     const line=el('p',x.reason),kr=x.market==='KR';
     n.append(top);
     if(x.price)n.append(el('p',x.date+' 종가 '+fmt(x.price,kr)+(x.value?' · 적정가 '+fmt(x.value,kr):'')));
     n.append(line);
     const observe=el('a','판단 근거와 신경망 보기 ›');observe.href='/observe?symbol='+encodeURIComponent(x.symbol);
     n.append(observe);
     x.evidence.forEach((id,i)=>{
        const a=el('a','지분 공시 '+(i+1));a.href='https://dart.fss.or.kr/dsaf001/main.do?rcpNo='+encodeURIComponent(id);
        a.target='_blank';a.rel='noopener noreferrer';n.append(a);
     });
     return n;
   }));
   $('marks').replaceChildren(...[...s.daily].reverse().map(([d,v,,count])=>{
     const n=el('div','','pair');n.append(el('span',d),el('b',won(v)),el('small','누적 '+count+'건'));return n;
   }));
   $('log').replaceChildren(...s.log.map(([d,message])=>el('p',stamp(d)+' · '+message,'sub')));
 }
 async function get(action='status'){
   if(busy)return;
   busy=true;
   clearTimeout(timer);$('control').disabled=true;
   try{
     if(location.hostname!=='127.0.0.1'||window.top!==window.self)throw Error('이 Mac의 전용 앱을 사용하세요.');
     const options={cache:'no-store',credentials:'same-origin',redirect:'error',mode:'same-origin'};
     if(!token)token=(await (await fetch('/api/config',options)).json()).token;
     const args=action==='status'?{action}:action==='start'?{action,amount:20000000}:{action,id:state.id};
     const r=await fetch('/api/week',{...options,method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':token},body:JSON.stringify(args)});
     const s=await r.json();
     if(!r.ok)throw Error(s.error||'다시 확인하세요.');
     $('error').hidden=true;show(s);
   }catch(e){
     token=null;$('error').hidden=false;
     put('error',e instanceof TypeError||e instanceof SyntaxError?'앱에 연결할 수 없습니다. 마지막 표시값을 유지하고 다시 조회합니다.':e.message);
     put('phase','연결 대기');$('phase').classList.remove('on');document.querySelector('trading-hands').removeAttribute('moving');
   }finally{
     busy=false;
     if(!state?.finished)timer=setTimeout(()=>get(),!token||state?.working?5000:30000);
   }
 }
 $('control').onclick=()=>get(!state.open?'start':state.paused?'resume':'pause');
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)get()});
 const circuit=BrainCircuit($('miniCircuit'),true);
 let seen='',off;
 async function pulse(){
   if(token&&!document.hidden&&state?.open&&!state.paused&&!state.finished){
     try{
       const r=await fetch('/api/observe',{method:'POST',credentials:'same-origin',redirect:'error',mode:'same-origin',
        headers:{'Content-Type':'application/json','X-Engine-Token':token},body:'{"action":"pulse"}'});
       if(r.ok){
         const x=await r.json();
         if(x.trace&&seen!==x.id){
           seen=x.id;circuit.show(x.trace);clearTimeout(off);off=setTimeout(()=>circuit.show(null),1600);
         }
       }
     }catch{circuit.show(null)}
   }else circuit.show(null);
   setTimeout(pulse,1800);
 }
 async function bulletin(){
   if(token&&!document.hidden){
     try{
       const r=await fetch('/api/observe',{method:'POST',credentials:'same-origin',redirect:'error',mode:'same-origin',
        headers:{'Content-Type':'application/json','X-Engine-Token':token},body:'{"action":"bulletin"}'});
       const d=r.ok?await r.json():{},link=$('bulletin');
       link.hidden=!d.unread;
       if(d.unread){
         link.textContent='새 전략 보고 '+d.unread+'건 ';
         link.append(el('span',d.top.fly+' · '+d.top.title+' ›'));
       }
     }catch{$('bulletin').hidden=true}
   }
   setTimeout(bulletin,token?30000:700);
 }
 get();pulse();bulletin();
})();
