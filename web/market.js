'use strict';
(()=>{
 const $=id=>document.getElementById(id),set=(id,text)=>$(id).textContent=text;
 const number=(n,d=2)=>n.toLocaleString('ko-KR',{maximumFractionDigits:d});
 const won=n=>number(n,0)+'원', sign=n=>n>0?'+':'', percent=n=>sign(n)+n.toFixed(2)+'%';
 const color=n=>n>0?'positive':n<0?'negative':'';
 const node=(tag,text,cls='')=>{const el=document.createElement(tag);el.textContent=text;el.className=cls;return el};
 const link=(url,text)=>{const a=node('a',text);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a};
 let token,months=1,fractional=true,latest=0,account,busy=false,lastOptions,timer,onlyFunds=false;
 const fmtPrice=(v,usd)=>usd?'$'+number(v):won(v);
 function error(e){
   $('error').hidden=false;
   set('error',e instanceof TypeError||e instanceof SyntaxError?'자료에 연결할 수 없습니다. 이 Mac에서 앱을 실행한 뒤 새로고침하세요.':e.message);
 }
 async function api(action,p={}){
   const r=await fetch('/api/market',{method:'POST',mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',
      headers:{'Content-Type':'application/json','X-Engine-Token':token},body:JSON.stringify({...p,action})});
   const s=await r.json();
   if(!r.ok)throw Error(s.error||'조회에 실패했습니다.');
   return s;
 }
 function settings(){
   const raw=$('amount').value.replaceAll(',','').trim();
   if(!/^\d{1,11}$/.test(raw)||+raw<1||+raw>1e10)throw Error('금액은 1원부터 100억 원까지 정수로 입력하세요.');
   const symbols=($('basket').value||$('symbols').value).trim().split(/[,\s]+/).filter(Boolean);
   if(!symbols.length)throw Error('비교할 종목을 입력하세요.');
   return {amount:+raw,months,fractional,symbols,...Object.fromEntries(['krFee','usFee','spread','tax'].map(k=>[k,Number($(k).value)]))};
 }
 function chart(s){
   const svg=$('chart'),history=s.history;
   svg.replaceChildren();
   function draw(tag,attrs,parent=svg){
     const n=document.createElementNS('http://www.w3.org/2000/svg',tag);
     for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
     parent.append(n);return n;
   }
   const levels=[s.amount,...history.map(r=>r[1])],hi=Math.max(...levels),lo=Math.min(...levels);
   const x=i=>5+590*i/(history.length-1),y=n=>hi===lo?122:200-161*(n-lo)/(hi-lo);
   const stroke=s.profit<0?'#2163dc':s.profit>0?'#dc4857':'#657993';
   const d=history.map((r,i)=>(i?'L':'M')+x(i)+' '+y(r[1])).join(' ');
   const g=draw('linearGradient',{id:'grad',x1:0,y1:0,x2:0,y2:1},draw('defs',{}));
   draw('stop',{offset:0,'stop-color':stroke,'stop-opacity':.18},g);
   draw('stop',{offset:1,'stop-color':stroke,'stop-opacity':.01},g);
   draw('path',{d:d+' L595 218 H5Z',fill:'url(#grad)'});
   draw('path',{d:'M5 '+y(s.amount)+'H595',stroke:'#a7b5cc','stroke-dasharray':'6 5',fill:'none'});
   draw('path',{d,stroke,fill:'none','stroke-width':2.5,'stroke-linejoin':'round','vector-effect':'non-scaling-stroke'});
   const pin=draw('circle',{r:5,fill:stroke,stroke:'#fff','stroke-width':2});
   const show=i=>{pin.setAttribute('cx',x(i));pin.setAttribute('cy',y(history[i][1]));set('cursor',history[i][0]+'　'+won(history[i][1]))};
   svg.onpointermove=e=>{const b=svg.getBoundingClientRect();show(Math.min(history.length-1,Math.max(0,Math.round((e.clientX-b.left)/b.width*(history.length-1)))))};
   svg.onpointerleave=()=>show(history.length-1);svg.onpointerleave();
 }
 function show(s){
   $('values').hidden=$('breakdown').hidden=false;
   set('state',s.old?'최신 조회가 지연돼 저장된 날짜까지 계산했습니다.':'');
   set('range',s.start+' ~ '+s.end);
   set('first',s.start);set('last',s.end);
   onlyFunds=s.rows.every(r=>r.etf);
   set('endValue',won(s.endValue));set('profit',sign(s.profit)+won(s.profit)+' ('+percent(s.rate)+')');$('profit').className=color(s.profit);
   set('principal',won(s.amount));set('cash',won(s.cash));set('cost',won(s.fees));set('drawdown',s.mdd.toFixed(2)+'%');
   chart(s);
   const missed=s.rows.filter(r=>!r.qty).map(r=>r.name);
   set('explain',s.count+'개 공통 거래일 · '+(fractional?'소수점 매수 가정':'1주 단위')+' · '+s.rows.map(r=>r.name).join(' / ')+
     (missed.length?' · '+missed.join(', ')+' 매수 금액이 부족해 해당 금액은 현금으로 남았습니다.':''));
   $('rows').replaceChildren(...s.rows.map(r=>{
     const card=node('article','','stock'), top=node('div','','pair'), b=node('b',r.name+' '),usd=r.currency==='USD';
     b.append(node('span',r.symbol));top.append(b,node('b',sign(r.profit)+won(r.profit),color(r.profit)));
     const details=node('p',fmtPrice(r.buy,usd)+' → '+fmtPrice(r.sell,usd)+' · '+number(r.qty,6)+'주 · ');
     details.append(link(r.url,'시세 보기'));
     card.append(top,details,node('p','매수 지출 '+won(r.paid)+' · 매도 수령 '+won(r.value)+' · 비용 등 '+won(r.fees)));return card;
   }));
   $('fx').replaceChildren();
   if(s.fx.length)$('fx').append(link(s.fxUrl,'원·달러 환율'),'　'+s.fx.map(f=>f.date+' '+number(f.value)+'원').join(' → '));
   set('source','Yahoo Finance · 시세 수집 '+new Date(s.checked).toLocaleString('ko-KR',{timeZone:'Asia/Seoul'})+' KST · 비용 등에 원 단위 반올림 차이 포함');
 }
 function dirty(){
   latest++;lastOptions=null;
   set('state','입력값을 반영하려면 수익을 계산하세요.');
   $('values').hidden=$('breakdown').hidden=true;
   set('range','');
   if(!account?.open)showAccount(account||{open:false});
 }
 async function calculate(){
   dirty();
   const key=latest;
   $('error').hidden=true;
   try{
     const args=settings();set('state','종가와 환율을 계산하고 있습니다.');
     const data=await api('replay',args);
     if(key!==latest)return;
     lastOptions=args;
     show(data);
     if(!account?.open)showAccount(account||{open:false});
   }catch(e){if(key===latest){error(e);set('state','계산 대기')}}
 }
 function showAccount(s){
   account=s;
   const panel=$('account'),historyOpen=panel.querySelector('details')?.open;panel.replaceChildren();
   function button(name,text,cls='action'){
     const el=node('button',text,cls);el.dataset.task=name;panel.append(el);return el;
   }
   if(!s.open){
     panel.append(node('p','가상 계좌를 만들면 오늘부터 단순 보유와 초파리의 성과를 따로 기록합니다. 매매에는 실제 돈이 쓰이지 않습니다.'));
     if(lastOptions){
       panel.append(node('p',won(lastOptions.amount)+' · '+lastOptions.symbols.join(', ')+' · '+(lastOptions.fractional?'소수점 가정':'1주 단위'),'detail'));
       if(onlyFunds){
         panel.append(node('p','현재 선택한 ETF는 단순 보유만 추적합니다. 초파리의 매매 판단을 함께 보려면 기업을 선택하세요.'));
         button('companies','삼성전자 · 엔비디아로 계산');
         button('open','ETF 단순 보유 추적하기','action secondary');
       }else{
         panel.append(node('p','첫 비교 매수는 계좌를 만든 날 이후 첫 공통 거래일 종가로 계산합니다. 초파리는 자료가 부족하거나 매수 조건을 충족하지 못하면 현금을 보유합니다.'));
         if(s.sources?.length){
           const option=node('label','','provider'),box=node('input','');
           box.type='checkbox';box.id='useResearch';
           option.append(box,'기존 '+s.sources.join(' · ')+' 자료 조회 허용 (이용료 발생 가능)');
           panel.append(option);
         }else panel.append(node('p','공개 시세로 단순 보유 수익을 추적할 수 있습니다. 국내 지분공시나 미국 전문가 자료가 없으면 초파리는 매수를 보류합니다.','sub'));
         button('open','이 조건으로 가상 계좌 만들기');
       }
     }else panel.append(node('p','금액과 종목을 선택하고 수익을 먼저 계산하세요.'));
     return;
   }
   panel.append(node('p',s.settings.symbols.join(' · ')+' · '+won(s.amount)+' · '+(s.paused?'중지됨':s.working?'갱신 중':'추적 중')));
   const pnl=s.equity-s.amount;
   panel.append(node('p','초파리 '+won(s.equity)+' ('+percent(100*pnl/s.amount)+')','metric'),
     node('p','손익 '+sign(pnl)+won(pnl)+' · 현금 '+won(s.cash)+' · 보유 주식 '+won(s.value)));
   const bench=s.benchmark;
   panel.append(node('p',bench.start?'단순 보유 '+won(bench.endValue)+' ('+percent(bench.rate)+') · '+bench.start+' ~ '+bench.end:'단순 보유 · 계좌 개설 후 첫 공통 거래일 종가 대기','detail'));
   const diff=s.equity-bench.endValue;
   if(bench.start)panel.append(node('p','단순 보유 대비 '+sign(diff)+won(diff),color(diff)));
   if(s.curve.length){
     const details=node('details','');
     details.open=!!historyOpen;
     details.append(node('summary','일별 평가액 비교'));
     const table=node('table','');
     const header=table.insertRow();
     for(const h of ['날짜','초파리','단순 보유'])header.append(node('th',h));
     for(const [d,total,base] of [...s.curve].reverse()){
       const row=table.insertRow();
       row.insertCell().textContent=d;
       row.insertCell().textContent=won(total);
       row.insertCell().textContent=base===undefined?'–':won(base);
     }
     const scroll=node('div','','scroll');
     scroll.append(table);details.append(scroll);panel.append(details);
   }
   for(const [symbol,qty] of Object.entries(s.held))panel.append(node('p',symbol+' · '+number(qty,6)+'주 보유'));
   panel.append(node('p',s.note));
   if(s.pending)panel.append(node('p',s.pending.symbol+' · '+(s.pending.side==='BUY'?'매수':'매도')+' '+s.pending.qty+'주 · 다음 거래일 종가 대기'));
   for(const row of s.review)panel.append(node('p',row.name+' · '+row.complete+'/'+row.steps+'단계 · '+row.action+'\n'+row.reason,'detail'));
   for(const order of s.paperOrders)panel.append(node('p',order.day+' '+order.symbol+' '+(order.side==='BUY'?'매수':'매도')+' '+order.filled+'주 · '+won(order.net),'detail'));
   panel.append(node('p','초파리는 공시와 뉴스, 거시 지표를 확인합니다. 판단일 이후 첫 거래일 종가가 지정가와 한도에 맞을 때만 가상 체결합니다. 앱 실행 중 30분마다 확인합니다.'));
   if(s.checked)panel.append(node('p','확인 '+s.checked.slice(0,16).replace('T',' ')+' KST'));
   button(s.paused?'resume':'pause',s.paused?'추적 재개':'추적 중지',s.paused?'action':'action secondary');
   if(s.paused)button('clear','이 가상 계좌의 기록 삭제','clear');
 }
 async function track(action){
   if(busy)return;
   if(action==='clear'&&!confirm('실제 시세 모의투자 기록만 삭제할까요?'))return;
   if(action==='open'&&!lastOptions)return;
   clearTimeout(timer);busy=true;
   try{
     const s=await api(action,action==='open'?{...lastOptions,useResearch:!!$('useResearch')?.checked}:{id:account?.id,confirm:action==='clear'?'가상 기록 삭제':undefined});
     showAccount(s);
   }catch(e){error(e)}
   finally{
     busy=false;
     if(account?.open&&!account.paused)timer=setTimeout(()=>track('status'),account.working?5000:20000);
   }
 }
 $('account').onclick=e=>{
   if(e.target.dataset.task==='companies'){
     $('basket').value='005930.KS, NVDA';
     $('basket').onchange();
   }else if(e.target.dataset.task)track(e.target.dataset.task);
 };
 $('amount').oninput=()=>{if(/^[0-9,]+$/.test($('amount').value))$('amount').value=number(Number($('amount').value.replaceAll(',','')));dirty()};
 $('symbols').oninput=dirty;
 for(const k of ['krFee','usFee','spread','tax'])$(k).oninput=dirty;
 $('basket').onchange=()=>{$('custom').hidden=!!$('basket').value;if($('basket').value)calculate();else{dirty();$('symbols').focus()}};
 for(const group of ['amounts','period','units'])$(group).onclick=e=>{
   if(!e.target.value)return;
   if(group==='amounts')$('amount').value=number(+e.target.value);
   else{
     for(const b of $(group).children)b.setAttribute('aria-pressed',String(b===e.target));
     if(group==='period')months=+e.target.value;else fractional=e.target.value==='part';
   }
   calculate();
 };
 $('settings').onsubmit=e=>{e.preventDefault();calculate();if(matchMedia('(max-width:740px)').matches)$('state').scrollIntoView({block:'center'})};
 (async()=>{
   try{
     if(location.hostname!=='127.0.0.1'||window.top!==window.self)throw Error('이 Mac의 전용 앱을 사용하세요.');
     token=(await (await fetch('/api/config',{cache:'no-store',credentials:'same-origin',redirect:'error'})).json()).token;
     await Promise.all([track('status'),calculate()]);
   }catch(e){error(e)}
 })();
})();
