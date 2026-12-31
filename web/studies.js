'use strict';
const Studies=(()=>{
 const key='adam.studies.v1', schema={
   rsi:['RSI',true,'#e54852','RSI',{period:14}],
   sto:['스토캐스틱',true,'#2468db','Stochastic',{period:5,k:3,d:3}],
   macd:['MACD',false,'#7950cd','MACD',{fast:12,slow:26,signal:9}],
   volume:['거래량',false,'#4b8a9d','Volume',{}],
   sma:['단순 이동평균',false,'#2683d6','SMA',{period:20}],
   ema:['지수 이동평균',false,'#008770','EMA',{period:60}],
   bands:['볼린저 밴드',false,'#9461cf','Bollinger_Bands',{period:20,sd:2}]
 };
 const labels={period:'기간',k:'K',d:'D',fast:'단기',slow:'장기',signal:'시그널',sd:'표준편차'};
 function validate(data={}){
   const out={days:[30,60,100,200,260].includes(+data?.days)?+data.days:100,fair:data?.fair!==false};
   for(const [name,[,on,color,,opts]] of Object.entries(schema)){
     const x=data?.[name],group=out[name]={
       on:typeof x?.on==='boolean'?x.on:on,
       color:/^#[0-9a-f]{6}$/i.test(x?.color)?x.color:color};
     for(const [k,v] of Object.entries(opts)){
       group[k]=Number.isInteger(+x?.[k])&&+x[k]>=1&&+x[k]<=(k==='sd'?5:200)?+x[k]:v;
     }
   }
   return out
 }
 function settings(){
   try{return validate(JSON.parse(localStorage.getItem(key)))}catch{return validate()}
 }
 function editor(local,refresh,s=settings()){
   layer('차트 지표 설정',`<form class="studyForm">
    <p>이 브라우저에 저장합니다. 매매 규칙은 그대로 유지됩니다.</p>
    ${local?'':'<p class="thin">현재 TradingView 차트입니다. 지표 종류를 저장하고 기간·색상은 차트 도구에서 조정하세요. 아래 세부 설정은 일봉 데이터가 있을 때 적용됩니다.</p>'}
    <div class="readerTools"><label>일봉 <select name="days">${[30,60,100,200,260].map(v=>`<option ${s.days===v?'selected':''} value="${v}">${v}일</option>`).join('')}</select></label>
    <label><input type="checkbox" name="fair" ${s.fair?'checked':''}> 적정주가 표시</label></div>
    ${Object.entries(schema).map(([name,[title,,,,opts]])=>`<div class="studyRow"><label><input type="checkbox" name="${name}" ${s[name].on?'checked':''}> ${title}</label>
     <div>${Object.keys(opts).map(k=>`<label>${labels[k]} <input name="${name}_${k}" type="number" min="1" max="${k==='sd'?5:200}" value="${s[name][k]}" required></label>`).join('')}
     <input type="color" name="${name}_color" value="${s[name].color}" aria-label="${title} 색상"></div></div>`).join('')}
    <div class="readerTools"><button class="lineButton" type="button" data-defaults>기본값 복원</button>
    <button class="cta" type="submit">차트에 적용</button></div></form>`,true);
   const f=$('.studyForm');
   f.querySelector('[data-defaults]').onclick=()=>editor(local,refresh,validate());
   f.onsubmit=e=>{
     e.preventDefault();
     const fields=new FormData(f), next={days:fields.get('days'),fair:fields.has('fair')};
     for(const [name,[,,,,opts]] of Object.entries(schema)){
       next[name]={on:fields.has(name),color:fields.get(name+'_color')};
       for(const k in opts)next[name][k]=+fields.get(name+'_'+k)
     }
     if(next.macd.fast>=next.macd.slow)return toast('MACD 단기는 장기보다 짧게 설정하세요.');
     try{localStorage.setItem(key,JSON.stringify(validate(next)))}catch{return toast('이 브라우저에 차트 설정을 저장할 수 없습니다.')}
     closeLayer();refresh()
   }
 }
 function widget(s){
   return {hide_top_toolbar:false,hide_volume:!s.volume.on,studies:Object.keys(schema).filter(k=>k!=='volume'&&s[k].on).map(k=>'STD;'+schema[k][3])}
 }
 const avg=v=>v.reduce((a,b)=>a+b,0)/v.length;
 const rolling=(v,n,f=avg)=>v.map((x,i)=>{
   if(i<n-1||v[i-n+1]==null)return null;
   return f(v.slice(i+1-n,i+1))
 });
 function ema(v,n){
   let a=null,seed=[];
   return v.map(x=>{
     if(x==null)return null;
     if(a==null){
       seed.push(x);if(seed.length<n)return null;
       a=avg(seed)
     }else a+=(x-a)*2/(n+1);
     return a
   })
 }
 function calculate(bars,s){
   const closes=bars.map(x=>x[1]),over=[],below=[];
   function add(dest,k,label,series,fixed=false){
     dest.push({label,color:s[k].color,lists:series.map(v=>v.slice(-s.days)),fixed})
   }
   if(s.rsi.on){
     const n=s.rsi.period;let gain=0,loss=0;
     const rsi=closes.map((x,i)=>{
       if(!i)return null;
       const diff=x-closes[i-1];
       gain=(i<=n?gain:gain*(n-1)/n)+Math.max(0,diff)/n;
       loss=(i<=n?loss:loss*(n-1)/n)+Math.max(0,-diff)/n;
       return i<n?null:gain+loss?gain*100/(gain+loss):50
     });
     add(below,'rsi','RSI ('+n+')',[rsi],true)
   }
   if(s.sto.on){
     const {period,k,d}=s.sto;
     const raw=rolling(bars,period,v=>{
       const h=Math.max(...v.map(x=>x[2])),l=Math.min(...v.map(x=>x[3]));
       return h===l?50:(v.at(-1)[1]-l)*100/(h-l)
     });
     const fast=rolling(raw,k);
     add(below,'sto',`Stochastic (${period}, ${k}, ${d})`,[rolling(fast,d),fast],true)
   }
   if(s.macd.on){
     const {fast,slow,signal}=s.macd,f=ema(closes,fast),l=ema(closes,slow);
     const diff=f.map((x,i)=>x==null||l[i]==null?null:x-l[i]);
     add(below,'macd',`MACD (${fast}, ${slow}, ${signal})`,[diff,ema(diff,signal)])
   }
   if(s.volume.on)add(below,'volume','거래량',[bars.map(v=>v[4])]);
   if(s.sma.on)add(over,'sma','SMA '+s.sma.period,[rolling(closes,s.sma.period)]);
   if(s.ema.on)add(over,'ema','EMA '+s.ema.period,[ema(closes,s.ema.period)]);
   if(s.bands.on){
     const {period,sd}=s.bands;
     const band=sign=>rolling(closes,period,v=>{
       const m=avg(v);return m+sign*sd*Math.sqrt(avg(v.map(x=>(x-m)**2)))
     });
     add(over,'bands',`BB (${period}, ${sd})`,[band(1),band(-1),rolling(closes,period)])
   }
   return {over,below}
 }
 function lines(group,h,lo,hi){
   return group.lists.map((v,j)=>{
     const points=v.map((x,i)=>x==null?'':(v[i-1]==null?'M':'L')+(600*i/(v.length-1||1)).toFixed(2)+' '+(h-h*(x-lo)/(hi-lo||1)).toFixed(2)).join(' ');
     return `<path d="${points}" fill="none" stroke="${group.color}" opacity="${j ? .68 : 1}" stroke-width="1.8" ${j===group.lists.length-1&&j?'stroke-dasharray="4 3"':''} vector-effect="non-scaling-stroke"/>`
   }).join('')
 }
 function minor(g){
   const points=g.lists.flat().filter(Number.isFinite),last=g.lists[0].at(-1);
   const lo=g.fixed?0:Math.min(0,...points),hi=g.fixed?100:Math.max(0,...points);
   const value=last==null?'—':new Intl.NumberFormat('ko-KR',{notation:'compact',maximumFractionDigits:2}).format(last);
   return `<div class="minorChart" style="--lineColor:${g.color}"><b>${g.label}${last==null?' · 일봉 부족':''}</b>
     <svg viewBox="0 0 600 80" preserveAspectRatio="none">${g.fixed?'<path d="M0 24h600M0 56h600" stroke="#c7cfde" stroke-dasharray="4 5"/>':''}
     ${lines(g,80,lo,hi)}</svg><em>${value}</em></div>`
 }
 return {settings,editor,widget,calculate,lines,minor,validate}
})();

// Market breadth and daily heatmap. Shared with the packaged viewer.
const MarketBreadth = (() => {
 function measure(rows,market){
   const lines=rows.filter(r=>r.market===market).map(r=>{
     const bars=new Map();
     for(const b of (Array.isArray(r.bars)?r.bars:[]).slice(-64)){
       const date=Array.isArray(b)?b[0]:b?.date, price=Array.isArray(b)?b[1]:b?.close;
       if(typeof date==='string'&&date&&Number.isFinite(price)&&price>0)bars.set(date,price)
     }
     return {r,bars}
   });
   const times=[...new Set(lines.flatMap(o=>[...o.bars.keys()]))].sort((a,b)=>/^D-?\d*$/.test(a)&&/^D-?\d*$/.test(b)?Number(a.slice(1))-Number(b.slice(1)):a.localeCompare(b)).slice(-61);
   return times.slice(1).map((t,i)=>{
     const moves=[];
     for(const {r,bars} of lines){
       const from=bars.get(times[i]),to=bars.get(t);
       if(from&&to)moves.push({id:r.id||r.symbol,name:r.name,change:(to/from-1)*100})
     }
     const up=moves.filter(x=>x.change>0).length,down=moves.filter(x=>x.change<0).length;
     return {t,up,down,n:moves.length,moves}
   })
 }
 function view(rows,escape,open){
   const blocks=['US','KR'].map(m=>{
     const data=measure(rows,m),last=data.at(-1);
     if(!last?.n)return '';
     const path=k=>data.map((d,i)=>!d.n?'':(data[i-1]?.n?'L':'M')+(i*600/Math.max(1,data.length-1)).toFixed(1)+' '+(145-140*d[k]/d.n).toFixed(1)).join(' ');
     return `<section class="breadth"><div class="mapHead"><h3>${m==='KR'?'국내':'미국'} 시장 폭</h3><span>Market Breadth</span></div>
       <div class="mapKey"><b>상승 ${last.up}</b><b>하락 ${last.down}</b><span>보합 ${last.n-last.up-last.down}</span></div>
       ${data.length>1?`<svg viewBox="0 0 600 150" preserveAspectRatio="none" role="img" aria-label="날짜별 상승과 하락 종목 비율"><path d="M0 75h600" stroke="#b7c3d9" stroke-dasharray="6 6"/>
       ${['up','down'].map((k,i)=>`<path d="${path(k)}" fill="none" stroke="${i?'#079f77':'#ef435c'}" stroke-linejoin="round" vector-effect="non-scaling-stroke" stroke-width="2.5"/>`).join('')}</svg>`:''}
       <div class="mapHead"><span>${escape(data[0].t)}</span><span>${escape(last.t)}</span></div>
       <h3>종목 히트맵</h3>
       <div class="heatTiles">${last.moves.sort((a,b)=>Math.abs(b.change)-Math.abs(a.change)).map(({id,name,change})=>{
         const color=change===0?'#566278':change>0?'#d32b4a':'#245ccf';
         return open(m,id,`<strong>${escape(m==='KR'?name||id:id)}</strong><span>${change>0?'+':''}${change.toFixed(2)}%</span>`,color,Math.min(1,.74+Math.abs(change)/12))
       }).join('')}</div><p>일봉을 비교할 수 있는 ${last.n}종목 기준입니다. 선은 매일 상승·하락한 종목의 비율이고, 칸은 전일 대비 등락률입니다. 빨강은 상승, 파랑은 하락입니다.</p></section>`
   });
   return blocks.join('')||'<div class="breadth"><h3>시장 폭과 종목 히트맵</h3><p>종목별 일봉이 두 거래일 이상 쌓이면 등락률을 표시합니다.</p></div>'
 }
 return {measure,view}
})();
