'use strict';
// A camera on a room with eight desks and the flies in it. This part only knows how to place, move and quote. What happens comes from the scripts below.
const FlyRoom=(box,seats,{bench=''}={})=>{
 const el=(tag,cls='',text='')=>{const n=document.createElement(tag);n.className=cls;n.textContent=text;return n};
 const calm=matchMedia('(prefers-reduced-motion: reduce)');
 const BODY='<svg viewBox="-16 0 148 105" aria-hidden="true"><g class="wings"><g class="wing"><path d="M51 54C34-23-36 13 28 44Q41 51 51 54Z"/></g><g class="wing"><path d="M62 54C87-24 151 14 85 46Q69 52 62 54Z"/></g></g><g class="legs"><path d="M45 68Q21 67 20 84M70 69Q93 64 96 83M46 76Q28 82 31 91M69 76Q86 81 83 91M49 87 42 98M65 87 71 98M51 41Q46 22 39 21M63 41Q68 22 75 21"/></g><ellipse class="shell" cx="57" cy="74" rx="16" ry="20"/><rect class="shell" x="25" y="32" width="65" height="44" rx="22"/><g class="eyes"><ellipse cx="37" cy="52" rx="15" ry="19"/><ellipse cx="78" cy="52" rx="15" ry="19"/></g><g fill="white"><circle cx="32" cy="43" r="4.4"/><circle cx="73" cy="43" r="4.4"/></g><path class="smile" d="M53 63Q57 67 62 63"/></svg>';
 if(!box.querySelector('.room')){
  const lens=el('div','lens'),room=el('div','room'),wall=el('div','wall'),board=el('span','board'),hud=el('div','hud'),shots=el('span','shots');
  board.append(el('small','','지금 보는 것'),el('b','boardText','기다리는 중'));wall.append(board);room.append(wall);lens.append(room);
  if(bench){const b=el('div','bench');b.append(el('span','',bench));room.append(b)}
  for(const [k,t] of [['all','전체'],['follow','따라가기']]){const b=el('button','',t);b.type='button';b.dataset.shot=k;shots.append(b)}
  shots.setAttribute('role','group');shots.setAttribute('aria-label','카메라');hud.append(el('span','tape'),shots);const info=el('div','about');info.hidden=true;box.append(lens,hud,info);
 }
 const room=box.querySelector('.room'),board=box.querySelector('.boardText'),tape=box.querySelector('.tape'),info=box.querySelector('.about');
 const home=i=>[12.5+25*(i%4),i<4?32.5:66],spot=k=>[9+11.7*k,90];
 let follow=false,picked=null,focus=null,seen=true,onpick=()=>{},onview=()=>{};
 const desks=seats.map((s,i)=>{const d=el('div','desk');[d.style.left,d.style.top]=[home(i)[0]+'%',home(i)[1]+'%'];d.append(el('span','screen'));if(s.sign){const t=el('span','sign');t.append(el('b','',s.sign),el('i','',s.under||''));d.append(t)}room.append(d);return d});
 const cut=(t,n=52)=>{t=String(t||'').replace(/\s+/g,' ').trim();return t.length>n?t.slice(0,n-1)+'…':t};
 function place(f,[x,y]){
  f.n.style.left=x+'%';f.n.style.top=y+'%';f.n.style.zIndex=Math.round(y);
  // A bubble leans away from the near wall. While its fly is still flying across it keeps leaning the old way.
  const lean=()=>{f.n.classList.toggle('left',x<30);f.n.classList.toggle('right',x>70)};clearTimeout(f.lean);
  if(f.x==null||Math.abs(f.x-x)<20)lean();else f.lean=setTimeout(lean,700);f.x=x;
 }
 function add(name,role,color,seat=-1){
  const n=el('button','bug b'+color%8),tag=el('span','tag'),say=el('span','bubble');
  n.type='button';n.innerHTML=BODY;tag.append(el('b','',name),el('i','',role),el('em','','대기'));say.hidden=true;say.setAttribute('aria-hidden','true');n.append(tag,say);
  const f={n,tag,say,seat,desk:desks[seat],note:''};n.onclick=()=>pick(picked===f?null:f);room.append(n);label(f,name,role);return f;
 }
 function label(f,name,role=''){f.name=name;f.role=role;f.tag.children[0].textContent=name;f.tag.children[1].textContent=role;f.n.setAttribute('aria-label',name+(role?', '+role:'')+'. 누르면 가까이 봅니다.')}
 function mood(f,word,cls=''){f.tag.lastChild.textContent=word;f.n.dataset.mood=cls;f.desk?.classList.toggle('on',cls==='work')}
 function speak(f,text,cls='',above=null){f.say.replaceChildren(el('b','',f.name),cut(text,above?34:52));f.say.className='bubble '+cls;f.say.style.bottom=above?`calc(100% + ${above.say.offsetHeight-2}px)`:'';f.say.hidden=!text}
 function hush(){for(const n of room.querySelectorAll('.bubble'))n.hidden=true}
 function rest(f){place(f,home(f.seat));f.n.classList.remove('away')}
 function send(f,at){place(f,at);f.n.classList.add('away')}
 function view(){
  const f=picked||(follow?focus:null),w=room.clientWidth,h=room.clientHeight;
  if(!f){room.style.transform='';return}
  const k=1.55,x=parseFloat(f.n.style.left)/100*w,y=parseFloat(f.n.style.top)/100*h;
  room.style.transform=`translate(${Math.min(0,Math.max(w-w*k,w/2-x*k))}px,${Math.min(0,Math.max(h-h*k,h/2-y*k))}px) scale(${k})`;
 }
 function buttons(){for(const b of box.querySelectorAll('.shots button'))b.setAttribute('aria-pressed',String(!picked&&(b.dataset.shot==='follow')===follow))}
 function pick(f){picked=f;for(const n of room.querySelectorAll('.bug'))n.classList.toggle('chosen',n===f?.n);buttons();view();info.hidden=!f;onpick(f)}
 for(const b of box.querySelectorAll('.shots button'))b.onclick=()=>{follow=b.dataset.shot==='follow';pick(null)};
 new IntersectionObserver(([x])=>{if(x.isIntersecting===seen)return;seen=x.isIntersecting;onview(room.live())}).observe(box);
 document.addEventListener('visibilitychange',()=>onview(room.live()));
 new ResizeObserver(view).observe(box);
 room.live=()=>seen&&!document.hidden;buttons();
 return{
  el,cut,home,spot,add,label,mood,speak,hush,rest,send,place,pick,info,desks,calm:()=>calm.matches,
  remove(f){f.n.remove()},look(f){focus=f;view()},title(t){board.textContent=t},stamp(t,live=false){tape.textContent=t;tape.classList.toggle('live',live)},
  live:()=>room.live(),picked:()=>picked,set onpick(fn){onpick=fn},set onview(fn){onview=fn}
 };
};
// The observation room: who does what comes from the activity journal of the seven-day book. Only the seats are arranged for the screen.
const FlyOffice=(box,{events,open,calm})=>{
 const SEATS=[
  {role:'후보 선정',kinds:['screen','cycle'],go:'살펴볼 기업부터 추릴게요.'},{role:'거시경제',kinds:['macro'],go:'금리랑 물가부터 볼게요.'},
  {role:'공시·재무',kinds:['source'],go:'공시랑 재무제표 찾아볼게요.'},{role:'차트 지표',kinds:['metric','price'],go:'가격이랑 거래량 볼게요.'},
  {role:'뉴스 위험',kinds:['news'],go:'위험한 기사가 있는지 찾아볼게요.'},{role:'투자 원칙',kinds:['rules'],go:'원칙이랑 하나씩 맞춰 볼게요.'},
  {role:'논문·기술',kinds:['paper','skill'],go:'논문이랑 글을 찾아볼게요.'},{role:'매매 판단',kinds:['decision','order'],go:'다 모아서 제가 정할게요.'}];
 const NAMES=['루미','모카','피코','미로','코코','로이','노바','두리'],BRAIN=['neural','learn'];
 const room=FlyRoom(box,SEATS),{el,cut,mood,speak,hush,rest,send}=room;
 let names=NAMES.slice(),last=-1,timer=null,quiet=[],at=0,turn=null,stories='';
 const flies=SEATS.map((s,i)=>{const f=room.add(names[i],s.role,i,i);rest(f);return f});
 function words(e){
  const who=e.name&&!String(e.result).includes(e.name)?e.name+' · ':'';
  if(e.kind==='price'&&/일봉/.test(e.query))return (e.name||e.query.split(' · ')[0])+(e.state==='start'?' 종가 받는 중':' 종가는 저장해 둔 걸로 봤어요');
  if(e.state==='start')return e.query+' 찾는 중';
  if(e.kind==='decision'||e.kind==='order')return who+e.query.split(' · ')[0]+(e.result?' · '+e.result:'');
  if(/^[\d\s.,·%+-]*$/.test(e.result||''))return who+e.query.split(' · ')[0]+' '+(e.result||'확인');   // a bare number needs its name
  return who+e.result;
 }
 const seat=e=>SEATS.findIndex(s=>s.kinds.includes(e?.kind));
 // One record, one scene. When the work moves to another desk, the last fly carries its result over and the next one answers.
 function act(e,ms=2200){
  if(!e)return;
  const brain=BRAIN.includes(e.kind)&&e.fly,to=brain?Math.max(0,names.indexOf(e.fly)):seat(e);
  if(to<0)return;
  room.title([e.name,brain?'신경망 계산':SEATS[to].role].filter(Boolean).join(' · '));hush();
  const f=flies[to],from=flies[last];
  if(!brain)for(const x of flies)if(x.n.classList.contains('away'))rest(x);
  if(brain){
   send(f,room.spot(to));mood(f,'계산 중','work');speak(f,words(e));
   for(const x of flies)if(x!==f&&x.n.dataset.mood==='work')mood(x,'계산함','done');
  }else{
   for(const x of flies)if(x!==f&&x.n.dataset.mood==='work')mood(x,'넘겼어요','done');
   mood(f,e.state==='start'?'찾는 중':e.state==='wait'?'자료 대기':'작업 중','work');
   if(from&&from!==f&&ms>800&&!calm()){
    const [x,y]=room.home(to);send(from,[x+(x<50?12:-12),y+2]);speak(f,SEATS[to].go,'soft');speak(from,from.note||SEATS[last].role+' 끝났어요.','high',f);
    const mine=turn=Symbol();setTimeout(()=>{if(turn!==mine)return;hush();rest(from);speak(f,words(e))},ms*.62);
   }else{turn=null;speak(f,words(e))}
   if(e.state!=='start'){mood(f,e.state==='wait'?'자료 대기':'완료','done');f.desk.classList.add('on')}
  }
  f.note=e.state==='start'?'':words(e);last=to;room.look(f);if(room.picked())about(room.picked());
 }
 function about(f){
  if(!f)return;const s=SEATS[f.seat],list=events().filter(e=>e.result&&(s.kinds.includes(e.kind)||BRAIN.includes(e.kind)&&e.fly===f.name)).slice(-3).reverse();
  room.info.replaceChildren(el('b','',f.name+' · '+s.role));
  for(const e of list){const b=el('button'),t=el('time','',e.at.slice(11,16));b.type='button';b.append(t,cut([e.name,e.result].filter(Boolean).join(' · '),64));b.onclick=()=>open(e);room.info.append(b)}
  if(!list.length)room.info.append(el('p','','아직 남은 기록이 없습니다.'));
 }
 room.onpick=about;
 function stop(){clearTimeout(timer);timer=null}
 // Between checks the last one is shown again, a few records from every desk, and it says so.
 function digest(list){
  const out=[],count={};
  for(const e of list){
   if(e.stage||e.state==='start'||!e.result&&e.kind!=='price'||e.kind==='cycle'&&e.state!=='ok')continue;
   const key=e.kind==='neural'?e.kind+e.fly:e.kind;
   if((count[key]=(count[key]||0)+1)>(e.kind==='neural'||e.kind==='price'?1:2))continue;
   out.push(e);
  }
  return out;
 }
 function loop(){
  stop();if(!quiet.length||!room.live())return;
  if(at>=quiet.length){at=0;hush();turn=null;last=-1;for(const f of flies){rest(f);mood(f,'대기')}room.title('다음 점검 대기');room.look(null);timer=setTimeout(loop,2600);return}
  const e=quiet[at++],ms=BRAIN.includes(e.kind)?1250:seat(e)!==last&&last>=0?4600:2700;act(e,ms);timer=setTimeout(loop,ms);
 }
 room.onview=on=>{if(on&&quiet.length)loop();else stop()};
 room.stamp('연결 중');
 const once=(text,live)=>(e,ms)=>{stop();quiet=[];stories='';room.stamp(typeof text==='function'?text(e):text,live);act(e,ms)};
 return{
  digest,live:once('실시간',true),replay:once(e=>'다시 보기 '+(e?.at||'').slice(11,16),false),sample:once('연습 계산',false),
  cast(map){const list=Object.values(map||{}).slice(0,8);names=NAMES.map((n,i)=>list[i]||n);flies.forEach((f,i)=>room.label(f,names[i],SEATS[i].role))},
  idle(list){
   const show=digest(list),key=show.map(e=>e.id).join();if(key===stories&&quiet.length)return;
   stories=key;stop();quiet=show;at=0;
   if(!show.length){room.stamp('기록 대기');room.title('다음 점검 대기');return}
   room.stamp('지난 점검 다시 보기 '+show.at(-1).at.slice(11,16));
   if(calm()){quiet=[];for(const e of show){const i=seat(e);if(i>=0){flies[i].note=words(e);mood(flies[i],'완료','done')}}act({...show.at(-1)},0);return}
   loop();
  }
 };
};
