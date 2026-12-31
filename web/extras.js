'use strict';
const Extras=(()=>{
 async function headlines(call,symbol){
   const cards=[...document.querySelectorAll('[data-story]')];
   for(let start=0;start<cards.length;start+=12){
     const batch=cards.slice(start,start+12);
     if(!batch[0].isConnected)return;
     try{
       const titles=await call('headlines',{symbol,ids:batch.map(el=>el.dataset.story)});
       for(const el of batch){
         const text=titles[el.dataset.story];
         if(text && el.isConnected && text!==el.textContent){
           el.title=el.textContent;el.textContent=text;
           el.parentNode.querySelector('small').append(' · 자동 번역');
         }
       }
     }catch{return}
   }
 }
 function read(call,symbol,item){
   const root=$('#translation'),heading=$('#readingTitle');
   let ko=true, data, lines=[], loading=false,err='';
   const choose=p=>ko?p.korean:p.original;
   function draw(){
     if(!root.isConnected)return;
     if(data)heading.textContent=choose(data.title);
     const trans=data&&(data.title.translated||lines.some(p=>p.translated));
     root.innerHTML=`<div class="readerTools"><b>${esc(data?.kind||item.kind||'뉴스')}</b>
      ${trans?`<button type="button" class="lineButton" data-original>${ko?'원문 보기':'한국어 보기'}</button>`:''}</div>
      ${data?.note?`<p class="thin">${esc(data.note)}</p>`:''}
      ${trans&&ko?`<small>${esc(data.model)} 자동 번역 · 숫자와 단위는 원문에서 확인하세요.</small>
        ${data.title.check?`<div class="sourceLine">${esc(data.title.original)}</div>`:''}`:''}
      ${lines.map(p=>`<p>${esc(choose(p))}${ko&&p.translated&&p.check?`<span class="sourceLine">${esc(p.original)}</span>`:''}</p>`).join('')}
      ${data&&!data.total?'<p>출처에서 제목만 공개했습니다. 확인된 본문이 없습니다.</p>':''}
      ${!data&&err&&item.text?`<p>${esc(item.text)}</p>`:''}
      ${err?`<p role="alert">${esc(err)}</p>`:''}
      ${loading?'<p role="status" class="thin">본문을 불러와 이 기기에서 번역 중입니다…</p>':
        err||data&&lines.length<data.total?`<button type="button" class="lineButton" data-next>${err?'다시 불러오기':'다음 내용 읽기 · '+lines.length+' / '+data.total}</button>`:''}
      ${data?.total&&data.total===lines.length?'<small>제공된 내용 끝</small>':''}`;
     root.querySelector('[data-original]')?.addEventListener('click',()=>{ko=!ko;draw()});
     root.querySelector('[data-next]')?.addEventListener('click',load);
   }
   async function load(){
     if(loading)return;
     err='';loading=true;draw();
     try{
       const next=await call('article',{symbol,id:item.id,offset:lines.length});
       if(!root.isConnected)return;
       data=next;lines.push(...data.parts)
     }catch(e){err=e.message}finally{loading=false;draw()}
   }
   load()
 }
 const won=n=>Number(n).toLocaleString('ko-KR')+'원';
 function download(d,type){
   const clean={version:1,month:d.month,budget:d.budget,recorded:d.recorded,models:d.rows.map(({id,count,chars})=>({id,count,chars}))};
   const csv=[['월','항목','용도','수량','단위','문자 수','비용(원)'],...d.rows.map(r=>[d.month,r.name,r.why,r.count,r.unit,r.chars,r.cost??'별도 확인']),
      ...d.fees.map(f=>[d.month,f.label,'등록 비용','','','',f.amount]),[d.month,'월 예산','','','','',d.budget??''],[d.month,'등록 합계','','','','',d.recorded]];
   const content=type==='csv'?'\uFEFF'+csv.map(row=>row.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\r\n'):JSON.stringify(clean);
   const anchor=document.createElement('a');
   anchor.href=URL.createObjectURL(new Blob([content],{type:type==='csv'?'text/csv;charset=utf-8':'application/json'}));
   anchor.download='adam-'+d.month+'.'+type; anchor.click();setTimeout(()=>URL.revokeObjectURL(anchor.href),3000)
 }
 function costs(call){
   const root=$('#usagePage');
   let seq=0;
   async function load(action='usage',p={}){
     const n=++seq;
     root.setAttribute('aria-busy','true');
     try{
       const data=await call(action,p);
       if(root.isConnected&&n===seq)draw(data)
     }catch(e){
       if(!root.isConnected||n!==seq)return;
       toast(e.message);if(!root.querySelector('form'))root.textContent=e.message
     }finally{if(n===seq)root.removeAttribute('aria-busy')}
   }
   function draw(d){
     const balance=d.budget-d.recorded,percent=d.budget?Math.min(100,d.recorded/d.budget*100):d.recorded&&d.budget===0?100:0;
     const list=local=>d.rows.filter(row=>(row.cost===0)===local).map(r=>`<div class="costItem"><div>
       <b>${esc(r.name)}</b><small>${esc(r.why)}</small></div><div><strong>${r.count.toLocaleString('ko-KR')} ${esc(r.unit)}</strong>
       <small>${r.chars?r.chars.toLocaleString('ko-KR')+'자 · ':''}${r.cost==null?'요금 별도':won(r.cost)}</small></div></div>`).join('');
     const amount=`type="number" name="amount" min="0" max="999999999999" required placeholder="금액(원)"`;
     root.innerHTML=`<div class="usageHeader"><h1>모델 사용량과 비용</h1><input id="usageMonth" aria-label="조회 월" type="month" value="${d.month}" min="2000-01" max="2099-12"></div>
       <section class="usageHero"><small>등록한 월 비용 합계</small><h2>${won(d.recorded)}</h2>
       <div class="usageTrack"><div style="width:${percent}%;background:${balance<0?'#ff9989':'#76baff'}"></div></div>
       <div>${d.budget==null?'운영 예산 미설정':'예산 '+won(d.budget)+' · '+won(Math.abs(balance))+(balance<0?' 초과':' 남음')}</div>
       <form data-save="budget"><input ${amount} aria-label="월 운영 예산" value="${d.budget??''}"><button class="lineButton">예산 저장</button></form></section>
       <p class="foot">매매 예산과 별개인 비용 기록입니다. 지출을 자동으로 제한하지 않습니다. 집계 시작일은 ${esc(d.started.slice(0,10))}입니다. 월 구분은 한국 시간 기준입니다.</p>
       ${d.incomplete?'<p role="alert">집계 중 오류가 발생해 사용량이 누락됐을 수 있습니다.</p>':''}
       <div class="sheet"><div class="sectionTitle"><h2>이 Mac에서 실행</h2><b>모델 호출료 0원</b></div>${list(true)}
       <p class="foot">이 앱은 유료 생성형 AI API를 호출하지 않습니다. 전기료와 앱 개발 도구 구독료는 포함되지 않습니다.</p></div>
       <div class="sheet"><h2>외부 자료 요청</h2>${list(false)}
       <p class="foot">시도한 요청 횟수입니다. 실제 청구 단위는 공급자별로 다릅니다. 구독료는 아래에 청구액을 등록하면 합계에 반영됩니다. 매매 수수료와 세금은 포함하지 않습니다.</p></div>
       <div class="sheet"><h2>등록한 비용</h2>
        ${d.fees.map((f,i)=>`<div class="costItem"><b>${esc(f.label)}</b><div>${won(f.amount)} <button class="lineButton" data-fee="${i}">편집</button></div></div>`).join('')}
        <form data-save="fee"><input name="label" required maxlength="39" aria-label="비용 이름" placeholder="이름 (예시 FMP)"><input ${amount} aria-label="등록 비용"><button class="cta">비용 저장</button></form>
        <p class="foot">같은 이름으로 저장하면 금액을 수정합니다. 0원을 저장하면 삭제합니다.</p>
        <div class="readerTools"><button class="lineButton" data-format="csv">CSV 내려받기</button><button class="lineButton" data-format="json">모바일용 JSON</button></div>
        <p class="foot">모바일 파일에는 연월, 예산, 합계와 모델별 집계만 포함됩니다. 계좌·종목·비용 이름은 포함되지 않습니다.</p></div>`;
     root.querySelector('#usageMonth').onchange=e=>load('usage',{month:e.target.value});
     root.querySelectorAll('[data-format]').forEach(b=>b.onclick=()=>download(d,b.dataset.format));
     root.querySelectorAll('[data-fee]').forEach(b=>b.onclick=()=>{
       const f=d.fees[b.dataset.fee],form=root.querySelector('[data-save=fee]');
       form.elements.label.value=f.label;form.elements.amount.value=f.amount;form.elements.amount.focus()
     });
     root.querySelectorAll('form').forEach(f=>f.onsubmit=e=>{
       e.preventDefault();if(root.hasAttribute('aria-busy'))return;
       load('usageSave',{month:d.month,kind:f.dataset.save,...Object.fromEntries(new FormData(f))})
     })
   }
   load()
 }
 return {read,headlines,costs}
})();
