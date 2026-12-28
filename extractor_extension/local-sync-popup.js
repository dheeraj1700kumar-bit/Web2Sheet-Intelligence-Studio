(() => {
 const el=id=>document.getElementById(id);
 async function action(type,extra={}){
   const response=await sendMessage({type,...extra});
   if(!response?.success)throw Error(response?.error||"Database bridge is unavailable.");
   return response.sync;
 }
 function render(s){
   if(!s)return;
   el("localDbStatus").textContent=(s.message||(s.enabled?"Paired. Click Retry to check connection.":"Not paired. Start the local database first."))+
    " Pending: "+s.pending+"."+(Number.isInteger(s.uniqueAds)?" SQLite: "+s.uniqueAds+" ads / "+s.observations+" observations.":"");
   el("localDbRetry").disabled=!s.enabled;
   el("localDbSaved").disabled=!s.enabled;
   el("localDbDisconnect").disabled=!s.enabled;
 }
 async function refresh(){try{render(await action("LOCAL_DB_STATUS"));}catch(e){el("localDbStatus").textContent=e.message;}}
 function setup(){
   if(!el("localDbPanel"))return;
   function bind(id,type,extra=()=>({})){
     el(id).addEventListener("click",async()=>{
       el(id).disabled=true;el("localDbStatus").textContent="Connecting / syncing…";
       try{render(await action(type,extra()));if(type==="LOCAL_DB_PAIR")el("localDbToken").value="";}
       catch(e){el("localDbStatus").textContent=e.message;}
       finally{el(id).disabled=false;}
     });
   }
   bind("localDbPair","LOCAL_DB_PAIR",()=>({token:el("localDbToken").value}));
   bind("localDbRetry","LOCAL_DB_RETRY");
   bind("localDbSaved","LOCAL_DB_SYNC_SAVED");
   bind("localDbDisconnect","LOCAL_DB_DISCONNECT");
   refresh();
 }
 globalThis.Web2SheetLocalDbPopup={setup,refresh};
 document.addEventListener("DOMContentLoaded",setup);
})();
