'use strict';
// The number to register at the exchange. Asked once when the page opens, and again when the connection to the internet changes.
(()=>{
 const spot=document.getElementById('address'),copy=document.getElementById('copy');
 async function look(){
   try{
     const o={cache:'no-store',credentials:'same-origin',redirect:'error',mode:'same-origin'},{token}=await(await fetch('/api/config',o)).json();
     const r=await fetch('/api/cash',{...o,method:'POST',headers:{'Content-Type':'application/json','X-Engine-Token':token},body:'{"action":"address"}'}),d=await r.json();
     if(!r.ok||!d.address)throw Error();
     spot.textContent=d.address;copy.hidden=false;
   }catch{spot.textContent='확인하지 못함';copy.hidden=true}
 }
 copy.onclick=async()=>{try{await navigator.clipboard.writeText(spot.textContent);copy.textContent='복사함'}catch{copy.textContent='직접 적어 주세요'}setTimeout(()=>copy.textContent='복사',2500)};
 addEventListener('online',()=>setTimeout(look,1500));look();
})();
// Key fields people can actually check: a big box, one press to paste, one press to look, and a line that says at once whether the value can be right.
(()=>{
 const tell={
  'toss-id':v=>/^tsck_/.test(v)?['ok','Client ID 모양이 맞습니다']:/^[\d.]+$/.test(v)?['bad','주소가 아니라 Client ID를 넣는 칸입니다']:['bad','토스증권의 Client ID는 tsck_ 로 시작합니다. Secret을 넣은 것은 아닌지 확인하세요'],
  'toss-secret':v=>/^tsck_/.test(v)?['bad','이것은 Client ID입니다. Client Secret을 넣으세요']:v.length<16?['bad','Secret치고 너무 짧습니다. 복사 단추로 다시 복사하세요']:['ok','붙여 넣었습니다'],
  upbit:v=>v.length===40&&/^\w+$/.test(v)?['ok','업비트 키 모양이 맞습니다']:['bad','업비트 키는 보통 영문과 숫자 40자입니다. 빠진 글자가 없는지 확인하세요']};
 for(const input of document.querySelectorAll('input[data-key]')){
  const box=document.createElement('div'),paste=document.createElement('button'),look=document.createElement('button'),note=document.createElement('p'),secret=input.type==='password';
  box.className='keyBox';note.className='keyNote';note.setAttribute('role','status');paste.type=look.type='button';paste.textContent='붙여넣기';look.textContent='보기';look.hidden=!secret;look.setAttribute('aria-pressed','false');
  input.before(box);box.append(input,look,paste);box.after(note);
  const check=()=>{const raw=input.value,v=raw.trim();if(!v){note.textContent='';note.className='keyNote';return}const [kind,text]=/\s/.test(v)?['bad','가운데에 빈칸이나 줄바꿈이 있습니다. 값 하나만 복사하세요']:tell[input.dataset.key](v);note.className='keyNote '+kind;note.textContent=text+' · '+v.length+'자'};
  input.addEventListener('input',check);
  look.onclick=()=>{const on=input.type==='password';input.type=on?'text':'password';look.textContent=on?'숨기기':'보기';look.setAttribute('aria-pressed',String(on))};
  paste.onclick=async()=>{try{input.value=(await navigator.clipboard.readText()).trim();check()}catch{note.className='keyNote bad';note.textContent='브라우저가 막았습니다. 칸을 누르고 Command와 V를 함께 누르세요'}input.focus()};
  input.form?.addEventListener('submit',()=>{if(secret){input.type='password';look.textContent='보기'}});
 }
})();
