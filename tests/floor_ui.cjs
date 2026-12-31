const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{
 const look=process.env.FLOOR_PART!=='touch',touch=process.env.FLOOR_PART!=='look',root=process.env.CREW_ROOT,browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']}),issues=[];
 const shot=async(p,n)=>{if(process.env.SNAP)await p.locator('#crew .camera').screenshot({path:process.env.SNAP+n+'.png'})};
 try{
   const p=await browser.newPage({viewport:{width:1280,height:950}});p.setDefaultTimeout(8000);
   p.on('pageerror',e=>issues.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/400/.test(m.text()))issues.push(m.text())});
   p.on('request',r=>{if(!r.url().startsWith(root+'/')&&!r.url().startsWith('data:'))issues.push('external '+r.url())});
   await p.addInitScript(()=>{window.heard=0;const f=AudioContext.prototype.createBufferSource,o=AudioContext.prototype.createOscillator;AudioContext.prototype.createBufferSource=function(){window.heard++;return f.call(this)};AudioContext.prototype.createOscillator=function(){window.heard++;return o.call(this)}});
   const btn=n=>p.getByRole('button',{name:n,exact:true}),tag=i=>p.locator('.bo-tag').nth(i),said=t=>p.locator('.bo-toast.on',{hasText:t}).waitFor(),head=t=>p.getByRole('heading',{name:t});
   await p.goto(root+'/cash');await tag(23).waitFor();await p.locator('.bo-notice',{hasText:'실제 매매는 꺼져'}).waitFor();
   assert.equal(await p.locator('.room,.bug').count(),0,'the flat room is gone');assert.equal(await p.locator('#crew canvas[data-engine]').count(),1);
   assert.equal(await p.locator('.bo-tag:not(.staff)[data-status=working]').count(),16);assert.deepEqual(await p.locator('.bo-tag.staff b').allInnerTexts(),['시세 담당','예측 담당','교육 담당','시험 담당','주문 담당','한도 담당','점검 담당','시너지 담당']);
   // One decision, desk by desk: the speaker is marked, says its sentence, and the screen says no order was made.
   await p.getByText('지금 시세로 연습 판단 보기').click();await p.locator('.bo-stamp',{hasText:/연습 판단 .*주문 없음/}).waitFor();await p.locator('.bo-bubble:not([hidden])').waitFor();
   await p.locator('.bo-tag[data-mood=work]').first().waitFor();await p.locator('.bo-tag[data-mood=done]').nth(1).waitFor();await shot(p,'floor-top');
   // No two name tags cover each other.
   const over=()=>p.locator('.bo-tag:not([hidden]) button').evaluateAll(a=>{const r=a.map(n=>n.getBoundingClientRect());let k=0;for(let i=0;i<r.length;i++)for(let j=0;j<i;j++)if(Math.min(r[i].right,r[j].right)-Math.max(r[i].left,r[j].left)>3&&Math.min(r[i].bottom,r[j].bottom)-Math.max(r[i].top,r[j].top)>3)k++;return k});
   assert.equal(await over(),0,'tags overlap');
   if(look){
   // The camera walks with whoever speaks.
   await btn('따라가기').click();await btn('위에서 보기').waitFor();await p.waitForTimeout(2600);await shot(p,'floor-follow');await btn('위에서 보기').click();
   // Every light in the opened circuit is the number the server computed for this fly and this asset.
   for(const [seat,key,name] of [[5,'chart','바람'],[0,'pick','가람'],[15,'judge','너람']]){
    await tag(seat).locator('button').click();await btn('위에서 보기').waitFor();if(!await head(name+'의 뇌 회로').isVisible())await tag(seat).locator('button').click();await head(name+'의 뇌 회로').waitFor();await p.waitForTimeout(300);
    const seen=await p.evaluate(async key=>{const d=await CrewApi('/api/team','status',{after:1e9}),t=d.thoughts.find(t=>t.key===document.querySelector('.camera3d').dataset.key),c=t.cells[key];return{want:[...c.x,...c.h,c.vote].map(v=>Math.min(1,Math.abs(v))),got:[...document.querySelectorAll('.bo-svg circle')].map(n=>+n.style.getPropertyValue('--on'))}},key);
    assert.match(await p.locator('.bo-panel p').first().innerText(),/불빛은 \d\d:\d\d 연습 판단에서 .+ 볼 때 이 신경망이 계산한 값/);assert.equal(seen.got.length,seen.want.length);assert(seen.got.some(v=>v>.2));seen.got.forEach((v,i)=>assert(Math.abs(v-seen.want[i])<1e-6,`${key} light ${i}: ${v} is not ${seen.want[i]}`));
    await p.locator('.crewSteps button[aria-pressed=true]').waitFor();await p.locator('.crewSet b',{hasText:{chart:'추세',pick:'강세 순위',judge:'매매 판단'}[key]}).waitFor();if(seat===5){await p.locator('.bo-brain small',{hasText:/신경 자리 124,816개/}).waitFor();await p.waitForTimeout(1200);await shot(p,'floor-brain')}await btn('닫기').click();await btn('위에서 보기').click()}
   // A seat with nothing to look at gives no light.
   await tag(4).locator('button').click();await btn('위에서 보기').waitFor();await tag(4).locator('button').click();await head('마람의 뇌 회로').waitFor();await p.waitForTimeout(300);assert(await p.locator('.bo-svg circle').evaluateAll(a=>a.every(n=>+n.style.getPropertyValue('--on')===0)));await btn('닫기').click();await btn('위에서 보기').click();
   await p.locator('.bo-bubble:not([hidden])').waitFor();
   for(const width of [1280,820,390,320]){await p.setViewportSize({width,height:860});await p.waitForTimeout(700);assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'floor wide '+width);assert.equal(await over(),0,'tags overlap '+width);await shot(p,'floor-'+width)}}
   if(touch){
   // One line, saved to that fly only. No made-up AI answer.
   await tag(5).locator('button').click();await btn('위에서 보기').waitFor();await tag(5).locator('button').click();await head('바람의 뇌 회로').waitFor();assert.equal(await p.locator('.bo-svg .hit').count(),64);
   assert.deepEqual(await p.locator('.bo-svg').evaluate(n=>{const b=n.getBoundingClientRect();return[...n.querySelectorAll('text')].filter(t=>{const r=t.getBoundingClientRect();return r.left<b.left||r.right>b.right}).map(t=>t.textContent)}),[],'names fit');
   assert.equal(await p.locator('.bo-panel p').first().evaluate(n=>getComputedStyle(n).color),'rgb(175, 194, 229)');
   await p.locator('.bo-svg .hit').first().press('Enter');await p.locator('.bo-svg + div input').fill('0.9');await p.getByText(/1일 등락 → 중간 1: .* → \+0.9/).waitFor();await btn('이대로 적용').click();await said('회로를 바꿨습니다');
   await p.getByLabel('AI에게 회로 설계 부탁하기').fill('5일 등락을 덜 믿게 해 줘');await btn('설계 부탁').click();await said('진짜 AI가 아직 연결되지');await btn('닫기').click();
   // The desks without a vote open their own records and cannot be sent away.
   for(const [i,t] of [[16,/새 종가를 기다리는|마지막 종가/],[19,/겨루는 시험지 네 장/],[20,/실제 매매가 꺼져/],[21,/지켜보지 않음/],[23,/계산함|가장 잘/]]){await btn('위에서 보기').click().catch(()=>{});await tag(i).locator('button').click();await tag(i).locator('button').click();await p.locator('.bo-panel',{hasText:t}).waitFor();if(i===20)await shot(p,'floor-staff');await btn('닫기').click();await btn('위에서 보기').click()}
   // The check: off, saved, off again.
   assert.match(await p.innerText('.bo-review'),/점검 꺼짐/);await btn('성과 점검 설정').click();await p.locator('input[name=everyMinutes]').fill('30');await btn('저장').click();await said('점검 기준을 저장했습니다');
   await p.locator('.bo-review',{hasText:/다음 점검까지 (30:00|29:)/}).waitFor();await btn('성과 점검 설정').click();await btn('점검 끄기').click();await p.locator('.bo-review',{hasText:'점검 꺼짐'}).waitFor();
   // Shot: a sound, red drops, the fall, then nobody. The desk stays empty until a fly has been taught and examined; that one sits for its trial, then works.
   await tag(5).locator('button').click();await btn('총 꺼내기').click();const before=await p.evaluate(()=>window.heard);const view=await p.locator('#office canvas,.camera3d canvas').first().boundingBox();
   const spot=await p.evaluate(()=>{const t=document.querySelectorAll('.bo-tag')[5].getBoundingClientRect(),v=document.querySelector('.bo-view').getBoundingClientRect();return[t.left+t.width/2,Math.min(v.bottom-20,t.bottom+(v.bottom-t.bottom)*.62)]});
   await p.waitForTimeout(1500);await p.mouse.click(...spot);await p.waitForTimeout(60);if(await p.evaluate(()=>window.heard)<before+4)await tag(5).locator('button').click();await p.waitForTimeout(90);await shot(p,'floor-hit');await p.waitForTimeout(350);await shot(p,'floor-fall');
   assert(await p.evaluate(()=>window.heard)>=before+4,'the shot is heard');await said('자리가 비었습니다');await p.locator('.bo-tag').nth(5).and(p.locator('[data-status=empty]')).waitFor({state:'attached'});await shot(p,'floor-vacant');
   await p.locator('.bo-tag[data-status=empty]',{hasText:'다음 초파리 시험 중'}).waitFor({state:'attached'});
   await p.waitForFunction(()=>/시험 중 0:0\d/.test(document.querySelectorAll('.bo-tag')[5].innerText),null,{timeout:40000});await shot(p,'floor-trial');
   await p.locator('.bo-tag').nth(5).and(p.locator('[data-status=working]')).waitFor({state:'attached',timeout:20000});assert.doesNotMatch(await tag(5).locator('b').textContent(),/바람|공석/);
   await btn('소리 끄기').click();await btn('소리 켜기').waitFor();
   await btn('총 넣기').click();await btn('위에서 보기').click();
   }
   assert.deepEqual(issues,[]);
   console.log('PASS • Office: in the place of the flat room, sixteen voters and eight desks by rule, speech, '+[look&&'following camera, lights equal the computed numbers, four widths',touch&&'one line saved, no made-up AI answer, own records, check on and off, shot, fall, vacancy, trial and work, sound on and off'].filter(Boolean).join(', ')+', no outside request, no order');
 }catch(e){console.error(issues.slice(0,4).join('\n'));if(process.env.SNAP)await browser.contexts()[0]?.pages()[0]?.screenshot({path:process.env.SNAP+'failed.png'});throw e}
 finally{await browser.close()}
})().catch(e=>{console.error(String(e.stack||e).slice(0,1300));process.exitCode=1});
