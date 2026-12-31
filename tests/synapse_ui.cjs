const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{
 const root=process.env.ARENA_ROOT,browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']}),issues=[];
 const shot=async(p,n)=>{if(process.env.SNAP)await p.screenshot({path:process.env.SNAP+n+'.png',fullPage:true})};
 try{
   const p=await browser.newPage({viewport:{width:1280,height:900}});p.setDefaultTimeout(9000);
   p.on('pageerror',e=>issues.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/400/.test(m.text()))issues.push(m.text())});
   p.on('request',r=>{if(!r.url().startsWith(root+'/')&&!r.url().startsWith('data:'))issues.push('external '+r.url())});p.on('dialog',d=>d.accept());
   // The brain on the search page opens the circuit, and back returns there.
   await p.goto(root+'/#home');await p.locator('.brainPlate').click();await p.locator('.in').first().waitFor();assert.equal(await p.locator('.in').count(),4);
   assert.equal(await p.getAttribute('#back','href'),'/#home');await shot(p,'synapse');
   for(const width of [1280,820,390,320]){await p.setViewportSize({width,height:844});await p.waitForTimeout(120);assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'wide '+width);
     const off=await p.evaluate(()=>{const b=document.getElementById('board').getBoundingClientRect();return [...document.querySelectorAll('#wires .dot')].filter(d=>{const r=d.getBoundingClientRect();return r.left<b.left||r.right>b.right+1||r.top<b.top||r.bottom>b.bottom+1}).length});assert.equal(off,0,'dots outside '+width);assert(await p.evaluate(()=>{const b=document.getElementById('board'),c=b.parentElement,s=getComputedStyle(c);return Math.abs(b.offsetWidth-(c.clientWidth-parseFloat(s.paddingLeft)-parseFloat(s.paddingRight)))<2&&getComputedStyle(b).borderTopWidth==='0px'}),'board is squeezed '+width);
     if(width===390)await shot(p,'synapse-390')}
   await p.setViewportSize({width:1280,height:900});
   // A sentence of one's own.
   const first=p.locator('.in textarea').first();await first.fill('거래량이 평소보다 3배 늘고 RSI 25 이하');await p.locator('.in small',{hasText:'거래량 평소의 3배 이상 + RSI 25 이하'}).waitFor();
   await p.locator('.in textarea').nth(1).fill('엘론 머스크가 글을 올리면');await p.locator('.in small.bad').waitFor();
   await p.click('#apply');await p.locator('#error',{hasText:'2번 입력'}).waitFor();
   await p.locator('#ideas button',{hasText:'3일 연속 하락'}).click();await p.locator('.in small.bad').waitFor({state:'detached'});
   // Pick a line, press an outcome and a reward; then drag its end somewhere else.
   await first.focus();await p.click('[data-out="20"]');await p.click('[data-pay="breed"]');assert.match(await p.innerText('#oneText'),/20% 이상 벌면 번식/);
   const grip=p.locator('#wires g:last-child .grip').first(),a=await grip.boundingBox(),b=await p.locator('[data-out="-15"]').boundingBox();
   await p.mouse.move(a.x+a.width/2,a.y+a.height/2);await p.mouse.down();await p.mouse.move(b.x+20,b.y+b.height/2,{steps:6});await p.mouse.up();
   assert.equal(await p.getAttribute('[data-out="-15"]','aria-pressed'),'true');
   await p.locator('#level').fill('35');assert.equal(await p.innerText('#levelText'),'35');
   await p.click('#add');assert.equal(await p.locator('.in').count(),5);await p.click('#cut');assert.equal(await p.locator('.in').count(),4);
   const phone=await browser.newContext({viewport:{width:390,height:844},hasTouch:true,isMobile:true}),t=await phone.newPage();await t.goto(root+'/synapse');await t.locator('.in').first().waitFor();
   const cdp=await phone.newCDPSession(t),g=await t.locator('#wires g:last-child .grip').first().boundingBox(),to=await t.locator('[data-out="5"]').boundingBox();
   const touch=(type,x,y)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:type==='touchEnd'?[]:[{x,y}]});
   await touch('touchStart',g.x+15,g.y+15);for(let k=1;k<=6;k++)await touch('touchMove',g.x+15+(to.x+20-g.x-15)*k/6,g.y+15+(to.y+15-g.y-15)*k/6);await touch('touchEnd');
   await t.waitForTimeout(80);assert.equal(await t.getAttribute('[data-out="5"]','aria-pressed'),'true','touch drag');await phone.close();
   // In words, and back again.
   await p.fill('#words','내부자가 사고 10% 벌면 번식 80, 20% 잃으면 사망');await p.click('#send');await p.locator('#said',{hasText:'선 2개로 새로 그렸어요'}).waitFor();assert.equal(await p.locator('.in').count(),2);await shot(p,'synapse-words');
   await p.click('#undo');assert.equal(await p.locator('.in').count(),4);await first.focus();assert.equal(await p.getAttribute('[data-out="-15"]','aria-pressed'),'true');
   await p.fill('#words','안녕');await p.click('#send');await p.locator('#reply.bad').waitFor();assert.equal(await p.locator('#undo').isVisible(),false);
   await p.fill('#words','비밀번호는 1234');await p.click('#send');await p.locator('#said',{hasText:'주소나 키'}).waitFor();
   await p.fill('#words','내부자가 사고 10% 벌면 번식 80, 거래량이 2배면 5% 식량, 5% 손실은 고통');await p.click('#send');await p.locator('#said',{hasText:'선 3개'}).waitFor();await p.fill('#words','안녕');await p.click('#send');await p.locator('#reply.bad').waitFor();assert(await p.locator('#undo').isVisible(),'undo survives a refusal');
   assert.equal(await p.locator('#wires .lit').count(),0);await p.click('#apply');await p.locator('#done',{hasText:'적용했습니다'}).waitFor();assert.match(await p.innerText('#state'),/적용됨/);assert.equal(await p.locator('#wires .lit').count(),3);assert.equal(await p.locator('#wires .flow').count(),6);await shot(p,'synapse-lit');await first.focus();await p.locator('#level').fill('0');assert.equal(await p.locator('#wires .lit').count(),0,'a draft is dark');await p.locator('#level').fill('80');await p.click('#apply');await p.locator('#wires .lit').nth(2).waitFor();
   await p.reload();await p.locator('.in').nth(2).waitFor();assert.match(await p.innerText('#state'),/적용됨/);
   // The next test uses it and says what became of every line.
   await p.goto(root+'/arena');await p.click('#run');await p.locator('#rewardResult b').waitFor({timeout:60000});assert.equal(await p.locator('#rewardResult p').count(),3);assert.match(await p.innerText('#rewardResult'),/내부자 매수 공시 → \+10%/);await shot(p,'synapse-result');
   await p.locator('.hero a[href="/synapse"]').first().click();await p.locator('.in').first().waitFor();await p.locator('#oneLast',{hasText:'1판에서'}).waitFor();assert.equal(await p.getAttribute('#back','href'),'/arena');
   await p.click('#apply');await p.locator('#done button').click();await p.locator('#done',{hasText:'껐습니다'}).waitFor();
   assert.deepEqual(issues,[]);
   console.log('PASS • Synapse: brain link, own sentence, press, drag, strength, words, undo, refusals, apply, test report, off, four widths, no outside request');
 }finally{await browser.close()}
})().catch(e=>{console.error(String(e.stack||e).slice(0,900));process.exitCode=1});
