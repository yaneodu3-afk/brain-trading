const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{
 const root=process.env.ARENA_ROOT,browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-background-networking']}),issues=[];
 const shot=async(p,n)=>{if(process.env.SNAP)await p.screenshot({path:process.env.SNAP+n+'.png',fullPage:true})};
 try{
   const p=await browser.newPage({viewport:{width:1280,height:900}});p.setDefaultTimeout(9000);
   p.on('pageerror',e=>issues.push(e.message));p.on('console',m=>{if(m.type()==='error'&&!/400/.test(m.text()))issues.push(m.text())});
   p.on('request',r=>{if(!r.url().startsWith(root+'/')&&!r.url().startsWith('data:'))issues.push('external '+r.url())});p.on('dialog',d=>d.accept());
   const wide=async n=>{for(const width of [1280,820,390,320]){await p.setViewportSize({width,height:860});assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),n+' wide '+width);if(width===390)await shot(p,n+'-390')}await p.setViewportSize({width:1280,height:900})};
   await p.goto(root+'/#home');await p.locator('.connectStrip a[href="/arena"]').click();await p.getByText('10분 시험 시작').waitFor();
   assert.equal(await p.locator('#kinds button[aria-pressed=true]').count(),5);await shot(p,'arena-start');await wide('arena-start');
   await p.locator('#open button').click();await p.locator('#error',{hasText:'먼저 시험'}).waitFor();
   for(const b of await p.locator('#kinds button').all())await b.click();
   await p.click('#run');await p.locator('#error',{hasText:'하나 이상'}).waitFor();
   for(const b of await p.locator('#kinds button').all())await b.click();
   await p.setInputFiles('#file',process.env.ARENA_FILE);await p.getByText('배웠습니다').waitFor({timeout:30000});assert.match(await p.innerText('#habit'),/매수 \d+번, 매도 \d+번/);
   await p.click('#run');await p.locator('#phase',{hasText:'시험 중'}).waitFor();await p.locator('#count',{hasText:/[1-9]\d*마리/}).waitFor();await shot(p,'arena-run');
   await p.locator('#values').waitFor({timeout:45000});assert.equal(await p.locator('#rules li').count(),4);assert.match(await p.innerText('#legend'),/내 습관 그대로/);
   await shot(p,'arena-result');await wide('arena-result');
   await p.click('#use');await p.getByText('모의 장부에서 쓰는 판입니다').waitFor();assert.equal(await p.locator('#versions .tag').first().evaluate(n=>getComputedStyle(n).borderTopWidth),'0px','camera styles leak');
   await p.fill('#amount','2000000');await p.locator('#open button').click();await p.locator('#book').waitFor();await p.locator('#checked',{hasText:'1번째'}).waitFor({timeout:20000});
   assert.match(await p.innerText('#equity'),/^[\d,]+원$/);await shot(p,'arena-book');
   await p.check('#auto');await p.reload();await p.locator('#book').waitFor();assert(await p.isChecked('#auto'));
   await p.click('#pause');await p.locator('#bookState',{hasText:'멈춤'}).waitFor();await p.click('#close');await p.locator('#open').waitFor();
   await p.click('#forget');await p.locator('#habit').waitFor({state:'hidden'});
   assert.deepEqual(issues,[]);
   console.log('PASS • Arena: kinds, file habit, run, exam card, version, practice book, daily switch, pause, erase, four widths, no outside request');
 }finally{await browser.close()}
})().catch(e=>{console.error(String(e.stack||e).slice(0,900));process.exitCode=1});
