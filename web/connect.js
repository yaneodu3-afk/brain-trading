'use strict';
(() => {
 const $=id=>document.getElementById(id);
 const won=n=>Number(n).toLocaleString('ko-KR')+'원';
 let token='',ticket='',session='',waiting=false;
 function show(name){
   for(const k of ['auth','choose','linked'])$(k).hidden=k!==name;
   $('error').hidden=true;
   $('message').textContent='';
   $('keys').reset();
   $('permit').checked=false;
 }
 function clearTicket(){
   const old=ticket;ticket='';
   if(old&&token)send('forget',{ticket:old},true).catch(()=>{});
   $('accounts').replaceChildren()
 }
 async function send(action,params={},keepalive=false){
   const url=action==='legacy'?'/api/action':'/api/connection';
   const body=action==='legacy'?{mode:'toss',action:'reload'}:{action,...params};
   const response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':token},
     body:JSON.stringify(body),mode:'same-origin',credentials:'same-origin',redirect:'error',cache:'no-store',keepalive});
   const result=await response.json();
   if(!response.ok)throw Error(response.status===403?'앱을 새로고침한 뒤 다시 시도하세요.':result.error||'계좌 연결을 확인하세요.');
   return result
 }
 async function run(message,task){
   if(waiting)return;
   waiting=true;
   $('error').hidden=true;
   $('message').textContent=message;
   document.querySelectorAll('button,input').forEach(el=>el.disabled=true);
   try{await task()}
   catch(err){
     $('message').textContent='';
     $('error').textContent=err instanceof TypeError||err instanceof SyntaxError?'이 Mac의 Brain trading이 실행 중인지 확인한 후 새로고침하세요.':err.message;
     // Until the app is reopened its own answer cannot tell which half was wrong. This much is certain either way.
     if(/^인증에 실패/.test($('error').textContent))$('error').textContent='Client ID나 Client Secret이 다르거나 키가 꺼져 있습니다. 주소 문제는 아닙니다. 토스증권 웹의 설정 → Open API에서 복사 단추로 두 값을 다시 복사해 넣으세요. Secret을 잃어버렸다면 새로 발급받아야 합니다.';
     $('error').hidden=false;
     $('error').scrollIntoView({block:'nearest'})
   }finally{
     document.querySelectorAll('button,input').forEach(el=>el.disabled=false);
     waiting=false
   }
 }
 function budgetHint(){
   const v=Number($('budget').value);
   $('budgetInfo').textContent=Number.isSafeInteger(v)&&v>0?`매수 예산 ${won(v)} · 자동매매 시 종목당 최대 ${won(Math.floor(v/5))}`:'0보다 큰 원 단위 금액을 입력하세요.'
 }
 function render(state){
   session=state.session||'';
   show(state.connected?'linked':'auth');
   $('useSaved').hidden=state.connected||!state.configured;
   if(!state.connected)return;
   $('mask').textContent='토스증권 '+state.mask;
   $('lock').textContent=state.active?'자동매매 켜짐':state.paused?'주문 잠김':'주문 잠금 해제됨';
   $('won').textContent=state.cash.KRW==null?'조회 대기':won(state.cash.KRW);
   $('usd').textContent=state.cash.USD==null?'':'달러 $'+Number(state.cash.USD).toLocaleString('ko-KR',{maximumFractionDigits:2});
   $('ready').hidden=!session||!!state.cap||!state.paused;
   $('limits').hidden=!state.cap;
   $('remaining').textContent=state.cap?won(state.remaining)+' / '+won(state.cap):'';
   $('notice').textContent=state.paused?'주문이 잠겨 있습니다. 토스증권 장부에서 다시 해제할 수 있습니다.':'직접 매수는 종목 검색 후 Analyze에서 확인하세요. 자동매매는 대상 종목과 예산을 따로 승인한 뒤 시작합니다.';
   $('pause').hidden=!session||state.paused||state.active;
   $('refresh').hidden=$('disconnect').hidden=!session||state.active;
   if(state.active)$('message').textContent='현재 자동매매 중입니다. 자동 트레이딩 화면에서 중지할 수 있습니다.';
   else if(state.stale)$('message').textContent='계좌 동기화에 실패했습니다. 토스증권 장부에서 갱신하세요.';
   else if(!session)$('message').textContent='기존 로컬 설정으로 연결됐습니다. 토스증권 장부에서 관리하세요.';
   budgetHint()
 }
 $('keys').onsubmit=e=>{
   e.preventDefault();
   if(waiting||!token)return;
   const args={clientId:$('client').value.trim(),clientSecret:$('secret').value.trim()};
   $('keys').reset();$('client').dispatchEvent(new Event('input'));$('secret').dispatchEvent(new Event('input'));
   run('토스증권에서 본인 계좌를 확인하고 있습니다.',async()=>{
     const promise=send('discover',args);
     args.clientId=args.clientSecret='';
     const result=await promise;
     show('choose');ticket=result.ticket;
     $('accounts').replaceChildren();
     for(const account of result.accounts){
       const button=document.createElement('button');
       button.className='choice';button.type='button';
       const name=document.createElement('span'),action=document.createElement('span');
       name.textContent='토스증권 '+account.mask;action.textContent='선택';
       button.append(name,action);$('accounts').append(button);
       button.onclick=()=>run('현금 매수 가능 금액을 조회하고 있습니다.',async()=>{
         try{
           const result=await send('select',{ticket,choice:account.id});
           ticket='';$('accounts').replaceChildren();render(result)
         }catch(err){clearTicket();show('auth');throw err}
       })
     }
   })
 };
 $('back').onclick=()=>{clearTicket();show('auth')};
 $('useSaved').onclick=()=>run('저장된 설정으로 연결 중입니다.',async()=>{await send('legacy');render(await send('status'))});
 $('budget').oninput=budgetHint;
 $('ready').onsubmit=e=>{
   e.preventDefault();
   const budget=Number($('budget').value),allowOrders=$('permit').checked;
   if(!allowOrders||!Number.isSafeInteger(budget)||budget<1)return;
   $('permit').checked=false;
   run('계좌와 매수 한도를 다시 확인하고 있습니다.',async()=>render(await send('unlock',{session,budget,allowOrders})))
 };
 $('refresh').onclick=()=>run('매수 가능 금액을 조회 중입니다.',async()=>render(await send('balance',{session})));
 $('pause').onclick=()=>run('주문을 잠그고 있습니다.',async()=>render(await send('lock',{session})));
 $('disconnect').onclick=()=>{
   if(!confirm('이 Mac의 연결을 해제하고 입력한 키를 메모리에서 지울까요? 이미 접수한 주문은 취소되지 않습니다.'))return;
   run('연결 해제 중입니다.',async()=>{render(await send('disconnect',{session}));$('ready').reset()})
 };
 window.addEventListener('pagehide',()=>{clearTicket();$('keys').reset();$('permit').checked=false});
 window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
 run('연결 상태를 확인하고 있습니다.',async()=>{
   if(location.hostname!=='127.0.0.1'||window.top!==window.self)throw Error('이 Mac의 Brain trading 앱에서 연결하세요.');
   const config=await fetch('/api/config',{mode:'same-origin',credentials:'same-origin',redirect:'error',cache:'no-store'}).then(r=>r.json());
   if(!config.token)throw Error('로컬 서버를 확인하세요.');
   token=config.token;
   render(await send('status'))
 })
})();
