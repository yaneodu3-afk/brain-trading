'use strict';
(()=>{
 const $=id=>document.getElementById(id),put=(id,text)=>$(id).textContent=text;
 const el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n};
 const num=n=>Math.round(n).toLocaleString('ko-KR'),won=n=>num(n)+'원',sign=n=>n>0?'+':'',pct=(n,d=1)=>sign(n)+(n*100).toFixed(d)+'%',tone=n=>n>0?'positive':n<0?'negative':'';
 const when=t=>+t.slice(5,7)+'월 '+ +t.slice(8,10)+'일 '+t.slice(11,16);
 let token,S,busy=false,timer,failed=false;
 async function call(action='status',extra={}){
   if(busy)return false;
   busy=true;clearTimeout(timer);let ok=false;
   try{
     const o={cache:'no-store',credentials:'same-origin',redirect:'error',mode:'same-origin'};
     if(!token)token=(await(await fetch('/api/config',o)).json()).token;
     const r=await fetch('/api/arena',{...o,method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':token},body:JSON.stringify({...extra,action})}),d=await r.json();
     if(r.status===403)token=null;
     if(!r.ok)throw Error(d.error||'다시 확인하세요.');
     if(action!=='status'||failed)$('error').hidden=true;
     failed=false;S=d;show();ok=true;
   }catch(e){
     const down=e instanceof TypeError||e instanceof SyntaxError;if(down){token=null;failed=true}
     $('error').hidden=false;put('error',down?'앱이 꺼져 있습니다. 브레인 트레이딩을 다시 열어 주세요.':e.message);if(action!=='status')$('error').scrollIntoView({block:'center'});
   }finally{busy=false;timer=setTimeout(call,S?.running?1500:S?.book&&!S.book.paused&&!S.book.checks?2500:20000)}
   return ok;
 }
 async function act(...a){for(let i=0;busy&&i<200;i++)await new Promise(r=>setTimeout(r,60));return call(...a)}
 function chart(v){
   const svg=$('chart'),NS='http://www.w3.org/2000/svg',all=[[v.curve,'#245be3',3,''],[v.base,'#9aa9c1',2,'6 5']];
   if(v.rivals.mine?.curve.length)all.push([v.rivals.mine.curve,'#dc4857',2,'']);
   if(v.rivals.now?.curve.length)all.push([v.rivals.now.curve,'#13a07c',2,'']);
   const vals=all.flatMap(a=>a[0]).concat(1),hi=Math.max(...vals),lo=Math.min(...vals),n=v.curve.length;
   const x=i=>4+592*i/Math.max(1,n-1),y=k=>hi===lo?110:206-186*(k-lo)/(hi-lo);
   svg.replaceChildren();
   const draw=(tag,a)=>{const e=document.createElementNS(NS,tag);for(const k in a)e.setAttribute(k,a[k]);svg.append(e);return e};
   draw('path',{d:`M4 ${y(1)}H596`,stroke:'#dbe3f0',fill:'none'});
   for(const [c,color,w,dash] of all)draw('path',{d:c.map((k,i)=>(i?'L':'M')+x(i).toFixed(1)+' '+y(k).toFixed(1)).join(''),stroke:color,'stroke-width':w,'stroke-dasharray':dash,fill:'none','stroke-linejoin':'round','vector-effect':'non-scaling-stroke'});
   const at=i=>put('cursor',v.days[i]+'　초파리 '+pct(v.curve[i]-1)+' · 그냥 보유 '+pct(v.base[i]-1));
   svg.onpointermove=e=>{const b=svg.getBoundingClientRect();at(Math.min(n-1,Math.max(0,Math.round((e.clientX-b.left)/b.width*(n-1)))))};svg.onpointerleave=()=>at(n-1);at(n-1);
   svg.setAttribute('aria-label',`초파리 ${pct(v.gain)}, 그냥 보유 ${pct(v.hold)}`);
   $('legend').replaceChildren(...[['#245be3','고친 판'],['#9aa9c1','그냥 보유'],v.rivals.mine&&['#dc4857','내 습관 그대로 '+pct(v.rivals.mine.gain)],v.rivals.now&&['#13a07c','쓰던 판 '+pct(v.rivals.now.gain)]].filter(Boolean).map(([c,t])=>{const s=el('span'),i=el('i');i.style.background=c;s.append(i,document.createTextNode(t));return s}));
 }
 function show(){
   const L=S.live,R=S.result,run=S.running;
   const t=R?.reward,wired=$('rewardResult');wired.replaceChildren();
   if(t){
     wired.append(el('b','시냅스 보상회로 · 배운 자리 '+num(t.samples)+'곳 · 바뀐 연결 '+num(t.links)+'개'));
     for(const r of t.rows)wired.append(el('p',r.label+' → '+pct(r.output/100,0)+' · 켜짐 '+num(r.chances)+'번, 닿음 '+num(r.hits)+'번, 초파리가 든 것 '+num(r.caught)+'번'+(r.chances?' · 신호가 켜지면 사고 싶은 정도 '+(Math.abs(r.pull)<.005?'그대로':(r.pull>0?'+':'−')+Math.abs(100*r.pull).toFixed(0)+'%p'):' · 이번 자산에서는 한 번도 켜지지 않았습니다')));
   }
   put('phase',run?'시험 중':R?(R.passed?'통과':'통과 못 함'):'시작 전');$('phase').className='pill'+(run||R?.passed?' on':'');
   put('caption',run?(L.gen?L.gen+'세대째 · 지금까지 시험한 초파리':S.phase):R?'지난 시험에 나선 초파리':'한 세대에');
   put('count',num(run?(L.tested||0):R?R.flies:256)+'마리');
   put('note',run?(L.gen?'앞 기간에서 배우고 다음 기간에서 살아남은 초파리만 다음 세대로 갑니다.':L.rule?'연구실 규칙 ‘'+L.rule+'’을 배우고 있습니다.':L.name?L.name+' 시세 '+((L.loaded||0)+1)+'/'+L.total:''):S.issue||(R?when(R.at)+'에 '+(R.seconds<60?R.seconds+'초':Math.round(R.seconds/60)+'분')+' 만에 마쳤습니다.':'몇 년 치 시세를 빨리 돌려 길어도 10분 안에 채점까지 마칩니다.'));
   $('hands').toggleAttribute('moving',run);$('bar').hidden=!run;$('bar').value=L.seconds||0;
   $('run').disabled=false;put('run',run?'시험 멈추기':R?'새로 시험하기':'10분 시험 시작');$('run').classList.toggle('secondary',run);
   const box=$('kinds').querySelector('.options');
   if(!box.children.length)for(const [k,n] of Object.entries(S.names)){const b=el('button',n);b.type='button';b.value=k;b.setAttribute('aria-pressed',S.kinds.includes(k));b.onclick=()=>b.setAttribute('aria-pressed',b.getAttribute('aria-pressed')!=='true');box.append(b)}
   for(const b of box.children)b.disabled=run;
   const h=S.habit;$('habit').hidden=$('forget').hidden=!h;
   put('habitText',h?'배웠습니다. 다음 시험은 내 습관에서 시작해 고쳐 나갑니다.':'증권사나 거래소에서 받은 거래내역 파일을 넣으면, 초파리가 언제 사고 언제 팔았는지를 배웁니다.');
   if(h){$('habit').replaceChildren(...[['배운 매매',`매수 ${h.buys}번, 매도 ${h.sells}번`],['기간',h.first+' ~ '+h.last],['나와 같은 선택',h.asked?(h.alike*100).toFixed(0)+'%':'확인할 기록 부족'],h.unknown.length&&['찾지 못한 종목',h.unknown.map(x=>x[0]).join(', ')]].filter(Boolean).map(([k,v])=>{const d=el('div');d.append(el('dt',k),el('dd',v));return d}))}
   $('values').hidden=!R;$('empty').hidden=!!R;
   if(R){
     put('range',R.start+' ~ '+R.end);put('gain',pct(R.gain));$('gain').className='amount '+tone(R.gain);put('versus','그냥 보유 '+pct(R.hold));$('versus').className='';
     put('first',R.start);put('last',R.end);chart(R);
     $('rules').replaceChildren(...R.rules.map(([t,ok])=>{const l=el('li',t);l.append(el('b',ok?'충족':'미달',ok?'ok':''));return l}));
     $('learned').hidden=R.learned==null;if(R.learned!=null)put('learned','배운 기간에는 '+pct(R.learned)+', 그냥 보유 '+pct(R.learnedHold)+'였습니다. 배운 기간만 아주 좋고 위의 성적이 나쁘면 지난 시세를 외운 것입니다.');
     put('trades',R.trades+'번');put('won',R.closed?R.won+'/'+R.closed:'없음');put('drop',(R.drop*100).toFixed(1)+'%');put('luck',(R.luck*100).toFixed(R.luck<.1?1:0)+'%');
     const using=S.use===R.id;$('use').disabled=using||run;put('use',using?'모의 장부에서 쓰는 판입니다':R.passed?'이 판을 모의 장부에 쓰기':'통과 못 했지만 모의로 지켜보기');$('use').classList.toggle('secondary',!R.passed);
     put('detail',R.assets.map(a=>a[2]).join(', ')+(R.taught.length?'. 연구실에서 넘겨받은 규칙: '+R.taught.join(', '):'')+(R.missing.length?'. 빠진 자산: '+R.missing.map(m=>m[0]+'('+m[1]+')').join(', '):'')+(R.attempts>1?`. 같은 기간을 이번 주에 ${R.attempts}번째 채점해 기준을 더 엄격하게 잡았습니다.`:'.'));
   }
   const b=S.book;$('book').hidden=!b;$('open').hidden=!!b;$('bookState').hidden=!b;
   if(b){
     put('bookState',b.paused?'멈춤':'매매 중');$('bookState').className='pill'+(b.paused?'':' on');put('equity',won(b.equity));put('profit',sign(b.profit)+won(b.profit)+' ('+sign(b.profit)+b.rate.toFixed(2)+'%)');$('profit').className=tone(b.profit);
     put('checked',(b.checked?'마지막 확인 '+when(b.checked)+' · '+b.checks+'번째':'첫 확인을 기다립니다.')+' · 현금 '+won(b.cash));
     const row=(a,s,c,cls)=>{const d=el('div','','line'),l=el('span',a);l.append(el('small',s));d.append(l,el('b',c,cls));return d};
     $('held').replaceChildren(...b.held.map(h=>row(h.name,S.names[h.kind],won(h.value)+' · '+sign(h.rate)+h.rate.toFixed(2)+'%',tone(h.rate))),...b.orders.map(o=>row(o.name,'다음 종가를 기다립니다',o.side==='BUY'?'살 예정':'팔 예정','')));
     $('log').replaceChildren(...(b.log.length?[el('h3','거래 기록')]:[]),...b.log.map(l=>row(l.name,when(l.at),(l.side==='BUY'?'매수 ':'매도 ')+won(l.money)+(l.profit==null?'':' · '+sign(l.profit)+won(l.profit)),l.profit==null?'':tone(l.profit))));
     put('pause',b.paused?'다시 매매':'매매 멈추기');$('close').hidden=!b.paused;
   }
   $('versionCard').hidden=!S.versions.length;$('auto').checked=S.auto;
   $('versions').replaceChildren(...S.versions.map(v=>{const d=el('div','','line'),l=el('span',v.n+'판 '+pct(v.gain));l.append(el('small',when(v.at)+' · '+v.kinds.map(k=>S.names[k]).join(', ')+(v.parent?' · '+v.parent+'판을 고침':'')+(v.auto?' · 스스로 고침':'')));
     let t=el('span','사용 중','tag ok');if(S.use!==v.id){t=el('button',v.n<(S.versions.find(x=>x.id===S.use)?.n||0)?'이 판으로 되돌리기':'이 판 쓰기');t.type='button';t.disabled=run;t.onclick=()=>act('use',{id:v.id})}
     d.append(l,t);return d}));
 }
 $('run').onclick=()=>S.running?act('stop'):act('start',{kinds:[...$('kinds').querySelectorAll('[aria-pressed=true]')].map(b=>b.value)});
 $('use').onclick=()=>act('use',{id:S.result.id});
 $('forget').onclick=()=>act('forget');$('auto').onchange=()=>act('auto',{on:$('auto').checked});
 $('file').onchange=async()=>{
   const files=[...$('file').files];$('file').value='';if(!files.length)return;
   if(files.reduce((n,f)=>n+f.size,0)>12e6){$('error').hidden=false;put('error','파일을 모두 합쳐 12MB까지 넣을 수 있습니다.');return}
   put('habitText','파일을 읽고 습관을 배우는 중입니다. 1분쯤 걸릴 수 있습니다.');
   const read=f=>new Promise((y,n)=>{const r=new FileReader();r.onload=()=>y({name:f.name,data:r.result.split(',')[1]||''});r.onerror=n;r.readAsDataURL(f)});
   if(!await act('learn',{files:await Promise.all(files.map(read))})&&S)show();
 };
 $('amount').oninput=()=>{const v=$('amount').value.replace(/\D/g,'');$('amount').value=v?num(+v):''};
 $('open').onsubmit=e=>{e.preventDefault();act('open',{amount:+$('amount').value.replace(/\D/g,'')})};
 $('pause').onclick=()=>act(S.book.paused?'resume':'pause',{id:S.book.id});
 $('close').onclick=()=>{if(confirm('모의 장부의 거래 기록을 지울까요? 되돌릴 수 없습니다.'))act('close',{id:S.book.id,confirm:'모의 장부 지우기'})};
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)call()});
 call();
})();
