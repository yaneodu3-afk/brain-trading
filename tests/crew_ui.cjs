const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{
 const root=process.env.CREW_ROOT,browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']}),issues=[];
 const shot=async(p,n)=>{if(process.env.SNAP)await p.screenshot({path:process.env.SNAP+n+'.png',fullPage:true})};
 try{
   const p=await browser.newPage({viewport:{width:1280,height:950}});p.setDefaultTimeout(12000);
   p.on('pageerror',e=>issues.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/400/.test(m.text()))issues.push(m.text())});
   p.on('request',r=>{if(!r.url().startsWith(root+'/')&&!r.url().startsWith('data:'))issues.push('external '+r.url())});
   const wide=async n=>{for(const width of [1280,820,390,320]){await p.setViewportSize({width,height:860});await p.waitForTimeout(900);assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),n+' wide '+width);if(width===390)await shot(p,n+'-390')}await p.setViewportSize({width:1280,height:950})};
   // Home leads straight to the real-money page; its team is still empty.
   await p.goto(root+'/#home');await p.locator('.enterTrade').click();await p.waitForURL('**/cash');await p.locator('.crewSteps button').nth(15).waitFor();await p.locator('.bo-tag').nth(23).waitFor();assert.equal(await p.locator('.bo-tag[data-status=empty]').count(),16);assert.equal(await p.locator('.bo-tag.staff').count(),8);assert.equal(await p.locator('#crew .bug').count(),0);
   assert.equal(await p.locator('option[value=team]').count(),0);await p.locator('.crewSteps button').nth(5).click();await p.locator('.crewSet b',{hasText:'추세'}).waitFor();
   // The school: switch on, watch an applicant, all desks taken.
   await p.goto(root+'/arena');await p.locator('.sign',{hasText:'모의 거래실'}).waitFor();await p.locator('#school .switchLine input').check();await p.locator('#school .tape.live').waitFor();
   await p.locator('.camera .bug .bubble:not([hidden])').first().waitFor({timeout:30000});await shot(p,'school-live');
   await p.waitForFunction(()=>document.querySelectorAll('.schoolSeats .seat').length===16&&![...document.querySelectorAll('.schoolSeats small')].some(n=>n.textContent==='빈자리'),null,{timeout:150000});
   assert.match(await p.innerText('#school'),/마리가 지원해/);await p.locator('.tape',{hasText:'지난 차례 다시 보기'}).waitFor({timeout:40000});await p.waitForTimeout(3200);await shot(p,'school');await wide('school');
   // The room where they trade: a rehearsal shows real opinions; every step opens its network and its switches.
   await p.goto(root+'/cash');await p.getByText('지금 시세로 연습 판단 보기').click();await p.locator('.bo-stamp',{hasText:'연습 판단'}).waitFor({timeout:30000});await p.locator('.bo-bubble:not([hidden])').waitFor();
   assert.match(await p.innerText('.bo-stamp'),/주문 없음/);await p.locator('.crewSteps button.on').waitFor();assert.equal(await p.getAttribute('.crewNet canvas','data-live'),'true');
   const bright=()=>p.locator('.crewNet canvas').evaluate(n=>{const d=n.getContext('2d').getImageData(0,0,n.width,n.height).data;let k=0;for(let i=0;i<d.length;i+=4)if(d[i+3]>120&&d[i]+d[i+1]+d[i+2]>420)k++;return k});const lit=await bright();await shot(p,'crew');await wide('crew');
   assert.match(await p.innerText('.crewPairs'),/가장 많이 보태고/);
   await p.locator('.crewSteps button').nth(7).click();await p.locator('.crewSet b',{hasText:'급락 감시'}).waitFor();assert(await p.locator('.crewActs .action:not(.secondary)').isDisabled());
   await p.locator('.crewSwitch input').uncheck();await p.getByText('지난 시세로 비교').click();await p.locator('.crewSay',{hasText:'새 설정은'}).waitFor({timeout:30000});
   await p.locator('.crewActs .action:not(.secondary)').click();await p.locator('.crewSay',{hasText:'저장했습니다'}).waitFor();await p.reload();await p.locator('.crewSteps button.off').waitFor();
   await p.fill('.crewTell input','급락 감시는 켜고 추세는 150으로');await p.locator('.crewTell button').click();await p.locator('.crewReply',{hasText:'목소리 150'}).waitFor();await p.locator('.crewActs .action:not(.secondary)').click();await p.locator('.crewSay',{hasText:'저장했습니다'}).waitFor();
   await p.fill('.crewTell input','안녕');await p.locator('.crewTell button').click();await p.locator('.crewReply.bad').waitFor();
   await p.getByText('진짜 AI 연결').click();await p.locator('.crewKey input[type=password]').fill('hello');await p.locator('.crewKey .action').click();await p.locator('.crewReply.bad',{hasText:/sk-ant-|설치되지/}).waitFor();assert.equal(await p.inputValue('.crewKey input[type=password]'),'');
   assert(lit>250,'the active network gives light '+lit);
   assert.equal(await p.inputValue('#version'),'team');assert.match(await p.innerText('#versionNote'),/초파리 16마리가 의견을 모아/);assert(await p.isChecked('#follow'));
   // A step in the observation room opens the same switches.
   await p.goto(root+'/observe');await p.locator('.modules [data-n="4"]').click();await p.locator('#tune .crewSet b',{hasText:'추세'}).waitFor();assert.match(await p.innerText('#tuneNote'),/원칙은 바뀌지 않습니다/);await shot(p,'tune');
   await p.goto(root+'/arena');await p.locator('#school .switchLine input').uncheck();await p.locator('#school .pill',{hasText:'쉬는 중'}).waitFor();
   assert.deepEqual(issues,[]);
   console.log('PASS • Crew: home link, school camera, eight desks, rehearsal, networks, switches, comparison, words, AI key check, four widths, no outside request, no order');
 }finally{await browser.close()}
})().catch(e=>{console.error(String(e.stack||e).slice(0,1100));process.exitCode=1});
