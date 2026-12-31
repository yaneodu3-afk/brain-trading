'use strict';
// The school: one applicant every five minutes, from the front desk to a seat. Every step shown is one the worker really reported.
(()=>{
 const host=document.getElementById('school');if(!host)return;
 const el=crewEl,STOPS=[['지원 접수','빈자리와 임시 자리부터'],['교육장','교과서 규칙 · 6~7주 과정처럼'],['모의 거래실','다른 자산과 날짜로 연습'],['순환 근무','8할 연습, 2할 근무'],['1차 시험','처음 보는 기간'],['2차 시험','또 다른 기간'],['3차 시험','또 다른 기간'],['대결장','앉아 있는 초파리와']];
 const AT={apply:0,mentor:1,class:1,practice:2,rotate:3,duel:7};
 const head=el('div','pair'),state=el('span','pill'),cam=el('div','camera'),grid=el('div','schoolGrid'),side=el('div'),facts=el('p','sub'),toggle=el('label','switchLine'),on=el('input'),words=el('span'),seats=el('div','schoolSeats'),how=el('details');
 head.append(el('h2','','초파리 육성 센터'),state);cam.setAttribute('aria-label','지원한 초파리가 교육받고 시험 보는 모습');
 on.type='checkbox';words.append(el('b','','5분마다 새 초파리 뽑기'),el('small','','앱이 켜져 있는 동안 계속합니다. 배터리로 쓸 때 30% 아래면 쉽니다. 실제 주문은 하지 않습니다.'));toggle.append(on,words);
 how.append(el('summary','','어떻게 뽑고 기르나요?'));
 for(const t of ['교육과 모의 거래, 멘토: JP모건의 마켓 신입 과정은 6~7주 교육으로 시작하고, 여름 과정에는 멘토와 모의 거래가 있습니다. 여기서는 교과서 규칙을 배우고, 지금 앉은 초파리가 멘토가 되어 자기 신경망을 물려줍니다.',
  '순환 근무: 포인트72 아카데미는 10개월 가운데 8개월을 교육하고 2개월은 두 투자팀을 돕니다. 여기서도 연습의 마지막 2할은 코인, 채권, 주식 자리를 돌며 한 종류만 다룹니다.',
  '시험 세 번: 매번 연습에 쓰지 않은 다른 기간입니다. 자리가 비었을 때보다 팀이 더 벌고, 그냥 보유보다 낫고, 거래를 5번 이상 바꾸고, 우연일 가능성이 10% 이하여야 합니다. 셋 다 우연히 통과할 가능성은 1,000마리에 한 마리쯤입니다.',
  '대결: 세 번 통과하면 가장 최근 기간에 앉아 있는 초파리와 수익률을 겨룹니다. 이긴 쪽이 앉습니다.',
  '손실 관리: 앉은 뒤 팀이 고점에서 5% 잃으면 가장 크게 깎은 초파리의 목소리를 절반으로 줄이고, 7.5%면 자리에서 내립니다. 밀레니엄의 방식으로 언론에 보도된 숫자입니다.',
  '같은 지난 시세로 계속 시험하면 운 좋은 초파리가 섞입니다. 그래서 자리에 앉았다고 앞으로도 번다는 뜻은 아닙니다.'])how.append(el('p','',t));
 const src=el('p');for(const [t,u] of [['JP모건','https://www.jpmorganchase.com/careers/explore-opportunities/programs/markets-fulltime-analyst'],['포인트72','https://point72.com/point72-academy/'],['손실 한도 보도','https://www.efinancialcareers.com/news/millennium-hedge-fund-jobs']]){const a=el('a','',t+' ↗');a.href=u;a.target='_blank';a.rel='noopener noreferrer';src.append(a,' ')}how.append(src);
 side.append(toggle,seats,facts);const better=el('div','schoolSelf');grid.append(cam,side);host.append(head,grid,better,how);
 const room=FlyRoom(cam,STOPS.map(([sign,under])=>({sign,under})),{bench:'다음 시험을 기다리는 자리'});
 let S=null,me=null,lined=[],after=0,log=[],timer=null,show=[],n=0,turned=false;
 const color=k=>S.seats.findIndex(s=>s.key===k),role=k=>S.seats[color(k)]?.role||'';
 function applicant(name,seat){if(me&&me.name===name)return me;if(me)room.remove(me);me=room.add(name,role(seat)+' 지원',Math.max(0,color(seat)));const [x,y]=room.home(0);room.send(me,[x,y+11]);return me}
 const goto=(f,i)=>{const [x,y]=room.home(i);room.send(f,[x,y+11]);room.desks.forEach((d,j)=>d.classList.toggle('on',j===i))};
 const luck=c=>`우연일 가능성 ${Math.round(c.luck*100)}%`;
 function tell(e){
  // One reported step. Numbers are the worker's own.
  const f=applicant(e.name,e.seat);let i=AT[e.event||e.kind],text='',word='',mood='work';
  switch(e.event||e.kind){
   case 'apply':text=`${role(e.seat)} 자리에 지원했어요.`;word='지원';break;
   case 'mentor':text='앉아 있는 선배에게 신경망을 물려받았어요.';word='멘토';break;
   case 'class':text='이동평균, RSI 같은 교과서 규칙을 배웠어요.';word='교육 중';break;
   case 'practice':text=`${e.gen}번째 연습. 지금까지 ${e.tested.toLocaleString()}마리가 겨뤘어요.`;word='연습 중';break;
   case 'rotate':text=`${e.desk} 자리에서 근무하고 있어요.`;word='근무 중';break;
   case 'exam':{const c=e.card;i=3+(c?.number||1);if(!c){text='시험을 보고 있어요.';word='시험 중';break}text=c.passed?`${c.number}차 통과! 빈자리일 때보다 ${crewPct(c.gain-c.empty)}, ${luck(c)}.`:`${c.number}차에서 떨어졌어요. ${c.rules.filter(r=>!r[1]).map(r=>r[0])[0]} 기준에 못 미쳤어요.`;word=c.passed?'통과':'탈락';mood='done';break}
   case 'duel':text=e.card.old==null?'빈자리라 바로 앉아요.':`${crewJosa(e.rival,'과','와')} 겨뤄 ${crewPct(e.card.new)} 대 ${crewPct(e.card.old)}로 ${e.card.won?'이겼어요':'졌어요'}.`;word=e.card.won?'승리':'패배';mood='done';break;
   case 'seat':i=7;text=e.temp?`${role(e.seat)} 자리에 임시로 앉아요.`:`${role(e.seat)} 자리의 주인이 됐어요!`;word=e.temp?'임시':'착석';mood='done';break;
   case 'cut':i=0;text='팀이 고점에서 5% 넘게 잃어 목소리가 절반이 됐어요.';word='감봉';break;
   case 'out':i=0;text='팀이 고점에서 7.5% 넘게 잃어 자리에서 내려왔어요.';word='퇴장';break;
   case 'fired':i=0;text=e.card.by==='hand'?'실전 매매 화면에서 내보내 자리를 떠났어요.':'성과 점검 기준에 못 미쳐 자리에서 내려왔어요.';word='퇴장';break;
   default:return false}
  goto(f,i);room.mood(f,word,mood);room.hush();room.speak(f,text);room.look(f);room.title(`${e.name} · ${STOPS[i][0]}`);return true;
 }
 function replay(){
  clearTimeout(timer);if(!room.live()||S?.busy||!show.length||room.picked())return;
  if(n>=show.length){n=0;room.hush();room.title(S.on?`다음 시험까지 ${Math.ceil(S.wait/60)}분`:'쉬는 중');timer=setTimeout(replay,3000);return}
  const ok=tell(show[n++]);timer=setTimeout(replay,ok?2900:60);
 }
 function line(){
  // Applicants with one or two passes wait on the bench for their next examination.
  const want=S.seats.flatMap(s=>s.waiting.map(w=>({...w,seat:s.key}))).slice(0,8),key=want.map(w=>w.name+w.passes).join();
  if(line.key===key)return;line.key=key;lined.forEach(f=>room.remove(f));
  lined=want.map((w,i)=>{const f=room.add(w.name,'',color(w.seat));room.send(f,room.spot(i));room.mood(f,w.passes+'번 통과','done');f.info=w;return f});
 }
 room.onpick=f=>{if(!f)return replay();const s=S.seats.find(x=>x.waiting.some(w=>w.name===f.name)||x.fly?.name===f.name);room.info.replaceChildren(el('b','',f.name),el('p','',f.info?`${role(f.info.seat)} 지원 · 시험 ${f.info.passes}번 통과`:s?`${s.role} 자리`:'이번에 지원한 초파리입니다.'))};
 room.onview=on=>on?replay():clearTimeout(timer);
 function board(){
  seats.replaceChildren(...S.seats.map((s,i)=>{const d=el('div','seat c'+i%8),f=s.fly,dots=el('span','dots');for(let k=0;k<3;k++)dots.append(el('i',f&&f.passes>k?'on':''));
   const t=el('div');t.append(el('b','',s.role),el('small','',f?`${f.name} · ${f.passes>=3?'정식':'임시'}${s.cut<1?' · 목소리 절반':''}`:'빈자리'));d.append(t,dots);
   dots.setAttribute('role','img');dots.setAttribute('aria-label',`시험 ${f?.passes||0}번 통과`);if(s.waiting.length)d.append(el('em','',`도전자 ${s.waiting.length}`));return d}));
 }
 // What the office changed about itself, and why. Numbers come from pretend trading on closes that arrived after the flies were chosen.
 function self(e){
  if(!e)return;better.replaceChildren(el('h3','','스스로 고치기'),el('p','sub',`시험지 네 장이 저마다 팀을 꾸려 새 시세로 모의 매매를 합니다. 가장 앞선 시험지의 팀이 본팀입니다. 본팀이 최고점을 새로 쓰면 꼴찌 시험지를 버리고, 고점에서 30% 내려오면 초파리, 시험지, 학습 방식을 모두 바꿉니다.`));
  const line=(a,b,c)=>{const d=el('div','line'),l=el('span','',a);l.append(el('small','',b));d.append(l,el('b',c>0?'positive':c<0?'negative':'',c==null?'기다리는 중':crewPct(c)));return d};
  better.append(line('본팀 모의 계좌',e.closes?`새 종가 ${e.closes}번 · 고점에서 ${crewPct(e.fall)} · 학습 방식 ${e.program}`:`새 종가를 기다리는 중 · 학습 방식 ${e.program}`,e.closes?e.gain:null),...e.papers.map(p=>line(`${p.lead?'지금 쓰는 시험지':'겨루는 시험지'} · ${p.gen}대째`,p.text,p.closes?p.gain:null)),...e.log.slice(-4).reverse().map(l=>el('p','sub',`${l.day} ${l.text}`)));
 }
 function take(d){
  S=d;const fresh=d.journal;log=[...log,...fresh].slice(-160);after=d.seq;on.checked=d.on;
  state.className='pill'+(d.on?' on':'');state.textContent=d.busy?'육성 중':d.on?`다음 시험까지 ${Math.floor(d.wait/60)}분 ${d.wait%60}초`:'쉬는 중';
  const p=d.passes;facts.textContent=d.applicants?`지금까지 ${d.applicants.toLocaleString()}마리가 지원해 1차 ${p[0]}, 2차 ${p[1]}, 3차 ${p[2]}마리가 통과했습니다. 실력이 없어도 세 번 다 통과했을 수는 약 ${d.byluck}마리입니다. 자리 대결은 도전자가 ${d.duels[0]}번 이기고 ${d.duels[1]}번 졌습니다.`:'아직 지원한 초파리가 없습니다. 켜면 15분쯤 안에 열여섯 자리가 임시로 찹니다.';
  if(d.issue)facts.textContent+=' '+d.issue;
  self(d.evo);
  board();line();
  const x=d.step;
  if(d.busy){turned=false;clearTimeout(timer);room.stamp('실시간',true);
   if(x.event==='forecast'){room.title('예측 모델 준비');room.hush();state.textContent=`예측 모델 준비 ${Math.round(100*x.done/x.total)}%`}
   else if(x.event==='prices'||!x.event)room.title('시세 받는 중');
   else if(x.event==='synergy'){room.hush();room.title('초파리들의 시너지 계산')}
   else if(x.name){const last=x.event==='exam'||x.event==='duel'?[...log].reverse().find(e=>e.kind===x.event&&e.fly===x.fly):null;tell(last||x)}
  }else if(!turned){turned=true;const from=log.findLastIndex(e=>e.kind==='apply');show=from<0?[]:log.slice(from);n=0;room.stamp(show.length?'지난 차례 다시 보기 '+show[0].at.slice(11,16):'기록 대기');if(!show.length)room.title('첫 지원자를 기다리는 중');else if(room.calm())tell(show.at(-1));else replay()}
 }
 on.onchange=async()=>{const v=on.checked;try{take(await CrewApi('/api/team','on',{on:v}));clearTimeout(next);next=setTimeout(poll,700)}catch(e){on.checked=!v;facts.textContent=e.message}};
 let next;const poll=async()=>{let ms=5000;clearTimeout(next);if(!document.hidden)try{take(await CrewApi('/api/team','status',{after}));ms=S.busy||S.on&&S.wait<8?1200:5000}catch{}next=setTimeout(poll,ms)};poll();
})();
