'use strict';
// The eight flies that trade: their room, their networks, and the settings a member turns by hand or in words.
const CrewApi=(()=>{let token='';return async(path,action,args={})=>{
 if(!token)token=(await(await fetch('/api/config')).json()).token;
 const r=await fetch(path,{method:'POST',cache:'no-store',headers:{'Content-Type':'application/json','X-Engine-Token':token},body:JSON.stringify({action,...args})}),d=await r.json();
 if(r.status===403)token='';if(!r.ok)throw Error(d.error||'다시 해 주세요.');return d;
}})();
const crewEl=(tag,cls='',text='')=>{const n=document.createElement(tag);n.className=cls;n.textContent=text;return n};
// '선정과', '위험이', but '지표와', '지표가'.
const crewJosa=(w,a,b)=>{const c=String(w).at(-1)?.charCodeAt(0)-0xac00;return w+(c>=0&&c<11172&&c%28?a:b)};
const crewPct=n=>(n>0?'+':n<0?'−':'')+Math.abs(n*100).toFixed(1)+'%';
// One seat's switches. Used by the real-money page and by the thought circuit in the observation room.
const CrewSettings=(host,{changed=()=>{}}={})=>{
 const el=crewEl,seatOf=k=>S.seats.find(s=>s.key===k);
 let S=null,draft=null,key='',busy=false;
 const plain=()=>Object.fromEntries(S.seats.map(s=>[s.key,{on:s.on,voice:s.voice,off:[...s.off]}]));
 const same=()=>JSON.stringify(draft)===JSON.stringify(plain());
 const say=(text,bad=false)=>{out.textContent=text;out.className='crewSay'+(bad?' bad':'')};
 const box=el('div','crewSet'),head=el('div','pair'),title=el('b'),swtch=el('label','crewSwitch'),flag=el('input'),fly=el('p','sub'),voice=el('label','force'),range=el('input'),value=el('b'),sees=el('div','crewSees'),
  acts=el('div','crewActs'),test=el('button','action secondary','지난 시세로 비교'),apply=el('button','action','이 설정 쓰기'),undo=el('button','clear','되돌리기'),out=el('p','crewSay');
 flag.type='checkbox';swtch.append(flag,el('span','','켜기'));head.append(title,swtch);range.type='range';range.min=0;range.max=200;range.step=10;voice.append(el('span','','목소리 크기'),range,value);
 for(const b of [test,apply,undo])b.type='button';acts.append(test,apply,undo);out.setAttribute('role','status');box.append(head,fly,voice,sees,acts,out);host.append(box);host.hidden=true;
 function show(){
  if(!S||!key)return;const s=seatOf(key),c=draft[key],f=s.fly;
  title.textContent=`${S.seats.indexOf(s)+1}. ${s.role}`;flag.checked=c.on;
  fly.textContent=f?`${f.name} · ${f.passes>=3?'시험 3번 통과':'임시 · 시험 통과 전'}${s.cut<1?' · 손실로 목소리 절반':''}`:'빈자리입니다. 육성 센터에서 뽑고 있습니다.';
  voice.hidden=key==='judge';range.value=c.voice;value.textContent=c.voice+'%';range.disabled=!c.on;
  sees.replaceChildren(el('small','','보게 할 것'));
  s.inputs.forEach((t,i)=>{const l=el('label'),x=el('input');x.type='checkbox';x.checked=!c.off.includes(i);x.disabled=!c.on;x.onchange=()=>{c.off=x.checked?c.off.filter(v=>v!==i):[...c.off,i].sort((a,b)=>a-b);if(c.off.length===s.inputs.length){c.off=c.off.filter(v=>v!==i);x.checked=true;say('자리마다 볼 것을 하나는 남겨 두어야 합니다.',true)}else say('');state()};l.append(x,el('span','',t));sees.append(l)});
  state();
 }
 function state(){apply.disabled=undo.disabled=busy||same();test.disabled=busy||same();changed(draft,!same())}
 flag.onchange=()=>{draft[key].on=flag.checked;say('');show()};range.oninput=()=>{draft[key].voice=+range.value;value.textContent=range.value+'%';state()};
 undo.onclick=()=>{draft=plain();say('');show()};
 test.onclick=async()=>{busy=true;state();say('초파리들을 지난 시세로 돌려 보는 중입니다.');try{const r=await CrewApi('/api/team','try',{config:draft});say(`${r.start.slice(2,7).replace('-','.')}부터 ${r.end.slice(2,7).replace('-','.')}까지 지금 설정은 ${crewPct(r.now)}, 새 설정은 ${crewPct(r.new)}입니다. 거래는 ${r.trades[0]}번에서 ${r.trades[1]}번이 됩니다. 지난 성적이 앞으로도 이어진다는 뜻은 아닙니다.`)}catch(e){say(e.message,true)}busy=false;state()};
 apply.onclick=async()=>{busy=true;state();try{const d=await CrewApi('/api/team','set',{config:draft});draft=null;take(d);say('설정을 저장했습니다. 다음 판단과 다음 육성부터 씁니다.')}catch(e){say(e.message,true)}busy=false;state()};
 function take(d){const keep=S&&draft&&!same();S=d;if(!keep)draft=plain();show()}
 return{take,open(k){key=k;host.hidden=false;say('');show()},draft:()=>draft,put(config){draft=config;show()},key:()=>key,say};
};
// The member's own AI service: connect, see what it cost, disconnect.
const CrewAi=(host,talk=()=>{})=>{
 const el=crewEl,line=el('div','pair crewAi'),name=el('span'),open=el('button','clear'),box=el('form','crewKey');let info=null;
 const key=el('input'),keep=el('label','crewKeep'),tick=el('input'),connect=el('button','action','연결'),how=el('p','sub'),a=el('a','','앤트로픽 콘솔');
 open.type='button';line.append(name,open);box.hidden=true;box.autocomplete='off';key.type='password';key.maxLength=260;key.required=true;key.placeholder='sk-ant-…';key.setAttribute('aria-label','앤트로픽 API 키');key.autocomplete='off';
 tick.type='checkbox';keep.append(tick,el('span','','이 Mac에 기억하기. 나만 읽을 수 있는 파일에 저장합니다.'));a.href='https://platform.claude.com/settings/keys';a.target='_blank';a.rel='noopener noreferrer';
 how.append(a,'에서 가입하고 금액을 충전한 뒤 키를 만들어 붙여 넣으세요. 요금은 본인 앤트로픽 계정에서 나가고, 명령 한 번에 보통 1~5센트입니다. 보내는 것은 적은 문장과 지금 회로뿐이고, 계좌와 잔고는 보내지 않습니다. 앤트로픽이 보낸 문장을 30일 동안 보관합니다.');
 box.append(how,key,keep,connect);host.append(line,box);
 function show(){const on=info?.connected;name.textContent=on?`${info.model} 연결됨`+(info.count?` · 이번에 ${info.count}번, 약 $${info.spent.toFixed(3)}`:''):'지금은 정해 둔 규칙으로만 읽습니다.';open.textContent=on?'연결 끊기':'진짜 AI 연결';if(on)box.hidden=true}
 async function run(action,args){info=await CrewApi('/api/ai',action,args);show()}
 open.onclick=async()=>{if(info?.connected){try{await run('disconnect')}catch{}}else{box.hidden=!box.hidden;if(!box.hidden)key.focus()}};
 box.onsubmit=async e=>{e.preventDefault();const value=key.value;key.value='';connect.disabled=true;connect.textContent='키 확인 중';try{await run('connect',{key:value,remember:tick.checked});talk('연결했습니다. 이제 편하게 말해도 알아듣습니다.')}catch(x){talk(x.message,true)}connect.disabled=false;connect.textContent='연결'};
 run('status').catch(()=>{});return{on:()=>!!info?.connected,refresh:()=>run('status').catch(()=>{})};
};
// A sentence instead of switches.
const CrewWords=(host,{placeholder,samples,send})=>{
 const el=crewEl,form=el('form','crewTell'),input=el('input'),go=el('button'),reply=el('div','crewReply'),chips=el('div','crewChips');let busy=false;
 input.maxLength=350;input.required=true;input.placeholder=placeholder;input.setAttribute('aria-label',placeholder);go.setAttribute('aria-label','보내기');form.autocomplete='off';reply.hidden=true;reply.setAttribute('aria-live','polite');
 go.innerHTML='<svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linejoin="round" aria-hidden="true"><path d="M3.5 12 20.5 4l-3 16-5.6-5.3L3.5 12Zm8.4 2.7L20.5 4"/></svg>';
 for(const t of samples){const b=el('button','',t);b.type='button';b.onclick=()=>{input.value=t;input.focus()};chips.append(b)}
 form.append(input,go);host.append(form,chips,reply);
 function talk(asked,lines,bad=false){reply.hidden=false;reply.className='crewReply'+(bad?' bad':'');reply.replaceChildren(...(asked?[el('small','',asked)]:[]),...lines.map(t=>el('p','',t)))}
 const ai=CrewAi(host,(t,bad)=>talk('',[t],bad));
 form.onsubmit=async e=>{e.preventDefault();const text=input.value.trim();if(!text||busy)return;busy=true;go.disabled=true;talk(text,[ai.on()?'Claude가 읽고 있어요.':'읽고 있어요.']);
  try{talk(text,await send(text));input.value=''}catch(x){talk(text,[x.message],true)}busy=false;go.disabled=false;if(ai.on())ai.refresh()};
};
// The dark panel: eight numbered steps and the real network of the one that is thinking.
const CrewNet=(host,{pick})=>{
 const el=crewEl,head=el('div','row pair'),light=el('span'),grid=el('div','crewSteps'),canvas=el('canvas'),cap=el('p'),still=matchMedia('(prefers-reduced-motion: reduce)');let S=null,seat='chart',cell=null,frame=0,seen=true,born=0;
 head.append(el('h2','','사고 회로'),light);canvas.width=720;canvas.height=380;canvas.setAttribute('role','img');host.append(head,grid,canvas,cap);
 function take(d){S=d;if(grid.children.length)return mark();d.seats.forEach((s,i)=>{const b=el('button');b.type='button';b.dataset.k=s.key;b.append(el('em','',i+1),s.role);b.onclick=()=>pick(s.key);grid.append(b)});mark()}
 function mark(lit=''){for(const b of grid.children){const s=S.seats.find(x=>x.key===b.dataset.k);b.classList.toggle('on',b.dataset.k===lit);b.classList.toggle('off',!s.on||!s.fly);b.setAttribute('aria-pressed',String(b.dataset.k===seat))}light.textContent=lit?S.seats.findIndex(s=>s.key===lit)+1+'번 켜짐':'누르면 설정을 바꿀 수 있어요'}
 function draw(now=performance.now()){
  cancelAnimationFrame(frame);const s=S?.seats.find(x=>x.key===seat);if(!s)return;const box=canvas.getBoundingClientRect(),dpr=Math.min(2,devicePixelRatio||1),W=box.width,small=W<460,H=Math.max(230,s.inputs.length*(small?21:23)+26);
  canvas.style.height=H+'px';canvas.width=W*dpr;canvas.height=H*dpr;const c=canvas.getContext('2d');c.scale(dpr,dpr);c.clearRect(0,0,W,H);
  const n=s.inputs.length,x0=small?132:172,x1=W*(small?.66:.62),x2=W-(small?34:62),Y=(i,m)=>16+(H-32)*(i+.5)/m,v=t=>Math.max(-1,Math.min(1,t||0)),ink=t=>t>0?'#54f5d6':'#ff8f9e';
  c.font='600 '+(small?11:12.5)+'px -apple-system,"Apple SD Gothic Neo",sans-serif';c.textBaseline='middle';
  const X=cell?.x||[],hid=cell?.h||[],out=cell?.out||[],top=Math.max(.01,...out.map(Math.abs));
  // Only links this decision really used give light: the input was not zero and the hidden cell answered. The light runs from what was seen to the opinion.
  const glow=(ink,size)=>{c.shadowColor=ink;c.shadowBlur=cell?size*dpr:0},age=still.matches?1:Math.min(1,(now-born)/700),beat=still.matches?.5:(now/1500)%1,used=[];
  for(let i=0;i<n;i++)for(let j=0;j<8;j++){const p=Math.abs(v(X[i]))*Math.abs(v(hid[j])),live=cell&&p>.12,q=[[x0,Y(i,n)],[(x0+x1)/2,Y(i,n)],[(x0+x1)/2,Y(j,8)],[x1,Y(j,8)]];glow('#7fb0ff',live?7+p*9:0);c.strokeStyle=live?`rgba(165,200,255,${(.18+p*.7)*age})`:`rgba(150,185,255,${cell?.045:.07})`;c.lineWidth=.6+(live?p*2:0);c.beginPath();c.moveTo(...q[0]);c.bezierCurveTo(...q[1],...q[2],...q[3]);c.stroke();if(live)used.push([p,q])}
  for(let j=0;j<8;j++){const o=v((out[j]||0)/top),live=cell&&Math.abs(o)>.12;glow(ink(o),live?8+Math.abs(o)*12:0);c.strokeStyle=live?ink(o)+Math.round((60+Math.abs(o)*195)*age).toString(16).padStart(2,'0'):'rgba(150,185,255,.12)';c.lineWidth=.8+(live?Math.abs(o)*3:0);c.beginPath();c.moveTo(x1,Y(j,8));c.quadraticCurveTo((x1+x2)/2,Y(j,8),x2,H/2);c.stroke()}
  if(cell&&!still.matches){
   const B=(q,t)=>[0,1].map(k=>(1-t)**3*q[0][k]+3*(1-t)**2*t*q[1][k]+3*(1-t)*t*t*q[2][k]+t**3*q[3][k]);used.sort((a,b)=>b[0]-a[0]);
   if(beat<.55)for(const [p,q] of used.slice(0,14)){const [x,y]=B(q,beat/.55);glow('#ffffff',12);c.fillStyle=`rgba(235,243,255,${.35+p*.65})`;c.beginPath();c.arc(x,y,1.4+p*1.8,0,7);c.fill()}
   else for(let j=0;j<8;j++){const o=v((out[j]||0)/top);if(Math.abs(o)<=.12)continue;const t=(beat-.55)/.45,x=(1-t)**2*x1+(1-t)*t*(x1+x2)+t*t*x2,y=(1-t)**2*Y(j,8)+2*(1-t)*t*Y(j,8)+t*t*H/2;glow(ink(o),14);c.fillStyle=ink(o);c.beginPath();c.arc(x,y,1.8+Math.abs(o)*2,0,7);c.fill()}
  }
  c.shadowBlur=0;
  s.inputs.forEach((t,i)=>{const o=s.off.includes(i),q=v(X[i]);c.fillStyle=o?'#5a6a8d':'#c6d5f5';c.textAlign='right';c.fillText(t,x0-12,Y(i,n),x0-16);glow(ink(q),!o&&Math.abs(q)>.05?6+Math.abs(q)*12:0);c.fillStyle=cell&&!o&&Math.abs(q)>.05?ink(q):'#4d5f88';c.beginPath();c.arc(x0,Y(i,n),3+Math.abs(q)*3.4,0,7);c.fill();c.shadowBlur=0});
  for(let j=0;j<8;j++){const q=v(hid[j]);glow('#b8b0ff',Math.abs(q)>.15?6+Math.abs(q)*14:0);c.fillStyle=cell?`rgba(175,166,255,${.25+Math.abs(q)*.75})`:'#3b4a72';c.beginPath();c.arc(x1,Y(j,8),5+Math.abs(q)*4,0,7);c.fill()}
  const vote=cell?.vote;glow(vote==null?'#000':ink(vote),vote==null?0:16+10*Math.sin(beat*Math.PI));c.fillStyle=vote==null?'#4d5f88':ink(vote);c.beginPath();c.arc(x2,H/2,small?12:15,0,7);c.fill();c.shadowBlur=0;c.fillStyle='#0d192e';c.textAlign='center';c.fillText(vote==null?'':vote>.15?'찬성':vote<-.15?'반대':'중립',x2,H/2+.5);
  canvas.setAttribute('aria-label',s.role+' 신경망. '+(vote==null?'쉬는 중':'의견 '+vote.toFixed(2)));canvas.dataset.live=String(!!cell);
  if(cell&&!still.matches&&seen&&!document.hidden)frame=requestAnimationFrame(draw);
 }
 new ResizeObserver(()=>draw()).observe(host);new IntersectionObserver(([x])=>{seen=x.isIntersecting;if(seen)draw()}).observe(canvas);document.addEventListener('visibilitychange',()=>draw());
 return{take,draw,mark,seat:()=>seat,show(k,data,text=''){if(data&&!data.vote&&!data.x.some(Boolean))data=null;if(seat!==k||cell!==data)born=performance.now();seat=k;cell=data||null;cap.textContent=text;mark(data?k:'');draw()}};
};
// The room on the real-money page. `make` builds the room: the 3D office there, the flat camera where 3D cannot start.
const Crew=(host,make=FlyRoom)=>{
 const el=crewEl,left=el('div','crewLeft'),right=el('div','crewRight'),cam=el('div','camera'),dark=el('div','network crewNet'),set=el('div','crewPanel'),tell=el('div','crewPanel'),pair=el('div','crewPairs'),think=el('button','action secondary','지금 시세로 연습 판단 보기');
 cam.setAttribute('aria-label','실전 매매 팀의 작업실');think.type='button';left.append(think,dark);right.append(tell,set,pair);host.append(cam,left,right);
 let S=null,room=null,flies=[],show=[],n=0,step=0,timer=null,held=false;
 const WORD=v=>v>.45?'강하게 찬성이에요':v>.15?'찬성이에요':v<-.45?'강하게 반대예요':v<-.15?'반대예요':'어느 쪽도 아니에요';
 const net=CrewNet(dark,{pick:k=>{held=true;clearTimeout(timer);const r=show[n];room.light?.(r||null,k);net.show(k,r?.cells[k],r?.cells[k]?`${crewJosa(r.name,'을','를')} 볼 때의 실제 계산입니다.`:'이 자리의 신경망입니다. 판단할 때 켜집니다.');settings.open(k);if(innerWidth<900)set.scrollIntoView({block:'nearest',behavior:'smooth'})}});
 const settings=CrewSettings(set,{changed:()=>{}});
 CrewWords(tell,{placeholder:'AI에게 명령',samples:['추세를 더 크게 듣고 급락 감시는 꺼 줘','떨어질 때 겁내지 않는 팀으로 바꿔 줘'],send:async text=>{const d=await CrewApi('/api/team','say',{text,config:settings.draft()});settings.put(d.config);if(!settings.key())settings.open('chart');return[...d.say,'아직 저장하지 않았습니다. 위에서 확인하고 ‘이 설정 쓰기’를 누르세요.']}});
 function reason(k,c){const s=S.seats.find(x=>x.key===k);let i=-1,b=.12;c.x.forEach((v,j)=>{if(Math.abs(v)>b){b=Math.abs(v);i=j}});return i<0?'눈에 띄는 것이 없어요':`‘${s.inputs[i]}’ ${c.x[i]>0?'높음':'낮음'}`}
 const stop=()=>{clearTimeout(timer);timer=null};
 // One decision as it was really made: every seat gives its opinion and why, then the last one adds them up.
 function play(){
  stop();if(!show.length||held||!room.live())return;
  const r=show[n%show.length],order=S.seats.map(s=>s.key).filter(k=>k!=='judge'&&r.cells[k]),k=order[step],i=S.seats.findIndex(s=>s.key===k);let ms=1700;
  room.title(`${r.name} · ${r.own?'계속 들고 갈까':'살까 말까'}`);room.hush();
  if(!step)flies.forEach(f=>{room.rest(f);room.mood(f,'대기')});
  room.light?.(r,k||'judge');
  if(k){const f=flies[i],c=r.cells[k];if(step){const p=flies[S.seats.findIndex(s=>s.key===order[step-1])];room.mood(p,'말했어요','done')}room.mood(f,'계산 중','work');room.speak(f,`${WORD(c.vote)}. ${k==='filings'&&!c.x.some(Boolean)?'볼 공시가 없어요':reason(k,c)}`);room.look(f);net.show(k,c,`${r.name} · ${f.name}의 의견 ${c.vote.toFixed(2)}`);step++}
  else{const last=flies.length-1,f=flies[last],p=Math.round(r.p*100);flies.forEach((x,j)=>{if(j<last&&r.cells[S.seats[j].key]){room.send(x,room.spot(j));room.mood(x,'말했어요','done')}});room.mood(f,'결정','work');room.look(f);
   room.speak(f,`모아 보니 ${p}점. ${r.act==='BUY'?'삽니다':r.act==='SELL'?'팝니다':r.own?p>45?'계속 들고 갑니다':'팔 때가 됐어요':p>55?'살 만해요':'사지 않습니다'}`);net.show('judge',r.cells.judge,r.cells.judge?'다른 자리들의 의견을 모으는 신경망입니다.':'매매 판단 자리가 꺼져 있어 의견의 평균으로 정합니다.');step=0;n=(n+1)%show.length;ms=4200}
  timer=setTimeout(play,ms);
 }
 function pairs(){
  const y=S.synergy;pair.replaceChildren(el('h3','','초파리들의 시너지'));if(!y){pair.append(el('p','sub','자리가 다 차면 누구와 누가 함께일 때 더 버는지 계산합니다.'));return}
  const names=S.subjects,keys=Object.keys(names),best=[...y.pairs].sort((a,b)=>b[2]-a[2]),top=Math.max(.001,...y.pairs.map(p=>Math.abs(p[2]))),box=el('div','heat');
  if(!y.pairs.length){const s=Object.entries(y.share).sort((a,b)=>b[1]-a[1]);pair.append(el('p','',s.length?`지난 시세에서 ${crewJosa(names[s[0][0]],'이','가')} 가장 많이 보태고(${crewPct(s[0][1])}), ${crewJosa(names[s.at(-1)[0]],'이','가')} 가장 적게 보탰습니다(${crewPct(s.at(-1)[1])}).`:''));return}
  for(const a of keys)for(const b of keys){const p=y.pairs.find(q=>q[0]===a&&q[1]===b||q[0]===b&&q[1]===a),d=el('i');if(p){const s=Math.round(Math.abs(p[2])/top*4);d.className=(p[2]>0?'up':'down')+s;d.title=`${names[a]} + ${names[b]} ${crewPct(p[2])}`}else d.className='self';box.append(d)}
  const text=el('div');if(best.length){const [u,w]=[best[0],best.at(-1)];text.append(el('p','',`${crewJosa(names[u[0]],'과','와')} ${crewJosa(names[u[1]],'이','가')} 함께일 때 가장 좋았습니다(${crewPct(u[2])}).`),el('p','',`${crewJosa(names[w[0]],'과','와')} ${crewJosa(names[w[1]],'은','는')} 서로 깎았습니다(${crewPct(w[2])}).`))}
  text.append(el('p','sub',`${y.start.slice(2,7).replace('-','.')}~${y.end.slice(2,7).replace('-','.')} 지난 시세로 256가지 조합을 모두 견준 것입니다. 팀 전체 ${crewPct(y.total)}.`));const row=el('div','crewHeat');row.append(box,text);pair.append(row);
 }
 function take(d){
  const first=!S;S=d;
  if(first){room=make(cam,d.seats,{bench:'신경망 계산석'});flies=d.seats.map((s,i)=>{const f=room.add(s.desk,s.role,i,i);room.rest(f);return f});room.onpick=f=>{if(!f){held=false;play();return}const k=S.seats[f.seat].key,r=show[n];held=true;stop();room.hush();room.light?.(r||null,k);room.info.replaceChildren(el('b','',`${f.name} · ${S.seats[f.seat].role}`));for(const x of show.filter(x=>x.cells[k]).slice(0,4))room.info.append(el('p','',`${x.name}: ${WORD(x.cells[k].vote)}. ${reason(k,x.cells[k])}`));if(!show.length)room.info.append(el('p','','아직 판단한 기록이 없습니다.'));net.show(k,r?.cells[k]);settings.open(k)};room.onview=on=>on?play():stop()}
  d.seats.forEach((s,i)=>{room.label(flies[i],s.fly?.name||'빈자리',s.role);flies[i].n.classList.toggle('empty',!s.fly);flies[i].n.classList.toggle('temp',!!s.fly&&s.fly.passes<3)});
  room.take?.(d);net.take(d);settings.take(d);pairs();
  const real=d.thoughts.filter(t=>t.real),list=(real.length?real:d.thoughts).slice(0,8),key=list.map(t=>t.at+t.key).join();
  if(key!==take.key){take.key=key;show=list;n=step=0;room.stamp(!list.length?'판단 기록 없음':real.length?'실제 판단 다시 보기 '+list[0].at.slice(5,16).replace('T',' '):'연습 판단 '+list[0].at.slice(11,16)+' · 주문 없음');if(!list.length){room.title('판단을 기다리는 중');room.light?.(null,'');net.show('chart',null,'판단할 때 신경망이 켜집니다.')}else if(room.calm()){room.light?.(list[0],'all');flies.forEach((f,i)=>{const c=list[0].cells[S.seats[i].key];if(c)room.mood(f,WORD(c.vote).replace('이에요','').replace('예요',''),'done')});net.show('judge',list[0].cells.judge)}else play()}
  think.disabled=!d.seats.some(s=>s.fly);
 }
 think.onclick=async()=>{think.disabled=true;think.textContent='초파리들이 보고 있습니다';held=false;try{take(await CrewApi('/api/team','think'))}catch(e){room.title(e.message)}think.textContent='지금 시세로 연습 판단 보기';think.disabled=false};
 const poll=async()=>{if(!document.hidden)try{take(await CrewApi('/api/team','status',{after:S?S.seq:0}))}catch{}setTimeout(poll,S?.busy?1500:6000)};poll();
};
