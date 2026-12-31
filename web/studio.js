'use strict';
const Studio=(()=>{
 let route='home',sym='',tab='news',detail,board,epoch=0,lookupId=0,delay,waiting=false,filters='전체',matches=[],cursor=-1,shown=12,shortInfo=null;
 const names={LLY:'일라이 릴리',NVDA:'엔비디아',AAPL:'애플',TSLA:'테슬라',MSFT:'마이크로소프트',GOOGL:'알파벳',AMZN:'아마존',META:'메타',AVGO:'브로드컴',AMD:'AMD',PLTR:'팔란티어'};
 const label=o=>names[o.symbol]||o.name;
 const bn=(a,t,style='',options='')=>`<button type="button" class="${style}" data-go="${esc(a)}" ${options}>${t}</button>`;
 const nval=(x,d=2)=>x==null?'—':num(x,d);
 const day=s=>String(s||'').slice(0,10).replaceAll('-','.');
 const time=s=>s?new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date(s)):'—';
 const call=(action,body={})=>request('/api/action',{method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':C.token},body:JSON.stringify({mode:'toss',action,...body})});
 const homeLogo=()=>`<a class="wordmark" href="#home"><img width="36" height="36" src="/fly.svg" alt=""><span>Brain trading<small>브레인 트레이딩</small></span></a>`;
 function shell(){
  const on=S.sessionAuto?.active;
  return `<div class="mast">${S.sessionAuto?.funded?`<a href="/invest" class="investStatus">1만 원 ${S.sessionAuto.funded==='partner'?'실투자':'모의투자'} 진행 중 · 현황과 중지 ${icon('arrow',15)}</a>`:''}<div class="bar">${homeLogo()}<div class="actions">
   ${route!=='home'?`<a class="tinyNav" href="#home">${icon('search',17)}<span>검색</span></a>`:''}
   ${on||route==='company'?`<a class="tinyNav ${on?'running':''}" href="${on?'#auto':'/cash'}"><i class="pin"></i>${on?'자동매매 켜짐':'자동 트레이딩'}</a>`:''}
   ${route!=='usage'?'<a class="tinyNav costLink" href="#usage">모델 비용</a>':''}
   <a class="tinyNav" href="/me">내 정보</a>
   ${bn('list',icon('stock',17)+'<span>관심 종목</span>','tinyNav','aria-label="관심 종목"')}
   ${bn('menu',icon('menu',20),'menuKey','aria-label="전체 메뉴"')}
  </div></div></div>`
 }
 function searchInput(v=''){
  return `<form id="finder" autocomplete="off" role="search"><div class="finderField">
   <input id="lookup" type="search" value="${esc(v)}" maxlength="70" placeholder="기업명 또는 종목코드 검색" aria-label="기업명 또는 종목코드 검색" autocomplete="off" spellcheck="false" enterkeyhint="search">
   <button type="submit" aria-label="검색">${icon('search',23)}</button></div><div id="suggest" hidden></div></form>`
 }
 const brain=()=>`<div class="neuro"><svg width="0" height="0" style="position:absolute" aria-hidden="true"><filter id="brainAlpha" color-interpolation-filters="sRGB"><feColorMatrix type="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  1.6 2.5 1.6 0 -.32"/></filter></svg><img alt="Janelia Male CNS 초파리 뇌 신경망" src="/male-cns.png"><canvas aria-hidden="true"></canvas></div>`;
 function landing(){
  const recent=Object.values(S.stocks).slice(-4).reverse();
  const list=recent.length?recent:[{symbol:'NVDA',market:'US',name:'엔비디아'},{symbol:'005930',market:'KR',name:'삼성전자'},{symbol:'AAPL',market:'US',name:'애플'}];
  return `<section class="welcome">
   <div class="ask"><h1>Search</h1>${searchInput()}
   <div class="suggested">${list.map(x=>bn('open:'+x.market+':'+x.symbol,esc(label(x)))).join('')}</div></div>
   <div class="entry">
   <a href="/synapse?home" class="brainPlate" aria-label="시냅스 보상회로 편집"><i></i><i></i><i></i><i></i>${brain()}</a>
   <a href="/synapse?home" class="tinyNav">시냅스 보상회로 편집 ↗</a>
   <a class="enterTrade" href="/cash"><span>자동 트레이딩</span>${icon('arrow',21)}</a></div>
   <div class="connectStrip"><a href="/arena" class="lineButton smallInvest">10분 시험장</a><a href="/account" class="lineButton smallInvest">내 모의 계좌</a><a href="/week" class="lineButton smallInvest">7일 자동 모의투자</a><a href="/market" class="lineButton smallInvest">실제 시세 모의투자</a><a href="/invest">가상시장 실험</a>${step('broker',S.broker.connected?'내 계좌 관리':'토스증권 연결','lineButton')}<a href="#usage">모델 사용량과 비용</a></div>
   <a class="lineButton smallInvest" href="/observe">초파리 관찰실 · 실시간 검색과 판단 ${icon('arrow',15)}</a>
   <div class="credit">${bn('credit','Janelia FlyEM　·　Male CNS 일러스트 '+icon('info',13))}</div>
  </section>`
 }
 const notice=(title,sub='',action='')=>`<div class="standby"><b>${esc(title)}</b><p>${esc(sub)}</p>${action}</div>`;
 const pending=o=>o?.auto?.status==='running'||o?.auto?.status==='queued';
 function frame(){
  return `<section class="workspace"><div class="headSearch">${searchInput(sym)}</div>
   <div class="tabs" role="navigation" aria-label="기업 분석 탭">${['news','stock','analyze'].map((v,i)=>`<a href="#company/${sym}/${v}" ${v===tab?'aria-current="page"':''}>${['News','Stock','Analyze'][i]}</a>`).join('')}</div>
   <div id="companyContent" aria-live="polite">${notice('기업 자료를 불러오는 중입니다.')}</div></section>`
 }
 function company(o){
  const name=label(o),d=o.dossier;
  return `<div class="firm"><div><h1>${esc(name)} <small>${o.symbol}</small></h1><p>${esc(d?.exchange|| (o.market==='KR'?'한국':'미국'))} · ${o.market==='KR'?'KRW':'USD'}${o.held?' · '+o.held+'주 보유':''}</p></div>
  <div class="price"><b>${o.price?money(o.price,o.market):'—'}</b>
   <small>${pending(o)?'자동 분석 중':S.broker.connected&&o.stamp?'토스증권 · '+time(o.stamp):d?.priceDate?esc(d.priceSource)+' 참고가 · '+day(d.priceDate):'시세 확인 전'}</small></div></div>
  ${o.auto?.message?notice(o.auto.message,'현재 수집한 자료만 표시합니다.',bn('retry','다시 수집','lineButton')):''}
  ${tab==='news'?newsView(o):tab==='stock'?stockView(o):analyzeView(o)}`
 }
 function render(){
  document.body.classList.add('explore');
  const parts=location.hash.slice(1).split('/');route=parts[0]||'home';
  if(route==='company'&&!S.stocks[parts[1]])route='home';
  if(!['company','auto','usage'].includes(route))route='home';
  const token=++epoch;
  sym=route==='company'?parts[1]:'';
  tab=['news','stock','analyze'].includes(parts[2])?parts[2]:'news';
  document.title=(sym?sym+' · '+tab:route==='usage'?'모델 사용량과 비용':route==='auto'?'자동 트레이딩':'기업 검색')+' · Brain trading';
  $('#app').innerHTML=`<div class="studio ${route}">${shell()}${route==='usage'?'<section id="usagePage" class="workspace">사용량을 집계하는 중입니다.</section>':route==='home'?landing():route==='company'?frame():macroPage()}</div>`;
  Synapses.mount();
  if(route==='usage')Extras.costs(call);
  if(route==='company')loadDetail(token);
  if(route==='auto'){MyBrain.mount($('#myBrain'));updateBoard(token)}
 }
 function navigateHash(hash){
  if(location.hash===hash)render();else location.hash=hash
 }
 function setSession(data){
  const changed=Boolean(S.sessionAuto?.active)!==data.active || S.sessionAuto?.funded!==data.funded;
  S.sessionAuto=data;
  if(changed&&$('.studio .mast'))$('.studio .mast').outerHTML=shell()
 }
 setInterval(async()=>{
  if(!S||page!=='studio'||route==='auto'||document.hidden)return;
  try{
   const d=await call('session');
   if(page==='studio')setSession(d)
  }catch{}
 },8000);
 document.addEventListener('click',e=>{
  const a=e.target.closest('a[href^="#"]');
  if(a&&a.hash===location.hash&&a.closest('.layer'))closeLayer()
 });
 window.addEventListener('hashchange',async()=>{
  if(['#research','#desk'].includes(location.hash)){location.reload();return}
  closeLayer();window.scrollTo(0,0);
  const k=location.hash.split('/')[1];if(k!==sym){filters='전체';shortInfo=null;shown=12;detail=null}
  if(page!=='studio'||mode!=='toss'){
    mode='toss';page='studio';await refresh()
  }else render()
 });
 async function loadDetail(token,force=false){
  try{
   const data=await call('detail',{symbol:sym,force});
   if(token!==epoch||page!=='studio')return;
   const before=detail;detail=data;S.stocks[sym]=data;setSession(data.sessionAuto);
   if(!$('#companyContent'))return;
   const body=$('#companyContent');
   if(!before||before.symbol!==sym||!body.querySelector('.firm')||pending(before)!==pending(data)||before.auto?.checked!==data.auto?.checked||
    (tab!=='stock'&&(before.feed.checked!==data.feed.checked||before.position.risk!==data.position.risk))||force||before.price!==data.price||before.held!==data.held){
    body.innerHTML=company(data);
   }
   const wait=pending(data)||data.feed.loading;
   setTimeout(()=>{if(epoch===token&&page==='studio')loadDetail(token)},wait?1800:30000)
  }catch(e){if(token===epoch&&$('#companyContent'))$('#companyContent').innerHTML=notice(e.message,'',bn('again','다시 시도','lineButton'))}
 }
 async function openSymbol(m,k){
  if(waiting)return;waiting=true;
  try{
   if(!S.stocks[k]){S=await call('add',{symbol:k,market:m})}
   if(sym===k){$('#suggest').hidden=true;$('#lookup').blur()}
   navigateHash('#company/'+k+'/news')
  }catch(e){toast(e.message)}finally{waiting=false}
 }
 function options(){
  const el=$('#suggest');
  if(!el)return;
  el.innerHTML=matches.map((x,i)=>bn('open:'+x.market+':'+x.symbol,`<strong>${esc(x.name)}</strong><span>${esc(x.symbol)} · ${x.market}</span>`,i===cursor?'isSelected':'')).join('')||'<p>기업명이나 티커를 확인하세요.</p>';el.hidden=false
 }
 async function lookup(v){
  const id=++lookupId;
  try{
   const d=await call('lookup',{query:v});
   if(id!==lookupId||$('#lookup')?.value!==v||document.activeElement!==$('#lookup'))return;
   matches=d.matches;cursor=-1;options();
   if(d.loading){if(!matches.length)$('#suggest').innerHTML='<p>국내·미국 종목 목록을 불러오는 중입니다.</p>';delay=setTimeout(()=>{if(id===lookupId)lookup(v)},1200)}
  }catch(e){toast(e.message)}
 }
 document.addEventListener('input',e=>{
  if(e.target.id==='f_budget'&&e.target.closest('#autoForm')){
   const value=Number(e.target.value),limit=board.economy.exposure;
   $('#budgetInfo').textContent=Number.isSafeInteger(value)&&value>0&&value<=1e12?
    `예산 ${money(value)} · 현재 거시 기준 최대 ${money(Math.floor(value*limit))} · 종목당 최대 ${money(Math.floor(value/5))}`:
    '0보다 큰 원 단위 정수로 입력하세요.';
   return
  }
  if(e.target.id!=='lookup')return;
  clearTimeout(delay);matches=[];cursor=-1;
  if(!e.target.value.trim()){$('#suggest').hidden=true;return}
  delay=setTimeout(()=>lookup(e.target.value),100)
 });
 document.addEventListener('keydown',e=>{
  if(e.target.id!=='lookup')return;
  if(e.key==='Escape'){$('#suggest').hidden=true;lookupId++}
  if(matches.length&&['ArrowDown','ArrowUp'].includes(e.key)){
   e.preventDefault();cursor=(cursor+(e.key==='ArrowDown'?1:-1)+matches.length)%matches.length;options();
   $('#suggest .isSelected')?.scrollIntoView({block:'nearest'})
  }
 });
 document.addEventListener('submit',async e=>{
  if(e.target.id!=='finder'&&e.target.id!=='autoForm')return;
  e.preventDefault();
  try{
   if(e.target.id==='autoForm'){await startSession(e.target);return}
   let v=$('#lookup').value.trim();if(!v)return;
   if(matches[cursor])return openSymbol(matches[cursor].market,matches[cursor].symbol);
   let rows=(await call('lookup',{query:v})).matches,exact=rows.find(x=>x.symbol===v.toUpperCase()||x.name===v);
   if(exact||rows.length===1){const x=exact||rows[0];return openSymbol(x.market,x.symbol)}
   const code=v.toUpperCase();
   if(/^[0-9A-Z]{6}$/.test(code)&&/[0-9]/.test(code))return openSymbol('KR',code);
   if(!rows.length&&/^[A-Z]{1,6}([.-][A-Z])?$/.test(code))return openSymbol('US',code);
   matches=rows;options()
  }catch(err){toast(err.message)}
 });
 const badgeText=['일반','주요','긴급 속보'];
 const marker=r=>`<span class="alertTag pr${r.rank}">${badgeText[r.rank]}</span>`;
 const topics=[
  [/lawsuit|fraud|charges|investigat|regulat|antitrust|tariff|ban\b|규제|금지|소송|제재|횡령/i,'규제와 법률','법적 조치의 당사자와 확정 여부를 살펴보세요. 거래 제한과 벌금은 매출과 현금 유출에 서로 다른 영향을 줄 수 있습니다.'],
  [/earnings|guidance|revenue|profit|eps\b|forecast|실적|전망|순이익|매출/i,'기업 실적','발표 대상 기간과 전망 기간을 구분하고, 매출과 순이익이 직전 예상 범위를 벗어났는지 아래 실적에서 확인하세요.'],
  [/chip|gpu|compute|\bai\b|semiconductor|반도체|칩|인공지능|데이터센터/i,'기술과 제품','제조·공급 단계와 판매 시점을 구분하고 실제 주문이나 매출이 확인되는지 공시에서 대조하세요.'],
  [/analyst|target|rating|investor|upgrade|downgrade|매수|목표가|증권사|투자자/i,'투자 의견','목표가나 투자의견은 발표 기관의 추정입니다. 평가 시점과 적용 배수를 연도별 적정가 근거와 비교해 보세요.'],
  [/rall|stock|shares|market|index|nasdaq|주가|상승|증시|증권|급락/i,'주식시장','기업 자체의 실적 변화와 업종 전체의 등락을 구분하세요. 가격 움직임과 거래량은 Stock 탭에서 확인할 수 있습니다.'],
  [/.*/,'기업 소식','제품 출시, 계약, 투자 계획의 규모와 이행 기간을 공시와 비교하세요.']
 ];
 const topic=x=>topics.find(([test])=>test.test(x.title));
 function newsArt(x,k){
  const t=topic(x),i=topics.indexOf(t);
  const repeat=(n,fn)=>Array.from({length:n},(_,a)=>fn(a)).join('');
  const shapes=[
   '<path d="M24 44L91 10l67 34H24zm-1 79h136M12 134h158"/>'+repeat(5,j=>`<rect x="${33+j*26}" y="54" width="12" height="60" rx="2"/>`),
   '<rect x="34" y="8" width="103" height="131" rx="8"/><path d="M54 31h64M54 46h41m-41 16h23M52 115h67"/>'+repeat(4,j=>`<path d="M${58+j*17} 106v-${[15,25,20,40][j]}" stroke-width="10"/>`),
   '<rect x="40" y="24" width="102" height="102" rx="9"/><rect x="55" y="39" width="72" height="72" rx="5"/>'+repeat(8,j=>`<path d="M${55+j*10} 10v14m0 102v14M24 ${40+j*10}h16m102 0h16"/>`),
   '<circle cx="77" cy="64" r="51"/><circle cx="77" cy="64" r="40"/><path d="M114 100l35 35m-97-60 21-22 15 12 18-24" stroke-width="6"/>',
   repeat(7,j=>`<g transform="translate(${19+j*23} ${[70,41,60,29,52,33,11][j]})"><path d="M0 -10V70"/><rect x="-6" y="5" width="12" height="${24+j*3}" fill="${j%3?'currentColor':'none'}"/></g>`),
   '<path d="M28 126V29h38V8h52v44h32v74M15 126h146M66 30v96m52 0V51"/>'+repeat(5,j=>`<path d="M78 ${22+j*21}h27m-66 20h16"/>`)
  ];
  return `<div class="artFace" aria-hidden="true"><span>${esc(k)}<small>${t[1]}</small></span><svg viewBox="0 0 180 150" fill="none" stroke="currentColor" stroke-width="3.25" stroke-linecap="round" stroke-linejoin="round">${shapes[i]}</svg></div>`
 }
 function newsView(o){
  const feed=o.feed||{},all=feed.items||[];
  if(!feed.checked)return notice('뉴스를 모으고 있습니다','기업 IR과 국내외 금융 매체를 조회 중입니다.');
  const list=all.filter(x=>filters==='전체'||x.source===filters);
  queueMicrotask(()=>Extras.headlines(call,o.symbol));
  const choices=['전체',...Object.keys(feed.sources)];
  return `<div class="filterRow">${choices.map(k=>bn('channel:'+k,k,k===filters?'on':'')).join('')}</div>
   <div class="headlineRow"><span>${list.length}건 · 긴급 속보 우선</span>${bn('newsInfo',time(feed.checked)+' 확인 '+icon('info',14))}</div>
   <div class="articles">${list.slice(0,shown).map((x,i)=>`<article class="newsCard p${x.rank}">
    <div class="newsPicture tone${(x.id.charCodeAt(0)+i)%4}">${newsArt(x,o.symbol)}
    ${x.image?`<img src="${esc(x.image)}" loading="lazy" referrerpolicy="no-referrer" alt="">`:''}
    ${marker(x)}</div>
    <div class="articleCopy"><small>${esc(x.source)} · ${time(x.date)} · ${esc(x.kind||(x.text?'공개 요약':'제목'))}</small>
    <h2 data-story="${esc(x.id)}">${esc(x.title)}</h2>${bn('article:'+x.id,'더보기 '+icon('right',14),'readArticle')}</div></article>`).join('')}</div>
   ${!list.length?notice('표시할 기사가 없습니다.',filters==='전체'?'최근 30일 내 조건에 맞는 소식이 없습니다.':feed.sources[filters]):''}
   ${list.length>shown?bn('more','기사 더 불러오기','lineButton centerButton'):''}
   <p class="foot">기업 원문과 피드 본문은 앱에서 번역해 읽을 수 있습니다. 일부 매체는 제목이나 요약만 제공합니다. 중요도는 제목과 요약의 키워드로 분류합니다.</p>`
 }
 document.addEventListener('error',e=>{if(e.target.matches?.('.newsPicture img'))e.target.remove()},true);
 function article(id){
  const x=detail.feed.items.find(z=>z.id===id);
  if(!x)return;
  const finance=detail.research?.notes?.['4']?.text;
  const info=detail.research?.notes?.['1']?.text;
  const focus=x.risk?`현금흐름 위험 표현 ‘${x.risk}’을 감지했습니다. ${x.attributed?'기업명과 문구가 함께 확인됩니다.':'보유 기업에 대한 직접적인 보도인지 불명확해 자동 매도 근거에서 제외했습니다.'} 차입금 만기와 현금 잔고를 공시에서 대조하세요.`:topic(x)[2];
  layer('뉴스 읽기',`<div class="reader">${marker(x)}
   <h2 id="readingTitle">${esc(x.title)}</h2><small>${esc(x.source)} · ${time(x.date)} KST</small>
   ${x.image?`<div class="newsPicture"><img src="${esc(x.image)}" alt="" referrerpolicy="no-referrer"></div>`:''}
   <div id="translation"></div>
   <h3>${topic(x)[1]} · 확인할 점</h3><p>${esc(focus)}</p>
   ${detail.position.actual?positionView(detail):''}
   ${finance?`<h3>최근 실적</h3><p>${esc(finance)}</p>`:''}${info?`<h3>주요 사업</h3><p>${esc(info)}</p>`:''}
   ${bn('tab:analyze','기업 분석 보기 '+icon('arrow',17),'cta')}</div>`,true);
  Extras.read(call,detail.symbol,x)
 }


 const moneyOf=(x,o=detail)=>x==null?'—':o.market==='US'&&Math.abs(x)>=1?'$'+num(x,2):money(x,o.market);
 const yearClass=['#2667ec','#02a473','#8259dd','#e29326'];
 function address(o){
   const exchange=o.market==='KR'?'KRX':String(o.dossier?.exchange||'NASDAQ').toUpperCase();
   const ticker=o.symbol.replaceAll('-','.');
   return (['NYSE','AMEX','KRX'].includes(exchange)?exchange:'NASDAQ')+':'+ticker
 }
 function pathOf(values,w,h,lo,hi){
  return values.map((v,i)=>(i?'L':'M')+(i*w/(values.length-1||1)).toFixed(2)+' '+(h-(v-lo)/(hi-lo||1)*h).toFixed(2)).join(' ')
 }
 function pricePanel(o,rows){
   const s=Studies.settings(),bars=o.bars,closes=bars.slice(-s.days).map(b=>b[1]);
   if(!s.fair)rows=[];
   const values=rows.filter(z=>z.base>0);
   if(closes.length<18){
     const opts={autosize:true,symbol:address(o),interval:'D',timezone:'Asia/Seoul',theme:'light',style:'2',locale:'kr',
      allow_symbol_change:false,hide_side_toolbar:true,...Studies.widget(s),save_image:false};
     const src='https://www.tradingview-widget.com/embed-widget/advanced-chart/?locale=kr#'+encodeURIComponent(JSON.stringify(opts));
     return `<div class="widgetBox"><iframe title="TradingView 주가와 선택한 지표" sandbox="allow-scripts allow-same-origin" referrerpolicy="no-referrer" src="${esc(src)}"></iframe></div>
       <p class="foot"><a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer">TradingView 제공</a> · 거래소별로 시세가 지연되거나 차트 제공이 제한될 수 있습니다. 상단 참고가와 차트의 시점·출처가 다를 수 있습니다. 토스증권을 연결하면 수정 일봉 위에 적정가를 표시합니다.</p>`
   }
   const ds=Studies.calculate(bars,s);
   const series=[...closes,...values.map(x=>x.base),...ds.over.flatMap(g=>g.lists.flat()).filter(Number.isFinite)];
   if(o.price>0)series.push(o.price);
   const hi=Math.max(...series)*1.04,lo=Math.min(...series)*.96;
   const path=pathOf(closes,600,260,lo,hi);
   const pctY=x=>100*(1-(x-lo)/(hi-lo));
   const tags=rows.map((x,i)=>({label:String(x.year).slice(2)+"’s",val:x.base,color:yearClass[i],i})).filter(x=>x.val>0).concat({label:moneyOf(o.price,o),val:o.price,color:'#e34343',i:-1}).filter(x=>x.val>0);
   tags.sort((a,b)=>b.val-a.val);
   tags.forEach((x,i)=>x.y=Math.max(pctY(x.val),i?tags[i-1].y+11:5));
   for(let j=tags.length-1;j>=0;j--)tags[j].y=Math.min(tags[j].y,j===tags.length-1?95:tags[j+1].y-11);
   return `<div class="localChart"><div class="chartSource">${esc(S.broker.connected?'토스증권':o.dossier?.priceSource||'시세')} · 수정 일봉 · ${day(bars.at(-1)[0])}</div>
    <div class="overlayKey">${ds.over.map(g=>`<b style="color:${g.color}">${g.label}${g.lists[0].at(-1)==null?' · 일봉 부족':''}</b>`).join('')}</div>
    <div class="plot"><svg viewBox="0 0 600 260" preserveAspectRatio="none">
    <defs><linearGradient id="fillPrice" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#ed4848" stop-opacity=".13"/><stop offset="1" stop-color="#ed4848" stop-opacity="0"/></linearGradient></defs>
    <path d="${path}L600 260H0Z" fill="url(#fillPrice)"/><path d="${path}" fill="none" stroke="#ef5050" stroke-width="2.5" vector-effect="non-scaling-stroke"/>
    ${ds.over.map(g=>Studies.lines(g,260,lo,hi)).join('')}
    ${tags.map(x=>`<path d="M0 ${2.6*pctY(x.val)}H584L600 ${x.y*2.6}" fill="none" stroke="${x.color}" stroke-width="1.25" stroke-dasharray="5 5" opacity=".85"/>`).join('')}</svg>
    ${tags.map(x=>x.i===-1?`<span style="--lineColor:${x.color};top:${x.y}%" class="flag now">${x.label}</span>`:bn('year:'+x.i,x.label,'flag',`style="--lineColor:${x.color};top:${x.y}%"`)).join('')}</div>
    ${ds.below.map(Studies.minor).join('')}
    <div class="axisDates"><span>${day(bars.at(-closes.length)[0])}</span><span>${day(bars.at(-1)[0])}</span></div></div>`
 }
 function valuationButtons(o){
   const v=o.outlook||{},rows=v.rows||[];
   return `<div class="sectionTitle"><h2>연도별 적정주가</h2><small>${v.validated?'5단계 평가':'자체 추정 · 참고용'}</small></div>
    <div class="years">${rows.map((x,i)=>bn('year:'+i,`<span>${String(x.year).slice(-2)}’s ${icon('up',13)}</span><strong>${moneyOf(x.base,o)}</strong><small>${o.price&&x.base?pct(x.base/o.price-1,1):'근거 확인'}</small>`,'yearTile',`style="--yc:${yearClass[i]}" aria-label="${x.year}년 적정주가 산출근거"`)).join('')}</div>
    ${!rows.length?notice(pending(o)?'예측값을 계산 중입니다.':'적정주가를 산정할 자료가 부족합니다.'):''}
    ${v.how?`<p class="foot">${esc(v.how)} · 연도를 눌러 계산 과정을 확인하세요.</p>`:''}`
 }
 function yearDetail(i){
   const o=detail,v=o.outlook,row=v.rows[i],r=o.research;
   const peers=v.references?.length&&!v.validated&&!r.peers?.length?v.references:o.dossier?.comparables||[];
   const timeline=r.notes?.['5']||{},finance=r.notes?.['4']||{};
   layer(row.year+'년 적정주가 산출근거',`<div class="reader">
    <div class="formula" style="--yc:${yearClass[i]}"><span>${row.year}E · ${esc(v.method||'자료 대기')}</span><h2>${moneyOf(row.base)}</h2>
    <p>${row.base?`${({PER:'EPS',PSR:'SPS',PBR:'BPS','EV/EBITDA':'EBITDA'})[v.method]} ${nval(row.driver,4)} × ${nval(v.band[1],4)}배${v.method==='EV/EBITDA'?'에서 순청구권을 빼고 희석 주식수로 나눔':''}`:'전망치 또는 적용 배수를 확인할 수 없습니다.'}</p></div>
    ${kv('보수 / 기준 / 낙관',[row.low,row.base,row.high].map(x=>moneyOf(x)).join(' / '))}
    ${kv('적용 배수',v.band?v.band.map(x=>nval(x,3)).join(' / '):'미확인')}
    ${kv('현재 참고가 대비',row.base&&o.price?pct(row.base/o.price-1):'—')}
    <h3>밸류에이션 판단근거</h3><p>${esc(v.how||'관련 자료 대기')}.</p>
    <p>${esc(timeline.text)}</p>
    ${row.shares?kv('순청구권 / 희석 주식수',nval(row.claims)+' / '+nval(row.shares)):''}
    ${i===3?`<p>4년차는 3년차 전망에 성장률 ${nval(v.extensionRate??v.gEPS)}%와 같은 배수를 적용한 시나리오입니다. ${row.shares?'순청구권과 희석 주식수는 3년차와 같습니다. ':''}주문 조건에는 사용하지 않습니다.</p>`:''}
    ${!v.validated?'<p class="warn">전체 평가 조건을 확인하기 전의 참고값입니다. 매수 신호로 사용하지 않습니다.</p>':''}
    ${peers.length?`<h3>비교 기업 · ${peers===v.references?'후행':'선행'} PER</h3>${peers.map(p=>kv(esc(p.symbol),num(p.per)+'배')).join('')}`:''}
    <h3>실적 기준</h3><p>${esc(finance.text||o.research.basis)}</p>
    ${safeLink(finance.url,'공시 원문 확인')}<br>${safeLink(C.sources[o.market],'기업 분석 원칙')}</div>`,true)
 }
 function tactical(o){
   const t=shortInfo||o.short;
   return `<div class="sectionTitle"><h2>단기 신호</h2>${bn('minute',icon('refresh',14)+'토스 1분봉','lineButton')}</div>
    ${t?`<div class="technical">${kv(shortInfo?'직전 완료 1분봉':'일봉 기준',esc(t.signal))}
      ${kv('지지 / 저항',moneyOf(t.support,o)+' / '+moneyOf(t.resistance,o))}
      ${kv('RSI / 평균 대비 거래량',num(t.rsi,1)+' / '+num(t.volume,2)+'배')}
      ${kv('가격과 RSI',esc(t.div))}</div>`:''}
    <p class="foot"><a href="https://www.youtube.com/watch?v=uiEbsqxkBxc" target="_blank" rel="noopener noreferrer">쉽알남의 다이버전스 주제</a>를 참고해 자체 계산한 지표입니다. 20개 봉의 지지·저항, 거래량과 RSI를 확인합니다. 단독으로 주문을 내지 않습니다.</p>`
 }
 function stockView(o){
   const rows=o.outlook?.rows||[];
   return `<div class="sheet"><div class="readerTools"><h2>주가 차트</h2>${bn('studies','지표 설정','lineButton')}</div>${pricePanel(o,rows)}${valuationButtons(o)}${tactical(o)}</div>`
 }
 function metric(o,key,title,rows){
   const all=rows.map(x=>x[key]).filter(x=>x!=null),min=Math.min(...all,0),max=Math.max(...all,0);
   const unit=key==='ev'?'배':o.market==='KR'?'원':'달러',range=max-min||1;
   return `<div class="metric"><div class="sectionTitle"><h2>${title} <small>FWD</small></h2><small>${unit}</small></div>
    <div class="bars" style="--zero:${-min/range*100}%">${rows.map((x,i)=>`<div class="barItem" style="--bar:${yearClass[i]};--level:${Math.abs(x[key]||0)/range*100}%;--bottom:${(Math.min(x[key]||0,0)-min)/range*100}%">
    <strong>${nval(x[key],o.market==='KR'&&key!=='ev'?0:2)}</strong><div><i></i></div><small>${x.year}E</small></div>`).join('')}</div>
    ${key==='ev'&&o.outlook?.daNote&&all.length?`<p class="foot">${esc(o.outlook.daNote)}</p>`:''}</div>`
 }
 function business(o){
  const note=o.research?.notes?.['1']?.text||'';
  let content='';
  if(o.market==='KR'&&note)content='주요 매출원은 '+note.split(' · ')[0].slice(0,165)+'입니다.';
  const themes=[[/accelerated computing|graphics processing|gpu\b/i,'GPU와 데이터센터용 가속 컴퓨팅 제품, 소프트웨어 공급으로 매출을 얻습니다.'],[/smartphones|iphone/i,'스마트폰 등 기기 판매와 연동 서비스에서 매출을 얻습니다.'],[/cloud services|cloud computing/i,'클라우드 사용료와 기업용 서비스 판매가 주요 수익원입니다.'],[/advertising/i,'이용자에게 광고를 노출하고 광고주로부터 수수료를 받습니다.'],[/electric vehicles/i,'전기차 판매와 관련 서비스에서 매출을 얻습니다.']];
  if(!content)content=themes.find(([rule])=>rule.test(note))?.[1]||note;
  const parts=note.split(' / ').filter(v=>v.includes('연간 매출'));
  return `<p>${esc(content||'사업보고서를 확인하는 중입니다.')}</p>
   ${parts.length?`<p>${esc(parts[0])}</p>`:''}
   ${content!==note&&note?`<details><summary>공시에서 확인한 내용</summary><p>${esc(note)}</p></details>`:''}`
 }
 function positionView(o){
  const p=o.position,u=o.outlook?.next;
  if(!p)return '';
  const f=x=>x==null?'—':num(x/(o.market==='KR'?1e8:1e6),1);
  return `<div class="sectionTitle"><h2>${o.held?'보유 후 판단':'실적 점검'}</h2><small>${o.market==='KR'?'억원':'백만 달러'} · 단일 분기</small></div>
    ${p.actual?`<table class="evaluation"><thead><tr><th>${p.period}</th><th>매출</th><th>순이익</th></tr></thead><tbody>
     ${[['전년 동기',p.previous],['발표 전 예상',p.estimate],['발표 실적',p.actual],[u?u.year+' Q'+u.q+' 예상':'다음 분기',u]].map(([key,row])=>`<tr><td>${key}</td><td>${f(row?.sales)}</td><td>${f(row?.profit)}</td></tr>`).join('')}</tbody></table>`:''}
    <div class="notePanel"><b>${esc(p.action)} · 현금흐름 위험 ${esc(p.risk)}</b><p>${esc(p.reason)}</p>
    ${(o.feed?.evidence||[]).slice(0,2).map(r=>bn('article:'+r.id,esc(r.title),'riskLink')).join('')}</div>`
 }
 function analyzeView(o){
  const v=o.outlook||{},r=o.research,rows=v.rows||[],a=o.analysis;
  return `<div class="sheet valuationBlock">${valuationButtons(o)}</div><div class="metrics">${rows.length?[['eps','EPS'],['bps','BPS'],['ev','EV/EBITDA'],['sps','SPS']].map(([key,title])=>metric(o,key,title,rows)).join(''):notice(pending(o)?'기업 자료를 분석하고 있습니다.':'추정 자료를 확인할 수 없습니다.')}</div>
    <div class="sheet">
    <details><summary>예측 방식과 가정</summary>
      ${v.manual?`<p>직접 저장한 ${esc(v.method)} 분석의 3년 전망과 연장 가정(${nval(v.extensionRate)}%)을 사용했습니다. 확인되지 않은 지표는 —로 표시합니다.</p>`:`<p>자체 추정입니다. 최근 12개월 실적과 연간 증가율 중앙값을 사용하며 성장률은 ±15% 이내로 적용합니다. 공시 제출일 ${day(v.anchor)||'—'}.</p>
      ${kv('EPS / 자본 / 매출 증가율',[v.gEPS,v.gBook,v.gSales].map(x=>x==null?'—':num(x)+'%').join(' / '))}
      <p>BPS와 SPS는 ${esc(v.shareBasis||'주식수')}를 고정해 계산합니다. EV/EBITDA는 현재의 시가총액에 확인한 차입금을 더하고 현금을 차감한 간이 기업가치를 연도별 추정 EBITDA로 나눕니다. 영업이익률과 감가상각비의 매출 비중은 일정하다고 가정합니다. ${esc(v.daNote)}</p>
      <p>다음 분기 예상 매출·순이익은 전년 동기 수치에 최근 네 분기 전년 동기 증감률의 중앙값을 적용합니다. 증감 폭은 ±30%입니다. 확인할 수 없는 값은 —로 표시합니다.</p>`}
    </details>
    <h2>사업 개요</h2>${business(o)}
    ${positionView(o)}
    <div class="sectionTitle"><h2>최종 판단</h2><b class="verdict">${esc(o.held?o.position.action:a.action)}</b></div>
    <p>${a.done} / ${a.steps.length}단계 확인 · ${a.steps.filter(s=>s.errors.length).map(s=>esc(s.title)).join(', ')||esc(a.reasons[0]||'')}${a.done<a.steps.length?' 자료가 필요합니다.':''}</p>
    <div class="studioBtns">${bn('evidence','전체 판단근거','lineButton')}${bn('buy','직접 매수 '+icon('arrow',17),'cta')}</div>
    <p class="foot">직접 매수는 금액과 수량을 확인하고 주문을 확정해야 전송됩니다.</p></div>`
 }


 function macroPage(){
   return `<section class="workspace autoView">
   <trading-hands>${brain()}</trading-hands>
   <a class="lineButton smallInvest" href="/observe">초파리 관찰실 · 7일 모의투자 ${icon('arrow',15)}</a>
   <a href="/market" class="lineButton smallInvest">실제 시세 모의투자 ${icon('arrow',15)}</a>
   <h1>자동 트레이딩</h1><div id="autoTop"></div><div id="myBrain"></div><div id="autoContent">${notice('거시 지표를 확인하고 있습니다.')}</div></section>`
 }
 function dotsView(d){
   if(!d?.columns)return notice('연준 점도표 확인 중');
   const values=d.columns.flatMap(r=>r.dots),lo=Math.floor(Math.min(...values)*4-1)/4,hi=Math.ceil(Math.max(...values)*4+1)/4;
   const cols=d.columns,width=520,x=i=>((i+.5)*width/cols.length),y=r=>20+175*(hi-r)/(hi-lo);
   let lines='';
   for(let r=hi;r>=lo;r-=.5)lines+=`<path d="M0 ${y(r)}h525" stroke="#e6ebf1"/><text x="575" y="${y(r)+5}" text-anchor="end">${num(r,2)}%</text>`;
   return `<div class="sectionTitle"><h2>연준 점도표</h2><small>${safeLink(d.url,day(d.date))}</small></div>
    <svg class="dotPlot" role="img" aria-label="연준 참가자별 금리 전망과 연도별 중간값" viewBox="0 0 580 235">${lines}
    ${cols.map((r,i)=>`<path d="M${x(i)-32} ${y(r.median)}h64" stroke="#ef6d37" stroke-width="2" opacity=".8"/>
      ${[...new Set(r.dots)].map(z=>{const count=r.dots.filter(n=>n===z).length;
        return Array.from({length:count},(_,j)=>`<circle cx="${x(i)+(j-(count-1)/2)*Math.min(9,90/count)}" cy="${y(z)}" r="3.3" fill="#2159d4"><title>${r.label} · ${z}%</title></circle>`).join('')}).join('')}
      <text text-anchor="middle" x="${x(i)}" y="217">${r.label}</text>`).join('')}</svg>
    <div class="plotLegend"><i></i>참가자별 정책금리 전망 <b></b>중간값</div>`
 }
 function curve(o){
   if(!o)return notice('장단기 금리차 확인 중');
   const vals=o.points.map(x=>x[1]),min=Math.min(...vals,0)-.1,max=Math.max(...vals,0)+.1;
   return `<div class="sectionTitle"><h2>미국 10년물 − 3개월물</h2><b>${o.value>0?'+':''}${num(o.value)}%p</b></div>
    <svg class="spreadPlot" viewBox="0 0 580 146" preserveAspectRatio="none" role="img" aria-label="장단기 금리차 추이">
    <path d="M0 ${max/(max-min)*146}H580" stroke="#9aaabe" stroke-dasharray="4 4"/>
    <path d="${pathOf(vals,580,146,min,max)}" stroke="#2062e8" stroke-width="2.3" vector-effect="non-scaling-stroke" fill="none"/></svg>
    <div class="axisDates"><span>${day(o.points[0][0])}</span><span>${day(o.date)}</span></div>`
 }
 function autoTop(b){
  const s=b.session;
  return `<div class="sessionBox ${s.active?'enabled':''}"><div><b><i class="pin"></i>${s.active?'실계좌 자동매매 중':'토스증권 자동매매 꺼짐'}</b>
   <p>${s.active?`${esc(b.mask)} · ${s.brain?'내 두뇌 ‘'+esc(s.brain)+'’ · ':''}${s.symbols.length}개 종목 · ${time(s.started)} 시작<br>주문 배정액 ${money(s.used)} / 예산 ${money(s.budget)}<br>${esc(s.message)}`:esc(b.error||(!b.connected?'토스증권 미연결 · 현재 분석만 가능합니다.':b.paused?'주문이 잠겨 있습니다.':'승인한 예산 내에서만 자동 주문을 전송합니다.'))}</p></div>
   ${s.active?bn('stop','자동매매 중지','danger'):!b.connected?'<a class="lineButton cta" href="/connect">토스증권 연결</a>':bn('arm','예산 설정 · 시작','cta')}</div>`
 }
 function autoContent(b){
  const s=b.session,d=b.economy,r=d.series||{},list=b.ranked;
  const metrics=[['jobs','미국 실업률','%'],['cpi','CPI 전년비','%'],['gdp','실질 GDP 연율','%'],['credit','하이일드 스프레드','%p'],['rate','정책금리 상단','%'],['fx','원 · 달러 환율','원']];
  return `<div class="sheet econ"><div class="sectionTitle"><h2>거시경제 분석</h2><small>${d.loading?'갱신 중':d.live?'확인 '+time(d.checked):'업데이트 대기'}</small></div>
   <div class="regime"><b>${esc(d.regime||'자료 수집 중')}</b><span>${d.live?'매수 배정 상한 '+num(d.exposure*100)+'%':'주문 대기'}</span></div>
   <p>${esc(d.risk?.join(' · ')||(d.live?'설정한 위험 신호가 없습니다.':'거시 자료가 모두 확인될 때까지 자동 주문을 대기합니다.'))}</p>
   ${!d.live&&d.failed?.length?'<p>이전 관측치 · '+esc(d.failed.join(', '))+' 확인 필요</p>':''}
   ${dotsView(d.dots)}
   <div class="econGrid">${metrics.map(([key,name,unit])=>`<a href="https://fred.stlouisfed.org/series/${r[key]?.sid||'UNRATE'}" target="_blank" rel="noopener noreferrer"><span>${name}</span><strong>${r[key]?num(r[key].value)+unit:'—'}</strong>
   <small>${r[key]?.stale?'갱신 지연 · ':''}${day(r[key]?.date)}</small></a>`).join('')}</div>
   ${curve(r.spread)}
   ${MarketBreadth.view(Object.values(S.stocks),esc,(m,id,title,c,o)=>`<a href="#company/${encodeURIComponent(id)}/stock" style="--tile:${c};--depth:${o}">${title}</a>`)}
   <details><summary>거시 지표와 매수 후보 선정 방식</summary>
   <p>실질 성장률 변화와 최근 3개월 실업률·물가 흐름으로 경기 국면을 추정합니다. 연준 점도표는 참가자별 전망이며 확정 경로가 아닙니다.</p>
   <p>장단기 역전, 3개월 실업률 0.5%p 이상 상승, 20거래일 신용 스프레드 0.75%p 이상 확대, 물가 상승과 성장 둔화의 동시 발생, 내년 금리 전망 중간값이 현재 상단보다 높은지 확인합니다. 위험 신호가 없으면 예산의 80%, 1~2개면 70%, 3개 이상이면 신규 매수 대기입니다.</p>
   <p>8·9단계를 통과한 종목 중 초파리 평균 점수 35%, 미국 섹터 상대 수익률 또는 국내 60일 모멘텀 25%, 매출·이익 성장 20%, 안전마진 20%를 반영합니다. 점수는 종목 간 순위를 위한 수치입니다.</p>
   <div class="links">${d.links.map((id,i)=>safeLink('https://app.notion.com/p/'+id,['전공반','입문반','중급반'][i])).join(' ')}</div></details></div>
   <div class="sheet picks"><div class="sectionTitle"><h2>투자 후보와 보유 판단</h2><a href="#home">종목 검색 +</a></div>
   ${list.map(x=>bn('pick:'+x.symbol,`<div><b>${esc(label(x))} · ${x.symbol}</b><p>${esc(x.reason)}</p><small>${x.complete}/${x.steps}단계 · 현금흐름 위험 ${esc(x.risk)} · ${x.held}주</small></div><div class="pickAction">${esc(x.action)}${x.score!=null?`<small>${num(x.score)}점</small>`:''}${s.active?`<small>${s.symbols.includes(x.symbol)&&b.eligible.includes(x.symbol)?'승인 종목':'자동매매 제외'}</small>`:''}</div>`,'pickRow')).join('')||notice('등록된 종목이 없습니다.','기업을 검색하면 이 목록에 추가됩니다.')}
   ${b.orders.length?`<h2>최근 자동 주문</h2>${b.orders.map(x=>kv(time(x.day)+' · '+x.symbol,esc(x.decision)+' '+x.filled+'/'+x.qty+'주 · '+esc(x.status))).join('')}`:''}
   <div class="studioBtns"><a class="lineButton" href="#research">토스증권 장부</a><a href="#desk" class="lineButton">모의투자 군집</a></div></div>`
 }
 async function updateBoard(token){
  try{
   const d=await call('overview');
   if(token!==epoch||!$('#autoContent')||page!=='studio')return;
   board=d;setSession(d.session);
   $('.autoView trading-hands')?.toggleAttribute('moving',!!d.session.funded||(d.session.active===true&&!d.paused));
   const top=$('#autoTop'),head=autoTop(d);if(top.dataset.html!==head){top.dataset.html=head;top.innerHTML=head}
   const content=$('#autoContent'),was=content.querySelector('details')?.open;
   if(content.dataset.version!==JSON.stringify([d.economy.checked,d.economy.loading,d.economy.live,d.session,d.ranked,d.connected,d.paused,d.orders,d.error])){
    content.dataset.version=JSON.stringify([d.economy.checked,d.economy.loading,d.economy.live,d.session,d.ranked,d.connected,d.paused,d.orders,d.error]);
    content.innerHTML=autoContent(d);if(was)content.querySelector('details').open=true;
   }
   setTimeout(()=>{if(token===epoch&&page==='studio')updateBoard(token)},d.economy.loading?1800:8000)
  }catch(e){
   if(token===epoch&&page==='studio'){
    $('.autoView trading-hands')?.removeAttribute('moving');
    toast('연결을 확인하세요. 자동매매 상태를 다시 불러옵니다.');
    setTimeout(()=>{if(token===epoch&&page==='studio')updateBoard(token)},5000)
   }
  }
 }
 function arm(){
  const b=board,selected=b.eligible;
  let reason=!b.connected?'토스증권 계좌를 연결하세요.':!b.enabled?'계좌 연결 화면에서 예산을 입력하고 주문 잠금을 해제하세요.':b.paused?'토스증권 장부에서 주문 잠금을 해제하세요.':!selected.length?'먼저 자동 분석 대상 종목을 검색하세요.':!b.economy.live?'거시 지표 갱신을 기다려 주세요.':'';
  layer('실계좌 자동매매 설정',`<p class="warn">시작하면 매수와 매도가 건별 확인 없이 토스증권으로 전송됩니다. 일반 검색 화면의 직접 매수와 별도로 동작합니다.</p>
   ${kv('대상 계좌',esc(b.mask||'미연결'))}
   ${kv('자동 분석 종목',selected.length?selected.map(esc).join(', '):'없음')}
   ${kv('토스 설정 1회 매수 한도',money(b.limit))}
   ${MyBrain.brains().length?`<label class="field">매매에 쓸 두뇌<select id="armBrain" form="autoForm" name="brain"><option value="">기본 초파리 군집</option>${MyBrain.brains().map(x=>`<option value="${esc(x.id)}">${esc(x.name)}</option>`).join('')}</select></label><div id="armRules" aria-live="polite"></div>`:''}
   ${b.remaining!=null?kv('이번 연결의 남은 매수 예산',money(b.remaining)):''}
   <p>이번 실행 중 매수 원금의 누적 상한입니다. 거시 상황에 따라 최대 70~80%, 종목당 20%를 사용합니다. 달러는 주문 시점 기준으로 환산하며 비용·환율 차이가 발생할 수 있습니다. 매도한 금액은 다시 쓰지 않습니다.</p>
   <p>이번에 승인한 목록에서만 주문합니다. 이전 자동매매로 산 주식도 대상입니다. 직접 매수한 수량은 자동 매도하지 않습니다. 한 번에 두 주 이상 살 수 있으면 첫 매수에 한도의 절반을 사용합니다.</p>
   <p>매출·순이익이 전년 동기보다 모두 줄고 현금흐름 위험 보도가 감지되면 매도합니다. 두 실적이 예상치의 ±5% 이내이면 보유합니다. 모두 예상치를 5% 넘게 웃돌고 위험이 감지되지 않으면 추가매수를 검토합니다. 뉴스 문구의 자동 분류에는 오류가 있을 수 있습니다.</p>
   <p>중지, 주문 잠금, 서버 재시작 시 신규 자동 주문을 멈춥니다. 브라우저 창만 닫으면 서버는 계속 실행됩니다. 이미 전송한 미체결 주문은 토스증권 장부에서 별도 취소해야 합니다.</p>
   ${reason?`<p class="warn">${reason}</p>${!b.connected||!b.enabled?'<a class="lineButton" href="/connect">토스증권 계좌 연결과 예산 설정</a>':!selected.length&&!b.paused?'<a class="lineButton" href="#home">종목 검색</a>':'<a class="lineButton" href="#research">토스증권 장부로 이동</a>'}`:
    `<form id="autoForm" data-symbols="${esc(selected.join(','))}"><label class="field">이번 실행의 매수 예산 (원)<input inputmode="numeric" autocomplete="off" name="budget" id="f_budget" value="${b.remaining??''}" pattern="[0-9]+" required></label>
    <p id="budgetInfo" aria-live="polite">${b.remaining!=null?`예산 ${money(b.remaining)} · 현재 거시 기준 최대 ${money(Math.floor(b.remaining*b.economy.exposure))} · 종목당 최대 ${money(Math.floor(b.remaining/5))}`:'원화 예산을 입력하면 매수 한도가 표시됩니다.'}</p>${field('confirm','‘자동매매 시작’을 입력해 승인하세요.','','input')}<button type="submit" class="danger">실계좌 자동매매 시작</button></form>`}`,true)
 }
 async function startSession(form){
  const button=form.querySelector('button');button.disabled=true;
  try{S=await call('activate',{...Object.fromEntries(new FormData(form)),symbols:form.dataset.symbols.split(',')});closeLayer();render();toast('실계좌 자동매매를 시작했습니다.')}finally{button.disabled=false}
 }
 document.addEventListener('click',async e=>{
  if(!e.target.closest('#finder')&&$('#suggest')){$('#suggest').hidden=true;lookupId++}
  const btn=e.target.closest('[data-go]');if(!btn)return;
  const [cmd,v,k]=btn.dataset.go.split(':');
  try{
   switch(cmd){
    case 'open':closeLayer();await openSymbol(v,k);break;
    case 'again':render();break;
    case 'retry':S=await call('collect',{symbol:sym});render();break;
    case 'pick':navigateHash('#company/'+v+'/analyze');break;
    case 'tab':closeLayer();navigateHash('#company/'+sym+'/'+v);break;
    case 'arm':arm();break;
    case 'stop':S=await call('deactivate');render();toast('자동매매를 중지했습니다. 미체결 주문은 별도로 확인하세요.');break;
    case 'credit':layer('초파리 뇌 시각화',`<p>Janelia FlyEM의 Male CNS 자료에 수록된 초파리 뇌를 사용했습니다. 빛의 흐름은 신경 활동을 설명하기 위해 만든 시각 효과입니다. 실시간 생체 측정이나 매매 신호를 나타내지 않습니다.</p>
      <p>${safeLink('https://male-cns.janelia.org/','Janelia Male CNS')} · ${safeLink('https://male-cns.janelia.org/_static/dimorphic-brain-only.png','원본')} · ${safeLink('https://creativecommons.org/licenses/by/4.0/','CC BY 4.0')}</p>`);break;
    case 'menu':layer('메뉴',`<div class="studioMenu"><a href="#home">기업 검색</a><a href="/me">내 정보와 로그아웃</a><a href="/arena">10분 시험장</a><a href="/cash">실전 매매</a><a href="/account">내 모의 계좌</a><a href="/week">7일 자동 모의투자</a><a href="#auto">토스증권 자동 트레이딩</a><a href="#usage">모델 사용량과 비용</a><a href="#research">토스증권 장부</a><a href="#desk">모의투자 · 초파리 군집</a>${step('sources','자료 연결')}${step('broker','토스증권 연결')}<a href="/docs/features.html" target="_blank">기능정의서 ↗</a></div>`);break;
    case 'list':layer('관심 종목',`<div class="studioMenu">${Object.values(S.stocks).map(o=>bn('open:'+o.market+':'+o.symbol,esc(label(o))+' · '+o.symbol)).join('')||'<p>검색한 종목이 여기에 표시됩니다.</p>'}<a href="#research">종목 관리 ↗</a></div>`);break;
    case 'studies':Studies.editor(detail.bars.length>=18,()=>{if(tab==='stock'&&$('#companyContent'))$('#companyContent').innerHTML=company(detail)});break;
    case 'year':yearDetail(+v);break;
    case 'channel':filters=v;shown=12;$('#companyContent').innerHTML=company(detail);$('.filterRow .on')?.scrollIntoView({block:'nearest',inline:'nearest'});break;
    case 'more':shown+=12;$('#companyContent').innerHTML=company(detail);break;
    case 'article':article(v);break;
    case 'newsInfo':layer('출처별 수집 상태',`<p>긴급 소식은 빨간색으로 맨 위에 표시합니다. 실적·인수·주요 공시는 노란색, 나머지는 검은색입니다. 보도 문구로 분류하므로 실제 중요도와 다를 수 있습니다.</p>${Object.entries(detail.feed.sources).map(([key,value])=>kv(esc(key),esc(value))).join('')}<p>매체의 공개 RSS, Google 뉴스의 발행사별 제목, 기업 공시를 사용합니다. 기사 본문이 제공되지 않으면 기업 분석 자료를 함께 보여 줍니다.</p>${bn('newsRefresh','새로고침','lineButton')}`);break;
    case 'newsRefresh':closeLayer();loadDetail(++epoch,true);break;
    case 'minute':btn.disabled=true;shortInfo=(await call('minutes',{symbol:sym})).short;
     if(!shortInfo)toast('완료된 분봉이 부족합니다.');
     else $('#companyContent').innerHTML=company(detail);break;
    case 'evidence':stockDetail(sym);break;
    case 'buy':
     S=await request('/api/state?mode=toss');
     if(!S.broker.connected||S.paused||!S.broker.enabled){
       layer('직접 매수',`<p>토스증권 계좌 연결과 실주문 설정, 주문 잠금 해제를 확인하세요. 아직 전송된 주문은 없습니다.</p><a class="lineButton" href="/connect">내 계좌와 예산 설정</a> <a href="#research" class="lineButton">토스증권 장부로 이동</a>`)
     }else orderForm(sym,null,'BUY');break;
   }
  }catch(err){toast(err.message)}finally{btn.disabled=false}
 });
 return {render}
})();
