'use strict';
const $=s=>document.querySelector(s);
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num=(x,n=2)=>Number(x).toLocaleString('ko-KR',{maximumFractionDigits:n});
const money=(x,m='KR')=>m==='US'?'$'+num(x,4):num(x,0)+'원';
const pct=(x,d=2)=>x==null?'—':(x>0?'+':'')+(x*100).toFixed(d)+'%';
const tone=x=>x>0?'pos':x<0?'neg':'flat';
const ret=x=>`<b class="${tone(x)}">${pct(x)}</b>`;
const dstr=s=>s?.slice(0,10).replaceAll('-','. ')||'—';
const step=(action,text,cl='',attr='')=>`<button data-act="${action}" class="${cl}" ${attr}>${text}</button>`;
const openBtn=(action,desc='자세히 보기')=>step(action,icon('right',17),'icon',`aria-label="${desc}"`);
const chip=(label,cl='')=>`<span class="tag ${cl}">${esc(label)}</span>`;
const empty=(msg,action='')=>`<div class="empty">${esc(msg)}${action}</div>`;
const modes={'demo':'모의투자','toss':'토스증권'};
const tabs={dash:['대시보드','home'],flies:['초파리 군집','fly'],stocks:['종목 분석','stock'],reports:['전략 보고서','report'],orders:['주문·체결','trade'],events:['진화 기록','clock'],settings:['설정','gear']};
const periods={month:'이번 달',quarter:'이번 분기',total:'누적'};
let S,C,mode='demo',page='dash',term='21',period='month',market='ALL',read='all',filter='active',busy=false,preview=null,toastTimer,activeId,chartValues;
const alive=()=>S.flies.filter(f=>!f.dead);
const byid=id=>S.flies.find(f=>f.id===+id);
const bykey=k=>S.stocks[k];
const unread=()=>S.reports.filter(x=>!x.read).length;
const badge=()=>unread()?`<span class="count">${unread()}</span>`:'';
const pick=(group,values,current)=>`<div class="switch">${Object.entries(values).map(([k,label])=>step(group+':'+k,label,k===current?'picked':'')).join('')}</div>`;
function toast(msg){
 $('#toast').textContent=msg;$('#toast').classList.add('visible');
 clearTimeout(toastTimer);toastTimer=setTimeout(()=>$('#toast').classList.remove('visible'),3800)
}
async function request(url,opts={}){
 const r=await fetch(url,opts),data=await r.json();
 if(!r.ok)throw new Error(data.error||'요청에 실패했습니다.');
 return data;
}
async function refresh(){
 S=await request('/api/state?mode='+mode);render();
}
async function act(action,body={}){
 if(busy)throw Error('이전 작업을 처리 중입니다.');
 busy=true;document.body.classList.add('busy');
 try{
  const r=await request('/api/action',{method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':C.token},body:JSON.stringify({mode,action,...body})});
  if(r.preview)return r;
  S=r;render();
 }finally{busy=false;document.body.classList.remove('busy')}
}
function navigate(next){
 closeLayer();page=next;render();window.scrollTo(0,0);document.body.classList.remove('openNav');
}
function render(){
 if(page==='studio'){Studio.render();return}
 document.body.classList.remove('explore');
 const sim=mode==='demo';
 document.title=tabs[page][0]+' · 브레인 트레이딩';
 $('#app').innerHTML=`
 <div id="scrim" data-act="menu"></div>
 <aside>
 <button class="brand" data-act="nav:dash"><img src="/fly.svg" width="39" alt=""><span>브레인 트레이딩<small>Brain trading</small></span></button>
 <button class="mode" data-act="mode"><i class="${sim?'':'liveIcon'}">${icon(sim?'flask':'wallet')}</i><strong>${modes[mode]}</strong>${icon('chevron',15)}</button>
 <nav>${Object.entries(tabs).map(([key,[label,ico]])=>`${key==='orders'?'<hr>':''}${step('nav:'+key,icon(ico,19)+label+(key==='reports'?badge():''),page===key?'active':'')}`).join('')}</nav>
 <a class="returnSearch" href="#home">${icon('search',16)}기업 검색으로</a>
 <div class="sideBottom">
 <a href="/docs/features.html" target="_blank" rel="noopener">${icon('book')}기능정의서 ${icon('up',14)}</a>
 ${step('broker',`<span class="dot ${S.broker.connected?'green':''}"></span><span>토스증권<small>${S.broker.connected?'연결됨 · '+esc(S.broker.mask):'연결 안 됨'}</small></span>${icon('right',15)}`,'broker')}
 </div>
 </aside>
 <main>
 <header><div class="row">${step('menu',icon('menu',22),'icon burger','aria-label="메뉴"')}<h1>${tabs[page][0]}</h1>
 ${chip(sim?'가상 시세':!S.broker.connected?'미연결':S.paused?'주문 정지':'실주문 가능',sim?'mint':'amber')}</div>
 <div class="row actions"><span class="date">${icon('cal',16)}${dstr(S.day)}</span>
 ${sim?step('advance:1',icon('play',13)+'1일 진행','primary split')+step('advanceMenu',icon('chevron',16),'primary splitR','aria-label="진행 기간 선택"'):step('refresh',icon('refresh',16)+(S.broker.connected?'동기화':'계좌 연결'),'primary')}
 </div></header>
 ${S.sessionAuto?.active?`<div class="liveInfo"><strong>실계좌 자동매매 중 · ${money(S.sessionAuto.used)} / ${money(S.sessionAuto.budget)}</strong><a class="danger" href="#auto">예산 확인 · 중지</a></div>`:''}
 ${sim?'':liveBanner()}
 <section id="page">${({dash:dashboard,flies:colony,stocks:stocksView,reports:reportsView,orders:ordersView,events:eventsView,settings:settings})[page]()}</section>
 </main>`;
 if(page==='dash') drawChart()
}
function liveBanner(){
 const b=S.broker;
 return `<div class="liveInfo"><div><strong>${b.connected?'토스증권 '+esc(b.mask):'실계좌 장부'}</strong>
 <span>${b.error?esc(b.error):!b.configured?'로컬에 API 키를 설정하면 시세와 잔고를 조회할 수 있습니다.':!b.connected?'연결 후 시세와 체결 내역을 동기화합니다.':(S.tick.slice(11,19)+' KST 동기화 · '+(b.enabled?(S.sessionAuto?.active?'자동 주문 허용':'자동매매 꺼짐'):'조회 전용'))}</span></div>
 ${b.enabled&&b.connected?step('pause',icon(S.paused?'play':'pause',14)+(S.paused?'주문 잠금 해제':'주문 정지'),S.paused?'outline':'danger'):step('broker','연결 안내','outline')}</div>`
}
function dashboard(){
 const best=[...alive()].sort((a,b)=>b.month-a.month)[0];
 const q=S.quarterly[0];
 return `<div class="dashGrid">
 <article class="panel chartPanel">
 <div class="row between"><h2>군집 수익률 ${step('about',icon('info',16),'icon hint','aria-label="수익률 계산 기준"')}</h2>${pick('term',{'21':'1개월','63':'3개월','126':'6개월',all:'전체'},term)}</div>
 <div class="big" id="chartNumber">—</div><div class="legend"><span><i></i>초파리 군집</span><span><i></i>동일 비중 비교군</span></div>
 <div id="graph"></div>
 </article>
 <article class="leader" data-act="fly:${best.id}">
 <div class="row between"><h2>${icon('crown',19)} 이달의 선두</h2>${step('fly:'+best.id,icon('up',17),'round','aria-label="선두 상세"')}</div>
 <div class="habitat"><div class="bio"><h3>${esc(best.name)}</h3><div class="subtle">${best.gen}세대 · ${leagueId(best)}</div><b>${S.curve.length?pct(best.month):'—'}</b></div>
 <div class="pix"><span>✦</span><span>✧</span><span>✦</span>${fly(best.id,true)}</div></div>
 <div class="meters">${meter('heart','번식 도파민',best.breed)}${meter('leaf','식량 도파민',best.food)}</div>
 </article>
 <article class="panel board">
 <div class="row between cardHead"><h2>초파리 순위 <small>${alive().length}마리</small></h2>${step('nav:flies','전체 보기 '+icon('right',14),'textButton')}</div>
 ${ranking(alive(),5)}
 </article>
 <div class="stack"><article class="panel brief">
 <div class="row between"><h2>새 전략 제안</h2>${openBtn('nav:reports','전략 전체 보기')}</div>
 ${S.reports.length?report(S.reports[0],true):empty('새 전략이 나오면 세 줄로 요약해 드립니다.')}
 </article>
 <article class="panel recap"><div class="row between"><h2>최근 진화 기록</h2>${openBtn('nav:events','진화 기록 보기')}</div>
 ${S.events.slice(0,3).map(eventLine).join('')||empty('첫 월간 평가 전입니다.')}</article></div></div>
 <footer>${mode==='demo'?'가상 종목과 모의 체결로 계산한 결과입니다. 실계좌와 분리되어 있습니다.':'배정 기준액 대비 앱 주문 성과입니다. 계좌 전체 평가액과 다를 수 있습니다.'}</footer>`
}
const leagueId=f=>'FLY-'+String(f.id).padStart(3,'0');
function meter(ico,label,value){
 return `<div class="meter ${ico}"><div class="row between"><span>${icon(ico,15)}${label}</span><b>${Math.round(value)}<small> / 100</small></b></div><div class="track"><div style="width:${Math.min(value,100)}%"></div></div></div>`
}
function drawChart(){
 const el=$('#graph');if(!el)return;
 const slice=term==='all'?S.curve:S.curve.slice(-(+term+1));
 if(slice.length<2){el.innerHTML=empty('두 거래일 이상 쌓이면 수익률을 표시합니다.');return}
 const values=slice.map(([d,a,b])=>[d,100*(a/slice[0][1]-1),100*(b/slice[0][2]-1)]);
 chartValues=values;
 const [date,change,bench]=values.at(-1);
 $('#chartNumber').innerHTML=`${pct(change/100)}<span class="delta ${tone(change-bench)}">비교군 대비 ${change>bench?'+':''}${(change-bench).toFixed(2)}%p</span>`;
 const W=Math.max(260,el.clientWidth),H=Math.max(145,el.clientHeight),top=12,bottom=H-29,left=42,right=W-10;
 const series=values.flatMap(d=>d.slice(1)),lo=Math.min(...series),hi=Math.max(...series);
 const span=Math.max(.01,hi-lo),tick=[.005,.01,.02,.05,.1,.2,.5,1,2,3,4,5,10,15,20,25,50,100].find(t=>t>=span/5)||Math.ceil(span/5);
 const min=Math.floor(lo/tick)*tick,max=Math.ceil(hi/tick)*tick||tick;
 const x=i=>left+i*(right-left)/(values.length-1),y=v=>bottom-(v-min)*(bottom-top)/(max-min);
 const path=k=>values.map((d,i)=>(i?'L':'M')+x(i).toFixed(2)+' '+y(d[k]).toFixed(2)).join('');
 let grid='';
 for(let v=min;v<=max+.0001;v+=tick){
   grid+=`<text x="0" y="${y(v)+4}">${+v.toFixed(3)}%</text><path d="M${left} ${y(v)}H${right}" stroke="${Math.abs(v)<.0001?'#cedbd8':'#e6ebe9'}" stroke-dasharray="${Math.abs(v)<.0001?'0':'3 4'}"/>`;
 }
 const n=Math.min(W<420?4:6,values.length);
 for(let i=0;i<n;i++){
  const j=Math.round((values.length-1)*i/(n-1));
  grid+=`<text text-anchor="${i===0?'start':i===n-1?'end':'middle'}" x="${x(j)}" y="${H-4}">${values[j][0].slice(5).replace('-','/')}</text>`
 }
 el.innerHTML=`<svg width="${W}" height="${H}" role="img" aria-label="기간별 군집 및 비교군 수익률 그래프"><defs><linearGradient id="shade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#26b793" stop-opacity=".23"/><stop offset="1" stop-color="#26b793" stop-opacity=".015"/></linearGradient></defs>
 ${grid}<path d="${path(1)}L${right} ${bottom}H${left}Z" fill="url(#shade)"/>
 <path d="${path(2)}" fill="none" stroke="#aab7bf" stroke-width="1.8" stroke-dasharray="5 4"/>
 <path d="${path(1)}" fill="none" stroke="#009875" stroke-width="2.7" stroke-linejoin="round" stroke-linecap="round"/>
 <circle cx="${right}" cy="${y(change)}" r="7" fill="#b5ebd9"/><circle cx="${right}" cy="${y(change)}" r="4" fill="#009875"/>
 <g id="marker" visibility="hidden"><path stroke="#699a90" stroke-dasharray="3 4" d="M0 ${top}V${bottom}"/><circle r="4.5" fill="#03886a" stroke="white" stroke-width="2"/></g></svg><div id="tooltip" hidden></div>`;
 el.onpointermove=e=>{
  const i=Math.max(0,Math.min(values.length-1,Math.round((e.clientX-el.getBoundingClientRect().left-left)*(values.length-1)/(right-left))));
  const [day,v,b]=values[i],tip=$('#tooltip'),marker=$('#marker');
  marker.setAttribute('visibility','visible');marker.setAttribute('transform','translate('+x(i)+' 0)');
  marker.querySelector('circle').setAttribute('cy',y(v));tip.hidden=false;
  tip.style.left=Math.max(0,Math.min(W-155,x(i)+12))+'px';
  tip.innerHTML=`${day}<br>군집　${pct(v/100)}<br>비교　${pct(b/100)}`
 };
 el.onpointerleave=()=>{$('#marker')?.setAttribute('visibility','hidden');if($('#tooltip'))$('#tooltip').hidden=true}
}
function spark(f){
 const seq=f.history.slice(-21).map(d=>d[1]);
 if(seq.length<2)return '—';
 const lo=Math.min(...seq),range=Math.max(...seq)-lo||1;
 const pts=seq.map((v,i)=>`${i*84/(seq.length-1)},${25-22*(v-lo)/range}`).join(' ');
 return `<svg viewBox="0 0 84 28" width="84" height="28"><polyline points="${pts}" fill="none" stroke="${seq.at(-1)>=seq[0]?'#16a481':'#6084ce'}" stroke-linejoin="round" stroke-width="1.8"/></svg>`
}
function avatar(f,caption=''){
 return `<div class="avatarBox"><i style="background:${colors[(f.id-1)%6][0]}20">${fly(f.id)}</i><div><strong>${esc(f.name)}</strong><small>${caption||f.gen+'세대'}</small></div></div>`
}
function ranking(flies,limit){
 const many=!limit;
 let list=[...flies].sort((a,b)=>b[period]-a[period]);if(limit)list=list.slice(0,limit);
 return `<div class="scroller"><table><thead><tr><th>순위</th><th>초파리</th><th>전략</th><th class="trend">최근 추이</th>
 ${many?'<th>번식</th><th>식량</th>':''}
 <th class="num">${step('rankMenu',periods[period]+' '+icon('chevron',13),'textButton')}</th></tr></thead><tbody>
 ${list.map((f,i)=>`<tr tabindex="0" data-act="fly:${f.id}"><td class="rank">${f.dead?'—':i+1}</td><td>${avatar(f)}</td><td>${esc(f.strategy)}</td><td class="trend">${spark(f)}</td>
 ${many?`<td>${Math.round(f.breed)}</td><td>${Math.round(f.food)}</td>`:''}<td class="num">${ret(f[period])}</td></tr>`).join('')}
 </tbody></table>${!list.length?empty('해당하는 초파리가 없습니다.'):''}</div>`
}
function colony(){
 return `<article class="panel board"><div class="row between cardHead"><h2>군집 구성</h2>${pick('filter',{active:'활동 '+alive().length,dead:'멸종 '+(S.flies.length-alive().length)},filter)}</div>
 ${ranking(S.flies.filter(f=>filter==='active'?!f.dead:f.dead))}</article>
 <footer>개체를 선택하면 계보와 신경망 신호, 보유 종목을 볼 수 있습니다.</footer>`
}
function report(r,short=false){
 return `<div class="story"><div class="row"><div class="storyIcon">${fly(S.flies.find(f=>f.name===r.fly)?.id||1)}</div><div><strong>${esc(r.fly)}의 ${esc(r.title)}</strong><small>${dstr(r.day)} · ${esc(r.reason)}</small></div>${!r.read?'<i class="newDot"></i>':''}</div>
 <ol>${r.lines.map(line=>`<li>${esc(line)}</li>`).join('')}</ol>
 ${short?'':`<div class="row end">${step('copy:'+r.id,icon('copy',15)+' 복사','textButton')}${r.read?chip('읽음'):step('read:'+r.id,icon('check',15)+' 읽음 표시','outline')}</div>`}</div>`
}
function reportsView(){
 return `<div class="row between subhead">${pick('read',{all:'전체 '+S.reports.length,new:'읽지 않음 '+unread()},read)}${step('read:all',icon('check',15)+' 모두 읽음','outline')}</div>
 <div class="cards">${S.reports.filter(r=>read==='all'||!r.read).map(r=>`<article class="panel">${report(r)}</article>`).join('')||empty('보고서가 없습니다.')}</div>`
}
function eventLine(e){
 return `<div class="event">${chip(e.kind,e.kind==='멸종'?'':'mint')}<strong>${esc(e.fly)}</strong><span>${esc(e.detail)}</span><small>${e.day.slice(5).replace('-','.')}</small></div>`
}
function eventsView(){
 return `<div class="two"><article class="panel"><h2>번식과 멸종</h2>${S.events.map(eventLine).join('')||empty('평가 전입니다.')}</article>
 <article class="panel"><h2>기간별 성적표</h2>${[...S.quarterly,...S.monthly].map(e=>`<details><summary>${e.period} · ${e.winner?esc(e.winner)+(e.loser?' 우승':' 번식'):'선정 보류'}</summary>
 ${e.loser?'<p>멸종 · '+esc(e.loser)+'</p>':'<p>월 수익률 기준 '+e.threshold+'%</p>'}
 ${e.ranks.map((r,i)=>kv((i+1)+'위 '+r.name,ret(r.value))).join('')}</details>`).join('')||empty('첫 결산 전입니다.')}</article></div>`
}


const collecting=o=>['queued','running'].includes(o.auto?.status);
const statusLabel=o=>({queued:'대기 중',running:'수집 중',error:'연결 확인'})[o.auto?.status]||o.analysis.action;
const safeLink=(uri,label)=>/^https:\/\//i.test(uri||'')?`<a href="${esc(uri)}" target="_blank" rel="noopener noreferrer">${esc(label)} ↗</a>`:esc(label);
function sourceHelp(){
 layer('자동 분석 자료 연결',`<p>종목을 등록하면 공개 자료부터 읽습니다. 기업별 수치는 입력하지 않아도 됩니다. API 권한이 필요한 자료는 이 Mac에서 한 번 연결하세요.</p>
 <h3>공시와 재무제표</h3>
 <p>${safeLink('https://huggingface.co/datasets/eddmpython/dartlab-data','DartLab 공개 자료')}에서 DART·SEC 재무제표, 임원, 부문별 매출과 국내 증권사 리포트 목록을 읽습니다. 수집 범위와 업데이트 시점은 종목마다 다릅니다.</p>
 <h3>자료 연결 설정.command</h3><p>프로젝트 폴더에서 위 파일을 실행하세요. 설정 후 ‘전체 갱신’을 누르면 새 키를 사용합니다. 키가 저장돼 있어도 조회 권한에 따라 결과가 다릅니다.</p>
 ${kv('OpenDART',S.providers.dart?'키 설정됨':'키 없음')}<p>${safeLink('https://opendart.fss.or.kr','OpenDART')} 원문에서 국내 임원·주요주주 장내 매매를 대조합니다. 보유 수량 변동만으로 거래를 추정하지 않습니다.</p>
 ${kv('FMP',S.providers.fmp?'키 설정됨':'키 없음')}<p>${safeLink('https://site.financialmodelingprep.com/datasets/analyst-ratings-tipranks','FMP × TipRanks')} 별점·의견·목표가와 미국 시세, 섹터, 내부자, 13F에 사용합니다. 데이터별 유료 권한이 필요할 수 있습니다.</p>
 ${kv('토스증권',S.broker.connected?'연결됨':'미연결')}<p>토스증권 연결 시 수정 일봉과 시세를 우선 사용합니다. 조회 전용으로도 가능합니다. 직접 주문은 건별로 확인합니다. 자동매매는 예산을 지정하고 별도로 켜야 합니다.</p>
 ${step('broker','토스증권 연결 안내','outline')}`,true)
}
function researchPanel(){
 const list=Object.values(S.stocks), autos=list.filter(o=>o.auto), active=autos.filter(collecting).length;
 const pending=autos.filter(o=>!collecting(o)&&o.analysis.done<o.analysis.steps.length).length;
 return `<article class="researchPanel panel">
 <div class="row between wrap"><h2>${icon('report',19)} 공시 자동 분석</h2><div class="row wrap">
 ${step('sources','자료 연결','outline')}${autos.length?step('collect',icon('refresh',14)+'전체 갱신','outline',active?'disabled':''):''}</div></div>
 <p>${active?'초파리들이 공시와 재무자료를 읽고 있습니다. 다른 화면으로 이동해도 계속합니다.':'종목을 추가하면 공시와 재무제표, 전문가 의견을 모아 6시간마다 다시 분석합니다.'}</p>
 <div class="dataRow"><span>자동 분석 <b>${autos.length}</b></span><span>수집 중 <b>${active}</b></span><span>자료 대기 <b>${pending}</b></span><span>매수 후보 <b>${autos.filter(o=>!collecting(o)&&o.analysis.buy).length}</b></span></div>
 <div class="sourceRow">${['DartLab 공개 자료',S.providers.dart?'OpenDART 키 설정':'OpenDART 키 없음',S.providers.fmp?'FMP 키 설정':'FMP 키 없음'].map((name,i)=>chip(name,i===0||!name.endsWith('없음')?'mint':'')).join('')}</div>
 </article>`
}
function stocksView(){
 const list=Object.values(S.stocks).filter(o=>market==='ALL'||market===o.market);
 const suggested=[['KR','005930','삼성전자'],['US','AAPL','애플']].filter(([m,k])=>!bykey(k)&&(market==='ALL'||market===m));
 return `${mode==='toss'?researchPanel():''}<div class="row between subhead">${pick('market',{ALL:'전체',KR:'국내 8단계',US:'미국 9단계'},market)}
 ${mode==='toss'?step('add',icon('plus',16)+'종목 추가','primary'):step('mode:toss','공시 자동 분석 '+icon('up',14),'primary')}</div>
 <article class="panel board">
 ${list.map(o=>`<button class="stockLine" data-act="stock:${o.symbol}"><span class="symbol">${o.market}</span><div><strong>${esc(o.name)}</strong><small>${o.symbol} · ${o.analysis.done}/${o.analysis.steps.length}단계${mode==='toss'?' · '+(o.auto?'자동':'직접 작성'):''}</small>
 ${o.auto?.checked?`<small>${esc(o.auto.checked.slice(5,16).replace('T',' '))} 확인 · 공시 ${o.dossier?.sources.length||0}건 · 의견 ${o.dossier?.opinions.length||0}건</small>`:''}</div>
 ${chip(statusLabel(o),collecting(o)||o.analysis.buy?'mint':o.analysis.exit||o.auto?.status==='error'?'amber':'')}${icon('right',17)}</button>`).join('')||empty('분석을 시작할 종목을 선택하세요.',`<div class="row wrap">${suggested.map(([m,k,n])=>step('quick:'+m+':'+k,icon('plus',14)+n,'outline')).join('')}</div>`)}
 </article><footer>${mode==='demo'?'가상의 기업과 재무자료입니다. 실제 종목은 공시 자동 분석을 선택하세요.':'공개 자료는 DartLab(CC BY 4.0)을 가공했습니다. 입력값이 빠지면 매수를 보류합니다. 자체 추정치와 공시를 함께 확인하세요.'}</footer>`
}
function dossier(o){
 const d=o.dossier,job=o.auto;
 if(!job)return '';
 if(collecting(o))return '<div class="summaryBox" data-watch="'+o.symbol+'">공시와 재무자료를 수집 중입니다. 완료되면 자동으로 갱신됩니다.</div>';
 if(job.status==='error')return `<p class="warn">${esc(job.message)} · 30분 후 자동 재시도</p>`;
 if(!d)return '';
 const scale=o.market==='KR'?1e8:1e6,unit=o.market==='KR'?'억원':'백만 달러';
 return `<section class="dossier"><div class="row between wrap"><strong>자동 수집 결과</strong><small>${esc(job.checked.slice(0,16).replace('T',' '))} KST</small></div>
 ${d.issues.length?`<div class="pendingList">${d.issues.map(x=>`<div>${esc(x)}</div>`).join('')}</div>`:''}
 <details><summary>공시 원문 <small>${d.sources.length}건</small></summary>${d.sources.map(x=>`<p>${esc(x.date)} · ${safeLink(x.url,x.title)}</p>`).join('')}</details>
 <details><summary>누적 실적과 현금흐름 <small>${unit}</small></summary>
 <div class="scroller"><table><thead><tr><th>회계기간</th><th>매출</th><th>순이익</th><th>영업 CF</th><th>희석 EPS</th></tr></thead><tbody>
 ${d.history.map(row=>`<tr><td>${esc(row.period)}</td>${[row.sales,row.profit,row.cfo,row.eps].map((x,i)=>`<td>${x==null?'—':num(x/(i===3?1:scale),2)}</td>`).join('')}</tr>`).join('')}</tbody></table></div><p>연초부터 해당 분기까지 누적 수치입니다. EPS는 주당 ${o.market==='KR'?'원':'달러'}입니다.</p></details>
 <details><summary>${o.market==='KR'?'증권사 리포트':'TipRanks 4점 이상 의견'} <small>${d.opinions.length}건</small></summary>
 ${d.opinions.map(x=>`<p>${esc(x.date)} · ${esc(x.name)} · ${esc(x.opinion)}<br>${safeLink(x.url,x.title||('별점 '+x.rating+' / 5 · 목표가 $'+x.target))}</p>`).join('')||'<p>조건에 맞는 의견을 확인하지 못했습니다.</p>'}</details>
 ${d.comparables.length?`<details><summary>비교사 선행 PER <small>자체 추정</small></summary>
 ${d.comparables.map(x=>kv(esc(x.symbol)+' · '+esc(x.priceDate),num(x.per)+'배')).join('')}</details>`:''}
 <p class="attribution">${safeLink('https://huggingface.co/datasets/eddmpython/dartlab-data','DartLab')} · ${safeLink('https://creativecommons.org/licenses/by/4.0/','CC BY 4.0')} · 재무 항목을 표준화하고 성장률과 전망치를 계산했습니다. 확인 단계 수는 입력값 검사 결과입니다.</p></section>`
}
function kv(key,val){return `<div class="kv"><span>${esc(key)}</span><strong>${val}</strong></div>`}
function assessmentSummary(o){
 if(collecting(o))return '';
 const a=o.analysis,r=o.research;
 if(!o.dossier||a.failed||a.done===a.steps.length)return a.reasons.map(x=>`<p>${esc(x)}</p>`).join('');
 const missing=a.steps.flatMap((step,i)=>step.errors.length?[i+1]:[]);
 const changes=[['매출',r.salesGrowth],['순이익',r.profitGrowth]].filter(([,v])=>v!=null)
  .map(([k,v])=>k+' '+pct(+v/100)).join(' · ');
 return (changes?kv('전년 동기 대비',changes):'')+(r.cfo!=null&&r.capex!=null?kv('누적 간이 FCF',money(+r.cfo-r.capex,o.market)):'')+
  `<p>${a.done}/${a.steps.length}단계 확인 · ${missing.join('·')}단계에 필요한 자료가 부족해 매수를 보류합니다.</p>`
}
function stockDetail(k){
 const o=bykey(k),a=o.analysis,t=a.tech,v=a.valuation,m=o.market,f=a.financial,usd=m==='US',r=o.research;
 const moneyOf=x=>money(x,m);
 const amount=o.price?moneyOf(o.price):'시세 미연결';
 const parts=[
  `<div class="row between"><h2>${esc(o.name)} · ${k}</h2>${chip(statusLabel(o),a.buy?'mint':'')}</div>`,
  `<div class="summaryBox">${kv(o.dossier&&!S.broker.connected?esc(o.dossier.priceSource)+' 참고가 · '+esc(o.dossier.priceDate||'시세 없음'):'현재가',amount)}${v?kv('적정가',moneyOf(v.base))+kv('기준 상승여력',ret(v.upside)):kv('적정가','산정 보류')}
  ${assessmentSummary(o)}</div>`,
  `<div class="row wrap">${mode==='toss'?step('collect:'+k,icon('refresh',14)+(o.auto?'다시 수집':'자동 분석 시작'),'primary',collecting(o)?'disabled':''):''}
  ${step('edit:'+k,icon('report',16)+'근거 입력·수정',mode==='toss'?'outline':'primary')}
  ${mode==='toss'?step('order:'+k,'주문 검토','outline')+step('remove:'+k,'목록에서 제거','textButton'):''}</div>`,
  dossier(o),
  `<h3>분석 상세 <small>${a.done} / ${a.steps.length}단계 확인</small></h3>
  <p>${esc(r.basis||'자료 기준 미입력')}<br>기준일 ${dstr(esc(r.asof))} · 다음 점검일 ${dstr(esc(r.review))}</p>`
 ];
 a.steps.forEach((item,i)=>{
  let more='';
  if(i===2&&usd&&a.extra.sector)more=kv('섹터 의견',a.extra.sector)+(r.leader!=='기타'&&+r.sector<+r.sp?'<p class="note">주도·추격 섹터라도 3개월 수익률이 S&P 500보다 낮으면 관망합니다.</p>':'');
  if(i===3&&f.current!=null)more=kv('유동비율',num(f.current)+'%')+kv('간이 FCF',num(f.fcf))+(usd?kv('현금흐름 +, −, −',f.supportive?'충족':'추가 검토'):kv('채권 회수 일수',num(f.dso)+'일'));
  if(i===4&&v)more=`${kv('주 평가법',v.method)}${kv('현재 가치 범위',moneyOf(v.low)+' ~ '+moneyOf(v.high))}${kv('안전마진',pct(v.margin))}${kv('보수 시나리오 등락',pct(v.downside))}
    <details><summary>산출 과정</summary><p>${v.how}</p>
    ${kv('비교 표본',v.n+'개사 '+(usd?'(자사 포함)':'(자사 제외)'))}
    ${kv('산술 / 기하 / 중앙값',[v.average,v.geo,v.median].map(x=>num(x)).join(' / '))}
    ${kv('자사 포함 중앙값 / 5년 평균',num(v.included)+' / '+(v.history?num(v.history):'N/A'))}
    ${kv(v.method==='PBR'?'정당화 PBR':'배수 ÷ 성장률',v.ratio==null?'적용 제외':num(v.ratio))}
    <p>${v.method==='EV/EBITDA'?'(EBITDA × 배수 − 순청구권) ÷ 희석 주식수':'주당 전망치 × 평가 배수'} · 다음 해 전망을 사용한 상대가치</p>
    <div class="scroller"><table><thead><tr><th>실적연도</th><th>보수</th><th>기준</th><th>낙관</th></tr></thead><tbody>
    <tr><td>배수</td>${v.band.map(n=>'<td>'+num(n,3)+'</td>').join('')}</tr>
    ${v.matrix.map((row,j)=>`<tr><td>${v.year+j+1}E</td>${row.map(n=>'<td>'+moneyOf(n)+'</td>').join('')}</tr>`).join('')}</tbody></table></div>
    <p>산술·기하·5년 배수 적용값 (5년 자료가 없으면 생략)</p>${v.comparison.map((row,j)=>kv(v.year+j+1+'년 기준',row.map(n=>moneyOf(n)).join(' / '))).join('')}</details>`;
  if(i===5&&t)more=`${priceChart(o.bars,1)}${priceChart(o.bars,5)}
    ${kv('추세 / 이평선',t.trend+' · '+t.pattern)}${kv('5·10·50·100·200일선',t.ma.map(n=>num(n)).join(' / '))}
    ${kv('20일 평균 대비 거래량',num(t.volume)+'배')}
    ${kv('RSI / Stoch RSI / Stochastic',[t.rsi,t.srsi,t.sto].map(n=>num(n,1)).join(' / '))}
    ${usd?kv('추세 · 이평선 · 거래량',t.signals.join(' · '))+kv('종합 차트 의견',t.signal):''}
    ${usd&&t.signal==='보류'&&t.signals[2]==='매도'?'<p class="note">평균보다 적은 거래량으로 주가가 올랐습니다. 거래량만 매도 신호여서 종합 판단은 보류합니다.</p>':''}`;
  if(i===6&&usd&&a.extra.target)more=kv('4점 이상 목표가 평균',moneyOf(a.extra.target))+kv('매수 / 중립 / 매도',a.extra.opinions.join(' / '));
  if(i===7&&!usd&&r.thesis)more=kv('훼손 조건',esc(r.thesis))+kv('주요 위험',esc(r.risks).replaceAll('\n','<br>'));
  if(usd&&i===7&&r.insider)more=kv('내부자 거래',esc(r.insider));
  if(usd&&i===8&&r.flow)more=kv('보유 기관 / 규모',num(r.institutions)+'곳 · '+moneyOf(r.invested))+kv('기관 순거래',esc(r.flow));
  parts.push(`<details><summary><span class="${item.errors.length?'muted':'ok'}">${i+1}.</span> ${item.title} <small>${item.errors.length?'자료 필요':'확인'}</small></summary><p>${item.hint}</p>
   ${item.note?`<p class="note">${esc(item.note)}</p>`:''}
   ${item.errors.length?`<p class="warn">${esc(item.errors.join(' · '))}</p>`:''}
   ${more}${mode==='toss'&&/^https?:\/\//i.test(item.source)?`<a href="${esc(item.source)}" target="_blank" rel="noopener noreferrer">근거 열기 ↗</a>`:''}</details>`);
 });
 parts.push(`<a class="notion" target="_blank" rel="noopener noreferrer" href="${C.sources[m]}">Notion 원칙 원문 ↗</a>`);
 layer('종목 분석',parts.join(''),true)
}
function priceChart(bars,n){
 const values=(n===1?bars:[...new Map(bars.map(b=>[Math.floor((Date.parse(b[0]) / 86400000 + 3)/7),b])).values()]).slice(-60).map(b=>b[1]);
 const lo=Math.min(...values),hi=Math.max(...values);
 const d=values.map((v,i)=>`${i?'L':'M'}${i*400/(values.length-1)},${61-55*(v-lo)/(hi-lo||1)}`).join(' ');
 return `<small>${n===1?'일별 종가':'주별 마지막 종가'} · ${num(lo)} ~ ${num(hi)}</small><svg class="miniChart" viewBox="0 0 400 68"><path d="${d}" stroke="#068d6c" stroke-width="2" fill="none"/></svg>`
}
function field(key,label,value='',kind='text',placeholder=''){
 const attrs=`name="${key}" id="f_${key}"`;
 const input=Array.isArray(kind)?`<select ${attrs}><option value="">선택</option>${kind.map(x=>`<option ${x===value?'selected':''}>${esc(x)}</option>`).join('')}</select>`:
 ['note','text','three','analyst'].includes(kind)?`<textarea ${attrs} rows="${kind==='text'?2:3}" placeholder="${esc(placeholder)}">${esc(value)}</textarea>`:
 `<input ${attrs} type="${kind==='date'?'date':'text'}" value="${esc(value)}" placeholder="${esc(placeholder)}" autocomplete="off">`;
 return `<label class="field">${esc(label)}${input}</label>`
}
function editStock(k){
 const o=bykey(k),m=o.market,r=o.research;
 let fields=`<form id="research" data-symbol="${k}"><div class="formGrid">${field('asof','분석 기준일',r.asof||S.day,'date')}${field('review','다음 점검일',r.review,'date')}</div>
 ${field('basis','자료 기준 · 단위 · 실적 발표일 · 연결 여부',r.basis)}`;
 C.steps[m].forEach(([title,hint],i)=>{
  const note=r.notes?.[i+1]||{};
  const dataFields=C.fields[m].filter(x=>x[0]===i+1);
  fields+=`<details ${i===0?'open':''}><summary>${i+1}. ${title}</summary><p>${hint}</p>
   ${field('note'+(i+1),'검토 결과 · 사실과 추정 구분',note.text,'note')}
   ${field('url'+(i+1),'근거 자료 URL',note.url,'url','https://')}
   <div class="formGrid">${dataFields.map(([,key,label,kind])=>`<div data-kind="${Array.isArray(kind)?'choice':kind}">${field(key,label,r[key],kind,kind==='analyst'?'4.5,매수,150':kind==='list'||kind==='ev'?'쉼표로 구분':'')}</div>`).join('')}</div></details>`
 });
 fields+=`<div class="row sticky"><button class="primary" type="submit">저장하고 다시 분석</button>${step('stock:'+k,'취소','outline','type="button"')}</div></form>`;
 layer(esc(o.name)+' · 분석 근거',`${o.auto?'<p class="warn">직접 저장하면 이 종목의 자동 갱신을 멈추고 수집 결과를 작성한 내용으로 교체합니다.</p>':''}<p>작성 중에도 저장할 수 있습니다. 자료가 부족하면 신규 매수를 보류합니다. 수치는 천 단위 구분 없이 입력하세요.</p>
 <div class="row wrap">${step('export:'+k,icon('download',15)+'입력 양식 저장','textButton')}
 <label class="textButton fileLabel">JSON 불러오기<input type="file" id="import" accept=".json" hidden></label></div>`+fields,true);
 foldFields();
}
function foldFields(){
 const method=$('#f_method')?.value;
 document.querySelectorAll('[data-kind]').forEach(el=>{
    const type=el.dataset.kind;
    el.hidden=((type==='ev'||type==='evRatio')&&method!=='EV/EBITDA')||(type==='pbr'&&method!=='PBR')
 })
}
function gather(){
 const form=$('#research'),k=form.dataset.symbol;
 const data=Object.fromEntries(new FormData(form));data.notes={};
 C.steps[bykey(k).market].forEach((_,i)=>{
  const n=i+1;data.notes[n]={text:data['note'+n],url:data['url'+n]};delete data['note'+n];delete data['url'+n]
 });return data
}
function flyDetail(id){
 const f=byid(id),kvs=Object.entries(f.positions);
 const candidates=f.plan.map(p=>`<div class="position"><button class="textButton" data-act="stock:${p.symbol}">${esc(bykey(p.symbol).name)} ${icon('right',14)}</button>
 <small>주식 회로 ${p.tank} · FAFB ${p.fafb}</small><b>${p.score.toFixed(3)}</b>
 ${mode==='toss'?step('order:'+p.symbol+':'+id+':BUY','매수 검토','outline'):''}</div>`).join('');
 layer('초파리 상세',`<div class="profile">${avatar(f,leagueId(f)+' · '+f.gen+'세대 · '+f.strategy)}${chip(f.dead?'멸종':'활동 중',f.dead?'':'mint')}</div>
 <div class="summaryBox">${kv('이번 달',ret(f.month))}${kv('이번 분기',ret(f.quarter))}${kv('생애 수익률',ret(f.total))}
 ${kv('기준 자본 / 평가액',money(f.base)+' / '+money(f.nav))}</div>
 ${meter('heart','번식 도파민',f.breed)}${meter('leaf','식량 도파민',f.food)}
 <h3>계보와 학습</h3>${kv('부모 / 자손',esc(f.parent||'창립 개체')+' / '+f.children+'마리')}
 ${kv('탄생'+(f.dead?' / 멸종':''),f.born+(f.dead?' / '+f.dead:''))}
 ${kv('원본 회로','league_v8 · a'+String(f.root).padStart(4,'0'))}
 ${kv('학습 횟수 / 학습 동기',f.updates+'회 / '+f.drive+'점')}
 ${kv('추세 · 가치 · 방어 · 성장',f.weights.join(' / ')+'%')}
 ${kv('재평가 / 최대 종목',f.frequency+'거래일 / '+f.slots+'개')}
 <h3>보유 종목</h3>${kvs.map(([k,q])=>`<div class="position"><span>${esc(bykey(k)?.name||k)} · ${q}주</span>${mode==='toss'?step('order:'+k+':'+id+':SELL','매도 검토','outline'):''}</div>`).join('')||empty('보유 종목이 없습니다.')}
 <h3>매수 후보와 종합 점수</h3>${candidates||empty('현재 매수 후보가 없습니다.')}`,true)
}


const orderStatus={PENDING:'접수',PENDING_CANCEL:'취소 대기',PARTIAL_FILLED:'부분 체결',FILLED:'체결',CANCELED:'취소',REJECTED:'거절',SUBMITTING:'전송 확인 필요',UNKNOWN:'접수 확인 필요'};
function ordersView(){
 const a=S.assets;
 return `${mode==='toss'?`<div class="two"><article class="panel"><h2>현금 매수 가능 금액</h2>
 ${a?kv('원화',money(a.cash.KRW))+kv('달러',money(a.cash.USD,'US')):empty('계좌를 연결하세요.')}</article>
 <article class="panel"><h2>토스증권 보유 주식</h2>${a?.holdings.map(h=>kv(h.symbol,esc(h.quantity)+'주 · '+money(h.lastPrice,h.currency==='USD'?'US':'KR'))).join('')||empty('조회한 보유 종목이 없습니다.')}</article></div>
 <article class="panel orderLog"><div class="row between"><h2>실계좌 주문</h2>${step('nav:stocks','종목 분석으로 '+icon('arrow',15),'outline')}</div>
 ${S.orders.map(o=>`<details><summary>${o.day.slice(0,10)}　${esc(o.symbol)} · ${o.side==='SELL'?'매도':'매수'}　${o.filled} / ${o.qty}주　${esc(orderStatus[o.status]||o.status)}</summary>
 ${kv('개체 / 지정가',esc(o.fly)+' / '+money(o.price,o.market))}${kv('누적 체결금 / 비용',money(o.amount,o.market)+' / '+money(o.cost,o.market))}
 ${o.automatic?kv('자동매매 · '+esc(o.decision),esc(o.period)+' · '+esc(o.explanation)):'<p>직접 승인 주문</p>'}
 <p>요청 ID　${esc(o.id)}<br>주문 ID　${esc(o.brokerId||'미확인')}</p>
 ${['SUBMITTING','UNKNOWN'].includes(o.status)?step('match:'+o.id,'토스 원주문 대조','outline'):['PARTIAL_FILLED','PENDING'].includes(o.status)?step('cancel:'+o.id,'미체결 취소 요청','outline'):''}</details>`).join('')||empty('전송한 주문이 없습니다.')}</article>`:''}
 <article class="panel board"><div class="row between cardHead"><h2>${mode==='toss'?'실제':'모의'} 체결 내역 <small>최근 500건</small></h2></div><div class="scroller"><table>
 <thead><tr><th>일자</th><th>초파리</th><th>종목</th><th>구분</th><th class="num">수량</th><th class="num">체결가</th><th class="num">비용</th></tr></thead>
 <tbody>${S.trades.map(t=>`<tr><td>${esc(t.day.slice(0,10))}</td><td>${esc(t.fly)}</td><td>${esc(bykey(t.symbol)?.name||t.symbol)}</td><td>${chip(t.side==='BUY'?'매수':'매도',t.side==='BUY'?'mint':'blue')}</td><td class="num">${num(t.qty)}주</td><td class="num">${money(t.price,t.market)}</td><td class="num">${money(t.fee,t.market)}</td></tr>`).join('')}</tbody></table></div>
 ${S.trades.length?'':empty('체결된 주문이 없습니다.')}</article>`
}
function orderForm(key,id,direction='BUY'){
 const o=bykey(key);
 const eligible=S.flies.filter(f=>direction==='BUY'?!f.dead&&f.plan.some(p=>p.symbol===key):f.positions[key]);
 const form=`<form id="order" data-symbol="${key}" data-side="${direction}"><label class="field">배정할 초파리<select name="flyId">${eligible.map(f=>`<option value="${f.id}" ${+id===f.id?'selected':''}>${esc(f.name)} · 보유 ${f.positions[key]||0}주 · 남은 배정액 ${money(f.cash)}</option>`).join('')}</select></label>
 <div class="formGrid">${field('qty','주문 수량 (주)','1','number')}${field('price','지정가 ('+(o.market==='US'?'USD':'KRW')+')',o.price,'number')}</div>
 ${direction==='BUY'&&S.broker.remaining!=null?`<p>이번 연결의 남은 매수 예산 <strong>${money(S.broker.remaining)}</strong> · 수수료와 환율 차이 별도</p>`:''}<p>토스증권 현금 지정가 · 당일 유효. 다음 화면에서 금액과 계좌를 확인합니다.</p><button class="primary" type="submit">주문 미리보기</button></form>`;
 layer('실주문 검토',`<h2>${esc(o.name)} · ${key}</h2><p>실제 계좌 장부 · ${esc(S.broker.mask)}</p>
 ${pick('side',{BUY:'매수',SELL:'매도'},direction)}
 ${eligible.length?form:empty(direction==='BUY'?'이 종목을 매수 후보로 선택한 개체가 없습니다.':'앱에서 체결한 보유 수량이 없습니다.')}`);
 activeId=key
}
function confirmForm(r){
 const o=r.preview;preview=r;
 layer('토스증권 실주문 최종 확인',`<p class="warn">실제 금액이 사용됩니다. 45초 안에 확인하세요.</p>
 ${kv('종합매매 계좌',esc(o.mask))}${kv('개체',esc(o.fly))}${kv('종목 / 방향',esc(o.symbol)+' · '+(o.side==='BUY'?'매수':'매도'))}
 ${kv('수량 × 지정가',o.qty+'주 × '+money(o.price,o.market))}${kv('주문금액',money(o.qty*o.price,o.market))}${kv('원화 환산 · 비용 제외',money(o.total))}
 <form id="confirm">${field('confirm','전송하려면 “실제 주문”을 입력하세요.','','input')}<button class="danger" type="submit">실제 지정가 주문 전송</button></form>`)
}
function settings(){
 return `<div class="two"><article class="panel"><h2>평가 설정</h2><form id="settings">${field('threshold','월간 번식 최소 수익률 (%)',S.threshold,'number')}
 <p>월 수익률이 플러스이고 기준 이상인 1위만 자손을 남깁니다. 분기에는 전 기간을 경험한 개체 중 최하위가 멸종하고 1위가 번식 +30, 식량 +25를 받습니다.</p>
 ${mode==='demo'?`<div class="formGrid">${field('feeKR','국내 편도 비용 (%)',S.feeKR,'number')}${field('feeUS','미국 편도 비용 (%)',S.feeUS,'number')}</div>`:''}
 <button type="submit" class="primary">설정 저장</button></form></article>
 <div class="stack"><article class="panel"><h2>계좌 연결</h2>${kv('토스증권',S.broker.connected?esc(S.broker.mask):'연결 안 됨')}
 ${kv('실주문 설정',S.broker.enabled?'사용':'잠금')}
 ${step('broker','연결 방법 보기 '+icon('right',14),'textButton')}</article>
 <article class="panel"><h2>투자 원칙과 문서</h2><div class="links">
 <a href="${C.sources.KR}" target="_blank" rel="noopener noreferrer">국내주식 기업분석 8단계 ↗</a>
 <a href="${C.sources.US}" target="_blank" rel="noopener noreferrer">미국 기업분석 9단계 ↗</a>
 <a href="/docs/features.html" target="_blank" rel="noopener">기능정의서 ↗</a>
 <a href="/docs/overview.svg" target="_blank" rel="noopener">시스템 개요도 ↗</a></div></article></div></div>`
}
function connectInfo(){
 const b=S.broker;
 layer('토스증권 연결',`<h2>${b.connected?'계좌 연결됨':b.configured?'로컬 키 설정됨':'로컬 키 설정 필요'}</h2>
 ${kv('인증과 계좌 조회',b.connected?'연결됨':b.configured?'인증 확인 필요':'키 설정 대기')}
 ${kv('실주문 기능',b.enabled?'사용 설정됨':'조회 전용')}
 ${kv('주문 상태',mode!=='toss'||!b.connected||!b.enabled||S.paused?'잠금':'잠금 해제')}
 ${kv('자동매매',S.sessionAuto?.active?'켜짐 · 예산 '+money(S.sessionAuto.budget):'꺼짐')}
 ${b.error?`<p class="warn">${esc(b.error)}</p>`:''}
 <p>토스증권 웹의 설정에서 Open API를 신청하고, 허용 IP를 등록한 뒤 발급받은 키를 이 Mac에서만 설정하세요.</p>
 <div class="readerTools"><a href="/connect" class="primary">${b.connected?'내 계좌 관리':'API 키 입력하고 계좌 연결'}</a></div>
 <p>이 Mac 전용 화면에서 Client ID와 Client Secret을 입력하세요. 채팅이나 공개 웹사이트에는 키를 보내지 마세요.</p>
 <p>계좌를 연결하면 시세·잔고와 주문 상태를 조회합니다. 실주문 설정과 잠금 해제 후 직접 주문은 건별로 확인하고, 자동매매는 별도 화면에서 대상과 예산을 승인합니다.</p>
 <div class="links"><a href="https://developers.tossinvest.com/docs/auth" target="_blank" rel="noopener noreferrer">토스증권 공식 가이드 ↗</a></div>
 ${mode==='demo'?step('mode:toss','토스증권 장부로 이동','primary'):`<div class="readerTools"><a class="primary" href="#research">토스증권 장부</a>${S.sessionAuto?.active?'<a href="#auto">자동매매 확인</a>':step('reload','설정 다시 읽고 연결','outline')}</div>`}`)
}
function layer(title,body,wide=false){
 $('#layers').innerHTML=`<div class="shade" data-act="close"></div><section class="layer ${wide?'drawer':''}" role="dialog" aria-modal="true">
 <div class="row between layerHead"><h2>${title}</h2>${step('close',icon('close',20),'icon','aria-label="닫기"')}</div>
 <div class="layerBody">${body}</div></section>`;
 document.body.classList.add('locked');$('.layerHead button').focus()
}
function closeLayer(){$('#layers').innerHTML='';document.body.classList.remove('locked')}
function optionList(title,options){
 layer(title,`<div class="options">${options.map(([act,label,note])=>step(act,`<div>${label}<small>${note}</small></div>${icon('right',16)}`)).join('')}</div>`)
}
document.addEventListener('click',async e=>{
 const btn=e.target.closest('[data-act]');if(!btn||busy)return;
 const [a,b,c,d]=btn.dataset.act.split(':');
 try{
 switch(a){
  case 'menu':document.body.classList.toggle('openNav');break;
  case 'close':closeLayer();break;
  case 'nav':navigate(b);break;
  case 'advanceMenu':optionList('모의 시세 진행',[['advance:1','1거래일','다음 모의 체결 확인'],['advance:5','5거래일','약 1주'],['advance:21','21거래일','약 한 달'],['advance:63','63거래일','약 한 분기']]);break;
  case 'advance':closeLayer();await act('advance',{count:+b});toast(b+'거래일을 진행했습니다.');break;
  case 'rankMenu':optionList('수익률 정렬',Object.entries(periods).map(([k,v])=>['period:'+k,v,'높은 수익률부터']));break;
  case 'period':period=b;closeLayer();render();break;
  case 'market':market=b;render();break;
  case 'filter':filter=b;render();break;
  case 'term':term=b;render();break;
  case 'read':if(b==='new'||b==='all'&&btn.closest('.switch')){read=b;render()}else{await act('read',{id:b==='all'?b:+b})}break;
  case 'copy':await navigator.clipboard.writeText(S.reports.find(p=>p.id===+b).lines.join('\n'));toast('세 줄을 복사했습니다.');break;
  case 'fly':flyDetail(b);break;
  case 'stock':stockDetail(b);break;
  case 'edit':editStock(b);break;
  case 'sources':sourceHelp();break;
  case 'quick':await act('add',{market:b,symbol:c});toast('자동 분석을 시작합니다.');break;
  case 'collect':
   if(b&&!bykey(b).auto&&!confirm('직접 작성한 내용을 자동 수집 자료로 교체할까요?'))break;
   await act('collect',b?{symbol:b}:{});
   if(b)stockDetail(b);
   toast('자동 분석을 시작합니다.');break;
  case 'broker':if(mode==='toss')location.assign('/connect');else connectInfo();break;
  case 'mode':
    if(b){closeLayer();mode=b;page=mode==='toss'?'stocks':'dash';market='ALL';document.body.classList.remove('openNav');await refresh();break}
    optionList('투자 장부 선택',[['mode:demo','모의투자','가상 종목 · 주문 전송 없음'],['mode:toss','토스증권','실제 종목 분석 · 실계좌 별도 연결']]);break;
  case 'reload':await act('reload');closeLayer();toast('로컬 키를 적용했습니다. 주문은 잠겨 있습니다.');break;
  case 'refresh':if(!S.broker.configured){connectInfo();break}closeLayer();await act('refresh');toast('계좌와 시세를 동기화했습니다.');break;
  case 'pause':if(!S.paused||confirm('실계좌 지정가 주문 검토를 시작할까요? 주문마다 최종 확인이 필요합니다.'))await act('pause',{paused:!S.paused});break;
  case 'order':orderForm(b,c,d);break;
  case 'side':orderForm(activeId,null,b);break;
  case 'cancel':if(confirm('이 주문의 미체결 잔량을 실제로 취소할까요?')){await act('cancel',{id:b});toast('취소 요청을 접수했습니다.')}break;
  case 'match':{const key=prompt('토스에서 확인한 원주문의 orderId를 입력하세요.');if(key)await act('match',{id:b,brokerId:key});break}
  case 'add':layer('종목 추가',`<form id="add"><label class="field">시장<select name="market"><option value="KR">국내주식</option><option value="US" ${market==='US'?'selected':''}>미국주식</option></select></label>
   ${field('symbol','종목코드 또는 티커','','input','005930 또는 AAPL')}
   <p>종목을 추가하면 공개 공시와 재무자료를 수집하고 6시간마다 갱신합니다. 주문은 전송하지 않습니다.</p><button class="primary" type="submit">자동 분석 시작</button></form>`);break;
  case 'remove':if(confirm('이 종목을 분석 목록에서 제거할까요?')){await act('remove',{symbol:b});closeLayer()}break;
  case 'export':{const blob=new Blob([JSON.stringify({symbol:b,market:bykey(b).market,research:gather()},null,2)],{type:'application/json'}),a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=b+'-research.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);break}
  case 'about':layer('수익률 계산 기준',`<p>활동 개체의 일별 평가 수익률을 동일한 비중으로 평균한 뒤 매일 복리로 연결합니다. 자손의 새 기준 자본은 수익으로 잡지 않습니다.</p><p>비교군은 각 종목을 최초 관찰 시점에 동일 금액으로 사서 보유한 경우입니다. 미국 종목은 원화로 환산합니다. 1·3·6개월은 21·63·126개 관측 구간입니다.</p>
  <p>모의 시세는 실제 시장 실적이 아닙니다. 실계좌 성과는 앱으로 체결한 포지션만 포함하며 입출금과 외부 매매는 제외합니다.</p>`);break;
 }
 }catch(err){toast(err.message)}
});
document.addEventListener('submit',async e=>{
 e.preventDefault();if(busy)return;
 const form=e.target,values=Object.fromEntries(new FormData(form));
 try{
 switch(form.id){
 case 'research':{const k=form.dataset.symbol;await act('research',{symbol:k,research:gather()});stockDetail(k);toast('분석을 저장했습니다.');break}
 case 'settings':await act('settings',values);toast('다음 평가부터 적용합니다.');break;
 case 'add':{market='ALL';await act('add',values);closeLayer();toast('자동 분석을 시작합니다.');break}
 case 'order':confirmForm(await act('preview',{symbol:form.dataset.symbol,side:form.dataset.side,...values,flyId:+values.flyId}));break;
 case 'confirm':{const token=preview.token;preview=null;closeLayer();await act('submit',{token,confirm:values.confirm});navigate('orders');toast('접수 결과를 확인하세요.');break}
 }
 }catch(err){toast(err.message);if(form.id==='confirm'){page='orders';await refresh()}}
});
document.addEventListener('change',async e=>{
 if(e.target.id==='f_method')foldFields();
 if(e.target.id==='import'&&e.target.files[0]){
  try{
   const doc=JSON.parse(await e.target.files[0].text()),k=$('#research').dataset.symbol;
   if(doc.symbol!==k||doc.market!==bykey(k).market||!doc.research)throw Error('동일 종목의 분석 JSON이 필요합니다.');
   const form=$('#research');
   for(const el of form.elements){
     if(!el.name)continue;
     const group=el.name.match(/^(note|url)(\d+)$/);
     el.value=group?doc.research.notes?.[group[2]]?.[group[1]==='note'?'text':'url']??'':doc.research[el.name]??'';
   }
   foldFields();toast('양식을 불러왔습니다. 검토 후 저장하세요.')
  }catch(err){toast(err.message)}
 }
});
document.addEventListener('keydown',e=>{
 if(e.key==='Escape'){closeLayer();document.body.classList.remove('openNav')}
 if(e.key==='Enter'&&e.target.matches('tr[data-act]'))e.target.click()
});
window.addEventListener('resize',drawChart);
let polling=false,lastPoll=0;
setInterval(async()=>{
 if(!S||polling||mode!=='toss'||busy||page==='settings'||page==='studio')return;
 const watch=$('[data-watch]')?.dataset.watch,old=S;
 if($('.layer')&&!watch)return;
 if(!watch&&!Object.values(S.stocks).some(collecting)&&Date.now()-lastPoll<30000)return;
 polling=true;lastPoll=Date.now();
 try{
  const next=await request('/api/state?mode=toss');
  if(S!==old||busy||mode!=='toss'||page==='settings'||($('.layer')&&(!watch||$('[data-watch]')?.dataset.watch!==watch)))return;
  S=next;render();
  if(watch&&$('[data-watch]')&&S.stocks[watch]&&!collecting(S.stocks[watch]))stockDetail(watch);
 }catch{lastPoll=0}finally{polling=false}
},2200);
(async()=>{try{
 if(location.hash==='#research'){mode='toss';page='stocks'}
 else if(location.hash!=='#desk'){mode='toss';page='studio'}
 C=await request('/api/config');await refresh()
}catch(err){$('#app').textContent=err.message}})();

