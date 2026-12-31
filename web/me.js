'use strict';
(()=>{
 const $=id=>document.getElementById(id),put=(id,text)=>$(id).textContent=text;
 const el=(tag,text='')=>{const n=document.createElement(tag);n.textContent=text;return n};
 const day=t=>+t.slice(0,4)+'년 '+ +t.slice(5,7)+'월 '+ +t.slice(8,10)+'일',won=n=>n.toLocaleString('ko-KR')+'원';
 let token,busy=false,draw;
 async function call(action,extra={}){
   const options={cache:'no-store',credentials:'same-origin',redirect:'error',mode:'same-origin'};
   if(!token)token=(await(await fetch('/api/config',options)).json()).token;
   const r=await fetch('/api/member',{...options,method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':token},body:JSON.stringify({...extra,action})});
   const d=await r.json();
   if(r.status===403)token=null;
   if(!r.ok)throw Error(d.error||'다시 확인하세요.');
   if(!d.member){location.replace('/join');return new Promise(()=>{})}
   return d;
 }
 function say(text,good=false){$('error').hidden=!text;put('error',text);$('error').classList.toggle('good',good);if(text)$('error').scrollIntoView({block:'nearest'})}
 function show({member,saved}){
   document.querySelector('main').hidden=false;
   (draw||(draw=Seal.mount($('seal'))))(member.name);
   put('name',member.name);put('since',day(member.created)+'에 가입');
   document.querySelector('.hiddenName').value=member.name;
   const a=saved.account,w=saved.week,rows=[
     ['모의 계좌',a?a.name+', 넣은 돈 '+won(a.put):'아직 만들지 않았습니다',a?'/account':'/account',a?'통장 보기':'만들기'],
     ['7일 모의투자',w?day(w.opened)+(w.finished?'에 시작해 끝났습니다':'에 시작, '+day(w.ends)+'에 끝'):'아직 시작하지 않았습니다','/week','보기'],
     ['투자 두뇌',saved.brains?saved.brains+'개':'아직 없습니다','/#auto','보기'],
     ['관심 종목',saved.stocks?saved.stocks+'곳':'아직 없습니다','/#home','보기'],
     ['토스증권',saved.connected?'연결됨':'연결 안 됨. 키는 저장하지 않습니다','/connect',saved.connected?'관리':'연결']];
   $('saved').replaceChildren(...rows.map(([k,v,href,label])=>{const d=el('div'),dd=el('dd',v),l=el('a',label);l.href=href;l.setAttribute('aria-label',k+' '+label);d.append(el('dt',k),dd,l);return d}));
   $('kept').hidden=!member.old;$('remove').hidden=member.old;
 }
 function form(id,run){
   $(id).onsubmit=async e=>{
     e.preventDefault();if(busy)return;busy=true;const b=$(id).querySelector('button');b.disabled=true;say('');
     try{await run()}catch(err){say(err instanceof TypeError||err instanceof SyntaxError?'앱이 꺼져 있습니다. 브레인 트레이딩을 다시 연 뒤 눌러 주세요.':err.message)}
     finally{busy=false;b.disabled=false}
   };
 }
 form('change',async()=>{await call('change',{old:$('old').value,password:$('new').value});$('change').reset();say('비밀번호를 바꿨습니다.',true)});
 form('recode',async()=>{
   const d=await call('recode',{password:$('now').value});$('recode').reset();
   $('slipCode').replaceChildren(...d.code.split('-').map(x=>el('span',x)));$('slipCode').hidden=false;
   say('새 복구 코드가 나왔습니다. 이 화면을 닫으면 다시 볼 수 없으니 적어 두세요.',true);
 });
 const sec=async body=>{
   const options={cache:'no-store',credentials:'same-origin',redirect:'error',mode:'same-origin'};
   if(!token)token=(await(await fetch('/api/config',options)).json()).token;
   const r=await fetch('/api/sec',{...options,method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':token},body:JSON.stringify(body)}),d=await r.json();
   if(!r.ok)throw Error(d.error||'다시 확인하세요.');return d;
 };
 form('sec',async()=>{const d=await sec({action:'set',mail:$('mail').value});say(d.mail?'저장했습니다. 다음 점검부터 SEC 신고서를 받습니다.':'이메일을 지웠습니다. SEC에 보내지 않습니다.',true)});
 form('remove',()=>call('remove',{password:$('last').value,confirm:'회원 탈퇴'}));
 $('logout').onclick=()=>call('logout').catch(()=>say('로그아웃하지 못했습니다. 앱이 켜져 있는지 확인하세요.'));
 call('status').then(d=>{show(d);return sec({action:'status'})}).then(d=>{$('mail').value=d.mail}).catch(()=>{document.querySelector('main').hidden=false;say('앱에 연결하지 못했습니다. 브레인 트레이딩을 다시 열어 주세요.')});
})();
