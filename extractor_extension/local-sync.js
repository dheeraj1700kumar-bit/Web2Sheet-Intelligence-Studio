// Runs in the background worker; explicit local-only pairing, durable offline queue.
(() => {
 const CONFIG="web2sheet_local_db_config",QUEUE="web2sheet_local_db_queue",STATUS="web2sheet_local_db_status";
 const BASE="http://127.0.0.1:8765";
 let chain=Promise.resolve();
 const serial=fn=>{const next=chain.then(fn);chain=next.catch(()=>{});return next;};
 const get=async key=>(await chrome.storage.local.get(key))[key];
 const set=(key,value)=>chrome.storage.local.set({[key]:value});
 const adRows=rows=>(Array.isArray(rows)?rows:[]).filter(r=>["Meta Ad Library","Google Ads Transparency Center"].includes(r?.Source)&&r["Ad ID"]);
 const request=async(path,token,body)=>{
   const controller=new AbortController();const timer=setTimeout(()=>controller.abort(),4500);
   try{
     const reply=await fetch(BASE+path,{method:body?"POST":"GET",headers:{Authorization:"Bearer "+token,...(body?{"Content-Type":"application/json"}:{})},body:body?JSON.stringify(body):undefined,signal:controller.signal,redirect:"error",credentials:"omit",cache:"no-store"});
     const result=await reply.json();
     if(!reply.ok||!result.ok)throw new Error(result.error||"Local bridge returned "+reply.status);
     return result;
   }finally{clearTimeout(timer);}
 };
 async function state(){
   const config=await get(CONFIG),queue=await get(QUEUE)||[],status=await get(STATUS)||{};
   return {enabled:!!config?.token,pending:queue.reduce((n,b)=>n+b.length,0),...status};
 }
 async function flush(){
   const config=await get(CONFIG);if(!config?.token)return state();
   let queue=await get(QUEUE)||[];
   try{
     const stats=await request("/health",config.token);
     let last=stats;
     // Bound an automatic sync attempt; retry remains available for large queues.
     for(let n=0;queue.length&&n<12;n++){
       last=await request("/ingest",config.token,{rows:queue[0]});
       queue=queue.slice(1);await set(QUEUE,queue);
     }
     await set(STATUS,{message:queue.length?"Connected; more batches pending. Click Retry.":"Connected — database up to date.",uniqueAds:last.unique_ads,observations:last.observations,online:true});
   }catch(e){await set(STATUS,{message:"Local sync pending: "+(e.message||"bridge unavailable"),online:false});}
   return state();
 }
 async function enqueue(rows){
   const config=await get(CONFIG);if(!config?.token)return state();
   const items=adRows(rows);if(!items.length)return state();
   const queue=await get(QUEUE)||[];
   // 25 rows per batch keeps typical raw-evidence payload far below the HTTP size limit.
   for(let i=0;i<items.length;i+=25)queue.push(items.slice(i,i+25));
   await set(QUEUE,queue); // persist before attempting the HTTP write
   return flush();
 }
 globalThis.Web2SheetLocalSync={
   capture:rows=>serial(async()=>{try{return await enqueue(rows);}catch(e){await set(STATUS,{message:"Could not queue database sync. Export or sync saved ads manually.",online:false}).catch(()=>{});return state();}}),
   status:()=>serial(state),
   retry:()=>serial(flush),
   pair:token=>serial(async()=>{
     if(typeof token!=="string"||!/^[-_a-zA-Z0-9]{32,100}$/.test(token.trim()))throw new Error("Paste the pairing code shown in Studio → Extension connection.");
     await request("/health",token.trim());
     await set(CONFIG,{token:token.trim()});
     return flush();
   }),
   disconnect:()=>serial(async()=>{await set(CONFIG,null);await set(STATUS,{message:"Disconnected. Any pending queue remains on this device.",online:false});return state();})
 };
})();
