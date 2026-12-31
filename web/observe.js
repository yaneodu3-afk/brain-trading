'use strict';
(()=>{
 const $=key=>document.getElementById(key);
 const put=(key,text)=>$(key).textContent=text;
 const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.className=cls;n.textContent=text;return n};
 const button=(label,go,cls='')=>{const n=el('button',label,cls);n.type='button';n.onclick=go;return n};
 const link=(label,url)=>{const a=el('a',label);a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a};
 const fmt=(n,d=2)=>n==null?'—':Number(n).toLocaleString('ko-KR',{maximumFractionDigits:d});
 const signed=n=>(n>0?'+':'')+Number(n).toFixed(3);
 const won=n=>fmt(n,0)+'원';
 const price=(n,r=row())=>r?.market==='US'?'$'+fmt(+n):won(+n);
 const date=s=>s?String(s).slice(5,16).replace('T',' '):'—';
 const time=s=>s?String(s).slice(11,19):'';
 const labels={cycle:'점검',screen:'후보 선정',source:'공시·재무',metric:'지표',price:'시세',news:'기사',rules:'투자 원칙',
              macro:'거시경제',neural:'신경망',learn:'학습',order:'모의 주문',decision:'판단',paper:'논문',skill:'기술 학습'};
 const metrics={
  rsi:['RSI · 14일','최근 상승폭과 하락폭의 균형을 확인합니다. 매수 후보의 신경망 입력에도 쓰입니다.'],
  price:['확정 종가','자체 추정 적정가와 비교하고, 이전 지정가 주문의 체결 조건을 확인합니다.'],
  volume:['거래량','거래량을 직전 20거래일 평균과 비교해 가격 움직임의 강도를 살핍니다.']
 };
 // Two of these are neural networks. The others are fixed rules and must never be shown as neurons.
 const MODULES=[
  {n:1,name:'후보 선정',kinds:['screen'],why:'수천 개 상장사에서 살펴볼 기업을 추립니다.'},
  {n:2,name:'거시경제',kinds:['macro'],why:'금리·물가·고용으로 이번에 투자할 수 있는 한도를 정합니다.'},
  {n:3,name:'공시·재무',kinds:['source'],why:'매출·이익·현금흐름으로 기업의 체력을 확인합니다.'},
  {n:4,name:'차트 지표',kinds:['metric','price'],why:'RSI·거래량·종가로 과열과 추세를 살핍니다.'},
  {n:5,name:'뉴스 위험',kinds:['news'],why:'현금흐름을 위협하는 보도가 있는지 찾습니다.'},
  {n:6,name:'투자 원칙',kinds:['rules'],why:'국내 8단계, 미국 9단계 원칙을 모두 충족했는지 대조합니다.'},
  {n:9,name:'논문 연구',kinds:['paper'],tail:true,why:'매매에서 풀지 못한 의문의 답을 공개 논문에서 찾습니다.'},
  {n:10,name:'매매 판단',kinds:['decision','order'],tail:true,why:'모든 결과를 모아 가상 주문을 낼지 정합니다.'},
  {n:11,name:'기술 학습',kinds:['skill'],tail:true,why:'부족한 투자기술을 크리에이터의 공개 글에서 찾아 시험합니다.'}
 ];
 const NETS={league:7,fafb:8};
 const calm=matchMedia('(prefers-reduced-motion: reduce)');
 const circuit=BrainCircuit($('circuit'));
 const office=FlyOffice($('camera'),{events:()=>events,open:e=>inspect(e),calm:()=>calm.matches});
 let book={rows:[],orders:[]},papers=[],lab=null,events=[],current=null,version=-1,epoch='',seq=0;
 let symbol=new URL(location.href).searchParams.get('symbol')||'',tab='rules',metric='rsi',filter='all';
 let following=true,playing=false,auto=false,queue=[],idx=-1,simulation=false,sampling=false,clock=null;
 let stream=[],streaming=false,typing=null,chosen=symbol,held=false;
 let token='',pollTimer,working=false,connected=false,searchResults=[],extra=null,focusIndex=-1,drawn='';
 let context={},asking=false,allReports=false,evidence='chart';
 function row(){return book.rows.find(x=>x.symbol===symbol)}
 function recent(){
   const matches=events.filter(e=>e.kind==='neural'&&e.trace&&e.symbol===symbol);
   return matches.filter(e=>e.batch===matches.at(-1).batch);
 }
 function playRecent(){
   const list=recent();
   if(!list.length)return;
   manual();filter='brain';pressed('filters','filter',filter);feed();
   queue=list;playing=true;step();
 }
 function pressed(root,key,value){
   for(const n of $(root).querySelectorAll('button'))n.setAttribute('aria-pressed',String(n.dataset[key]===value));
 }
 function badge(){
   const active=connected&&book.open&&!book.paused&&!book.finished;
   const busy=working||!!lab?.busy||!!lab?.skills?.busy;
   $('status').className='status'+(active?' on':'')+(busy&&active?' busy':'');
   put('status',!connected?'연결 대기':!book.open?'시작 전':book.finished?'7일 종료':book.paused?'일시 중지':working?'분석 중':lab?.busy?'논문 연구 중':lab?.skills?.busy?'기술 학습 중':'다음 점검 대기');
   put('stamp','7일 모의투자 · '+(book.checked?'최근 평가 '+date(book.checked)+' KST':'한국 시간'));
   $('live').setAttribute('aria-pressed',String(following));
   $('play').disabled=!(events.length||queue.length);
   put('play',playing?'Ⅱ 일시 정지':!following&&idx>=0&&idx<queue.length-1?'▷ 이어 보기':'▷ 기록 재생');
   $('next').disabled=following||idx<0||idx>=queue.length-1;
   $('next').hidden=following||!queue.length;
   const count=recent().length;
   $('recent').hidden=!count||playing;
   put('recent','회로 '+count+'건 재생');
   $('sample').disabled=sampling||!connected;
   put('sample',sampling?'계산 중':row()?.eligible?'저장 자료로 계산':'예제로 계산');
 }
 function moduleOf(e){return MODULES.find(m=>m.kinds.includes(e?.kind))}
 function nets(e){return Object.keys(e?.trace||{}).filter(k=>NETS[k])}
 function illuminate(e){
   const trace=e?.trace||null,used=nets(e),m=e&&!(e.kind==='cycle')?moduleOf(e):null;
   circuit.show(trace);
   for(const b of document.querySelectorAll('.modules button')){
     const on=!!m&&+b.dataset.n===m.n;
     b.classList.toggle('on',on);b.setAttribute('aria-pressed',String(on));
   }
   for(const [k,n] of Object.entries(NETS)){
     const v=trace?.[k];
     document.querySelector('#lobes [data-net='+k+']').classList.toggle('on',!!v);
     put(k+'Count',v?'입력 '+fmt(v.ids.length)+'/'+fmt(v.n)+' · 출력 '+v.out.length+' · 연결 '+fmt(v.links):'꺼짐');
   }
   document.body.classList.toggle('lit',!!(m||used.length));
   const numbers=[...(m?[m.n]:[]),...used.map(k=>NETS[k])].sort((a,b)=>a-b);
   put('light',!connected?'연결 대기':!numbers.length?'모두 꺼짐':numbers.join('·')+'번 켜짐'+(used.length?'':' · 신경망 꺼짐'));
 }
 function age(e){return e?.at?Math.max(0,Math.round((Date.now()-Date.parse(e.at))/1000)):0}
 function type(id,box,text,ms){
   const out=$(id),same=out.dataset.text===text;
   clearInterval(typing?.[id]);typing=typing||{};
   out.dataset.text=text;
   if(same||calm.matches||ms<260||document.hidden){out.textContent=text;return}
   const letters=[...text],start=performance.now(),span=Math.min(ms,letters.length*42);
   out.textContent='';
   typing[id]=setInterval(()=>{
     const n=Math.ceil((performance.now()-start)/span*letters.length);
     out.textContent=letters.slice(0,n).join('');
     if(n>=letters.length)clearInterval(typing[id]);
   },30);
 }
 function talk(e,ms=0){
   const item=row(),m=moduleOf(e),used=nets(e);
   const name=e?.fly||(!e&&book.pending?.symbol===symbol?book.names?.[book.pending.flyId]:'');
   put('who',name||'초파리 군집');
   const late=age(e);
   put('mode',simulation?(simulation.example?'가상 예제':'별도 계산')+' · '+(idx+1)+'/'+queue.length:
       streaming?'실시간'+(late>4?' · '+late+'초 전 계산':''):
       following?working||lab?.busy?'실시간 관찰':'최근 평가':
       (playing?auto?'지난 점검 다시 보기':'기록 재생':e?.id?'선택한 기록':'자료 확인')+(e?.at?' · '+time(e.at):''));
   const head=$('headline');head.replaceChildren();
   const title=used.length&&e.kind!=='paper'?used.map(k=>NETS[k]).join('·')+'번 신경망 작동':m?m.n+'번 '+m.name+' 작동':
     e?.kind==='cycle'?e.query:!e?(item?item.name+' · '+item.action:'다음 점검을 기다리고 있어요'):e.query;
   head.append(document.createTextNode(title));
   if(used.length||m)head.append(el('small',used.length?(e.trial?'연구용 신경망':'신경망'):m.n===9||m.n===11?'자료 조사':'규칙 계산',used.length?'net':''));
   put('why',e?.why||(item?item.name+'의 '+(item.market==='KR'?'국내 8단계':'미국 9단계')+' 투자 원칙을 확인했어요.':book.note||'최근 평가를 확인합니다.'));
   put('result',e?(e.name?e.name+' · ':'')+(e.result||(e.state==='start'?'찾는 중':'확인했습니다.')):(item?item.reason:''));
   if(e?.kind==='paper'){$('finder').classList.remove('finding');return}
   const asked=e?e.query:item?item.name+' · '+metrics[metric][0]:'자료 조회 대기';
   $('finder').classList.toggle('finding',!!e&&(streaming||playing));
   type('query','finder',asked,ms);
   $('origin').hidden=!e?.source;put('origin',e?.source||'');
 }
 function doc(title,meta,cls='',go=null){
   const n=go?button(title,go,'doc'):el('div',title,'doc');
   if(meta)n.append(el('small',meta,cls));
   return n;
 }
 function bars(title,rows,scale){
   const box=el('div');box.append(el('h3',title));
   for(const [name,v] of rows){
     const line=el('div','','bar2'),track=el('i'),fill=el('span','',v<0?'negative':'');
     fill.style.width=Math.min(100,Math.abs(v)*scale)+'%';track.append(fill);
     line.append(el('span',name),track,el('b',signed(v)));box.append(line);
   }
   return box;
 }
 // The panel under the fly shows the material behind this one step, never a generic picture.
 function show(e){
   const box=$('docs'),r=row();box.replaceChildren();evidence='chart';
   let meta=e?.source||'';
   const list=(rows,empty)=>{
     evidence='docs';
     for(const [t,day,risk] of rows)box.append(doc(t,[day,risk?'위험 표현 · '+risk:''].filter(Boolean).join(' · '),risk?'risk':''));
     if(!rows.length)box.append(el('p',empty,'empty'));
   };
   if(e?.kind==='news'){
     const saved=(r?.articles||[]).filter(a=>a.source===e.source).slice(0,4).map(a=>[a.title,a.date.slice(0,10),a.risk]);
     if(e.titles)list(e.titles,'이 출처에서 관련 기사를 찾지 못했습니다.');
     else if(e.state==='start')list([],'기사를 찾는 중입니다.');
     else if(e.source)list(saved,e.result||'관련 기사가 없습니다.');
     else list((r?.articles||[]).slice(0,4).map(a=>[a.title,a.source+' · '+a.date.slice(0,10),a.risk]),e.result||'관련 기사가 없습니다.');
   }else if(e?.kind==='skill'&&!e.trace){
     evidence='docs';
     for(const [t,note] of e.titles||[])box.append(doc(t,note));
     if(!e.titles?.length)box.append(el('p',e.result,'empty'));
   }else if(e?.kind==='source'){
     const notes=(r?.principles||[]).filter(p=>p.note).slice(0,3).map(p=>[p.note.slice(0,150),p.title,'']);
     if(e.titles)list(e.titles,e.result);else if(e.state==='start')list([],'공시와 재무제표를 찾는 중입니다.');else list(notes,e.result||'확인한 자료가 없습니다.');
   }else if(e?.kind==='screen'){
     evidence='docs';box.append(doc(e.result||'상장사 목록을 비교하는 중입니다.',e.query));
     if(e.state!=='start')for(const x of book.rows.filter(x=>(e.result||'').includes(x.name)))
       box.append(doc(x.name,x.symbol+' · '+x.action+' · '+x.reason,'',()=>{manual();selectStock(x.symbol);showEvent(null)}));
   }else if(e?.kind==='rules'){
     evidence='docs';
     for(const [i,p] of (r?.principles||[]).entries())box.append(doc((i+1)+'. '+p.title,p.missing?'자료 대기 · '+p.missing:'충족',p.missing?'wait':'ok'));
     if(!r?.principles?.length)box.append(el('p',e.result,'empty'));
   }else if(e?.factors){
     evidence='docs';meta=e.fly+' · 후보 점수 '+signed(e.score);
     const both=el('div','','bars');
     if(e.inputs?.length)both.append(bars('신경망에 크게 들어온 입력',e.inputs,100));
     both.append(bars('초파리 성향의 기여',e.factors.map(f=>[f.name+' '+f.weight+'%',f.contribution]),150));
     box.append(both,el('p',e.result,'formula'));
     if(!e.inputs?.length)box.append(el('p','이 기록은 입력값을 저장하기 전에 계산됐습니다.','formula'));
   }
   $('docs').hidden=evidence!=='docs';document.querySelector('.plot').hidden=evidence!=='chart';
   put('evidenceTitle',e?.factors?'왜 이 점수인가요':e?.kind==='rules'?'원칙 대조 결과':'검색한 자료');
   put('evidenceMeta',meta);
   if(evidence==='chart')draw();
 }
 function selectStock(key){
   if(!book.rows.some(r=>r.symbol===key))return;
   symbol=key;$('stock').value=symbol;
 }
 function showEvent(e,ms=0){
   const before=symbol+tab;current=e;
   if(e?.symbol&&!simulation)selectStock(e.symbol);
   extra=e?.points?.length?e:null;
   if(metrics[e?.chart])metric=e.chart;
   talk(e,ms);illuminate(e);show(e);badge();camera(e,ms);
   if(!streaming&&!playing){
     if(e?.kind==='news')tab='news';
     if(e?.kind==='order')tab='orders';
     if(e?.kind==='source'||e?.kind==='rules')tab='rules';
     if(e?.kind==='paper')tab='papers';
   }
   if(e?.kind==='paper'||!e)research(e,ms);
   if(symbol+tab!==before||focusIndex>=0||drawn!==symbol+tab+version){drawn=symbol+tab+version;materials()}
   if(symbol+tab!==before||!e||e.kind==='neural')summary();
   markSelection();
 }
 // The room follows whatever the page is showing. With nothing to show it goes back over the last check.
 function camera(e,ms){
   if(!e)return office.idle(lastCheck());
   const span=ms?ms/.55:2200;
   if(simulation)office.sample(e,span);else if(streaming)office.live(e,span);else office.replay(e,span);
 }
 function halt(){
   clearTimeout(clock);playing=false;following=false;auto=false;stream=[];streaming=false;
   $('finder').classList.remove('finding');$('paperFinder').classList.remove('finding');
 }
 function manual(){
   halt();idx=-1;queue=[];simulation=false;current=null;extra=null;illuminate(null);badge();
   $('matches').hidden=true;
 }
 // At rest, show the company the simulation cares about most, not whichever step came last.
 function settle(){
   const own=Object.keys(book.held||{})[0];
   selectStock(chosen||book.pending?.symbol||own||book.rows.find(r=>r.eligible)?.symbol||symbol);
 }
 function live(){
   manual();settle();following=true;tab='rules';metric='rsi';showEvent(null);feed();
 }
 // A finished lookup replaces its own "searching" record when there is a backlog.
 function story(list){
   // Search strings that differ from the result title stay, because they are what was typed.
   const key=e=>[e.kind,e.symbol,e.kind==='source'?'':e.query].join();
   const finished=new Set(list.filter(e=>e.state!=='start').map(key));
   return list.filter((e,i)=>{
     if(e.state==='start'&&!e.stage&&finished.has(key(e)))return false;
     const prev=list[i-1];
     return !(prev&&prev.kind===e.kind&&prev.query===e.query&&prev.symbol===e.symbol&&prev.result===e.result&&prev.fly===e.fly);
   });
 }
 function follow(list){
   stream=stream.concat(list);
   if(stream.length>6)stream=story(stream);
   if(!streaming)pump();
 }
 function pump(){
   clearTimeout(clock);
   if(!following)return;
   const e=stream.shift();
   if(!e){
     streaming=false;$('finder').classList.remove('finding');$('paperFinder').classList.remove('finding');
     tab='rules';metric='rsi';settle();showEvent(null);return;
   }
   streaming=true;
   // Slowed down for reading. A backlog is shortened, never dropped, and its age is displayed.
   const full=e.trace?2100:e.points||e.series||e.titles||e.stage?1700:1200;
   const ms=Math.max(e.trace?900:480,full*Math.min(1,16/(stream.length+1)));
   showEvent(e,ms*.55);
   clock=setTimeout(pump,ms);
 }
 function step(){
   clearTimeout(clock);
   if(idx>=queue.length-1){
     const done=auto;playing=false;
     $('finder').classList.remove('finding');$('paperFinder').classList.remove('finding');
     if(done){live();return}
     talk(current);illuminate(null);badge();
     put('mode',simulation?(simulation.example?'예제 완료':'별도 계산 완료'):'기록 재생 완료');
     return;
   }
   const e=queue[++idx],ms=e.trace?auto?1300:2100:auto?2700:1550;
   showEvent(e,playing?ms*.5:0);
   if(playing)clock=setTimeout(step,ms);
 }
 function lastCheck(){
   const main=events.filter(e=>!e.stage&&e.kind!=='skill'),last=main.at(-1);
   return last?story(main.filter(e=>e.batch===last.batch)):[];
 }
 function play(){
   if(playing){const e=current;halt();talk(e);badge();return}
   if(idx<0||idx>=queue.length-1){
     const list=filter==='all'?lastCheck():filtered().filter((e,_,all)=>e.batch===all.at(-1).batch);
     if(!list.length)return;
     manual();queue=list;
   }
   following=false;playing=true;step();
 }
 function inspect(e){
   manual();queue=filtered();
   if(!queue.includes(e))queue=events;
   idx=queue.indexOf(e);showEvent(e);
 }
 function metricSelect(key){
   manual();metric=key;
   showEvent({query:metrics[key][0],why:metrics[key][1],result:metricValue(key),name:row()?.name,kind:'metric'});
 }
 function metricValue(key){
   const value=row()?.series?.[key]?.at(-1);
   return value==null?'확인된 지표가 없습니다.':key==='price'?price(value):key==='rsi'?'RSI '+fmt(value):fmt(value)+'주';
 }
 function markSelection(){
   $('feed').querySelectorAll('.entry').forEach(n=>n.setAttribute('aria-current',String(!simulation&&current?.id===+n.dataset.id)));
 }
 function filtered(){
   const sets={brain:['neural','learn'],search:['cycle','screen','source','metric','price','news','macro','paper','skill'],decision:['order','decision','rules']};
   return filter==='all'?events:events.filter(e=>sets[filter].includes(e.kind));
 }
 function feed(){
   const rows=filtered(),box=$('feed'),pos=box.scrollTop;
   put('total',rows.length+'건 · KST');
   box.replaceChildren();
   if(!rows.length)box.append(el('p',filter==='brain'?'아직 저장된 신경망 계산이 없습니다. 자료 조회 중에는 회로가 꺼져 있습니다.':'이 항목에 새로 기록된 활동이 없습니다.','empty'));
   const frag=document.createDocumentFragment();
   for(const e of rows.slice().reverse()){
     const n=button('',()=>{inspect(e);if(innerWidth<791)$('finder').scrollIntoView({block:'start'})},'entry '+e.kind+' '+(e.state||''));
     n.dataset.id=e.id;
     const text=el('span'),when=el('time',time(e.at));
     when.dateTime=e.at;when.prepend(el('span',e.at.slice(5,10).replace('-','.')));
     text.append(el('b',[labels[e.kind],e.fly,e.name].filter(Boolean).join(' · ')),document.createTextNode(e.query),
       el('small',e.result||'조회 시작'));
     n.append(when,text);frag.append(n);
   }
   box.append(frag);markSelection();box.scrollTop=pos>10?pos:0;
 }
 // Rebuild one research session from the journal, up to the step on screen.
 function session(e){
   const list=events.filter(x=>x.stage&&(!e?.id||x.id<=e.id));
   const from=list.findLastIndex(x=>x.stage==='query');
   if(from<0)return null;
   const s={state:{},hits:[],rules:{}};
   for(const x of list.slice(from)){
     if(x.stage==='query'){s.words=x.words;s.why=x.why;s.fly=x.fly;s.at=x.at}
     if(x.stage==='hits')s.hits=x.hits||[];
     if(x.stage==='download')s.state[x.paper]=['start','내려받는 중'];
     if(x.stage==='skip')s.state[x.paper]=['wait','제외 · '+x.result];
     if(x.stage==='read')s.state[x.paper]=['ok','읽음 · '+x.result];
     if(x.stage==='trial')s.trial=x;
     if(x.stage==='done')s.done=x;
   }
   return s;
 }
 function stored(){
   const h=lab?.history?.[0];
   if(!h)return null;
   const s={words:h.words,why:h.why,fly:h.fly,at:h.at,hits:h.hits||[],state:{},done:{result:'논문 '+h.read+'편 읽음 · 새 전략 '+h.new+'건'}};
   for(const x of h.skipped||[])s.state[x.id]=['wait','제외 · '+x.why];
   return s;
 }
 function research(e,ms=0){
   const live=e?.kind==='paper'&&e.stage,s=(live?session(e):lab?.busy?session():null)||stored()||session();
   const box=$('paperHits');box.replaceChildren();
   $('paperFinder').classList.toggle('finding',!!live&&(streaming||playing));
   if(!s){
     type('paperQuery','paperFinder','뉴럴 네트워크 작동 방식',ms);
     put('paperOrigin','PMC');
     put('paperWhy','왜 찾나요? 초파리 신경망이 어떤 뇌 연결을 본떴는지 확인하기 위한 기본 논문입니다.');
     papers.forEach((p,i)=>paperRow(box,p.ko,'Nature · 2024 · '+p.why,p.state==='saved'?['ok','저장됨']:p.state==='loading'?['start','내려받는 중']:['','저장 전'],
       ()=>openPaper(p.key)));
   }else{
     type('paperQuery','paperFinder',(s.words||[]).join(' · '),ms);
     put('paperOrigin','Europe PMC');
     put('paperWhy','왜 찾나요? '+(s.fly?s.fly+' · ':'')+s.why);
     const known=new Map((lab?.papers||[]).map(p=>[p.id,p]));
     const active=h=>s.state[h.id]||(known.has(h.id)&&!live?['ok','읽음']:null);
     const rows=s.hits.slice().sort((a,b)=>!!active(b)-!!active(a)).slice(0,5);
     for(const h of rows){
       const st=active(h)||['','후보'],p=known.get(h.id);
       paperRow(box,h.title,[h.journal,h.date,p?.rules?.length&&!st[1].includes('규칙')?'매매 규칙 '+p.rules.length+'개 발견':''].filter(Boolean).join(' · '),
         [st[0],st[1].split(' · ')[0]],p?()=>openPaper(h.id):null,st[1].includes(' · ')?st[1].split(' · ').slice(1).join(' · '):'');
     }
     if(!rows.length)box.append(el('p',live||lab?.busy?'논문 목록을 받는 중입니다.':'조건에 맞는 논문이 없었습니다.','empty'));
     if(live&&s.trial&&e.stage!=='done')box.append(doc(s.trial.query+' · '+(s.trial.fly||''),s.trial.result));
   }
   put('labState',lab?lab.busy?'연구 중 · '+(lab.progress||''):lab.last?'최근 연구 '+date(lab.last):'첫 연구 대기':'');
   $('research').hidden=!lab;$('research').disabled=!!lab?.busy||working||!book.open||book.paused||book.finished;
   put('labNote',!lab?'앱을 다시 시작하면 논문 연구 기능이 켜집니다.':lab.issue||(lab.busy?'':'하루 한 번 스스로 찾습니다. 모의투자 주문에는 쓰지 않습니다.'));
 }
 function paperRow(box,title,meta,[kind,text],go,detail=''){
   const n=doc(title,'','',go);
   n.append(el('span',text,'state '+kind),el('small',[meta,detail].filter(Boolean).join(' · ')));
   box.append(n);
 }
 function openPaper(key){
   halt();tab='papers';badge();materials();
   const d=[...$('materials').querySelectorAll('details')].find(n=>n.dataset.key===key);
   if(d){d.open=true;d.scrollIntoView({block:'center',behavior:calm.matches?'auto':'smooth'})}
 }
 function reportCard(){
   const box=$('reports'),list=lab?.reports||[];
   $('reportCard').hidden=!lab;box.replaceChildren();
   put('unread',lab?.unread?'새 보고 '+lab.unread+'건':'모두 확인');$('unread').classList.toggle('none',!lab?.unread);
   if(!list.length){box.append(el('p',lab?.busy?'초파리가 논문을 읽고 있어요.':'아직 발견한 전략이 없습니다. 논문에서 재현할 수 있는 규칙을 찾으면 3줄로 보고합니다.','empty'));return}
   const sorted=list.filter(r=>!r.read).concat(list.filter(r=>r.read));
   for(const r of allReports?sorted:sorted.slice(0,3)){
     const n=el('article','','report'),head=el('div','','row'),v=r.stat?.verdict;
     head.append(el('h3',r.fly+' · '+r.title));
     head.append(el('span',v||(r.stat===null&&r.paper?'검증 대기':'월간 탐색'),'state '+(v==='추가 검증 후보'?'ok':v?'wait':'')));
     const three=el('ol');
     r.lines.forEach((t,i)=>{const li=el('li');li.append(el('b',['왜','방법',r.paper||r.sources?'결과':'기준'][i]),el('span',t));three.append(li)});
     n.append(head,three);
     if(r.stat){
       const d=el('details'),s=r.stat;d.append(el('summary','검증 숫자 보기'),
        el('p','학습 '+date10(s.start)+' ~ '+date10(s.cut)+' · 완료된 거래 '+fmt(s.fit)+'건'),
        el('p','검증 '+date10(s.cut)+' ~ '+date10(s.end)+' · 신호 '+fmt(s.trials)+'건 중 신경망이 고른 진입 '+fmt(s.kept)+'건'),
        el('p','규칙만 사용 '+pct(s.raw)+' · 신경망 선별 '+pct(s.adjusted)+' · 단순 보유 '+pct(s.baseline)),
        el('p','종목 '+s.count+'곳의 과거 일봉으로 한 번 시험한 결과입니다. 복제한 초파리만 학습했고 모의투자 주문에는 반영하지 않았습니다.'));
       if(r.sources)d.append(el('p',(r.stated?'기간 숫자는 원문에 나온 값입니다.':'원문에 기간 숫자가 없어 널리 쓰는 기본값으로 시험했습니다.')+' 글에서 다룬 종목과 시간 단위는 다를 수 있습니다.'));
       if(lab.reports.length>4)d.append(el('p','지금까지 전략 '+lab.reports.length+'개를 시험했습니다. 많이 시험할수록 우연히 좋아 보이는 전략도 늘어납니다.'));
       if(s.baseline<0&&s.adjusted>s.baseline)d.append(el('p','검증 기간에 주가가 내려, 거래를 쉬고 현금으로 둔 시간만으로도 손실이 작아질 수 있습니다.'));
       n.append(d);
     }
     const act=el('div','','actions');
     if(r.paper)act.append(button('출처 논문',()=>openPaper(r.paper)));
     const from=(r.sources||[]).find(s=>s.link);
     if(from)act.append(link(from.site+' 원문 ↗',from.link));
     if(!r.read)act.append(button('확인했어요',async ev=>{
       ev.target.disabled=true;
       try{const next=await post({action:'ack',key:r.key});lab={...lab,...next};reportCard()}catch{ev.target.disabled=false}
     }));
     if(act.childElementCount)n.append(act);
     box.append(n);
   }
   if(sorted.length>3)box.append(button(allReports?'접기':'이전 보고 '+(sorted.length-3)+'건 더 보기',()=>{allReports=!allReports;reportCard()},'more'));
 }
 function lesson(v,open=false){
   const d=el('details'),head=el('summary',v.title);d.open=open;
   head.append(el('span','왜 배웠나요? '+v.lines[0],'meta'));d.append(head,el('p',v.lines[1]),el('p',v.lines[2]));
   if(v.rows.length){
     const table=el('table','','lens');
     for(const [name,value,good] of v.rows){
       const tr=el('tr'),cell=el('td',value+' ');cell.append(el('span',good?'충족':'미충족',good?'ok':'no'));
       tr.append(el('td',name),cell);table.append(tr);
     }
     d.append(table,el('p','현재 자료만으로 본 결과입니다. 시점별 재무 자료를 보관하지 않아 과거 수익률은 검증하지 않았습니다.','sub'));
   }
   for(const s of v.sources.slice(0,3))if(s.link)d.append(link(s.site+' · '+s.title+' ↗',s.link));
   return d;
 }
 function skillCard(){
   const s=lab?.skills;$('skillPane').hidden=!s;
   if(!s)return;
   const h=s.history[0];
   put('skillState',s.busy?'학습 중 · '+s.progress:s.last?'최근 학습 '+date(s.last):'첫 학습 대기');
   put('skillWhy',h?'왜 배웠나요? '+h.why:'후보를 분석하다 막힌 부분에서 부족한 기술을 찾고, 맞는 채널에서 배웁니다.');
   for(const [id,rows] of [['techChips',s.tech],['fundChips',s.fund]])
     $(id).replaceChildren(...rows.map(x=>{const n=el('span',x.title,'s '+x.state);n.title=x.verdict||{tested:'적용해 봄',missing:'아직 시험하지 않음',nodata:'이 앱이 수집하지 않는 자료'}[x.state];return n}));
   const cards=[['트레이딩뷰','공개 피드의 글에서 차트 기술을 찾습니다.'+(s.feeds.tradingview!=null?' 최근 '+s.feeds.tradingview+'편 확인.':''),[link('에디터 픽 보기 ↗','https://kr.tradingview.com/ideas/editors-picks/')]],
     ['시킹알파','공개 피드의 제목에서 기업 분석 관점을 찾습니다. 본문은 읽지 않습니다.'+(s.feeds.seekingalpha!=null?' 최근 '+s.feeds.seekingalpha+'개 확인.':''),[link('최신 글 보기 ↗','https://kr.seekingalpha.com/latest-articles')]]];
   for(const y of s.youtube)cards.push([y.name,'지금 부족한 기술은 ‘'+y.skill+'’입니다. 영상을 보고 알려주세요.',[link('영상 찾기 ↗',y.link),button('본 내용 알려주기',()=>openTeach(y.id))]]);
   $('channels').replaceChildren(...cards.map(([name,text,links])=>{
     const n=el('div','','channel'),l=el('div','','links');l.append(...links);n.append(el('b',name),el('p',text),l);return n;
   }));
   const opened=new Set([...$('lessons').querySelectorAll('details[open]')].map(d=>d.firstChild.firstChild.textContent));
   $('lessons').replaceChildren(...s.views.slice(0,5).map(v=>lesson(v,opened.has(v.title))));
   if(h?.skipped?.length)$('lessons').append(el('p',h.skipped.join(', ')+'은(는) 보는 사람마다 다르게 그려 같은 결과를 재현할 수 없어 학습에서 뺐습니다.','sub'));
   $('learn').disabled=s.busy||lab.busy||working||!book.open||book.paused||book.finished;
   if(!$('skillNote').dataset.keep)put('skillNote',s.issue||'하루 한 번 스스로 배웁니다. 모의투자 주문에는 쓰지 않습니다.');
   if(!$('creator').childElementCount)for(const [id,name] of s.creators)$('creator').add(new Option(name,id));
 }
 function openTeach(id){
   $('teachForm').hidden=false;$('creator').value=id;$('lessonText').focus();
   $('teachForm').scrollIntoView({block:'nearest',behavior:calm.matches?'auto':'smooth'});
 }
 async function teach(){
   const text=$('lessonText').value.trim(),url=$('lessonLink').value.trim(),box=$('teachResult');
   if(text.length<10){put('teachNote','배운 내용을 10자 이상 적어 주세요.');return}
   $('teach').disabled=true;put('teachNote','규칙을 찾아 과거 데이터로 시험하고 있어요.');box.replaceChildren();
   try{
     const r=await post({action:'teach',creator:$('creator').value,link:url,text});
     if(r.busy){put('teachNote','초파리가 다른 자료를 배우는 중입니다. 잠시 뒤 다시 눌러 주세요.');return}
     const out=el('div','','reply');
     for(const x of r.reports){out.append(el('strong',x.title));for(const l of x.lines)out.append(el('p',l));if(!x.stated)out.append(el('p','적은 글에 기간 숫자가 없어 널리 쓰는 기본값으로 시험했습니다.','sub'))}
     for(const v of r.views){out.append(el('strong',v.title));out.append(el('p',v.lines[1]),el('p',v.lines[2]))}
     if(r.already.length)out.append(el('p','이미 같은 조건으로 시험한 기술 · '+r.already.join(', ')));
     if(r.skipped.length)out.append(el('p','재현할 수 없어 뺀 기술 · '+r.skipped.join(', ')));
     if(!r.reports.length&&!r.views.length&&!r.already.length)out.append(el('p','시험할 수 있는 기술을 찾지 못했습니다. 지금 배울 수 있는 기술은 '+r.known.join(', ')+'입니다.'));
     box.append(out);$('lessonText').value='';$('lessonLink').value='';put('teachNote','배운 내용을 기록했습니다.');
     clearTimeout(pollTimer);poll();
   }catch{put('teachNote','확인할 수 없는 내용입니다. 주소는 유튜브, 트레이딩뷰, 시킹알파만 넣을 수 있습니다.')}
   finally{$('teach').disabled=false}
 }
 const date10=s=>String(s||'').slice(0,10),pct=n=>(n>0?'+':'')+Number(n).toFixed(2)+'%';
 function summary(){
   const r=row(),p=book.pending,s=$('summary'),v=$('votes');
   s.replaceChildren();v.replaceChildren();$('warning').hidden=true;
   put('verdict',r?(p?.symbol===symbol?'미체결':r.action):'대기');
   if(!r){s.append(el('p',book.note));return}
   s.append(el('h3',r.name),el('p',r.symbol+' · 원칙 '+r.done+'/'+r.steps+'단계'),
    el('p',r.reason),el('p','종가 '+(r.price!=null?price(r.price):'확인 중')+' · 적정가 '+(r.value?price(r.value):'산출 보류')));
   if(p?.symbol===r.symbol)s.append(el('p','가상 '+side(p)+' · 지정가 '+price(p.price),'action'));
   if(book.held?.[symbol])s.append(el('p','가상 보유 '+fmt(book.held[symbol])+'주','action'));
   if(r.warning){
     $('warning').hidden=false;
     put('warning','근거 확인 필요 · '+r.principles.filter(x=>x.missing==='실질 근거 없음').map(x=>x.title).join(', ')+' 항목에 실질적인 설명이 없습니다. 단계 수는 엔진 기록 그대로입니다.');
   }
   if(!r.scores.length){v.append(el('small','이 종목은 현재 개체별 후보 목록에 없습니다.','sub'));return}
   v.append(el('h3','개체별 후보 점수 · '+r.scores.length+'마리'));
   for(const f of r.scores){
     const b=button('',()=>{
       const found=events.findLast(e=>e.kind==='neural'&&e.fly===f.fly&&e.symbol===symbol);
       if(found)inspect(found);
       else{manual();showEvent({kind:'saved',query:f.fly+' · '+f.strategy,fly:f.fly,name:r.name,
         why:'저장된 개체별 점수입니다. 해당 시점의 활성 세포 기록은 없습니다.',
         result:'성향과 신경망을 합한 점수 '+signed(f.score)+' · 후보 순위 '+f.rank+'위'})}
       if(innerWidth<791)$('finder').scrollIntoView({block:'start'});
     },'vote'+(current?.fly===f.fly?' active':''));
     const label=el('span',f.fly),bar=el('i'),fill=el('span','',f.score<0?'negative':'');
     label.append(el('small',f.strategy));fill.style.width=Math.min(100,Math.abs(f.score)*100)+'%';bar.append(fill);
     b.append(label,bar,el('b',signed(f.score)));v.append(b);
   }
   v.append(el('p','점수는 선호도이며 상승 확률이 아닙니다. 이름을 누르면 가장 최근의 계산 기록을 봅니다.','sub'));
 }
 function side(p){return (p.side==='BUY'?'매수':'매도')+' '+fmt(p.qty)+'주'}
 function block(title,meta,why,body,url,i,warning=false){
   const details=el('details'),summary=el('summary',title);
   if(meta)summary.append(el('span',meta,'meta'+(warning?' missing':'')));
   details.append(summary,el('p',why,'sub'));
   if(body)details.append(el('p',body));
   if(url)details.append(link('출처 보기 ↗',url));
   if(i===focusIndex)details.open=true;
   $('materials').append(details);return details;
 }
 function materials(){
   const r=row(),box=$('materials');
   const opened=[...box.querySelectorAll('details[open]')].map(d=>d.firstChild.textContent);
   box.replaceChildren();pressed('tabs','tab',tab);
   put('sourceTitle',tab==='papers'?'참고 문헌':tab==='orders'?'7일 장부':r?.symbol||'');
   if(tab==='rules'){
     (r?.principles||[]).forEach((p,i)=>block((i+1)+'. '+p.title,p.missing||'근거 기록 있음',p.why,p.note,p.url,i,p.warning));
     (r?.evidence||[]).forEach((n,i)=>block('지분 변동 원문 '+(i+1),n,'실제 장내 거래 수량과 증감 방향을 대조한 공시입니다.','',
       'https://dart.fss.or.kr/dsaf001/main.do?rcpNo='+encodeURIComponent(n),100+i));
   }else if(tab==='news'){
     if(r?.feedAt){
       box.append(el('p','현금흐름 위험 · '+r.risk+'　최근 7일 출처 '+(r.coverage||0)+'곳. 제목과 제공된 본문·요약에서 회사의 유동성 위협을 점검했습니다.','hint'));
     }
     (r?.articles||[]).forEach((a,i)=>{
       const status=a.risk?'위험 표현 발견 · '+a.risk:'현금흐름 위험 표현 대조';
       const d=block(a.title,[a.source,a.date.slice(0,10),a.kind].join(' · '),status,
         a.text||'제목만 수집된 자료입니다.',a.url,i,!!a.risk);
       if(a.translate){
         const translate=button('한국어로 보기',async()=>{
           translate.disabled=true;translate.textContent='이 Mac에서 번역 중';
           try{
             const t=await post({action:'translate',symbol:r.symbol,id:a.id});
             translate.replaceWith(el('p',t.lines.join('\n')+'\n\n로컬 자동 번역 · '+(t.check?'원문 수치를 다시 확인하세요.':'투자 원칙 계산에는 원문을 사용합니다.'),'hint'));
           }catch{translate.disabled=false;translate.textContent='번역 재시도'}
         },'fileBtn');
         d.append(translate);
       }
     });
     if(!r?.articles?.length)box.append(el('p','이 종목에서 수집된 기사나 공시 제목이 없습니다. 자료 부족은 위험 미감지와 구분합니다.','empty'));
   }else if(tab==='papers'){
     for(const p of lab?.papers||[]){
       const used=(lab.reports||[]).filter(r=>r.paper===p.id);
       const d=block(p.title,[p.journal,p.date,'본문 '+fmt(p.paragraphs)+'문단',used.length?'전략 '+used.length+'건':'재현할 규칙 없음'].filter(Boolean).join(' · '),
         '왜 받았나요? '+p.fly+' · '+p.why,used.map(r=>'찾은 규칙 · '+r.rule).join('\n')||'진입과 청산 조건이 명확하지 않아 학습에 쓰지 않았습니다.',
         'https://pmc.ncbi.nlm.nih.gov/articles/'+encodeURIComponent(p.id)+'/',-1);
       d.dataset.key=p.id;
       const go=button('저장한 본문 읽기',()=>passage(go,p,used),'fileBtn');d.append(go);
     }
     box.append(el('p','아래 두 편은 초파리 신경망의 구조를 이해하기 위한 기본 논문입니다. 선택한 파일만 이 Mac에 저장하며 매매 점수에는 사용하지 않습니다.','hint'));
     papers.forEach((p,i)=>{
       const msg={idle:'저장 전',loading:'내려받는 중',error:'저장 실패 · 재시도 가능',saved:'이 Mac에 저장됨 · '+fmt(p.size/1e6,1)+' MB'};
       const d=block(p.ko,'Nature · 2024 · '+msg[p.state],p.why,p.title,p.url,i,p.state==='error');
       d.dataset.key=p.key;
       if(p.state==='saved')d.append(link('저장한 PDF 받기','/papers/'+p.key+'.pdf'));
       else{
         const go=button(p.state==='loading'?'저장 중':'PDF 저장 · 약 '+(p.key==='wiring'?23:49)+'MB',async()=>{
           go.disabled=true;
           try{papers=(await post({action:'paper',key:p.key})).papers;if(tab==='papers')materials()}
           catch{go.disabled=false;go.textContent='오류 · 저장 재시도'}
         },'fileBtn');
         go.disabled=p.state==='loading';d.append(go);
       }
     });
   }else{
     if(book.open)box.append(el('p','가상 평가액 '+won(book.equity)+' · 수익률 '+book.rate.toFixed(2)+'% · 체결 '+book.orders.length+'건','hint'));
     for(const o of [book.pending,...book.orders].filter(Boolean)){
       const r=book.rows.find(x=>x.symbol===o.symbol);
       const filled=o.status==='FILLED';
       block((r?.name||o.symbol)+' · '+side(o)+' · '+(filled?'체결':'미체결'),
        (filled?o.day:date(o.created))+' · '+(book.names[o.flyId]||'초파리')+' · '+(filled?'체결가 ':'지정가 ')+
        price(o.price,r||{market:/^\d+$/.test(o.symbol)?'KR':'US'}),o.reason,
        filled?'거래 비용을 반영한 가상 대금 '+won(o.net):'판단일 이후 첫 거래일 종가와 거래량, 지정가 조건을 충족해야 체결됩니다.','',null).open=true;
     }
     for(const [d,text] of book.log||[])box.append(el('p',date(d)+'　'+text,'meta'));
   }
   if(!box.childElementCount)box.append(el('p','아직 확인한 자료가 없습니다.','empty'));
   if(focusIndex<0)for(const d of box.querySelectorAll('details'))if(opened.includes(d.firstChild.textContent))d.open=true;
   focusIndex=-1;
 }
 async function passage(go,p,used){
   go.disabled=true;go.textContent='여는 중';
   try{
     const data=await post({action:'article',key:p.id}),box=el('div','','passage'),marks=new Set(used.map(r=>r.paragraph));
     let title='',first=null;
     data.lines.forEach(([h,text],i)=>{
       if(h!==title)box.append(el('h4',title=h));
       const line=el('p');
       if(marks.has(i+1)){const m=el('mark',text);line.append(m);first=first||line}else line.textContent=text;
       box.append(line);
     });
     go.replaceWith(box);
     if(first)box.scrollTop=first.offsetTop-box.offsetTop-40;
   }catch{go.disabled=false;go.textContent='저장본을 열지 못했습니다 · 재시도'}
 }
 function search(){
   const q=$('ask').value.trim().toLowerCase(),box=$('matches');
   box.replaceChildren();searchResults=[];
   if(!q){box.hidden=true;return}
   const add=(category,title,action,tags='')=>{
     if(!(category+' '+title+' '+tags).toLowerCase().includes(q)||searchResults.length>=7)return;
     const b=button(title,()=>{$('ask').value='';manual();action()});b.prepend(el('small',category));
     searchResults.push(b);box.append(b);
   };
   for(const [k,[title,why]] of Object.entries(metrics))add('지표',title,()=>metricSelect(k),why);
   const view=(which,i,material,why,result)=>{
     tab=which;focusIndex=i;showEvent({kind:'saved',query:material,why,result});
     const match=$('materials').querySelectorAll('details')[i];
     if(match)match.scrollIntoView({block:'nearest'});
   };
   for(const r of book.rows)add('종목',r.name+' · '+r.symbol,()=>{selectStock(r.symbol);tab='rules';showEvent(null)});
   for(const p of lab?.papers||[])add('읽은 논문',p.title,()=>openPaper(p.id),p.why);
   for(const p of papers)add('논문 · 신경망',p.ko,()=>openPaper(p.key),p.title+' 뉴럴 네트워크 FlyWire');
   (row()?.principles||[]).forEach((p,i)=>add('투자 원칙 · 공시',p.title,()=>view('rules',i,p.title,p.why,p.missing||p.note.slice(0,165)),p.note));
   (row()?.articles||[]).forEach((a,i)=>add('기사 · '+a.source,a.title,()=>view('news',i,a.title,
     '기업 내부의 현금흐름을 위협하는 표현과 보도 대상을 대조했습니다.',a.risk||'이 자료에서 위험 표현 미감지'),a.text));
   box.hidden=!searchResults.length;
 }
 function go(path){
   const url=new URL(path,location.origin);
   if(url.pathname!=='/observe'){location.href=path;return}
   const key=url.searchParams.get('symbol'),view=url.searchParams.get('view');
   if(key&&book.rows.some(r=>r.symbol===key)){manual();selectStock(key);showEvent(null)}
   if(view==='brain')playRecent();
   (view==='lab'?$('paperPane'):view==='skill'?$('skillPane'):$('finder')).scrollIntoView({block:view==='lab'?'center':'start',behavior:calm.matches?'auto':'smooth'});
 }
 function hints(list){
   $('hints').replaceChildren(...list.slice(0,4).map(t=>button(t,()=>question(t))));
 }
 // One question at a time. Steps and firing patterns are the server's record of this answer, played slowly.
 const thinkCircuit=BrainCircuit($('thinkCircuit'));
 let thinking=null;
 function spark(row){
   thinkCircuit.show(row?.trace||null);
   $('think').classList.toggle('on',!!row);
   for(const k of Object.keys(NETS)){
     const box=document.querySelector('#thinkLobes [data-net='+k+']'),v=row?.trace?.[k];
     box.classList.toggle('on',!!v);
     box.lastElementChild.textContent=v?'입력 '+fmt(v.ids.length)+'/'+fmt(v.n)+' · 출력 '+v.out.length+' · 연결 '+fmt(v.links):'꺼짐';
   }
 }
 async function think(steps){
   thinking?.skip();
   const list=$('thinkSteps'),flock=$('flock');
   list.replaceChildren();flock.replaceChildren();spark(null);
   const items=steps.map((s,i)=>{
     const li=el('li','',s.flies?'net':''),body=el('div');
     body.append(el('b',s.title),el('span',s.why),el('strong',s.result));
     li.append(el('em',s.flies?'7·8':s.n||(i?'✓':'?')),body);list.append(li);return li;
   });
   let wake=null;
   const me={off:calm.matches||document.hidden,skip(){me.off=true;wake?.()}};
   thinking=me;
   const wait=ms=>me.off?Promise.resolve():new Promise(done=>{const t=setTimeout(done,ms);wake=()=>{clearTimeout(t);done()}});
   const stocks=steps.filter(s=>s.flies).length;
   for(const [i,s] of steps.entries()){
     if(thinking!==me)return;
     items[i].classList.add('now');
     put('thinkState',(i+1)+'/'+steps.length+'단계 · '+(s.flies?'7·8번 켜짐':s.n?s.n+'번 확인 중 · 신경망 꺼짐':'신경망 꺼짐'));
     if(s.flies){
       const chips=s.flies.map(f=>{const c=el('div');c.append(el('span',f.name),el('span','—'));return c});
       flock.replaceChildren(...chips);
       if(s.inputs?.length)items[i].querySelector('span').textContent=s.why+' 크게 들어온 입력은 '+s.inputs.slice(0,3).map(([k,v])=>k+' '+(v>0?'+':'')+v.toFixed(2)).join(', ')+'입니다.';
       for(const [j,f] of s.flies.entries()){
         if(!me.off){spark(f);chips[j].classList.add('now')}
         chips[j].classList.add(f.neural>0?'near':'far');
         chips[j].lastElementChild.textContent=(f.neural>0?'접근 +':'회피 ')+f.neural.toFixed(2);
         await wait(s.flies.length===1?1700:stocks>2?260:stocks>1?330:460);
         if(thinking!==me)return;
         chips[j].classList.remove('now');
       }
       spark(null);
     }else await wait(i?820:950);
     if(thinking!==me)return;
     items[i].classList.remove('now');items[i].classList.add('done');
   }
   put('thinkState',steps.length+'단계 완료 · 모두 꺼짐');
 }
 // The conversation lives only in this tab. The server returns the companies and topic to carry over.
 async function question(text){
   text=text.trim();
   if(!text||asking)return;
   asking=true;$('send').disabled=true;$('matches').hidden=true;$('ask').value='';$('forget').hidden=false;$('talk').hidden=false;
   const thread=$('thread'),turn=el('div','','turn'),reply=el('div','','reply waiting');
   reply.append(el('span','질문을 읽고 있어요.'));
   turn.append(el('p',text,'ask'),reply);thread.prepend(turn);thread.scrollTop=0;
   while(thread.childElementCount>12)thread.lastChild.remove();
   $('thinkSteps').replaceChildren();$('flock').replaceChildren();spark(null);put('thinkState','질문을 읽는 중');
   try{
     const a=await post({action:'ask',text,context,symbol});
     context=a.context||{};
     const steps=a.steps||[];
     if(steps.length){
       reply.replaceChildren(el('span','생각하는 중이에요. 과정이 끝나면 답을 보여드릴게요.'),button('바로 답 보기',()=>thinking?.skip()));
       await think(steps);
     }else $('think').hidden=true;
     const show=[el('strong',a.title)];
     a.lines.forEach((line,i)=>show.push(el('p',line,i===0&&a.lines.length>1?'lead':'')));
     if(a.reaction){
       const r=el('p',(a.reaction.startsWith('연구용')?'':'신경망 반응 · ')+a.reaction,'reaction');
       r.append(el('small','신경망이 다가가거나 피하려는 반응입니다. 매수 의견이나 상승 확률이 아닙니다.'));show.push(r);
     }
     show.push(el('small',[...(a.sources||[]),a.model].filter(Boolean).join(' · ')));
     const links=el('div','','links');
     if(steps.length)links.append(button('생각 과정 다시 보기',()=>{$('think').scrollIntoView({block:'nearest'});think(steps)},'open'));
     if(a.path)links.append(button(a.path.startsWith('/observe')?'관련 화면 보기':'자세히 보기',()=>go(a.path),'open'));
     show.push(links);
     reply.className='reply';reply.replaceChildren(...show);
     hints(a.suggest||[]);
   }catch(err){
     spark(null);put('thinkState','모두 꺼짐');reply.className='reply';
     reply.textContent=lab?'답변을 가져오지 못했습니다. 잠시 뒤 다시 질문해 주세요.':'앱을 다시 시작하면 질문 기능을 쓸 수 있습니다.';
   }finally{
     asking=false;$('send').disabled=false;$('matches').hidden=true;
     if(innerWidth>790)$('ask').focus({preventScroll:true});$('matches').hidden=true;
   }
 }
 function draw(){
   const selected=current?.series?current:current?.symbol?events.findLast(x=>x.batch===current.batch&&x.series&&x.symbol===current.symbol):null;
   const r=simulation?{series:simulation.chart,market:simulation.market,name:simulation.name}:selected||
     (current?.symbol&&current.symbol!==symbol?null:row()),area=$('graph'),key=metric,macro=extra;
   const vals=macro?macro.points.map(x=>x[1]):r?.series?.[key];
   const dates=macro?macro.points.map(x=>x[0]):r?.series?.dates;
   const rsi=!macro&&key==='rsi',vol=!macro&&key==='volume';
   put('plotTitle',macro?macro.query.split(' · ')[0]:metrics[key][0]);
   pressed('metrics','key',macro?'':key);
   put('chartNote',macro?macro.why:metrics[key][1]+(rsi&&r?.indicator?' 차트 종합 판단은 '+r.indicator+'입니다.':''));
   area.replaceChildren();put('value','—');put('asof','');
   if(!vals?.length){area.append(el('p','확정 자료를 기다리는 중입니다.','empty'));return}
   const ns='http://www.w3.org/2000/svg';
   const node=(name,attrs,parent,text)=>{
     const n=document.createElementNS(ns,name);
     for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
     if(text!=null)n.textContent=text;
     if(parent)parent.append(n);
     return n;
   };
   const w=Math.max(228,area.clientWidth),h=innerWidth>480?169:150,base=h-25,top=10;
   const left=6,right=w-(rsi?30:8),last=vals.length-1;
   let lo=vol||rsi?0:Math.min(...vals),hi=rsi?100:Math.max(...vals);
   if(lo===hi){lo-=1;hi+=1}
   const X=i=>left+(right-left)*i/Math.max(1,last),Y=v=>base-(base-top)*(v-lo)/(hi-lo);
   const svg=node('svg',{viewBox:'0 0 '+w+' '+h,role:'img','aria-label':$('plotTitle').textContent+' '+dates[0]+' ~ '+dates.at(-1)},area);
   const defs=node('defs',{},svg),grad=node('linearGradient',{id:'area',x1:0,y1:0,x2:0,y2:1},defs);
   for(const [a,o] of [[0,.24],[1,0]])node('stop',{offset:a,'stop-color':'#397cfc','stop-opacity':o},grad);
   const label=(x,y,t,align)=>node('text',{x,y,fill:'#637798','font-size':11,'text-anchor':align},svg,t);
   for(const v of rsi?[30,50,70]:[lo,(lo+hi)/2,hi]){
     node('path',{d:'M'+left+' '+Y(v)+'H'+right,stroke:'#dce5f3','stroke-dasharray':'4 4'},svg);
     if(rsi)label(w-4,Y(v)+4,v,'end');
   }
   if(vol){
     vals.forEach((v,i)=>node('rect',{x:X(i)-1,y:Y(v),width:Math.max(1,(right-left)/vals.length*.74),height:base-Y(v),rx:1,fill:'#5486f2'},svg));
   }else{
     const d=vals.map((v,i)=>(i?'L':'M')+X(i)+' '+Y(v)).join('');
     node('path',{d:d+'V'+base+'H'+left+'Z',fill:'url(#area)'},svg);
     node('path',{d,fill:'none',stroke:'#2969eb','stroke-width':2.4,'stroke-linejoin':'round','stroke-linecap':'round'},svg);
   }
   for(const i of [0,Math.round(last/2),last])label(X(i),h-5,dates[i].slice(5).replace('-','.'),i===0?'start':i===last?'end':'middle');
   const guide=node('line',{y1:top,y2:base,stroke:'#8daef4','stroke-dasharray':'3 3'},svg);
   const dot=node('circle',{r:4.9,fill:'#236af6',stroke:'white','stroke-width':2},svg);
   function cursor(i){
     const v=vals[i];dot.setAttribute('cx',X(i));dot.setAttribute('cy',Y(v));guide.setAttribute('x1',X(i));guide.setAttribute('x2',X(i));
     put('value',macro?fmt(v,3):rsi?v.toFixed(2):vol?fmt(v)+'주':price(v,r));
     put('asof',dates[i]+' · '+(macro?macro.source:r.name));
   }
   cursor(last);
   svg.onpointermove=e=>cursor(Math.max(0,Math.min(last,Math.round((e.clientX-svg.getBoundingClientRect().left-left)/(right-left)*last))));
   svg.onpointerleave=()=>cursor(last);
 }
 async function post(data){
   if(location.hostname!=='127.0.0.1'||window.top!==window.self)throw Error('호스트');
   const options={cache:'no-store',credentials:'same-origin',redirect:'error',mode:'same-origin',signal:AbortSignal.timeout(['translate','ask','teach'].includes(data.action)?30000:9500)};
   if(!token)token=(await (await fetch('/api/config',options)).json()).token;
   const r=await fetch('/api/observe',{...options,method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':token},body:JSON.stringify(data)});
   if(!r.ok){if(r.status===403)token='';throw Error('관찰 자료 확인 필요')}
   return r.json();
 }
 async function poll(){
   if(document.hidden)return;
   try{
     const data=await post({action:'read',epoch,seq,version,...(lab?{labRev:lab.rev}:{})});
     const first=!epoch,was=connected;
     connected=true;working=data.working;epoch=data.epoch;seq=data.seq;version=data.version;
     $('error').hidden=!data.incomplete;
     if(data.incomplete)put('error','일부 활동 기록을 저장하지 못했습니다. 매매 결과는 모의 장부를 확인하세요.');
     const newPapers=JSON.stringify(data.papers)!==JSON.stringify(papers);
     papers=data.papers;
     if(data.lab){lab=data.lab;reportCard();skillCard()}
     if(data.reset)events=[];
     events=events.concat(data.events).slice(-480);
     if(data.book){
       book=data.book;office.cast(book.names);
       const sel=$('stock');sel.replaceChildren();
       if(!row())symbol=book.pending?.symbol||book.rows.find(r=>r.eligible)?.symbol||book.rows[0]?.symbol||'';
       for(const r of book.rows)sel.add(new Option(r.name+' · '+r.symbol,r.symbol));
       if(!book.rows.length)sel.add(new Option('분석 후보 대기',''));
       sel.value=symbol;sel.disabled=!book.rows.length;
       summary();materials();
     }
     if(first){
       const view=new URL(location.href).searchParams.get('view'),list=lastCheck();
       hints(['최근 매매 내역은?','모의투자 수익률은?','왜 이 종목을 골랐어?','어떤 논문을 읽었어?']);
       if(view==='brain'&&recent().length)playRecent();
       else{
         showEvent(null);
         if(view==='lab')$('paperPane').scrollIntoView({block:'center'});
         else if(view==='skill')$('skillPane').scrollIntoView({block:'start'});
         else if(working||lab?.busy)follow(data.events.slice(-3));
         else if(list.length&&book.open&&!calm.matches&&!document.hidden&&!new URL(location.href).searchParams.get('symbol')){
           // Between checks, show what the last check did. Labelled as a replay, replaced by anything live.
           following=false;auto=playing=true;queue=office.digest(list);idx=-1;step();
         }
       }
     }else if(!data.reset&&was&&data.events.length&&(following||auto)){
       if(auto)live();
       follow(data.events);
     }else if(following&&!streaming&&(data.book||data.lab||data.reset))showEvent(null);
     else if(data.lab&&!streaming&&!playing)research(null);
     if(!data.lab&&lab)$('learn').disabled=!!lab.skills?.busy||lab.busy||working||!book.open||book.paused||book.finished;
     if((newPapers||data.lab)&&tab==='papers')materials();
     if(first||data.events.length||data.reset||data.book)feed();
     badge();
     const remaining=book.open&&!book.paused&&!book.finished&&!working?' 다음 점검까지 약 '+Math.max(1,Math.ceil(data.delay/60))+'분.':'';
     put('cadence',(working?data.progress+' · ':'')+'최근 480건까지 표시합니다.'+remaining+' 기록을 누르면 해당 시점의 근거를 볼 수 있습니다.');
   }catch(err){
     connected=false;working=false;token='';
     if(following){clearTimeout(clock);stream=[];streaming=false;illuminate(null)}
     badge();
     $('error').hidden=false;put('error','앱 연결을 확인하고 있습니다. 마지막 표시값을 유지하며 자동으로 다시 시도합니다.');
   }finally{
     clearTimeout(pollTimer);pollTimer=setTimeout(poll,connected?working||lab?.busy||lab?.skills?.busy?550:1800:4000);
   }
 }
 $('sample').onclick=async()=>{
   const key=symbol,example=!row()?.eligible;
   manual();sampling=true;badge();
   try{
     const data=await post(example?{action:'example'}:{action:'sample',symbol:key});
     if(following||key!==symbol)return;
     queue=data.events;idx=-1;simulation=data;playing=true;step();
   }catch{put('result','이 종목의 저장 자료를 계산하지 못했습니다. 최신 평가를 확인하세요.')}
   finally{sampling=false;badge()}
 };
 $('live').onclick=live;
 $('recent').onclick=playRecent;
 $('play').onclick=play;
 $('next').onclick=()=>{halt();step()};
 $('stock').onchange=e=>{manual();symbol=chosen=e.target.value;tab='rules';metric='rsi';showEvent(null)};
 $('how').onclick=()=>{$('legend').hidden=!$('legend').hidden;$('how').setAttribute('aria-expanded',String(!$('legend').hidden))};
 $('metrics').onclick=e=>{if(e.target.dataset.key)metricSelect(e.target.dataset.key)};
 $('tabs').onclick=e=>{if(e.target.dataset.tab){tab=e.target.dataset.tab;materials()}};
 $('filters').onclick=e=>{
   if(!e.target.dataset.filter)return;
   filter=e.target.dataset.filter;pressed('filters','filter',filter);$('feed').scrollTop=0;feed();
 };
 $('ask').oninput=search;
 $('askForm').onsubmit=e=>{e.preventDefault();question($('ask').value)};
 $('askForm').onkeydown=e=>{
   if(e.key==='Escape'){$('matches').hidden=true;$('ask').focus();return}
   const i=searchResults.indexOf(document.activeElement);
   if(e.key==='ArrowDown'&&!$('matches').hidden){e.preventDefault();searchResults[i+1]?.focus()}
   if(e.key==='ArrowUp'&&i>=0){e.preventDefault();(searchResults[i-1]||$('ask')).focus()}
 };
 $('forget').onclick=()=>{thinking?.skip();thinking=null;spark(null);context={};$('thread').replaceChildren();$('talk').hidden=$('forget').hidden=true;$('ask').focus()};
 $('research').onclick=async()=>{
   $('research').disabled=true;
   try{
     const r=await post({action:'research'});
     put('labNote',r.started?'논문을 찾기 시작했습니다.':'지금은 시작할 수 없습니다. 모의투자 점검이 끝난 뒤 다시 눌러 주세요.');
     if(r.started){live();clearTimeout(pollTimer);poll();return}
   }catch{put('labNote','요청을 처리하지 못했습니다.')}
   $('research').disabled=false;
 };
 $('teachForm').onsubmit=e=>{e.preventDefault();teach()};
 $('learn').onclick=async()=>{
   $('learn').disabled=true;
   try{
     const r=await post({action:'learn'});
     if(r.started){delete $('skillNote').dataset.keep;put('skillNote','채널에서 기술을 찾기 시작했습니다.');live();clearTimeout(pollTimer);poll();return}
     $('skillNote').dataset.keep='1';put('skillNote','지금은 시작할 수 없습니다. 점검이나 논문 연구가 끝난 뒤 다시 눌러 주세요.');
   }catch{put('skillNote','요청을 처리하지 못했습니다.')}
   $('learn').disabled=false;
 };
 // A numbered step also opens the matching seat of the team that trades. The seven-day book keeps its fixed principles.
 const SEAT={1:'pick',2:'macro',3:'filings',4:'chart',5:'risk',6:'rules',9:'study',10:'judge',11:'study'};let settings=null;
 async function tune(n){
   $('tune').hidden=false;put('tuneNote','실제 매매를 하는 여덟 마리 팀의 설정입니다. 7일 모의투자의 투자 원칙은 바뀌지 않습니다.');
   try{settings??=CrewSettings($('tuneSet'));settings.take(await CrewApi('/api/team','status',{after:1e9}));settings.open(SEAT[n])}catch(e){$('tuneSet').hidden=true;put('tuneNote','앱을 다시 켜면 설정할 수 있습니다.')}
 }
 $('tuneClose').onclick=()=>{$('tune').hidden=true};
 for(const m of MODULES){
   const b=button('',()=>{
     const e=events.findLast(x=>m.kinds.includes(x.kind)&&x.state!=='start')||events.findLast(x=>m.kinds.includes(x.kind));
     if(e)inspect(e);else{manual();showEvent({kind:'saved',query:m.name,why:m.why,result:'아직 기록이 없습니다.'})}
     tune(m.n);
   });
   b.dataset.n=m.n;b.title=m.why;b.setAttribute('aria-label',m.n+'번 '+m.name);b.setAttribute('aria-pressed','false');
   b.append(el('em',m.n),document.createTextNode(m.name));$(m.tail?'modulesTail':'modules').append(b);
 }
 document.addEventListener('click',e=>{if(!$('askForm').contains(e.target))$('matches').hidden=true});
 document.addEventListener('visibilitychange',()=>{
   clearTimeout(pollTimer);
   if(document.hidden){if(playing){clearTimeout(clock);held=true}}
   else{if(held&&playing)step();held=false;poll()}
 });
 new ResizeObserver(()=>{if(evidence==='chart')draw()}).observe($('graph'));
 poll();
})();
