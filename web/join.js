'use strict';
(()=>{
 const $=id=>document.getElementById(id),put=(id,text)=>$(id).textContent=text;
 const TEXT={
   join:['회원가입','아이디가 곧 내 도장입니다. 내가 만든 모의 계좌와 투자 두뇌는 이 도장으로만 열립니다.','도장 새기고 가입하기','비밀번호','new-password'],
   login:['로그인','내 도장으로 내 기록을 엽니다.','로그인','비밀번호','current-password'],
   recover:['비밀번호 다시 정하기','가입할 때 적어 둔 복구 코드를 넣으세요. 새 비밀번호와 함께 복구 코드도 새로 나옵니다.','새 비밀번호로 바꾸기','새 비밀번호','new-password']};
 const wanted=new URLSearchParams(location.search).get('next')||'',next=/^\/[a-z]+$/.test(wanted)&&wanted!=='/join'?wanted:'';
 let token,mode='join',busy=false,draw;
 const [gate,handed]=document.querySelectorAll('main');
 async function call(action,extra={}){
   const options={cache:'no-store',credentials:'same-origin',redirect:'error',mode:'same-origin'};
   if(!token)token=(await(await fetch('/api/config',options)).json()).token;
   const r=await fetch('/api/member',{...options,method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':token},body:JSON.stringify({...extra,action})});
   const d=await r.json();
   if(r.status===403)token=null;
   if(!r.ok)throw Error(d.error||'다시 확인하세요.');
   return d;
 }
 const problem=text=>{$('error').hidden=!text;put('error',text||'')};
 const go=()=>location.replace(next||'/');
 function show(to){
   mode=to;const [title,lead,button,label,fill]=TEXT[mode];
   put('title',title);put('lead',lead);put('go',button);put('passwordLabel',label);problem('');
   $('password').autocomplete=fill;$('password').minLength=mode==='login'?1:8;$('code').required=mode==='recover';
   for(const n of document.querySelectorAll('[data-in]'))n.hidden=!n.dataset.in.split(' ').includes(mode);
   for(const n of document.querySelectorAll('[data-to]'))n.hidden=n.dataset.to===mode||(mode==='join'&&n.dataset.to==='recover');
 }
 function hand(d){
   const has=d.saved.account;
   $('slipCode').replaceChildren(...d.code.split('-').map(x=>{const s=document.createElement('span');s.textContent=x;return s}));
   $('copy').onclick=async()=>{try{await navigator.clipboard.writeText(d.code);put('copy','복사했습니다')}catch{put('copy','직접 적어 주세요')}};
   $('file').href='data:text/plain;charset=utf-8,'+encodeURIComponent('Brain trading 복구 코드\n아이디: '+d.member.name+'\n복구 코드: '+d.code+'\n\n비밀번호를 잊었을 때 로그인 화면의 ‘비밀번호를 잊었어요’에서 씁니다.\n한 번 쓰면 새 코드로 바뀝니다.\n');
   const to=next||(has?'/':'/account');
   put('start',to==='/account'&&!has?'내 모의 계좌 만들기':'시작하기');
   $('kept').onchange=()=>{const ok=$('kept').checked;$('start').setAttribute('aria-disabled',!ok);if(ok)$('start').href=to;else $('start').removeAttribute('href')};
   gate.hidden=true;handed.hidden=false;scrollTo(0,0);
 }
 $('form').onsubmit=async e=>{
   e.preventDefault();if(busy)return;
   busy=true;$('go').disabled=true;problem('');put('go',mode==='join'?'내 기록장을 만드는 중입니다':'확인하는 중입니다');
   try{
     const body={name:$('name').value.trim(),password:$('password').value};
     if(mode==='recover')body.code=$('code').value;
     const d=await call(mode,body);
     $('password').value='';$('code').value='';
     if(!d.code)return go();
     $('seal').classList.add('press');await new Promise(r=>setTimeout(r,matchMedia('(prefers-reduced-motion: reduce)').matches?0:620));
     hand(d);
   }catch(err){problem(err instanceof TypeError||err instanceof SyntaxError?'앱이 꺼져 있습니다. 브레인 트레이딩을 다시 연 뒤 눌러 주세요.':err.message)}
   finally{busy=false;$('go').disabled=false;put('go',TEXT[mode][2])}
 };
 $('name').oninput=()=>draw([...$('name').value.replace(/\s/g,'')].slice(0,16).join(''));
 $('peek').onclick=()=>{const on=$('password').type==='password';$('password').type=on?'text':'password';$('peek').setAttribute('aria-pressed',on);put('peek',on?'가리기':'보기')};
 for(const b of document.querySelectorAll('[data-to]'))b.onclick=()=>{show(b.dataset.to);$('name').focus()};
 (async()=>{
   let d={count:0};
   try{d=await call('status');if(d.member)return go()}catch{problem('앱에 연결하지 못했습니다. 브레인 트레이딩을 다시 열어 주세요.')}
   gate.hidden=false;draw=Seal.mount($('seal'));draw('');
   const text=$('error').textContent;show(d.count?'login':'join');problem(text);$('inherits').hidden=!d.inherits;$('name').focus();
   if($('name').value)$('name').oninput();
 })();
})();
