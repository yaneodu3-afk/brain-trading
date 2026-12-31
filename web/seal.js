'use strict';
// A member's seal. The ID is carved out of the ink, as large as the circle allows.
const Seal=(()=>{
 const NS='http://www.w3.org/2000/svg';
 const node=(tag,set)=>{const n=document.createElementNS(NS,tag);for(const k in set)n.setAttribute(k,set[k]);return n};
 function split(name){
   const c=[...name],n=c.length,thin=/^[ -~]+$/.test(name),rows=thin?(n<9?1:2):n<4?1:n<9?2:n<13?3:4,size=Math.ceil(n/rows);
   return Array.from({length:rows},(_,i)=>c.slice(i*size,i*size+size).join('')).filter(Boolean);
 }
 function mount(box){
   const id='ink'+box.id,svg=node('svg',{viewBox:'0 0 400 400','aria-hidden':'true'}),defs=node('defs',{}),f=node('filter',{id,x:'-5%',y:'-5%',width:'110%',height:'110%'});
   f.append(node('feTurbulence',{type:'fractalNoise',baseFrequency:'.045 .05',numOctaves:'4',seed:'11',result:'n'}),
     node('feColorMatrix',{in:'n',type:'matrix',values:'0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 -9 0 0 6.9',result:'m'}),
     node('feDisplacementMap',{in:'SourceGraphic',in2:'n',scale:'4',xChannelSelector:'R',yChannelSelector:'G',result:'e'}),
     node('feComposite',{in:'e',in2:'m',operator:'in'}));
   defs.append(f);
   const ink=node('g',{filter:`url(#${id})`}),text=node('text',{'text-anchor':'middle',class:'carved','font-size':'100'});
   ink.append(node('circle',{cx:200,cy:200,r:176,class:'pad'}),node('circle',{cx:200,cy:200,r:160,class:'ring'}),text);
   svg.append(defs,ink);box.replaceChildren(svg);
   return name=>{
     box.classList.toggle('empty',!name);
     const rows=split(name||'아이디');
     text.removeAttribute('transform');
     text.replaceChildren(...rows.map((r,i)=>{const t=node('tspan',{x:0,y:i*96});t.textContent=r;return t}));
     // The corners of the lettering touch the inner ring.
     const b=text.getBBox(),k=Math.min(296/Math.hypot(b.width,b.height*.86),2.1);
     text.setAttribute('transform',`translate(200 200) scale(${k.toFixed(3)}) translate(${-(b.x+b.width/2)} ${-(b.y+b.height/2)})`);
   };
 }
 return {mount};
})();
