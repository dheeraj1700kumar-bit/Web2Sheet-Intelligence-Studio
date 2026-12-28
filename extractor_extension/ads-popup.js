// Popup UI controller. Runs in Web2Sheet's existing dashboard and saves to its dataset.
(() => {
  const A=globalThis.Web2SheetAds;
  let source=A.META_TEMPLATE;
  let busy=false;
  const $ad=id=>document.getElementById(id);
  function status(msg,error=false){
    const s=$ad("adsStatus");s.textContent=msg;s.classList.toggle("ad-error",error);
  }
  function count(){
    const rows=appState.data.filter(r=>[A.META,A.GOOGLE].includes(r.Source));
    $ad("adsCount").textContent=rows.length+" saved ad"+(rows.length===1?"":"s");
    $ad("adsExport").disabled=!rows.length;
  }
  function choose(which){
    source=which;const meta=which===A.META_TEMPLATE;
    for(const [id,selected] of [["adsMeta",meta],["adsGoogle",!meta]]) {
      const btn=$ad(id);btn.classList.toggle("active",selected);btn.setAttribute("aria-pressed",String(selected));
    }
    $ad("adsUrl").placeholder=meta?"Meta Ad Library URL":"Individual Google creative page URL";
    $ad("adsText").placeholder=meta?"Paste visible text of one ad, including its Library ID":"Paste the visible Google ad details (optional for image-only ads)";
    $ad("adsHelp").textContent=meta?"Search by product or advertiser, then use Scan Page to collect loaded ad cards if authorized. Expand details before rescanning for additional disclosures.":"Search by advertiser or website, then open one creative and copy its detail-page URL.";
    $ad("adsOpen").textContent=meta?"Open Meta Ad Library ↗":"Open Google Ads Transparency ↗";
    $ad("adsUrl").value="";$ad("adsText").value="";
    for(const id of ["adsAdvertiser","adsCopy","adsHeadline","adsDescription","adsImage","adsVideo","adsCreative","adsLanding"]) $ad(id).value="";
    $ad("adsAllowed").checked=false;$ad("adsSelect").disabled=true;
    status("");
    if(meta&&chrome.storage?.local)chrome.storage.local.get("web2sheetMetaAuthorizedCollection").then(v=>{
      if(source===which&&v.web2sheetMetaAuthorizedCollection===true){$ad("adsAllowed").checked=true;$ad("adsSelect").disabled=false;}
    }).catch(()=>{});
    chrome.tabs.query({active:true,currentWindow:true}).then(tabs=>{
      const url=tabs?.[0]?.url||"";
      if(source===which && A.sourceOf(url)===which && !$ad("adsUrl").value)$ad("adsUrl").value=url;
    }).catch(()=>{});
  }
  async function save(){
    if(busy||multiScanActive||loadingState)return status("Wait for the current extraction to finish.",true);
    busy=true;$ad("adsAdd").disabled=true;
    try {
      const row=A.parse(source,$ad("adsText").value,$ad("adsUrl").value.trim(),{
        advertiser:$ad("adsAdvertiser").value.trim(),
        copy:$ad("adsCopy").value.trim(),
        headline:$ad("adsHeadline").value.trim(),
        description:$ad("adsDescription").value.trim(),
        image:$ad("adsImage").value.trim(),
        video:$ad("adsVideo").value.trim(),
        creative:$ad("adsCreative").value.trim(),
        landing:$ad("adsLanding").value.trim()
      });
      const result=await sendMessage({type:"SAVE_DATASET",mode:"append",addHistory:true,payload:{
        data:[row],columns:Object.keys(row),meta:{sourceTitle:row.Source,sourceUrl:row["Source URL"],extractionMethod:"ad-manual",pageCount:1}
      }});
      if(!result?.success||!result.state)throw new Error(result?.error||"Unable to save ad.");
      applyState(result.state);renderAll();globalThis.Web2SheetLocalDbPopup?.refresh();
      $ad("adsText").value="";
      for(const id of ["adsAdvertiser","adsCopy","adsHeadline","adsDescription","adsImage","adsVideo","adsCreative","adsLanding"])$ad(id).value="";
      status("Ad saved or updated. Missing metrics are marked explicitly. Export your ad dataset.");
    }catch(e){status(e.message,true);}
    finally{busy=false;$ad("adsAdd").disabled=false;count();}
  }
  async function select(){
    if(!$ad("adsAllowed").checked||busy||multiScanActive||loadingState)return;
    busy=true;$ad("adsSelect").disabled=true;
    try {
      const tabs=await chrome.tabs.query({active:true,currentWindow:true});
      if(A.sourceOf(tabs?.[0]?.url||"")!==source)throw new Error("Open the selected ad library first.");
      const response=await sendMessage({type:"SCAN_SELECTION",template:source});
      if(!response?.success)throw new Error(response?.error||"Unable to start selection.");
      status("Click inside one visible ad. Reopen Web2Sheet to see the saved row. Escape cancels.");
    }catch(e){status(e.message,true);}
    finally{busy=false;$ad("adsSelect").disabled=!$ad("adsAllowed").checked;}
  }
  async function exportAds(){
    const rows=appState.data.filter(r=>[A.META,A.GOOGLE].includes(r.Source));
    if(!rows.length)return status("No ads to export.",true);
    const url=URL.createObjectURL(new Blob([JSON.stringify(rows,null,2)],{type:"application/json"}));
    try {
      await chrome.downloads.download({url,filename:"web2sheet-ads.json",saveAs:true,conflictAction:"uniquify"});
      status("Ad-only JSON export started.");
    }catch(e){status(e.message,true);}
    finally{setTimeout(()=>URL.revokeObjectURL(url),5000);}
  }
  async function authorizeMetaPageScan(){
    // One explicit local confirmation; subsequent Scan Page clicks use the saved choice.
    const key="web2sheetMetaAuthorizedCollection";
    const stored=await chrome.storage.local.get(key);
    if(stored[key]===true || (source===A.META_TEMPLATE&&$ad("adsAllowed").checked)){
      if(stored[key]!==true) await chrome.storage.local.set({[key]:true});
      return true;
    }
    const allowed=window.confirm("Scan all loaded Meta Ad Library results, including additional cards loaded by scrolling? Only continue if Meta has authorized automated collection for your use.");
    if(allowed){
      await chrome.storage.local.set({[key]:true});
      if(source===A.META_TEMPLATE){$ad("adsAllowed").checked=true;$ad("adsSelect").disabled=false;}
    }
    return allowed;
  }
  function setup(){
    if(!$ad("adsPanel"))return;
    $ad("adsMeta").addEventListener("click",()=>choose(A.META_TEMPLATE));
    $ad("adsGoogle").addEventListener("click",()=>choose(A.GOOGLE_TEMPLATE));
    $ad("adsOpen").addEventListener("click",()=>chrome.tabs.create({url:source===A.META_TEMPLATE?"https://www.facebook.com/ads/library/":"https://adstransparency.google.com/?region=IN"}));
    $ad("adsAllowed").addEventListener("change",()=>{
      $ad("adsSelect").disabled=!$ad("adsAllowed").checked;
      if(source===A.META_TEMPLATE && chrome.storage?.local) chrome.storage.local.set({web2sheetMetaAuthorizedCollection:$ad("adsAllowed").checked}).catch(()=>{});
    });
    $ad("adsAdd").addEventListener("click",save);
    $ad("adsSelect").addEventListener("click",select);
    $ad("adsExport").addEventListener("click",exportAds);
    chrome.tabs.query({active:true,currentWindow:true}).then(tabs=>choose(A.sourceOf(tabs?.[0]?.url||"")||A.META_TEMPLATE)).catch(()=>choose(A.META_TEMPLATE));
    count();
  }
  globalThis.Web2SheetAdsPopup={setup,count,authorizeMetaPageScan};
})();
