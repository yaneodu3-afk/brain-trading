'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const won = n => n.toLocaleString('ko-KR') + '원';
  const put = (id, value) => { $(id).textContent = value; };
  function element(type, value, cls=''){
    const el = document.createElement(type);
    el.className = cls;
    el.textContent = value;
    return el;
  }
  let token, state, busy=false, kind='practice', timer, approval='', stopRequested=false;
  const action = (name, label, cls='') => {
    const b = element('button',label,'action '+cls);
    b.disabled = !name;
    if(name) b.dataset.action = name;
    $('actions').append(b);
  };
  function draw(s){
    const live = s.kind === 'partner', funded = s.phase === 'funded', pending = s.phase === 'requested';
    const unavailable = live && !s.available;
    state = s;
    document.body.classList.toggle('live',live);
    for(const k of ['practice','partner']) $(k).setAttribute('aria-pressed', String(k === s.kind));
    put('mode',live ? (s.institution||'실투자') + (s.mask ? ' · •••• '+s.mask : '') : '가상 투자금 전용');
    put('phase',unavailable ? '제휴 연결 전' : s.running ? '자동투자 중' : s.pending ? '주문 대조 필요' :
      funded ? (s.ticks?'중지됨':'시작 전') : pending?'입금 확인 중':live?'입금 전':'모의투자');
    $('phase').classList.toggle('on',s.running);
    document.querySelector('trading-hands').toggleAttribute('moving',s.running);
    put('valueLabel',funded ? (live?'총 평가금액':'모의 평가금액') : live?'목표 투자금':'모의 투자금');
    put('value',won(funded?s.equity:10000));
    const pnl = s.equity-s.deposit;
    $('change').hidden = !funded || !s.ticks || s.pending;
    $('change').className = pnl>0?'positive':pnl<0?'negative':'';
    put('change',(pnl>0?'+':'')+won(pnl)+' ('+(pnl>0?'+':'')+(pnl/100).toFixed(2)+'%)');
    $('wallet').hidden = !funded;
    put('depositLabel',live?'입금 확인액':'가상 투자금');
    for(const k of ['deposit','spent','reserved','cash','remaining','marketValue']) put(k,won(s[k]));
    $('usage').value = s.spent+s.reserved;
    $('intro').hidden = funded && !!s.ticks;
    put('step1',live?'본인 계좌로 입금 승인':'모의 투자금 준비');
    put('stepHelp',live?'제휴 금융기관이 본인 확인과 입금을 처리합니다. 입금이 확인돼야 자동투자를 승인할 수 있습니다.':'버튼을 누르면 초파리들이 함께 쓸 가상 자금 1만 원이 생깁니다.');
    put('noticeTitle',live?'실투자 유의사항':'모의투자 안내');
    put('noticeText',live?(unavailable?'현재 이 앱에서는 실입금과 주문이 불가능합니다. 별도 계좌로 송금하지 마세요.':
      '원금 손실이 발생할 수 있습니다. 브라우저를 닫아도 앱이 켜져 있으면 주문이 계속됩니다. 중지 전에 접수된 주문은 금융기관에서 확인하세요.'):
      '가상 기업, 시세, 실적과 뉴스로 3초마다 한 거래일을 재현합니다. 이 Mac에서만 실행되며 실제 입금이나 주문은 없습니다. 매회 최대 65거래일 후 멈춥니다.');
    $('actions').replaceChildren();
    if(s.running){
      put('info',s.pending?'금융기관의 최종 체결 결과를 기다립니다.':
        '초파리 '+s.flies+'마리가 '+s.symbols.length+'개 종목을 분석하고 있습니다.');
      action('stop', live?'실투자 중지':'모의투자 중지','stop');
    }else if(unavailable){
      put('info','증권사와 입금 서비스가 연결되면 사용할 수 있습니다. 지금은 실제 돈을 받지 않습니다.');
      action(null,'실입금 불가');
      action('practice','모의투자 열기','secondary');
    }else if(s.phase === 'empty'){
      put('info',live?'금융기관에서 본인 인증과 입금을 승인하세요. 입금만으로 주문이 시작되지는 않습니다.':
        '초파리 '+s.flies+'마리가 1만 원을 나눠 투자합니다. 실제 돈은 이동하지 않습니다.');
      action('deposit',live?'1만 원 입금 요청':'가상 1만 원 넣기');
    }else if(pending){
      put('info','금융기관에서 입금을 승인한 뒤 여기로 돌아와 결과를 확인하세요.');
      if(approval){
        const a = element('a','금융기관에서 입금 승인','action');
        a.href=approval; a.target='_blank'; a.rel='noopener noreferrer';
        $('actions').append(a);
      }else action('resumeApproval','기존 입금 요청 확인');
      action('verify','입금 결과 조회','secondary');
    }else if(s.pending){
      put('info','주문 결과를 확인할 때까지 새 주문을 보내지 않습니다.');
      action('reconcile','주문 결과 대조');
    }else if(live && !s.symbols.length){
      put('info','종목을 먼저 검색하고 자동 분석이 끝난 뒤 시작할 수 있습니다.');
      const a=element('a','종목 검색','action'); a.href='/#home'; $('actions').append(a);
    }else{
      put('info',live?'1만 원 한도에서 자동 매수·매도를 승인할 대상입니다. '+s.symbols.join(', '):
        '자동투자를 켜면 가상 거래가 시작됩니다. 중지해도 남은 한도와 보유 종목은 유지됩니다.');
      action('start',(live?'실계좌 자동투자 ':'모의 자동투자 ')+(s.ticks?'재개':'시작'));
    }
    put('status',s.note);
    $('activity').hidden = !funded || !s.ticks;
    put('date',(live?'':'가상 ')+s.day.replaceAll('-','.'));
    put('summary','보유 '+s.holdings.length+'종목 · 초파리 '+s.flies+'마리'+(live?'':' · '+s.ticks+'거래일 경과'));
    $('holdings').replaceChildren(...s.holdings.map(r=>element('span',r.name+' '+r.qty+'주')));
    put('orderTitle',live?'최근 주문':'모의 거래 기록');
    const rows=s.orders.map(o=>{
      const div=element('div','','trade'), line=element('div','','pair'), buy=o.side==='BUY';
      line.append(element('b',o.name+' '+(buy?'매수':'매도')),element('b',o.filled?won(o.netKRW):'미체결',buy?'positive':'negative'));
      div.append(line,element('p',o.day.slice(0,10)+' · '+o.fly+' · '+o.filled+'주'),element('p',o.reason));
      return div;
    });
    $('orders').replaceChildren(...(rows.length?rows:[element('p','아직 체결된 주문이 없습니다.')]));
    $('reset').hidden=live||s.running||!funded;
  }
  async function api(action, extra){
    const response=await fetch('/api/invest',{method:'POST',mode:'same-origin',credentials:'same-origin',redirect:'error',
      headers:{'Content-Type':'application/json','X-Engine-Token':token},
      body:JSON.stringify({kind,action,revision:state?.revision,...extra})});
    const s=await response.json();
    if(!response.ok)throw new Error(s.error||'상태를 확인하지 못했습니다.');
    if(s.kind!==kind)throw new Error('투자 방식을 다시 확인하세요.');
    if(s.approval)approval=s.approval;
    if(s.phase!=='requested')approval='';
    return s;
  }
  async function run(name, target=kind){
    if(busy){
      if(name==='stop')stopRequested=true;
      return;
    }
    const live=target==='partner', extra={};
    if(name==='start' && live){
      if(!confirm(state.institution+' •••• '+state.mask+'\n'+state.symbols.join(', ')+'\n1만 원 한도에서 실주문이 자동 전송됩니다. 시작할까요?'))return;
      extra.confirm='1만 원 자동투자 시작'; extra.symbols=state.symbols;
    }else if(name==='deposit' && live){
      if(!confirm(state.institution+'에 본인 계좌로 1만 원 입금을 요청할까요? 이체 승인은 금융기관에서 진행합니다.'))return;
      extra.confirm='본인 계좌로 1만 원 입금 요청';
    }else if(name==='reset'){
      if(!confirm('1만 원 모의투자의 가상 현금과 거래 기록을 모두 지울까요?'))return;
      extra.confirm='모의 초기화';
    }
    clearTimeout(timer);
    busy=true;
    if(target!==kind)approval='';
    kind=target;
    $('error').hidden=true;
    try{
      if(!token){
        if(window.top!==window.self || location.hostname!=='127.0.0.1')throw new Error('이 Mac의 앱에서 열어 주세요.');
        token=(await (await fetch('/api/config',{credentials:'same-origin',redirect:'error',cache:'no-store'})).json()).token;
      }
      let s=await api(name,extra);
      if(name==='view' && s.activeKind && s.activeKind!==kind){
        approval='';kind=s.activeKind;
        s=await api('view');
      }
      if(name!=='view'||state?.revision!==s.revision||state?.running!==s.running||state?.kind!==s.kind)draw(s);
    }catch(e){
      try{draw(await api('view'))}catch{
        $('actions').replaceChildren();action('view','상태 다시 확인');
        document.querySelector('trading-hands').removeAttribute('moving');
        put('phase','연결 확인 필요'); put('info','이 Mac의 앱에서 현재 상태를 다시 확인하세요.');
      }
      put('error',e instanceof TypeError||e instanceof SyntaxError?'서버에 연결할 수 없습니다. 중지 여부를 확인하세요.':e.message);
      $('error').hidden=false;
    }finally{
      busy=false;
      if(stopRequested){
        stopRequested=false;
        if(state?.running)run('stop',state.kind);
      }else if(state?.running)timer=setTimeout(()=>run('view'),state.kind==='practice'?1500:5000);
    }
  }
  $('actions').addEventListener('click',e=>{
    const name=e.target.dataset.action;
    if(name==='practice')run('view','practice'); else if(name)run(name);
  });
  $('reset').onclick=()=>run('reset');
  for(const k of ['practice','partner'])$(k).onclick=()=>{
    if(kind!==k && state?.running){
      put('error','현재 자동투자를 중지한 뒤 방식을 변경하세요.'); $('error').hidden=false;return;
    }
    run('view',k);
  };
  window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
  window.addEventListener('focus',()=>{if(!busy && state)run('view')});
  Synapses.mount();
  run('view');
})();
