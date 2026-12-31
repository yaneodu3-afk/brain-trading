'use strict';
(()=>{
const $=id=>document.getElementById(id),el=(tag,text='',cls='')=>{const n=document.createElement(tag);n.textContent=text;n.className=cls;return n};
const svg=(tag,attrs)=>{const n=document.createElementNS('http://www.w3.org/2000/svg',tag);for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);return n};
const SAMPLES=['내부자가 사고 10% 벌면 번식, 20% 잃으면 사망','손실을 싫어하는 초파리로 만들어 줘','2번 세기 70으로 바꿔 줘'];
let token='',info=null,rows=[],days=20,sel=0,dirty=false,past=null,busy=false;
const error=text=>{$('error').textContent=text;$('error').hidden=!text;if(text)$('error').scrollIntoView({block:'nearest'})};
async function post(action,args={}){
 if(!token)token=(await(await fetch('/api/config')).json()).token;
 const r=await fetch('/api/arena',{method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':token},body:JSON.stringify({action,...args})});
 const d=await r.json();if(!r.ok)throw Error(d.error);return d;
}
const plain=()=>rows.map(({name,signal,output,channel,level})=>({name,signal,output,channel,level}));
const pct=n=>(n>0?'+':'−')+Math.abs(n)+'%';
const pay=key=>info.channels.find(c=>c.key===key);
function mark(){
 dirty=true;$('done').hidden=true;error('');state();
}
function state(){
 $('state').className='pill'+(info.enabled&&!dirty?' on':'');
 $('state').textContent=dirty?'초안 · 적용 전':info.enabled?'적용됨 · 다음 시험부터':'아직 적용 전';
 $('apply').disabled=busy||!rows.length;wires();
}
// ---- the board ----
function build(){
 const ins=$('ins');ins.replaceChildren();
 rows.forEach((r,i)=>{
  const box=el('div','','in c'+i%10),text=el('textarea'),note=el('small');
  text.rows=1;text.value=r.name;text.maxLength=100;text.placeholder='NAME '+(i+1);text.setAttribute('aria-label',i+1+'번 입력 문장');text.spellcheck=false;
  text.onfocus=()=>pick(i);
  text.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();text.blur()}};
  text.oninput=()=>{r.name=text.value.replace(/\n/g,' ');r.signal=null;r.label='';grow(text);mark();understand(r,note);wires();one()};
  box.append(text,note);box.onclick=e=>{if(e.target!==text)text.focus()};ins.append(box);r.note=note;say(r);
 });
 for(const t of ins.querySelectorAll('textarea'))grow(t);
 $('add').disabled=rows.length>=info.most;
 pick(Math.min(sel,rows.length-1));
}
function grow(t){t.style.height='auto';t.style.height=t.scrollHeight+'px'}
function say(r,text,cls){r.note.className=cls||'';r.note.textContent=text??(r.label?r.label===r.name?'':r.label:'')}
let timers=new WeakMap();
function understand(r,note){
 clearTimeout(timers.get(r));
 const words=r.name.trim();
 if(!words){say(r,'한 문장으로 적어 주세요','wait');return}
 say(r,'읽는 중','wait');
 timers.set(r,setTimeout(async()=>{
  try{
   const d=await post('read',{name:words});if(r.name.trim()!==words)return;
   r.signal=d.signal;r.label=d.label;say(r,(d.guess?'AI 짐작: ':'')+(d.label===words?'알아들었어요':d.label),d.guess?'wait':'');
  }catch(e){if(r.name.trim()===words)say(r,e.message,'bad')}
  wires();one();
 },550));
}
function fixed(){
 for(const n of info.outputs){
  const b=el('button','','out '+(n>0?'gain':'loss'));b.type='button';b.dataset.out=n;b.append(el('b',pct(n)),el('small',n>0?'수익':'손실'));b.setAttribute('aria-label',Math.abs(n)+'% '+(n>0?'이상 벌면':'넘게 잃으면'));b.onclick=()=>join(sel,'output',n);$('outs').append(b);
 }
 for(const c of info.channels){
  const b=el('button','','pay');b.type='button';b.dataset.pay=c.key;b.append(el('b',c.name),el('small',c.does));b.onclick=()=>join(sel,'channel',c.key);$('pays').append(b);
 }
 for(const n of info.periods)$('days').add(new Option(n+'거래일',n));
 for(const t of info.ideas){const b=el('button',t);b.type='button';b.onclick=()=>{const r=rows[sel];r.name=t;const box=$('ins').children[sel].querySelector('textarea');box.value=t;grow(box);mark();understand(r);wires();one()};$('ideas').append(b)}
 for(const t of SAMPLES){const b=el('button',t);b.type='button';b.onclick=()=>{$('words').value=t;$('words').focus()};$('samples').append(b)}
}
function join(i,what,value){
 if(!rows[i])return;
 rows[i][what]=value;mark();pick(i);
}
function pick(i){
 sel=i;const r=rows[i];if(!r)return;
 [...$('ins').children].forEach((n,k)=>n.classList.toggle('on',k===i));
 for(const b of $('outs').children){b.className='out '+(+b.dataset.out>0?'gain':'loss')+(rows.some(x=>x.output===+b.dataset.out)?'':' idle')+' c'+i%10;b.setAttribute('aria-pressed',String(+b.dataset.out===r.output))}
 for(const b of $('pays').children){b.className='pay c'+i%10;b.setAttribute('aria-pressed',String(b.dataset.pay===r.channel))}
 wires();one();
}
function one(){
 const r=rows[sel];if(!r)return;
 $('one').className='one c'+sel%10;
 $('oneTitle').textContent=sel+1+'번 선';
 $('oneText').textContent=`${r.label||r.name||'입력 문장'} 뒤 ${days}거래일에 ${Math.abs(r.output)}% ${r.output>0?'이상 벌면':'넘게 잃으면'} ${pay(r.channel).name}: ${pay(r.channel).does}.`;
 $('level').value=r.level;$('levelText').textContent=r.level;$('level').setAttribute('aria-valuetext',r.level+(r.level?'':', 보상 꺼짐'));
 $('cut').disabled=rows.length<2;
 const old=info.last?.rows.find(x=>x.label===r.label&&x.output===r.output);
 $('oneLast').hidden=!old;
 if(old)$('oneLast').textContent=`${info.last.n}판에서 이 신호는 ${old.chances}번 켜졌고, ${old.hits}번이 이 출력에 닿았어요. 뽑힌 초파리는 그중 ${old.caught}번 들고 있었어요.`;
}
function spots(){
 // Where every line meets its cells. Lines sharing one cell are spread out so that none hides another.
 const base=$('board').getBoundingClientRect(),at=n=>{const b=n.getBoundingClientRect();return{l:b.left-base.left,r:b.right-base.left,t:b.top-base.top,h:b.height}};
 const slot=(list,i,box)=>{const n=list.length,k=list.indexOf(i);return box.t+box.h*(k+1)/(n+1)};
 return rows.map((r,i)=>{
  const a=at($('ins').children[i]),b=at($('outs').querySelector(`[data-out="${r.output}"]`)),c=at($('pays').querySelector(`[data-pay="${r.channel}"]`));
  const same=rows.map((x,k)=>k).filter(k=>rows[k].output===r.output),paid=rows.map((x,k)=>k).filter(k=>rows[k].channel===r.channel);
  return{a:[a.r,a.t+a.h/2],b:[b.l,slot(same,i,b)],c:[b.r,slot(same,i,b)],d:[c.l,slot(paid,i,c)]};
 });
}
const curve=([x,y],[u,v])=>{const k=Math.max(12,(u-x)*.55);return`M${x} ${y}C${x+k} ${y} ${u-k} ${v} ${u} ${v}`};
function wires(){
 if(!info||!rows.length||$('ins').children.length!==rows.length)return;      // the cells are being rebuilt; build() draws again
 const root=$('wires'),all=spots(),order=rows.map((_,i)=>i).sort((p,q)=>(p===sel)-(q===sel));root.replaceChildren();
 for(const i of order){
  const s=all[i],r=rows[i],lit=info.enabled&&!dirty&&r.level>0,g=svg('g',{class:'c'+i%10+(lit?' lit':'')}),on=i===sel?' on':'',off=r.level?'':' off',w=2+r.level/28;
  for(const [p,q] of [[s.a,s.b],[s.c,s.d]]){g.append(svg('path',{class:'wire'+on+off,d:curve(p,q),'stroke-width':w}));if(lit)g.append(svg('path',{class:'flow',d:curve(p,q),'stroke-width':Math.max(1.6,w*.5),pathLength:100}))}
  for(const p of [s.a,s.b,s.c,s.d])g.append(svg('circle',{class:'dot',cx:p[0],cy:p[1],r:i===sel?6.5:5}));
  for(const [p,what] of [[s.a,'output'],[s.c,'channel']]){const c=svg('circle',{class:'grip',cx:p[0],cy:p[1],r:15});c.onpointerdown=e=>lift(e,i,what,p);c.addEventListener('touchstart',e=>e.preventDefault(),{passive:false});g.append(c)}
  root.append(g);
 }
}
function lift(e,i,what,from){
 // Nothing is redrawn until the finger lets go: a phone sends the moves to the dot it first touched, so that dot has to stay.
 e.preventDefault();e.target.setPointerCapture(e.pointerId);
 const dot=e.target,line=svg('path',{class:'loose c'+i%10}),kind=what==='output'?'.out':'.pay';$('wires').append(line);
 const clear=()=>{for(const n of document.querySelectorAll('.aim'))n.classList.remove('aim')};
 const over=ev=>document.elementsFromPoint(ev.clientX,ev.clientY).map(n=>n.closest(kind)).find(Boolean);
 dot.onpointermove=ev=>{const b=$('board').getBoundingClientRect();line.setAttribute('d',curve(from,[ev.clientX-b.left,ev.clientY-b.top]));clear();over(ev)?.classList.add('aim')};
 dot.onpointerup=dot.onpointercancel=ev=>{
  const t=ev.type==='pointerup'?over(ev):null;dot.onpointermove=dot.onpointerup=dot.onpointercancel=null;line.remove();clear();
  if(t)join(i,what,what==='output'?+t.dataset.out:t.dataset.pay);else pick(i);
 };
}
// ---- buttons ----
$('level').oninput=()=>{rows[sel].level=+$('level').value;mark();wires();one()};
$('days').onchange=()=>{days=+$('days').value;mark();one()};
$('add').onclick=()=>{rows.push({name:'',signal:null,label:'',output:rows.length%2?-10:10,channel:rows.length%2?'pain':'food',level:60});sel=rows.length-1;mark();build();$('ins').lastChild.querySelector('textarea').focus()};
$('cut').onclick=()=>{rows.splice(sel,1);sel=Math.max(0,sel-1);mark();build()};
$('apply').onclick=async()=>{
 busy=true;state();error('');$('apply').textContent='적용하는 중';
 try{
  take(await post('applyCircuit',{rows:plain(),days,enabled:true,rev:info.rev}));
  const box=$('done'),go=el('a','10분 시험하러 가기 →'),off=el('button','회로 끄기','clear');go.href='/arena';off.type='button';
  off.onclick=async()=>{try{take(await post('applyCircuit',{rows:plain(),days,enabled:false,rev:info.rev}));box.replaceChildren('회로를 껐습니다. 다음 시험은 보상회로 없이 합니다.')}catch(e){error(e.message)}};
  box.replaceChildren('적용했습니다. 다음 시험부터 이 회로로 배웁니다. ',go,' ',off);box.hidden=false;
 }catch(e){error(e.message)}
 busy=false;$('apply').textContent='적용 →';state();
};
$('tell').onsubmit=async e=>{
 e.preventDefault();const text=$('words').value.trim();if(!text||busy)return;
 busy=true;state();$('send').disabled=true;$('reply').hidden=false;$('reply').className='';$('asked').textContent=text;$('said').replaceChildren(el('p',ai.on()?'Claude가 회로를 그리고 있어요.':'회로를 그리는 중이에요.'));$('undo').hidden=true;
 const before={rows:rows.map(r=>({...r})),days,sel,dirty};
 try{
  const d=await post('design',{text,rows:plain(),days});
  past=before;rows=d.rows;days=d.days;sel=0;$('days').value=days;$('said').replaceChildren(...d.say.map(t=>el('p',t)));
  if(d.how==='model')$('said').append(el('p','짐작한 것이니 선을 확인하고 적용하세요.'));
  $('undo').hidden=false;$('words').value='';mark();build();
 }catch(x){$('reply').className='bad';$('said').replaceChildren(el('p',x.message));$('undo').hidden=!past}
 busy=false;$('send').disabled=false;state();if(ai.on())ai.refresh();
};
const ai=CrewAi($('ai'),(t,bad)=>{$('reply').hidden=false;$('reply').className=bad?'bad':'';$('asked').textContent='';$('said').replaceChildren(el('p',t));$('undo').hidden=!past});
$('undo').onclick=()=>{if(!past)return;({rows,days,sel,dirty}=past);past=null;$('days').value=days;$('reply').hidden=true;build();state()};
function take(d){
 const first=!info;info=d;rows=d.rows.map(r=>({...r}));days=d.days;dirty=false;if(first)fixed();$('days').value=days;build();state();
}
new ResizeObserver(()=>{for(const t of document.querySelectorAll('.in textarea'))grow(t);wires()}).observe($('board'));
if(new URL(location.href).searchParams.has('home'))$('back').href='/#home';
addEventListener('beforeunload',e=>{if(dirty)e.preventDefault()});
post('circuit').then(take).catch(e=>{$('state').textContent='열지 못함';error(e.message)});
})();
