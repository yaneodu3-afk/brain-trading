'use strict';
// Loaded before every page's own script. When the sign-in has run out, go and sign in, then come back.
(()=>{
 const ask=window.fetch.bind(window);
 window.fetch=async(...request)=>{
   const r=await ask(...request);
   if(r.status!==401||!(await r.clone().json().catch(()=>({}))).login)return r;
   location.replace('/join?next='+encodeURIComponent(location.pathname));
   return new Promise(()=>{});
 };
})();
