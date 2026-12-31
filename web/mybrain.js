'use strict';
// A person's own notes become their own brain. Text stays in this tab and this Mac's server. Nothing here can send an order.
const MyBrain=(()=>{
 const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.className=cls;n.textContent=text;return n};
 const add=(n,...kids)=>{n.append(...kids.filter(Boolean));return n};
 const btn=(text,go,cls='mbText')=>{const b=el('button',text,cls);b.type='button';b.onclick=go;return b};
 const won=n=>Number(n).toLocaleString('ko-KR')+'원';
 const pct=(n,d=2)=>(n>0?'+':'')+Number(n).toFixed(d)+'%';
 const cost=(n,m)=>m==='US'?'$'+Number(n).toLocaleString('ko-KR',{maximumFractionDigits:2}):won(Math.round(n));
 const LIMIT=12e6,OK=/\.(txt|md|markdown|csv|html?|zip)$/i;
 const RULES=[['stop','손절','%','산 가격보다 이만큼 내리면 팝니다'],['take','익절','%','산 가격보다 이만큼 오르면 팝니다'],['position','종목당 최대','%','한 종목에 넣는 비중'],
  ['cash','현금 유지','%','항상 남겨 둘 현금'],['rsiBuy','RSI 매수 기준','이하','이 값 이하일 때만 삽니다'],['rsiSell','RSI 매도 기준','이상','이 값 이상이면 팝니다'],
  ['volume','거래량 기준','배','20일 평균의 몇 배 이상일 때만 삽니다'],['split','분할 매수','회','나눠 사는 횟수']];
 let root,state=null,draft=null,files=[],busy='',error='',composing=false,extend=null,shots={},timer=0,typed='',online=false,name='',open=new Set(),confirming='';
 async function post(data,wait=60000){
   const r=await fetch('/api/brain',{method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':C.token},body:JSON.stringify(data),
     mode:'same-origin',credentials:'same-origin',redirect:'error',cache:'no-store',signal:AbortSignal.timeout(wait)});
   const d=await r.json();
   if(!r.ok)throw Error(r.status===403?'앱을 새로고침한 뒤 다시 시도하세요.':d.error||'요청을 처리하지 못했습니다.');
   return d;
 }
 async function run(label,task){
   if(busy)return;
   busy=label;error='';draw();
   try{await task()}
   catch(e){error=e.name==='TimeoutError'?'시간이 너무 오래 걸립니다. 기록을 나눠서 넣어 주세요.':e instanceof TypeError||e instanceof SyntaxError?'앱에 연결할 수 없습니다. Brain trading이 켜져 있는지 확인하세요.':e.message}
   finally{busy='';draw()}
 }
 const base64=file=>new Promise((done,fail)=>{const r=new FileReader();r.onload=()=>done(r.result.split(',')[1]||'');r.onerror=()=>fail(Error('파일을 읽지 못했습니다.'));r.readAsDataURL(file)});
 function take(list){
   error='';
   for(const f of list){
     if(!OK.test(f.name)){error='‘'+f.name+'’은 읽을 수 없습니다. PDF나 워드는 글을 복사해 붙여 넣어 주세요.';continue}
     if(files.length>=30||files.reduce((a,b)=>a+b.size,f.size)>LIMIT){error='파일은 모두 합쳐 12MB, 30개까지 넣을 수 있습니다.';break}
     if(!files.some(x=>x.name===f.name&&x.size===f.size))files.push(f);
   }
   draw();
 }
 function read(){
   if(typed.trim().length<20&&!files.length){error='투자일지나 공부한 내용을 20자 이상 붙여 넣거나 파일을 골라 주세요.';draw();return}
   run('기록을 읽고 신경망에 맞추는 중입니다.',async()=>{
     const data=await Promise.all(files.map(async f=>({name:f.name,data:await base64(f)})));
     draft=await post({action:'analyze',text:typed,files:data,online,...(extend?{id:extend}:{})});
     const old=state.brains.find(b=>b.id===extend);name=old?old.name:name||'나의 투자 두뇌';
     typed='';files=[];composing=false;
   });
 }
 const adjust=change=>run('두뇌를 다시 계산하는 중입니다.',async()=>{draft=await post({action:'adjust',draft:draft.draft,...change})});
 function setProfile(change){
   const p=structuredClone(draft.profile);change(p);adjust({profile:p});
 }
 const save=()=>run('과거 시세로 시험하는 중입니다.',async()=>{
   state=await post({action:'create',draft:draft.draft,name});draft=null;extend=null;name='';open=new Set([state.made]);
 });
 function compose(){
   const box=el('div','','mbCompose'),old=state.brains.find(b=>b.id===extend);
   const drop=el('div','','mbDrop'),area=el('textarea');
   area.rows=7;area.maxLength=1500000;area.value=typed;area.spellcheck=false;
   area.setAttribute('aria-label','투자일지와 공부 기록');
   area.placeholder='노션이나 메모장에 적은 투자일지, 매매 원칙, 공부한 내용을 붙여 넣으세요.\n\n예) 손절은 -7%에서 지킨다. 급등주 추격은 하지 말자. 실적과 현금흐름을 먼저 본다.\n예) 2026-08-03 삼성전자 매수 / 2026-09-10 삼성전자 매도 수익률 +6.2%';
   area.oninput=()=>{typed=area.value;count.textContent=typed.length?typed.length.toLocaleString('ko-KR')+'자':''};
   const pick=el('input');pick.type='file';pick.multiple=true;pick.accept='.txt,.md,.markdown,.csv,.html,.htm,.zip';pick.hidden=true;pick.onchange=()=>{take(pick.files)};
   for(const t of ['dragenter','dragover'])drop.addEventListener(t,e=>{e.preventDefault();drop.classList.add('over')});
   for(const t of ['dragleave','drop'])drop.addEventListener(t,e=>{e.preventDefault();drop.classList.remove('over')});
   drop.addEventListener('drop',e=>{if(e.dataTransfer.files.length)take(e.dataTransfer.files);else{const t=e.dataTransfer.getData('text');if(t){typed+=(typed?'\n':'')+t;draw()}}});
   const count=el('small',typed.length?typed.length.toLocaleString('ko-KR')+'자':'','mbCount');
   const bar=add(el('div','','mbBar'),btn('파일 고르기',()=>pick.click(),'mbSoft'),el('small','txt · md · csv · html · 노션에서 내보낸 zip'),count);
   add(drop,area,pick,bar);
   if(files.length)drop.append(add(el('div','','mbFiles'),...files.map(f=>add(el('span','','mbFile'),document.createTextNode(f.name+' '),btn('×',()=>{files=files.filter(x=>x!==f);draw()},'mbX')))));
   const check=el('label','','mbCheck'),tick=el('input');tick.type='checkbox';tick.checked=online;tick.onchange=()=>{online=tick.checked};
   add(check,tick,el('span','기록에 나온 종목의 과거 시세를 Yahoo Finance에서 받아 매매 결과까지 학습합니다. 종목코드만 전송합니다.'));
   const go=btn('기록 읽기',read,'mbMain');go.disabled=!!busy;
   add(box,old?el('p','‘'+old.name+'’에 기록을 더합니다. 전에 읽은 문장은 그대로 유지합니다.','mbLead'):null,drop,check,
     add(el('div','','mbActions'),go,state.brains.length||extend?btn('취소',()=>{composing=false;extend=null;typed='';files=[];draw()}):null,!extend?importer():null),
     el('p','기록은 이 Mac에서만 읽고 원문은 저장하지 않습니다. 판단에 쓴 문장만 최대 60개 보관하며, 두뇌를 지우면 함께 사라집니다.','mbFine'));
   return box;
 }
 function importer(){
   const pick=el('input');pick.type='file';pick.accept='.json';pick.hidden=true;
   pick.onchange=()=>{const f=pick.files[0];if(!f)return;run('두뇌 파일을 확인하는 중입니다.',async()=>{
     if(f.size>400000)throw Error('두뇌 파일이 너무 큽니다.');
     let data;try{data=JSON.parse(await f.text())}catch{throw Error('두뇌 파일을 읽지 못했습니다.')}
     state=await post({action:'import',data});composing=false;open=new Set([state.made]);
   })};
   return add(el('span'),pick,btn('공유받은 두뇌 파일 열기',()=>pick.click()));
 }
 function slider(label,value,min,max,step,show,set,hint=''){
   const n=el('label','','mbSlide'),out=el('b',show(value)),input=el('input');
   Object.assign(input,{type:'range',min,max,step,value,disabled:!!busy});input.setAttribute('aria-label',label);
   input.oninput=()=>{out.textContent=show(+input.value)};input.onchange=()=>set(+input.value);
   return add(n,add(el('span'),el('span',label),out),input,hint?el('small',hint):null);
 }
 function review(){
   const d=draft,p=d.profile,box=el('div','','mbReview');
   box.append(el('p','문장 '+d.lines.toLocaleString('ko-KR')+'개에서 투자 판단에 쓸 문장 '+d.total+'개와 매매 기록 '+d.tradeTotal+'건을 찾았습니다. 잘못 읽은 곳은 바꿔 주세요.','mbLead'));
   const cols=el('div','','mbCols'),left=el('div'),right=el('div');
   left.append(el('h3','내 투자 성향'));
   d.styles.forEach((s,i)=>left.append(slider(s,p.weights[i],0,100,1,v=>v+'%',v=>setProfile(q=>{q.weights[i]=v;if(!q.weights.some(Boolean))q.weights[i]=1}))));
   left.append(el('h3','신경망 함수'),
     slider('신경망 비중',Math.round(p.share*100),0,80,1,v=>v+'%',v=>setProfile(q=>{q.share=v/100}),'나머지는 위의 투자 성향으로 판단합니다.'),
     slider('위험 회피 민감도',p.caution,.5,2,.05,v=>v.toFixed(2)+'배',v=>setProfile(q=>{q.caution=v}),'높을수록 피하라는 신호를 크게 듣습니다.'));
   const seen=state.sights.filter(([,slots])=>p.gain[slots[0]]!==1);
   if(seen.length)left.append(el('h3','더 크게, 더 작게 보는 지표'),add(el('div','','mbChips'),...seen.map(([n,slots])=>el('span',n+' ×'+p.gain[slots[0]].toFixed(2),'mbChip '+(p.gain[slots[0]]>1?'up':'down')))));
   right.append(el('h3','내가 정한 규칙'));
   const grid=el('div','','mbRules');
   for(const [k,label,unit,hint] of RULES){
     const n=el('label','','mbRule'+(p.rules[k]!=null?' set':'')),input=el('input');input.type='number';input.step='any';input.value=p.rules[k]??'';input.placeholder='없음';input.disabled=!!busy;input.title=hint;
     input.setAttribute('aria-label',label+' '+unit);input.onchange=()=>setProfile(q=>{q.rules[k]=input.value===''?null:+input.value});
     grid.append(add(n,el('span',label),add(el('span','','mbUnit'),input,document.createTextNode(unit))));
   }
   for(const [k,label,unit] of [['slots','보유 종목 수','개'],['pace','새로 고르는 간격','거래일']]){
     const n=el('label','','mbRule set'),input=el('input');input.type='number';input.value=p[k];input.disabled=!!busy;input.setAttribute('aria-label',label);
     input.onchange=()=>setProfile(q=>{q[k]=+input.value});grid.append(add(n,el('span',label),add(el('span','','mbUnit'),input,document.createTextNode(unit))));
   }
   const strict=el('label','','mbCheck'),tick=el('input');tick.type='checkbox';tick.checked=p.principles;tick.disabled=!!busy;tick.onchange=()=>setProfile(q=>{q.principles=tick.checked});
   right.append(grid,add(strict,tick,el('span','모의투자에서도 앱의 기본 투자 원칙(국내 8단계·미국 9단계)을 지킵니다. 엄격해서 거의 사지 않을 수 있습니다.')));
   if(d.tradeTotal)right.append(el('p','매매 기록 '+d.learned+'건의 결과로 신경망 연결 '+d.changed.toLocaleString('ko-KR')+'개를 학습했습니다.'+(d.lacking.length?' 시세가 없는 종목: '+d.lacking.slice(0,5).join(', '):''),'mbNote'));
   add(cols,left,right);box.append(cols);
   const list=el('details','','mbEvidence');list.open=true;list.append(el('summary','이렇게 읽었어요 · '+Math.min(d.evidence.length,60)+'문장'));
   for(const e of d.evidence){
     const line=el('div','','mbLine'+(e.sign?'':' off')),marks=[...e.style.map(i=>d.styles[i]),...e.sight.map(i=>d.sights[i])];
     const rules=Object.entries(e.rules).map(([k,v])=>{const r=RULES.find(r=>r[0]===k);return r?r[1]+' '+v+r[2]:k==='slots'?v+'종목':''}).filter(Boolean);
     const choice=el('span','','mbChoice');
     for(const [v,t] of [[1,'중요'],[-1,'피함'],[0,'제외']]){const b=btn(t,()=>adjust({signs:{[e.id]:v}}),'');b.setAttribute('aria-pressed',String(e.sign===v));b.disabled=!!busy;choice.append(b)}
     add(line,add(el('div'),el('p',e.text),el('small',[...new Set(marks),...rules].join(' · '))),choice);list.append(line);
   }
   box.append(list);
   const label=el('label','','mbName'),input=el('input');input.maxLength=24;input.value=name;input.oninput=()=>{name=input.value};add(label,el('span','두뇌 이름'),input);
   const go=btn(d.brain?'두뇌 다시 만들기':'이 두뇌 만들기',save,'mbMain');go.disabled=!!busy;
   box.append(add(el('div','','mbActions'),label,go,btn('버리기',()=>{draft=null;extend=null;draw()})));
   return box;
 }
 function chart(t){
   const w=520,h=110,all=[...t.mine.curve,...t.plain.curve,1],lo=Math.min(...all),hi=Math.max(...all),NS='http://www.w3.org/2000/svg';
   const svg=document.createElementNS(NS,'svg');svg.setAttribute('viewBox','0 0 '+w+' '+h);svg.setAttribute('role','img');
   svg.setAttribute('aria-label','내 두뇌 '+pct(t.mine.rate)+', 기본 두뇌 '+pct(t.plain.rate));
   const y=v=>6+(h-12)*(hi-v)/Math.max(1e-6,hi-lo),line=(v,color,wide,dash)=>{
     const p=document.createElementNS(NS,'path');p.setAttribute('d',v.map((n,i)=>(i?'L':'M')+(i*w/Math.max(1,v.length-1)).toFixed(1)+' '+y(n).toFixed(1)).join(''));
     p.setAttribute('fill','none');p.setAttribute('stroke',color);p.setAttribute('stroke-width',wide);if(dash)p.setAttribute('stroke-dasharray',dash);svg.append(p)};
   line([1,1],'#c5cedd',1,'4 4');line(t.plain.curve,'#8a97ad',1.8);line(t.mine.curve,'#6a45d6',2.6);return svg;
 }
 function trial(b){
   const t=b.test,box=el('div','','mbTrial');box.append(el('h3','과거 시세로 시험한 결과'));
   if(!t){box.append(el('p','비교할 시세가 부족합니다. 7일 모의투자 점검이 끝난 뒤 기록을 다시 읽으면 시험합니다.','mbNote'));return box}
   const table=el('table');
   for(const [n,r,c,cls] of [['내 두뇌',t.mine.rate,'거래 '+t.mine.trades+'회 · 최대 하락 '+pct(t.mine.fall),'mine'],['기본 두뇌',t.plain.rate,'거래 '+t.plain.trades+'회 · 최대 하락 '+pct(t.plain.fall),'plain'],['그냥 보유',t.hold,'종목 '+t.stocks+'곳을 똑같이 나눠 보유','']])
     table.append(add(el('tr','',cls),el('td',n),el('td',pct(r)),el('td',c)));
   box.append(chart(t),table);
   if(!t.mine.trades)box.append(el('p','적은 매수 조건이 엄격해 이 기간에는 한 번도 사지 않았습니다. 0%는 잘해서가 아니라 거래가 없어서입니다.','mbNote'));
   box.append(el('p',t.start.replaceAll('-','.')+' ~ '+t.end.replaceAll('-','.')+' 한 번의 시험입니다. '+t.unseen.join('·')+' 성향은 과거 자료가 없어 반영하지 못했습니다. 앞으로의 수익을 보장하지 않습니다.','mbFine'));
   return box;
 }
 function picture(b){
   const box=el('div','','mbNet'),s=shots[b.id];
   const p=b.profile,sum=[['입력','지표마다 내가 보는 만큼 키우거나 줄입니다'],['회피 신호','×'+p.caution.toFixed(2)],['최종 점수','투자 성향 '+Math.round(100-p.share*100)+'% + 신경망 '+Math.round(p.share*100)+'%']];
   box.append(el('h3','바뀐 신경망 함수'),add(el('dl'),...sum.map(([a,c])=>add(el('div'),el('dt',a),el('dd',c)))));
   if(!s){const g=btn('신경망 비교해 보기',()=>run('두 두뇌에 같은 종목을 넣어 계산하는 중입니다.',async()=>{shots[b.id]=await post({action:'picture',id:b.id})}),'mbSoft');box.append(g);return box}
   const pair=el('div','','mbPair');
   for(const [title,d] of [['기본 두뇌',s.before],['내 두뇌',s.after]]){
     const c=el('canvas'),n=el('div','','mbBrain');c.setAttribute('aria-label',title+'의 활성 신경망');
     add(n,add(el('div'),el('b',title),el('span',Math.abs(d.neural)<.005?'중립 0.00':(d.neural>0?'접근 +':'회피 ')+d.neural.toFixed(2))),c);pair.append(n);
     requestAnimationFrame(()=>{if(c.isConnected)BrainCircuit(c).show(d.trace)});
   }
   box.append(pair,el('p',s.name+'을 두 두뇌에 똑같이 넣어 실제로 계산한 결과입니다.'+(s.full?'':' 재무 자료 없이 가격과 거래량만 넣었습니다.')+' 내 두뇌의 값은 평소 반응을 0으로 맞춘 것입니다. 매수 의견이 아닙니다.','mbFine'));
   return box;
 }
 function bot(b){
   const a=b.account,box=el('div','','mbBot'),act=(label,go,cls)=>btn(label,()=>run('처리하는 중입니다.',async()=>{state=await post({action:'bot',id:b.id,do:go})}),cls);
   box.append(el('h3','모의 트레이딩봇'));
   if(!a){box.append(el('p','가상 1,000만 원으로 이 두뇌가 스스로 사고팝니다. 7일 모의투자, 실계좌와 완전히 분리돼 있습니다.','mbNote'),act('모의 트레이딩봇 시작','start','mbMain'));return box}
   box.append(add(el('div','','mbMoney'),el('b',won(a.value)),el('span',(a.profit>0?'+':'')+won(a.profit)+' ('+pct(a.rate,Math.abs(a.rate)<.01&&a.rate?3:2)+')',a.profit>0?'up':a.profit<0?'down':''),el('small',a.running?'진행 중':'멈춤','mbState '+(a.running?'on':''))),
     el('p',a.note+(a.tick?' · 점검 '+a.tick.slice(5,16).replace('T',' ').replace('-','.'):''),'mbNote'),...a.next.map(t=>el('p',t,'mbNote')));
   for(const h of a.held)box.append(add(el('div','','mbRow'),el('b',h.name+' '+h.qty+'주'),el('span',cost(h.cost,h.market)+' → '+cost(h.price,h.market)+' ('+pct(h.change)+')')));
   for(const o of a.pending)box.append(add(el('div','','mbRow'),el('b',o.name+' '+(o.side==='BUY'?'매수':'매도')+' '+o.qty+'주 대기'),el('span',o.reason)));
   if(a.views.length){
     const d=el('details');d.dataset.key='views'+b.id;d.open=open.has(d.dataset.key);d.ontoggle=()=>{d.open?open.add(d.dataset.key):open.delete(d.dataset.key)};
     d.append(el('summary','종목별 판단 이유 · '+a.views.length+'곳'));for(const v of a.views)d.append(add(el('div','','mbRow'),el('b',v.name+' · '+v.action),el('span',v.reason+' (점수 '+(v.score>0?'+':'')+v.score.toFixed(2)+')')));box.append(d);
   }
   if(a.orders.length){
     const d=el('details');d.dataset.key='orders'+b.id;d.open=open.has(d.dataset.key);d.ontoggle=()=>{d.open?open.add(d.dataset.key):open.delete(d.dataset.key)};
     d.append(el('summary','체결 '+a.orders.length+'건'));for(const o of a.orders)d.append(add(el('div','','mbRow'),el('b',o.day.slice(5).replace('-','.')+' '+o.name+' '+(o.side==='BUY'?'매수':'매도')+' '+o.qty+'주'),el('span',cost(o.price,o.market)+' · '+o.reason)));box.append(d);
   }
   box.append(add(el('div','','mbActions'),a.running?act('멈추기','pause','mbSoft'):act('다시 시작','resume','mbSoft'),a.running?null:act('가상 계좌 초기화','reset','mbText')));
   return box;
 }
 function brainCard(b){
   const d=el('details','','mbCard');d.open=open.has(b.id)||state.brains.length===1;
   d.ontoggle=()=>{d.open?open.add(b.id):open.delete(b.id)};
   const top=b.profile.weights.map((w,i)=>[w,state.styles[i]]).sort((x,y)=>y[0]-x[0]).slice(0,2).map(([w,n])=>n+' '+w+'%').join(' · ');
   d.append(add(el('summary'),add(el('span'),el('b',b.name),el('small',top+(b.imported?' · 공유받은 두뇌':' · 문장 '+b.sentences+'개')+(b.learned?' · 매매 '+b.learned+'건 학습':''))),b.account?el('span',pct(b.account.rate),'mbBadge'):null));
   const rules=RULES.filter(([k])=>b.profile.rules[k]!=null).map(([k,n,u])=>n+' '+b.profile.rules[k]+u);
   if(rules.length)d.append(add(el('div','','mbChips'),...rules.map(r=>el('span',r,'mbChip'))));
   d.append(bot(b),trial(b),picture(b));
   const foot=el('div','','mbActions');
   add(foot,b.imported?null:btn('기록 추가',()=>{extend=b.id;composing=true;draw();root.scrollIntoView({block:'start'})},'mbSoft'),btn('두뇌 파일로 공유',()=>run('두뇌 파일을 만드는 중입니다.',async()=>{
     const data=await post({action:'export',id:b.id}),a=el('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}));
     a.download=b.name.replace(/[^\p{L}\p{N} _-]/gu,'')+'.brain.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000)})),
     confirming===b.id?null:btn('지우기',()=>{confirming=b.id;draw()}));
   d.append(foot);
   if(confirming===b.id){
     const f=el('form','','mbDelete'),input=el('input');input.placeholder=b.name;input.setAttribute('aria-label','지울 두뇌 이름');
     f.onsubmit=e=>{e.preventDefault();run('지우는 중입니다.',async()=>{state=await post({action:'delete',id:b.id,confirm:input.value});confirming=''})};
     const yes=el('button','영구 삭제','mbDanger');add(f,el('p','두뇌, 읽은 문장, 매매 기록, 가상 계좌가 모두 지워지고 되돌릴 수 없습니다. 지우려면 이름을 똑같이 입력하세요.'),input,yes,btn('취소',()=>{confirming='';draw()}));d.append(f);
   }
   d.append(el('p','공유 파일에는 성향과 신경망 값만 들어갑니다. 적은 글과 매매 내역은 들어가지 않습니다.','mbFine'));
   return d;
 }
 function draw(){
   if(!root?.isConnected)return;
   const focus=document.activeElement?.closest?.('#myBrain')?document.activeElement.getAttribute('aria-label'):null,pos=root.querySelector('textarea')?.selectionStart;
   const box=el('div','','sheet mb'),head=el('div','','sectionTitle');
   head.append(el('h2','나만의 투자 두뇌'));
   if(state?.brains.length&&!composing&&!draft&&state.brains.length<state.limit)head.append(btn('새 두뇌 만들기 +',()=>{composing=true;extend=null;draw()}));
   box.append(head);
   if(!state)box.append(el('p',error||'불러오는 중입니다.','mbNote'));
   else{
     if(!state.brains.length&&!draft)box.append(el('p','투자일지와 공부 기록을 넣으면 내 성향과 규칙을 찾아 초파리 신경망의 계산 방식을 바꿉니다. 만든 두뇌는 모의 트레이딩봇으로 시험할 수 있습니다.','mbLead'));
     if(state.fault)box.append(el('p',state.fault,'mbError'));
     if(draft)box.append(review());else if(composing||!state.brains.length)box.append(compose());
     if(error)box.append(add(el('p',error,'mbError')));
     if(busy){const n=el('p',busy,'mbBusy');n.setAttribute('role','status');box.append(n)}
     if(!draft)for(const b of state.brains)box.append(brainCard(b));
   }
   root.replaceChildren(box);
   if(focus){const n=[...root.querySelectorAll('[aria-label]')].find(n=>n.getAttribute('aria-label')===focus);n?.focus({preventScroll:true});if(n?.tagName==='TEXTAREA'&&pos!=null)n.setSelectionRange(pos,pos)}
 }
 async function refresh(){
   clearTimeout(timer);
   if(!root?.isConnected)return;
   const typing=root.contains(document.activeElement)&&/INPUT|TEXTAREA/.test(document.activeElement.tagName);
   if(!busy&&!draft&&!document.hidden){
     try{const next=await post({action:'status'},9000);if(!busy&&!draft&&JSON.stringify(next)!==JSON.stringify(state)){state=next;error='';if(!typing)draw()}}
     catch(e){if(!state){error='이 기능은 앱을 다시 시작한 뒤 쓸 수 있습니다.';draw()}}
   }
   timer=setTimeout(refresh,state?.brains.some(b=>b.account?.running)?12000:30000);
 }
 document.addEventListener('change',e=>{
   if(e.target.id!=='armBrain')return;
   const b=state?.brains.find(b=>b.id===e.target.value),out=document.getElementById('armRules');out.replaceChildren();
   if(!b)return;
   const r=b.profile.rules,own=RULES.filter(([k])=>r[k]!=null).map(([k,n,u])=>n+' '+r[k]+u);
   out.append(el('p','‘'+b.name+'’은 앱의 기본 투자 원칙과 예산 한도를 통과한 종목 가운데서만 고릅니다. 적용 규칙: '+(own.join(' · ')||'따로 정한 규칙 없음')+' · 최대 '+b.profile.slots+'종목.'),
     el('p',r.stop!=null||r.take!=null||r.rsiSell!=null?'자동매매로 산 주식은 위 매도 기준에 닿으면 확인 없이 실제로 팝니다. 지정가 주문이라 급락하면 체결되지 않을 수 있습니다.':'손절이나 익절 기준이 없어 가격이 내려도 스스로 팔지 않습니다.','warn'));
 });
 return {mount(node){root=node;if(state)draw();else draw();refresh()},brains:()=>state?.brains||[]};
})();
