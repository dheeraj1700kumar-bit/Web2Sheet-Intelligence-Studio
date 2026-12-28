// Web2Sheet: ad evidence helpers, used by popup and authorized selection.
// All data comes from user-supplied text or rendered, authorized page evidence.
(() => {
  "use strict";
  const META = "Meta Ad Library", GOOGLE = "Google Ads Transparency Center";
  const META_TEMPLATE = "meta_ad_library", GOOGLE_TEMPLATE = "google_ads_transparency";
  function safeUrl(value, base) {
    try {
      const raw=String(value || "").trim();
      if(!raw)return "";
      const u = new URL(raw, base);
      return ["https:", "http:"].includes(u.protocol) && !u.username && !u.password ? u.href : "";
    } catch { return ""; }
  }
  function sourceOf(value) {
    try {
      const u = new URL(value);
      if (u.protocol !== "https:" || u.username || u.password) return "";
      if (["facebook.com","www.facebook.com","m.facebook.com"].includes(u.hostname) && /^\/ads\/library\/?$/.test(u.pathname)) return META_TEMPLATE;
      if (u.hostname === "adstransparency.google.com" && (/^\/$/.test(u.pathname) || /^\/advertiser\/AR\d+(?:\/creative\/CR\d+)?\/?$/i.test(u.pathname))) return GOOGLE_TEMPLATE;
    } catch {}
    return "";
  }
  function metaIds(value) {
    return [...new Set([...String(value || "").matchAll(/\bLibrary\s+ID\s*:?\s*(\d{5,})\b/gi)].map(m=>m[1]))];
  }
  function googleRef(value, base) {
    try {
      const u = new URL(value, base);
      if (sourceOf(u.href) !== GOOGLE_TEMPLATE) return null;
      const m = u.pathname.match(/^\/advertiser\/(AR\d+)\/creative\/(CR\d+)\/?$/i);
      return m ? {advertiserId:m[1].toUpperCase(),creativeId:m[2].toUpperCase(),url:u.origin+"/advertiser/"+m[1]+"/creative/"+m[2]} : null;
    } catch { return null; }
  }
  const textLines = raw => String(raw||"").split(/\r?\n/).map(l=>l.trim()).filter(Boolean);
  const ctaPattern = /^(Shop now|Learn more|Sign up|Contact us|Get offer|Book now|Download|Send message|Apply now|Buy now|Order now|Get quote|Watch more|Subscribe)$/i;
  function labelValue(raw, names) {
    const lines = textLines(raw);
    for (let n=0;n<lines.length;n++) {
      for (const name of names) {
        const re = new RegExp("^"+name+"\\s*(?::|–|—)\\s*(.+)$","i");
        const match=lines[n].match(re);
        if (match) return match[1].trim();
        if (lines[n].replace(/[:–—]\s*$/,"").trim().toLowerCase() === name.toLowerCase() && lines[n+1] && !/^(?:Library ID|Ad status|Status|Description|Headline|Ad spend|Amount spent|Total reach|Potential reach|Reach|Impressions|Start date|End date|Advertiser)\s*:/i.test(lines[n+1])) return lines[n+1];
      }
    }
    return "";
  }
  const MISSING = "Not disclosed in captured evidence";
  const DISPLAYED_NA = "N/A (displayed)";
  const normalizeLabel = s => String(s||"").toLowerCase().replace(/\s+/g," ").trim();
  function metric(raw, labels) {
    // Only accept values adjacent to an explicit metric label. Preserve ranges, currency and units.
    const metricStarts=/(?:Amount spent(?: on this ad)?|Estimated amount spent|Total ad spend|Ad spend|Spend range|Spend|EU total reach|EU reach|Total reach|Potential reach|People reached|Accounts reached|Reach|Estimated audience size|Audience size|Total EU impressions|EU impressions|Total impressions|Impressions|Impression range|Number of times this ad was shown|Number of times the ad was shown|Times shown|Total number of recipients|Total recipients)/i;
    const prefix=new RegExp("^"+metricStarts.source+"\\b","i");
    const separator=new RegExp("(N/?A|\\d(?:[kmb])?\\+?|not available|not disclosed)(?:\\s*[|·]\\s*|\\s+)(?="+metricStarts.source+"\\b)","gi");
    const lines=textLines(raw).flatMap(line=>prefix.test(line)?line.replace(separator,"$1\n").split("\n").map(v=>v.trim()).filter(Boolean):[line]);
    const valuePattern=/^(?:(?:less than|under|more than|over|at least|approximately|about|up to|[<>≤≥~≈])\s*)?(?:(?:INR|USD|EUR|GBP|BRL|CAD|AUD|PHP|JPY|Rs\.?|[₹$€£¥])\s*)?\d[\d,.\s]*(?:[kmb]|thousand|million|billion)?(?:\s*(?:-|–|—|to)\s*(?:(?:INR|USD|EUR|GBP|BRL|CAD|AUD|PHP|JPY|Rs\.?|[₹$€£¥])\s*)?\d[\d,.\s]*(?:[kmb]|thousand|million|billion)?)?(?:\s*\+)?(?:\s+(?:INR|USD|EUR|GBP|BRL|CAD|AUD|PHP|JPY|people|accounts|impressions|views|times))?$/i;
    for(let i=0;i<lines.length;i++){
      for(const label of labels){
        const escaped=label.replace(/[.*+?^${}()|[\]\\]/g,"\\$&");
        const match=lines[i].match(new RegExp("^"+escaped+"(?:\\s*\\([^)]{1,70}\\))?\\s*(?::|–|—)?\\s*(.*)$","i"));
        if(!match)continue;
        const tail=match[1].trim();
        const value=(tail||lines[i+1]||"").trim();
        if(/^(?:N\/?A|not available|not applicable|unavailable|not disclosed|—|–)$/i.test(value))return DISPLAYED_NA;
        if(valuePattern.test(value))return value;
      }
    }
    return MISSING;
  }
  function adStatus(raw) {
    const lines=textLines(raw);
    const explicit=labelValue(raw,["Ad status","Status"]);
    const statuses=["active","inactive","not running","currently running","not currently running","running","stopped","ended"];
    const normalized=normalizeLabel(explicit);
    const candidates=[...new Set(lines.map(normalizeLabel).filter(l=>statuses.includes(l)).map(l=>["active","currently running","running"].includes(l)?"Active":"Inactive"))];
    const exact=normalized&&statuses.includes(normalized)?normalized:(candidates.length===1?candidates[0].toLowerCase():"");
    if(["active","currently running","running"].includes(exact))return "Active";
    if(exact)return "Inactive";
    return MISSING;
  }
  function adDate(raw, names) {
    const dateLike=v=>/\d/.test(v)&&(/[a-z]{3,}/i.test(v)||/\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}/.test(v))&&!/^Library ID/i.test(v);
    const v=labelValue(raw,names);
    if(v&&dateLike(v))return v;
    for(const line of textLines(raw)){
      for(const name of names){
        const prefix=line.slice(0,name.length);
        if(prefix.toLowerCase()!==name.toLowerCase())continue;
        const rest=line.slice(name.length).replace(/^\s*(?::|–|—)?\s*/,"").trim();
        if(rest&&dateLike(rest))return rest;
      }
    }
    return MISSING;
  }
  function urlList(values){
    return [...new Set((Array.isArray(values)?values:[]).map(u=>safeUrl(u)).filter(Boolean))].slice(0,50).join(" | ");
  }
  function platformNames(raw,extra) {
    const known=/\b(?:Facebook|Instagram|Audience Network|Messenger|Threads|WhatsApp)\b/gi;
    const normalize=p=>{"use strict";return ({"facebook":"Facebook","instagram":"Instagram","audience network":"Audience Network","messenger":"Messenger","threads":"Threads","whatsapp":"WhatsApp"})[p.toLowerCase()];};
    const lines=textLines(raw);
    const observed=[];
    for(let i=0;i<lines.length;i++){
      const line=lines[i];
      if(!/^Platforms?\b|^Publisher platforms\b/i.test(line))continue;
      const inline=line.replace(/^(?:Publisher )?Platforms?\s*:?\s*/i,"");
      observed.push(...(inline.match(known)||[]));
      if(!inline&&lines[i+1]&&/^(?:(?:Facebook|Instagram|Audience Network|Messenger|Threads|WhatsApp)[ ,|·/]*?)+$/i.test(lines[i+1])) observed.push(...(lines[i+1].match(known)||[]));
    }
    for(const label of (extra.platformCandidates||[]))if(/^(?:Facebook|Instagram|Audience Network|Messenger|Threads|WhatsApp)$/i.test(label))observed.push(label);
    return [...new Set(observed.map(normalize).filter(Boolean))].join(" | ")||MISSING;
  }
  function transparencyFields(raw) {
    const lines=textLines(raw);
    const nonEU=lines.some(l=>/^Non[- ]EU[- ]targeted ad$/i.test(l));
    const eu=lines.some(l=>/^(?:EU[- ]targeted ad|Ad targeted to (?:the )?EU|Ad shown in the EU)$/i.test(l));
    const header=lines.findIndex(l=>/^Transparency by location\b/i.test(l));
    const detail=[];
    if(header>=0){
      const inline=lines[header].replace(/^Transparency by location\s*:?[ ]*/i,"");
      if(inline)detail.push(inline);
      for(let i=header+1;i<lines.length&&detail.length<16;i++){
        if(/^(?:Sponsored|Library ID|See ad details|Platforms|Started running on|This ad has multiple versions|Non[- ]EU[- ]targeted ad|EU[- ]targeted ad|Track|Shop now|Learn more)$/i.test(lines[i]))break;
        if(/^(?:Ad spend|Amount spent|Reach|Total reach|EU reach|Impressions|EU impressions|Countries|Region|Location|Country|Germany|France|Italy|Spain|Netherlands|India|European Union|EU)\b/i.test(lines[i]) || /^N\/?A$|^\d[\d,. -]*$/i.test(lines[i]))detail.push(lines[i]);
        else break;
      }
    }
    const targeting=nonEU&&!eu?"Non-EU-targeted ad":eu&&!nonEU?"EU-targeted ad":MISSING;
    return {
      "EU targeting (as displayed)":targeting,
      "Transparency by location":header>=0?"Section shown":MISSING,
      "Transparency by location (visible details)":detail.length?detail.join(" | "):MISSING,
      "Multiple versions":lines.some(l=>/\bthis ad has multiple versions\b/i.test(l))?"Yes":lines.some(l=>/\bthis ad has (?:one|a single) version\b/i.test(l))?"No":MISSING
    };
  }
  function formatValue(raw) {
    const exact=textLines(raw).find(l=>/^(Text|Image|Video|Carousel|Responsive|Display)$/i.test(l));
    return labelValue(raw,["Ad format","Format"]) || exact || "";
  }
  function parse(template, raw, sourceUrl, extra={}) {
    if(sourceOf(sourceUrl)!==template) throw new Error("Enter a valid source URL for the selected ad library.");
    raw=String(raw||"").trim();
    if(raw.length>16000) throw new Error("Paste one ad at a time (maximum 16,000 characters).");
    const lines=textLines(raw);
    const suppliedCreative=safeUrl(extra.creative||"");
    const suppliedLanding=safeUrl(extra.landing||"");
    const candidates=Array.isArray(extra.creativeCandidates) ? [...new Set(extra.creativeCandidates.map(u=>safeUrl(u)).filter(Boolean))].slice(0,20).join(" | ") : "";
    const links=Array.isArray(extra.linkCandidates) ? [...new Set(extra.linkCandidates.map(u=>safeUrl(u)).filter(Boolean))].slice(0,20).join(" | ") : "";
    const method=extra.method||"manual-paste";
    const imageLike=/\.(?:png|jpg|jpeg|webp|gif|avif|bmp)(?:[?#]|$)/i;
    const videoLike=/\.(?:mp4|webm|mov|m4v|ogv|m3u8|mpd)(?:[?#]|$)/i;
    const images=urlList([...(extra.imageCandidates||[]),extra.image||"",imageLike.test(suppliedCreative)?suppliedCreative:""]);
    const videos=urlList([...(extra.videoCandidates||[]),extra.video||"",videoLike.test(suppliedCreative)?suppliedCreative:""]);
    const posters=urlList(extra.posterCandidates);
    const embeds=urlList(extra.embedCandidates);
    const spend=metric(raw,["Amount spent","Ad spend","Total ad spend","Spend","Amount spent on this ad","Estimated amount spent","Spend range"]);
    const currencyLabel=raw.match(/^(?:Amount spent|Ad spend|Total ad spend|Spend|Amount spent on this ad|Estimated amount spent|Spend range)\s*\(\s*(INR|USD|EUR|GBP|BRL|CAD|AUD|PHP|JPY)\s*\)/im)?.[1]?.toUpperCase() || "";
    const reach=metric(raw,["Total reach","Reach","People reached","Accounts reached","Total number of recipients","Total recipients","EU total reach"]);
    const potential=metric(raw,["Potential reach","Estimated audience size","Estimated audience","Audience size"]);
    const impressions=metric(raw,["Impressions","Total impressions","Impression range","Number of times this ad was shown","Number of times the ad was shown","Times shown"]);
    const observationTime=new Date().toISOString();
    const row = {
      "Source":template===META_TEMPLATE?META:GOOGLE,
      "Source URL":sourceUrl,
      "Advertiser":String(extra.advertiser||"").trim(),
      "Ad text":String(extra.copy||"").trim(),
      "Headline":String(extra.headline||"").trim()||labelValue(raw,["Headline","Ad headline"])||MISSING,
      "Description":String(extra.description||"").trim()||labelValue(raw,["Description","Ad description","Link description"])||MISSING,
      "Ad spend (as displayed)":spend,
      "Ad spend currency (as displayed)":spend===MISSING?MISSING:(currencyLabel||spend.match(/₹|\$|€|£|¥|\b(?:INR|USD|EUR|GBP|BRL|CAD|AUD|PHP|JPY)\b/i)?.[0]||MISSING),
      "Ad spend observed at":(spend===MISSING||spend===DISPLAYED_NA)?"":observationTime,
      "Reach (as displayed)":reach,
      "Reach observed at":(reach===MISSING||reach===DISPLAYED_NA)?"":observationTime,
      "Potential reach (as displayed)":potential,
      "Potential reach observed at":(potential===MISSING||potential===DISPLAYED_NA)?"":observationTime,
      "Impressions (as displayed)":impressions,
      "Impressions observed at":(impressions===MISSING||impressions===DISPLAYED_NA)?"":observationTime,
      "Image URLs":images||MISSING,
      "Video URLs":videos||MISSING,
      "Video poster URLs":posters||MISSING,
      "Embedded video links":embeds||MISSING,
      "Creative media observed":"",
      "CTA":String(extra.cta||"").trim()||lines.find(l=>ctaPattern.test(l))||"",
      "Format":formatValue(raw),
      "Creative URL (user supplied)":suppliedCreative,
      "Creative URL candidates":candidates,
      "Landing URL (user supplied)":suppliedLanding,
      "Visible link candidates":links,
      "Raw visible evidence":raw.slice(0,16000),
      "Capture method":method,
      "Metric evidence source":"Displayed page text or pasted evidence; may include third-party overlays",
      "Captured at":observationTime
    };
    if(template===META_TEMPLATE){
      const ids=metaIds(raw);
      const sourceId=new URL(sourceUrl).searchParams.get("id");
      if(sourceId && /^\d{5,}$/.test(sourceId)) ids.push(sourceId);
      const unique=[...new Set(ids)];
      if(unique.length!==1) throw new Error("Include one Meta ad's Library ID (or its individual ad link).");
      const id=unique[0];
      const sponsored=lines.findIndex(l=>/^Sponsored$/i.test(l));
      const potential=sponsored>0?lines[sponsored-1]:"";
      row["Ad ID"]=id;
      row["Library ID"]=id;
      row["Ad URL"]="https://www.facebook.com/ads/library/?id="+id;
      row["Status"]=adStatus(raw);
      row["Start date (as displayed)"]=adDate(raw,["Started running on","Start date","Started on"]);
      row["End date (as displayed)"]=adDate(raw,["Stopped running on","Ended on","End date"]);
      row["Platforms (as displayed)"]=platformNames(raw,extra);
      Object.assign(row,transparencyFields(raw));
      const euReach=metric(raw,["EU total reach","EU reach"]);
      const euImpressions=metric(raw,["EU impressions","Total EU impressions"]);
      row["EU reach (as displayed)"]=euReach;
      // A general impressions count is kept separate unless the visible label explicitly says EU.
      row["EU impressions (as displayed)"]=euImpressions;
      row["Paid for by"]=labelValue(raw,["Paid for by","Payer"])||MISSING;
      row["Advertiser"] ||= labelValue(raw,["Advertiser","Page name"]) || (potential&&!/^(Active|Inactive|Platforms|Library ID|See ad details|Started running)/i.test(potential)?potential:"");
      row["Ad text"] ||= labelValue(raw,["Primary text","Ad text","Ad copy"]) || (sponsored>=0?lines.slice(sponsored+1).filter(l=>!ctaPattern.test(l)&&!/^See ad details$/i.test(l)&&!/^(?:Ad status|Status|Library ID|Started running on|End date|Ad spend|Amount spent|Total reach|Potential reach|Reach|Impressions|Headline|Description)\b/i.test(l)).join(" ").slice(0,6000):"");
    } else if(template===GOOGLE_TEMPLATE){
      const refs=[sourceUrl,extra.adUrl,...(extra.linkCandidates||[])]
        .filter(Boolean).map(v=>googleRef(v,sourceUrl)).filter(Boolean);
      const seen=[...new Map(refs.map(r=>[r.creativeId,r])).values()];
      if(seen.length>1) throw new Error("More than one Google creative found. Open or select just one ad.");
      if(!seen.length) throw new Error("Open an individual Google ad and use its creative page URL.");
      const ref=seen[0];
      row["Ad ID"]=ref.creativeId;
      row["Creative ID"]=ref.creativeId;
      row["Advertiser ID"]=ref.advertiserId;
      row["Ad URL"]=ref.url;
      row["Advertiser"] ||= labelValue(raw,["Advertiser","Advertiser name","Paid for by"]);
      row["Ad text"] ||= labelValue(raw,["Ad text","Headline","Description"]);
      row["Status"]=adStatus(raw);
      row["First shown (as displayed)"]=adDate(raw,["First shown on","First shown","First seen"]);
      row["Last shown (as displayed)"]=adDate(raw,["Last shown on","Last shown","Last seen"]);
      row["Region (as displayed)"]=labelValue(raw,["Region","Location"]);
    } else throw new Error("Unknown ad source.");
    row["Ad text"] ||= MISSING;
    row["Status"] ||= MISSING;
    row["Status observed at"]=row["Status"]===MISSING?"":observationTime;
    row["Creative media observed"]=[images?"image URL":"",videos?"video URL":"",posters?"video poster URL":"",embeds?"embedded video link":"",suppliedCreative?"user-supplied creative URL":""].filter(Boolean).join(" | ")||MISSING;
    return Object.fromEntries(Object.entries(row).filter(([,v])=>typeof v==="string"&&v.trim()));
  }
  function dedupKey(row){
    if([META,GOOGLE].includes(row?.Source)&&row["Ad ID"]) return row.Source+"|"+row["Ad ID"];
    return "";
  }
  globalThis.Web2SheetAds={META,GOOGLE,META_TEMPLATE,GOOGLE_TEMPLATE,sourceOf,safeUrl,metaIds,googleRef,parse,dedupKey,MISSING,DISPLAYED_NA};
})();
