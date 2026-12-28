// Installed before original content script. Reads rendered ad cards; no hidden endpoints.
(() => {
  const A = globalThis.Web2SheetAds;
  function visible(el){
    if(!el||typeof el.getBoundingClientRect!=="function")return false;
    const r=el.getBoundingClientRect(),s=getComputedStyle(el);
    return r.width>0&&r.height>0&&s.display!=="none"&&s.visibility!=="hidden"&&s.opacity!=="0";
  }
  function links(el){
    const all=[...(el.matches?.("a[href]")?[el]:[]),...el.querySelectorAll("a[href]")];
    return all.filter(visible).map(a=>A.safeUrl(a.href,location.href)).filter(Boolean);
  }
  // Creative Studio media discovery: rendered elements only; no interception, hidden endpoints, or blob reconstruction.
  function media(el){
    const all=[...(el.matches?.("img,video,iframe")?[el]:[]),...el.querySelectorAll("img,video,iframe")];
    const images=[],videos=[],posters=[],embeds=[],notes=[];
    const push=(list,value)=>{const u=A.safeUrl(value,location.href);if(u&&!list.includes(u))list.push(u)};
    for(const n of all.slice(0,180)){
      if(!visible(n))continue;
      const r=n.getBoundingClientRect();
      if(r.width<80||r.height<60)continue;
      const tag=String(n.tagName||"").toLowerCase();
      if(tag==="img"){
        // currentSrc is the actual rendered srcset choice. Visible lazy-src candidates can
        // also be preserved if the preview has not yet completed loading.
        push(images,n.currentSrc||n.src);
        if(!n.complete||!n.naturalWidth||n.naturalWidth<80)push(images,n.getAttribute?.("data-src")||n.getAttribute?.("data-lazy-src"));
      }
      if(tag==="video"){
        const actual=n.currentSrc||n.src;
        push(videos,actual);push(posters,n.poster);
        for(const source of n.querySelectorAll("source[src]"))push(videos,source.src);
        if(actual&&/^(blob:|data:)/i.test(actual))notes.push("Rendered video uses an ephemeral browser URL; retained poster/source link only unless a direct public file is exposed.");
        if(!actual)notes.push("Video not yet loaded or available only through its player; open the source ad.");
      }
      if(tag==="iframe"){
        const href=A.safeUrl(n.src,location.href);
        try{
          const u=new URL(href);
          if((["youtube.com","www.youtube.com","www.youtube-nocookie.com","youtube-nocookie.com"].includes(u.hostname)&&u.pathname.startsWith("/embed/"))||
            (u.hostname==="player.vimeo.com"&&u.pathname.startsWith("/video/"))||
            (["facebook.com","www.facebook.com"].includes(u.hostname)&&u.pathname==="/plugins/video.php"))push(embeds,href);
        }catch{}
      }
    }
    // Some creatives use visible CSS background images rather than <img>.
    // Only inspect a small number of large elements inside this identified ad card.
    const backgroundNodes=[el,...el.querySelectorAll('[style*="background"],[role="img"]')].slice(0,80);
    for(const n of backgroundNodes){
      if(!visible(n))continue;const r=n.getBoundingClientRect();
      if(r.width<100||r.height<80)continue;
      const bg=getComputedStyle(n).backgroundImage||"";
      const match=bg.match(/^url\(["']?(https?:[^"')]+)["']?\)$/i);
      if(match)push(images,match[1]);
    }
    if(!images.length&&!videos.length&&!posters.length&&embeds.length)notes.push("Embedded player only; open the source ad.");
    return {images,videos,posters,embeds,notes:[...new Set(notes)]};
  }
  function candidates(el){const m=media(el);return [...m.images,...m.videos];}
  function choose(target,template){
    if(A.sourceOf(location.href)!==template) return null;
    let best=null, direct=A.googleRef(location.href);
    for(let el=target,depth=0;el&&el!==document.body&&depth<22;el=el.parentElement,depth++){
      if(!visible(el))continue;
      if(el.matches("main,[role=main],html,body"))break;
      const raw=el.innerText||"";
      if(raw.length>12000)break;
      if(template===A.META_TEMPLATE){
        const ids=A.metaIds(raw);
        if(ids.length>1)break;
        const detailSignal=/\b(?:Sponsored|Started running on|Ad status|Amount spent|Ad spend|Impressions|Total reach|People reached)\b/i.test(raw);
        const directId=new URL(location.href).searchParams.get("id");
        if((ids.length===1&&detailSignal)||(ids.length===0&&/^\d{5,}$/.test(directId||"")&&detailSignal)){
          best=el;if(el.matches("article,[role=article]"))break;
        }
      } else {
        const refs=links(el).map(u=>A.googleRef(u)).filter(Boolean);
        const ids=[...new Set(refs.map(r=>r.creativeId))];
        if(ids.length>1||(direct&&ids.some(i=>i!==direct.creativeId)))break;
        if(ids.length===1){
          best=el;if(el.matches("article,[role=article],a[href]"))break;
        } else if(direct&&(raw.trim().length>4||candidates(el).length)){
          // Detail page: only select an explicitly clicked useful container.
          best ||= el;if(el.matches("article,[role=article]")){best=el;break;}
        }
      }
    }
    return best;
  }
  function platformCandidates(el){
    // Platform icons are often rendered as title/aria-label/alt rather than text.
    const labels=[];
    for(const node of el.querySelectorAll("[aria-label],[title],img[alt],[data-tooltip-content]")){
      if(!visible(node))continue;
      for(const attr of ["aria-label","title","alt","data-tooltip-content"]){
        const value=node.getAttribute?.(attr)||"";
        if(/^(?:Facebook|Instagram|Audience Network|Messenger|Threads|WhatsApp)$/i.test(value.trim()))labels.push(value.trim());
      }
    }
    return labels;
  }
  function extract(el,template,method="authorized-single-card-selection"){
    try {const m=media(el);const row=A.parse(template,el.innerText||"",location.href,{
      method,
      platformCandidates:platformCandidates(el),
      creativeCandidates:[...m.images,...m.videos],
      imageCandidates:m.images,videoCandidates:m.videos,posterCandidates:m.posters,embedCandidates:m.embeds,
      linkCandidates:links(el)
    });if(row)row["Media capture note"]=m.notes.join(" | ")||"Direct references only; availability may change.";return row;}catch(e){console.warn("Web2Sheet ad selection:",e.message);return null;}
  }
  function metaCardFromAnchor(anchor,id){
    let best=null,bestScore=-1;
    for(let el=anchor,depth=0;el&&el!==document.body&&depth<24;el=el.parentElement,depth++){
      if(!visible(el))continue;
      if(el.matches("main,[role=main],html,body"))break;
      const raw=el.innerText||"";
      if(raw.length>16000)break;
      const ids=A.metaIds(raw);
      if(ids.length>1)break;
      if(ids.length!==1||ids[0]!==id)continue;
      const score=(/\bSponsored\b/i.test(raw)?8:0)+
        (/\bStarted running on\b/i.test(raw)?4:0)+
        (/\bSee ad details\b/i.test(raw)?3:0)+
        (/\bPlatforms\b/i.test(raw)?2:0)+
        (/\bTransparency by location\b/i.test(raw)?2:0)+
        (/\bThis ad has multiple versions\b/i.test(raw)?2:0)+
        (/\b(?:Amount spent|Ad spend|Total reach|Impressions)\b/i.test(raw)?2:0)+
        (/^(?:Active|Inactive)$/im.test(raw)?2:0)+
        (el.querySelector?.("img,video,iframe")?4:0);
      // A bare ID is insufficient to distinguish an ad from unrelated copied text.
      if(score>=2&&score>bestScore){best=el;bestScore=score;}
      if(best&&el.matches("article,[role=article]")&&score>=12)break;
    }
    return best;
  }
  function collectMetaCards(root=document.body){
    const found=new Map(), idsSeen=new Set();
    // ID anchors keep unrelated search controls and nested creative wrappers out of the dataset.
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    let node, visited=0;
    while((node=walker.nextNode())&&visited++<250000){
      const text=node.nodeValue||"";
      if(!/Library\s*ID/i.test(text)&&!/^\s*\d{5,}\s*$/.test(text))continue;
      const parent=node.parentElement;
      if(!parent||!visible(parent))continue;
      let ids=A.metaIds(text);
      if(!ids.length){
        let p=parent;
        for(let depth=0;p&&depth<4;depth++,p=p.parentElement){
          const t=p.innerText||"";
          if(t.length>2000)break;
          ids=A.metaIds(t);if(ids.length)break;
        }
      }
      if(ids.length!==1)continue;
      const id=ids[0];idsSeen.add(id);
      if(found.has(id))continue;
      const card=metaCardFromAnchor(parent,id);
      if(card)found.set(id,card);
    }
    return {cards:found,idsSeen,limitHit:visited>=250000};
  }
  function combine(a,b){
    const absent=v=>!v||v===A.MISSING||v===A.DISPLAYED_NA;
    const r={...a};
    for(const [k,v] of Object.entries(b)){
      if(!absent(v)||!r[k]||(r[k]===A.MISSING&&v===A.DISPLAYED_NA))r[k]=v;
    }
    for(const k of ["Image URLs","Video URLs","Video poster URLs","Embedded video links","Creative URL candidates","Visible link candidates"]){
      const items=[a[k],b[k]].filter(v=>!absent(v)).flatMap(v=>v.split(" | "));
      if(items.length)r[k]=[...new Set(items)].join(" | ");
    }
    return r;
  }
  const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  async function scanMetaPage({scroll=true,maxSteps=45,maxMilliseconds=25000}={}){
    if(A.sourceOf(location.href)!==A.META_TEMPLATE)throw new Error("Open Meta Ad Library first.");
    const sourceUrl=location.href,rows=new Map(),seen=new Set();
    const root=document.scrollingElement||document.documentElement,original=root.scrollTop;
    const start=Date.now();
    let steps=0,atEnd=false,reason="loaded-page-only",stable=0,limitHit=false;
    function capture(){
      if(location.href!==sourceUrl)return;
      const batch=collectMetaCards();
      limitHit ||= batch.limitHit;
      for(const id of batch.idsSeen)seen.add(id);
      for(const [id,card] of batch.cards){
        const row=extract(card,A.META_TEMPLATE,"authorized-page-scan");
        if(row&&row["Library ID"]===id)rows.set(id,rows.has(id)?combine(rows.get(id),row):row);
      }
    }
    try{
      capture();
      if(scroll){
        root.scrollTop=0;await delay(350);capture();
        let priorHeight=root.scrollHeight,priorSize=rows.size;
        while(steps<maxSteps&&Date.now()-start<maxMilliseconds&&rows.size<1000){
          if(location.href!==sourceUrl){reason="source-changed";break;}
          const maxTop=Math.max(0,root.scrollHeight-root.clientHeight);
          const top=root.scrollTop;
          if(top>=maxTop-4){
            await delay(650);capture();
            if(root.scrollHeight===priorHeight&&rows.size===priorSize)stable++;else stable=0;
            priorHeight=root.scrollHeight;priorSize=rows.size;
            if(stable>=3){atEnd=true;reason="end-of-loaded-results";break;}
          }else{
            root.scrollTop=Math.min(maxTop,top+Math.max(200,Math.floor(root.clientHeight*.85)));
            await delay(430);capture();stable=0;
            priorHeight=root.scrollHeight;priorSize=rows.size;
          }
          steps++;
        }
        if(!atEnd&&reason!=="source-changed")reason="scan-limit-reached";
      }
    }finally{if(location.href===sourceUrl&&scroll)root.scrollTop=original;}
    const data=[...rows.values()];
    if(!data.length)return {success:false,data:[],error:"No ad cards with readable Library IDs found. Wait for the results to load or open one ad's details."};
    const columns=[...new Set(data.flatMap(r=>Object.keys(r)))];
    return {success:true,data,rows:data,records:data,columns,meta:{
      sourceTitle:document.title,sourceUrl,pageCount:1,extractionMethod:"meta-ad-page-scan",
      recordCount:data.length,detectedLibraryIds:seen.size,unparsedIds:seen.size-data.length,
      scrollSteps:steps,scanStopReason:reason,partial:limitHit||(scroll&&!atEnd)||seen.size>data.length,
      scannedAt:new Date().toISOString()
    }};
  }
  function notify(message,error=false){
    const old=document.getElementById("web2sheet-ad-toast");
    if(old)old.remove();
    const toast=document.createElement("div");toast.id="web2sheet-ad-toast";
    toast.setAttribute("role","status");toast.textContent=message;
    toast.style.cssText="position:fixed;right:18px;bottom:18px;z-index:2147483647;max-width:360px;padding:12px 16px;background:"+(error?"#991b1b":"#172033")+";color:white;border-radius:9px;font:13px/1.5 Arial,sans-serif;box-shadow:0 8px 25px #0003;pointer-events:none;";
    document.body.append(toast);
    setTimeout(()=>toast.remove(),5500);
  }
  globalThis.Web2SheetAdSelection={choose,extract,notify,collectMetaCards,scanMetaPage};
})();
