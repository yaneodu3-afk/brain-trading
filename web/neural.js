'use strict';
// The source plate is static. Only the illustrative pulses are animated.
const Synapses=(()=>{
 const colors=['#096efa','#03ccad','#fd4066','#a353ff','#ff991d','#00b5fb'];
 const routes=[
 [[-.02,.44],[.05,.12],[.21,.05],[.30,.54]],
 [[.27,.51],[.36,.13],[.45,.44],[.38,.69]],
 [[.36,.65],[.25,.86],[.18,.39],[.08,.47]],
 [[.39,.48],[.25,.47],[.16,.13],[.01,.19]],
 [[.02,.8],[.17,.82],[.04,.30],[.17,.20]],
 [[.34,.39],[.21,.28],[.16,.60],[.06,.41]],
 [[.085,.72],[.10,.53],[.31,.58],[.34,.26]],
 [[.01,.34],[.17,.61],[.10,.70],[.28,.77]],
 [[.01,.18],[.10,.32],[.26,.12],[.31,.53]],
 [[.28,.30],[.37,.45],[.4,.81],[.32,.79]],
 [[.01,.66],[.11,.70],[.20,.70],[.23,.40]],
 [[.14,.19],[.07,.22],[.11,.33],[.015,.48]]];
 function attach(container){
  const c=container.querySelector('canvas');
  if(!c||c.dataset.start)return;
  c.dataset.start='1';
  c.width=1080;c.height=608;
  const ctx=c.getContext('2d'),reduced=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const fibers=[];
  for(const sign of [-1,1])for(let i=0;i<routes.length;i++){
   const pts=[];
   for(let j=0;j<=80;j++){
    const u=j/80,v=1-u;
    const dir=k=>routes[i][0][k]*v**3+routes[i][1][k]*3*u*v**2+routes[i][2][k]*3*u*u*v+routes[i][3][k]*u**3;
    pts.push([(0.5+sign*dir(0))*c.width+2*Math.sin(j*.4+i*9),dir(1)*c.height+3*Math.cos(j*.33+sign*i)])
   }
   fibers.push({pts,color:colors[(i+(sign>0?0:3))%6],start:(i*.317+sign*.19+1)%1,duration:1850+(i%5)*200,reverse:i%2})
  }
  let prev=-1e5;
  function draw(t){
   if(!c.isConnected)return;
   if(!document.hidden&&t-prev>32||reduced){
    prev=t;ctx.clearRect(0,0,c.width,c.height);
    ctx.lineCap='round';ctx.lineJoin='round';
    for(const f of fibers){
     const phase=(t/f.duration+f.start)%1,idx=Math.floor(phase*100);
     ctx.strokeStyle=f.color;ctx.fillStyle=f.color;
     ctx.lineWidth=2.4;ctx.globalAlpha=.22;ctx.beginPath();
     for(const [x,y] of f.pts)ctx.lineTo(x,y);
     ctx.stroke();
     for(let part=0;part<4;part++){
      const a=Math.max(0,idx-20+part*5),b=Math.min(80,idx-15+part*5);
      if(a>=b)continue;
      ctx.beginPath();ctx.globalAlpha=(part+1)*.24;ctx.lineWidth=4;
      for(let j=a;j<=b;j++)ctx.lineTo(...f.pts[f.reverse?80-j:j]);
      ctx.stroke();
     }
     if(idx<=80){
      const [x,y]=f.pts[f.reverse?80-idx:idx];
      ctx.globalAlpha=1;
      const glow=ctx.createRadialGradient(x,y,0,x,y,26);
      glow.addColorStop(0,'#ffffff');glow.addColorStop(.19,f.color);glow.addColorStop(1,f.color+'00');
      ctx.fillStyle=glow;ctx.fillRect(x-26,y-26,52,52);
      ctx.fillStyle='white';ctx.beginPath();ctx.arc(x,y,3.7,0,Math.PI*2);ctx.fill()
     }
    }
   }
   if(!reduced)requestAnimationFrame(draw)
  }
  draw(performance.now());
 }
 // The landing illustration is separate from the measured activity monitor.
 return {mount:()=>document.querySelectorAll('.brainPlate .neuro').forEach(attach)}
})();

// Trading hands. Purely decorative, no network, account or order callbacks.
(() => {
 const period = 3520;
 // Little, ring, middle, index and thumb. A loose two-handed typing rhythm.
 const beats = [
   [[2280], [990,2550], [430,1590,2840], [0,1300,2020,3160], [735,2490]],
   [[1850], [685,2710], [200,1180,2360,3000], [520,1420,2150,3320], [950,1970]]
 ];
 const digits = [
   // Base, segment lengths, spread and fingertip radius.
   [24,57,18,14,-.35,7.8], [43,54,25,20,-.2,8.7],
   [64,51,29,22,-.08,9.4], [85,52,25,20,.02,9.1]
 ];
 function pose(t, times) {
   if(t===null)return 0;
   let nearest=period;
   for(const beat of times){
     const delta=(t-beat+period*1.5)%period-period/2;
     if(Math.abs(delta)<Math.abs(nearest))nearest=delta
   }
   // Lift, touch, release. The return is slower than the downward stroke.
   if(nearest < -245 || nearest > 225)return 0;
   if(nearest < -128)return -.24*Math.sin(Math.PI*(nearest+245)/234);
   if(nearest < 0)return .38+.62*Math.cos(Math.PI*nearest/128);
   return .5+.5*Math.cos(Math.PI*nearest/225)
 }
 const pt=(x,y)=>x.toFixed(2)+' '+y.toFixed(2);
 function hand(side){
   const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
   svg.setAttribute('viewBox','0 0 132 121');
   svg.setAttribute('aria-hidden','true');
   svg.setAttribute('class','typingHand');
   const id='palm-'+side;
   svg.innerHTML=`<defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">
     <stop stop-color="#fff"/><stop offset=".62" stop-color="#f3f7ff"/><stop offset="1" stop-color="#dce9ff"/>
   </linearGradient></defs><g stroke-linecap="round" stroke-linejoin="round">
    <path class="palm" fill="url(#${id})" stroke="#516b94" stroke-width="2.65"/>
    <path class="creases" fill="none" stroke="#839bc1" stroke-width="1.8"/>
    <path class="touch" fill="none" stroke="${side?'#7a6cf7':'#3184ef'}" stroke-width="2.4"/>
   </g>`;
   return svg
 }
 function draw(svg,side,t){
   const taps=beats[side].map(seq=>pose(t,seq));
   const a=taps[4],tx=114+5*a,ty=62+8*a;
   // Back of the hand, then the inside of the thumb facing the brain.
   let d=`M14 58C18 31 38 15 66 11C91 7 103 17 ${pt(tx,ty-13)}
     C${pt(tx+10,ty+1)} ${pt(tx-2,ty+13)} ${pt(tx-11,ty+3)}
     Q94 52 95 64`;
   let joints=`M${pt(tx-6,ty-8)}q-5 0 -7 4`, touches='';
   for(let i=3;i>=0;i--){
     const [x,y,proximal,distal,spread,r]=digits[i];
     // Adjacent fingers follow the pressing finger slightly.
     const adjacent=Math.max(0,taps[i-1]||0,i<3?taps[i+1]:0);
     const p=taps[i]+.26*adjacent*(1-taps[i]);
     // Each phalanx projects onto the drawing plane as its joint straightens.
     const bend=.54-.44*p, curl=bend+.33-.21*p, angle=spread+.06*p;
     const mx=x+proximal*Math.sin(angle), my=y+proximal*Math.cos(bend)*Math.cos(angle);
     const fx=mx+distal*Math.sin(angle+.1),fy=my+distal*Math.cos(curl)*Math.cos(angle+.1);
     const webX=[14,33,53,74][i],webY=[58,65,62,61][i];
     d+=` Q${pt(mx+r,my)} ${pt(fx+r,fy)}
       C${pt(fx+r,fy+r*1.34)} ${pt(fx-r,fy+r*1.34)} ${pt(fx-r,fy)}
       Q${pt(mx-r,my)} ${pt(webX,webY)}`;
     joints+=`M${pt(mx-3.5,my-2.8)}q3.5 -2 7 0`;
     if(p>.66)touches+=`M${pt(fx-6,fy+r+5)}q6 2 12 0`
   }
   const g=svg.lastElementChild;
   const roll=(taps[3]+.5*taps[2]-taps[0]-.5*taps[1])*1.9;
   g.setAttribute('transform',`${side?'translate(132 0) scale(-1 1) ':''}translate(0 ${Math.max(0,...taps)*1.6}) rotate(${roll} 70 18)`);
   g.children[0].setAttribute('d',d+'Z');
   g.children[1].setAttribute('d',joints);
   g.children[2].setAttribute('d',touches)
 }
 class TradingHands extends HTMLElement {
   static get observedAttributes(){return ['moving']}
   connectedCallback(){
     if(!this.hands){
       this.hands=[hand(0),hand(1)];
       this.prepend(this.hands[0]);this.append(this.hands[1]);
       this.reduced=matchMedia('(prefers-reduced-motion: reduce)');
       this.update=()=>this.sync();
       this.observer=new IntersectionObserver(([entry])=>{this.visible=entry.isIntersecting;this.sync()});
     }
     this.visible=false;
     this.reduced.addEventListener('change',this.update);
     this.observer.observe(this);
     this.sync()
   }
   disconnectedCallback(){
     cancelAnimationFrame(this.frame);
     this.observer.disconnect();
     this.reduced.removeEventListener('change',this.update)
   }
   attributeChangedCallback(){if(this.hands)this.sync()}
   sync(){
     cancelAnimationFrame(this.frame);
     if(!this.isConnected)return;
     const paint=t=>this.hands.forEach((svg,side)=>draw(svg,side,t));
     if(!this.hasAttribute('moving')||!this.visible||this.reduced.matches){paint(null);return}
     let last=-Infinity;
     const animate=now=>{
       if(now-last>=1000/36){paint(now%period);last=now}
       this.frame=requestAnimationFrame(animate)
     };
     animate(performance.now())
   }
 }
 customElements.define('trading-hands',TradingHands)
})();
