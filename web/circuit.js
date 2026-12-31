'use strict';
// Spatial positions are schematic and stable by ID. Only measured IDs and
// connections can have color. Time dilation never generates new edges.
function BrainCircuit(canvas, light=false){
 canvas.dataset.active='false';
 const ctx=canvas.getContext('2d'),motion=matchMedia('(prefers-reduced-motion: reduce)');
 const cache=new Map(),base=document.createElement('canvas');
 let trace=null,frame=0,paths=[],last=0,visible=true;
 function positions(n,side,output){
   const key=[n,side,output].join('/');
   if(cache.has(key))return cache.get(key);
   const points=Array.from({length:n},(_,id)=>{
     const a=id*2.39996322973,r=Math.sqrt((id+.5)/n);
     const x=Math.cos(a)*r,y=Math.sin(a)*r;
     // Symmetric lobes with output cells arranged near their inner edges.
     const u=output?.067+.031*x:.242+.218*x*(1-.08*y)+.016*Math.sin(3*y);
     const v=output?.53+.29*y:.48+.422*y*(1-.17*x*x)-.085*x+.055*Math.sin(4*x);
     return [.5+side*u,v];
   });
   cache.set(key,points);return points;
 }
 function render(){
   cancelAnimationFrame(frame);paths=[];
   const box=canvas.getBoundingClientRect(),dpr=Math.min(2,devicePixelRatio||1);
   if(!box.width||!box.height)return;
   const w=canvas.width=base.width=Math.round(box.width*dpr);
   const h=canvas.height=base.height=Math.round(box.height*dpr);
   const c=base.getContext('2d'),unit=Math.min(h/140,w/420);
   for(const [side,k,n,m,ink] of [[-1,'league',1927,69,light?'#6533dd':'#af97ff'],[1,'fafb',5177,96,light?'#008e9c':'#43efd2']]){
     const view=trace?.[k],ids=positions(view?.n||n,side,false),outs=positions(view?.m||m,side,true);
     function point(p){return [p[0]*w,p[1]*h]}
     function dots(list,indices,radius,color){
       c.fillStyle=color;c.beginPath();
       for(const id of indices){
         const [x,y]=point(list[id]);c.moveTo(x+radius,y);c.arc(x,y,radius,0,Math.PI*2);
       }
       c.fill();
     }
     const dim=light?'#8a9db566':'#7891bd63';
     dots(ids,ids.keys(),Math.max(.45,unit*(side<0?.78:.57)),dim);
     dots(outs,outs.keys(),unit*1.1,dim);
     if(!view)continue;
     c.lineWidth=Math.max(.55,unit*.75);
     c.strokeStyle=ink+'68';
     for(const [i,code] of view.lines.entries()){
       const p=point(ids[Math.floor(code/view.m)]),q=point(outs[code%view.m]);
       const middle=[(p[0]+q[0])/2,(p[1]+q[1])/2+Math.sign(p[1]-h/2)*h*.14];
       c.beginPath();c.moveTo(...p);c.quadraticCurveTo(...middle,...q);c.stroke();
       if(i<22)paths.push({p,q,middle,ink,i});
     }
     c.shadowColor=ink;c.shadowBlur=unit*6;
     dots(ids,view.ids,unit*1.63,ink);dots(outs,view.out,unit*2.25,ink);c.shadowBlur=0;
     dots(outs,view.out,unit*1.03,light?ink:'#f6ffff');
   }
   function paint(t){
     if(!canvas.isConnected||!visible)return;
     if(paths.length&&!motion.matches&&!document.hidden)frame=requestAnimationFrame(paint);
     if(t&&t-last<34)return;
     last=t;ctx.clearRect(0,0,w,h);ctx.drawImage(base,0,0);
     if(motion.matches)return;
     for(const {p,q,middle,ink,i} of paths){
       const a=(t/1350+i*.214)%1,b=1-a;
       const pos=d=>b*b*p[d]+2*a*b*middle[d]+a*a*q[d];
       ctx.fillStyle=light?ink:'#ffffff';ctx.shadowColor=ink;ctx.shadowBlur=8*unit;
       ctx.beginPath();ctx.arc(pos(0),pos(1),unit*1.95,0,Math.PI*2);ctx.fill();
     }
     ctx.shadowBlur=0;
   }
   paint(0);
 }
 const resize=new ResizeObserver(render);resize.observe(canvas);
 const observer=new IntersectionObserver(([item])=>{visible=item.isIntersecting;render()});observer.observe(canvas);
 motion.addEventListener('change',render);
 document.addEventListener('visibilitychange',render);
 return {show(data){
   if(data===trace)return;
   trace=data||null;
   canvas.dataset.active=String(!!trace);
   render();
 }};
}
