const fs=require("node:fs"),path=require("node:path"),vm=require("node:vm"),assert=require("node:assert/strict");
const root=path.dirname(__dirname);
const read=n=>fs.readFileSync(path.join(root,n),"utf8");
function load(ctx,n){vm.runInContext(read(n),ctx,{filename:n});}
const sourceMeta="https://www.facebook.com/ads/library/?q=pet%20hair%20remover";
const sourceGoogle="https://adstransparency.google.com/advertiser/AR12345678901234567890/creative/CR98765432109876543210?region=IN";
const metaRaw="Active\nLibrary ID: 123456789012345\nStarted running on 23 December 2026\nExample Pet Brand\nSponsored\nRemove pet hair from your sofa.\nShop now";
const googleRaw="Advertiser: Example Pet Brand\nFormat: Video\nFirst shown: Dec 1, 2026\nLast shown: Dec 23, 2026\nHeadline: Hair free sofa\nLearn more";
const aCtx=vm.createContext({URL,console});load(aCtx,"ad-evidence.js");
const A=aCtx.Web2SheetAds;
const meta=A.parse(A.META_TEMPLATE,metaRaw,sourceMeta);
const google=A.parse(A.GOOGLE_TEMPLATE,googleRaw,sourceGoogle);
const missing=A.MISSING;
const richMeta=A.parse(A.META_TEMPLATE,metaRaw+"\nAd status: Inactive\nAmount spent (INR):\n₹1,000 – ₹4,999\nTotal reach: 25,000 - 30,000\nPotential reach: 100K - 500K\nImpressions: <100,000\nHeadline: Remove hair quickly\nDescription: Reusable roller\nEnd date: 24 December 2026",sourceMeta,{
  imageCandidates:["https://example.test/image.jpg"],videoCandidates:["https://example.test/video.mp4"],posterCandidates:["https://example.test/poster.jpg"],embedCandidates:["https://www.youtube.com/embed/example"]
});
assert.equal(richMeta["Ad spend (as displayed)"],"₹1,000 – ₹4,999");
assert.equal(richMeta["Ad spend currency (as displayed)"],"INR");
assert.equal(richMeta["Reach (as displayed)"],"25,000 - 30,000");
assert.equal(richMeta["Potential reach (as displayed)"],"100K - 500K");
assert.equal(richMeta["Impressions (as displayed)"],"<100,000");
assert.equal(richMeta["Status"],"Inactive");
assert.equal(richMeta["End date (as displayed)"],"24 December 2026");
assert.equal(richMeta["Headline"],"Remove hair quickly");
assert.equal(richMeta["Description"],"Reusable roller");
assert.equal(richMeta["Image URLs"],"https://example.test/image.jpg");
assert.equal(richMeta["Video URLs"],"https://example.test/video.mp4");
assert.equal(richMeta["Video poster URLs"],"https://example.test/poster.jpg");
assert.equal(richMeta["Ad URL"],"https://www.facebook.com/ads/library/?id=123456789012345");
assert.equal(meta["Ad spend (as displayed)"],missing);
assert.equal(meta["Reach (as displayed)"],missing);
assert.equal(meta["Potential reach (as displayed)"],missing);
assert.equal(meta["Image URLs"],missing);
const potentialOnly=A.parse(A.META_TEMPLATE,"Library ID: 123456789012345\nPotential reach: 10,000 - 20,000\nImpressions: 1,000",sourceMeta);
assert.equal(potentialOnly["Reach (as displayed)"],missing);
assert.equal(potentialOnly["Impressions (as displayed)"],"1,000");
assert.equal(potentialOnly["Status"],missing);
assert.equal(A.parse(A.META_TEMPLATE,"Library ID: 123456789012345\nReach: 0\nAmount spent: 0 INR",sourceMeta)["Reach (as displayed)"],"0");
assert.equal(A.parse(A.META_TEMPLATE,"Library ID: 123456789012345\nAmount spent: 0 INR",sourceMeta)["Ad spend (as displayed)"],"0 INR");
assert.equal(A.parse(A.GOOGLE_TEMPLATE,googleRaw+"\nNumber of times this ad was shown: 1K - 10K",sourceGoogle)["Impressions (as displayed)"],"1K - 10K");
assert.equal(A.parse(A.META_TEMPLATE,"Library ID: 123456789012345\nBuy now for ₹499!\nGet 10,000 customers",sourceMeta)["Ad spend (as displayed)"],missing);
console.log("PASS: spend, currency, actual reach vs potential reach, impression ranges, statuses, description and media.");
assert.equal(meta["Ad ID"],"123456789012345");
assert.equal(meta.Advertiser,"Example Pet Brand");
assert.equal(meta["Ad text"],"Remove pet hair from your sofa.");
assert.equal(meta.CTA,"Shop now");
assert.equal(google["Ad ID"],"CR98765432109876543210");
assert.equal(google["Advertiser ID"],"AR12345678901234567890");
assert.equal(google.Format,"Video");
assert.equal(google["First shown (as displayed)"],"Dec 1, 2026");
assert.equal(google["Ad text"],"Hair free sofa");
assert.equal(google.CTA,"Learn more");
assert.equal(A.sourceOf("https://facebook.com.evil.test/ads/library/"),"");
assert.equal(A.sourceOf("https://adstransparency.google.com.evil.test/"),"");
assert.equal(A.safeUrl("",sourceMeta),"");
assert.equal(A.safeUrl("javascript:alert(1)"),"");
assert.throws(()=>A.parse(A.META_TEMPLATE,metaRaw+"\nLibrary ID: 222222222",sourceMeta),/one Meta/);
assert.throws(()=>A.parse(A.GOOGLE_TEMPLATE,"No ID","https://adstransparency.google.com/"),/individual/);
assert.throws(()=>A.parse(A.GOOGLE_TEMPLATE,googleRaw,sourceGoogle,{linkCandidates:["https://adstransparency.google.com/advertiser/AR12345678901234567890/creative/CR1234567890"]}),/More than one/);
assert.equal(A.parse(A.GOOGLE_TEMPLATE,"",sourceGoogle)["Creative ID"],google["Creative ID"]);
assert.ok(!("ROAS" in meta));
console.log("PASS: Meta and Google parsers, IDs, source validation, media-only records and ambiguous records.");

function card(tag,text,parent,opts={}){
  return {tagName:tag.toUpperCase(),innerText:text,parentElement:parent,href:opts.href,src:opts.src,
    querySelectorAll(s){return s==="a[href]"?(opts.links||[]):(opts.media||[]);},
    matches(s){return (tag==="article"&&s.includes("article"))||(tag==="main"&&s.includes("main"))||(tag==="a"&&s.includes("a[href]"))||(tag==="img"&&s.includes("img"))||(tag==="video"&&s.includes("video"));},
    getBoundingClientRect(){return {width:200,height:150};}};
}
const doc={body:{},getElementById:()=>null,createElement:()=>({setAttribute(){},style:{},remove(){}})};doc.body.append=()=>{};
const cCtx=vm.createContext({URL,console,document:doc,location:{href:sourceMeta},getComputedStyle:()=>({display:"block",visibility:"visible",opacity:"1"}),setTimeout:()=>{}});
load(cCtx,"ad-evidence.js");load(cCtx,"ads-content.js");
const select=cCtx.Web2SheetAdSelection;
const main=card("main",metaRaw+"\nLibrary ID: 999999999",doc.body);
const img=card("img","",null,{src:"https://example.test/pet.png"});
const video=card("video","",null,{src:"https://example.test/pet.mp4"});video.poster="https://example.test/poster.png";
const iframe=card("iframe","",null,{src:"https://www.youtube.com/embed/example"});
const ad=card("article",metaRaw,main,{media:[img,video,iframe]});
const inner=card("p","Remove pet hair",ad);
assert.equal(select.choose(inner,A.META_TEMPLATE),ad);
assert.equal(select.extract(ad,A.META_TEMPLATE)["Image URLs"],"https://example.test/pet.png");
assert.equal(select.extract(ad,A.META_TEMPLATE)["Video URLs"],"https://example.test/pet.mp4");
assert.equal(select.extract(ad,A.META_TEMPLATE)["Video poster URLs"],"https://example.test/poster.png");
assert.equal(select.extract(ad,A.META_TEMPLATE)["Embedded video links"],"https://www.youtube.com/embed/example");
assert.equal(select.choose(main,A.META_TEMPLATE),null);
cCtx.location.href="https://adstransparency.google.com/advertiser/AR12345678901234567890";
const gMain=card("main","creatives",doc.body);
const gLink=card("a","Hair free sofa",null,{href:sourceGoogle});
const gad=card("article",googleRaw,gMain,{links:[gLink],media:[img]});
const ginner=card("p","Hair free sofa",gad);
assert.equal(select.choose(ginner,A.GOOGLE_TEMPLATE),gad);
assert.equal(select.extract(gad,A.GOOGLE_TEMPLATE)["Creative ID"],google["Creative ID"]);
cCtx.location.href=sourceGoogle;
const mediaOnly=card("img","",doc.body,{src:"https://example.test/creative.png"});
assert.equal(select.choose(mediaOnly,A.GOOGLE_TEMPLATE),mediaOnly);
assert.equal(select.extract(mediaOnly,A.GOOGLE_TEMPLATE)["Creative URL candidates"],"https://example.test/creative.png");
console.log("PASS: local mock DOM selection for both providers and image-only Google detail.");

const handlers={};const event=()=>({addListener(){}});
const storage={};
const chrome={runtime:{onMessage:{addListener:f=>handlers.msg=f},onInstalled:event(),onStartup:event(),sendMessage(){}},tabs:{onUpdated:event(),onRemoved:event()},storage:{local:{async get(k){return {[k]:storage[k]};},async set(o){Object.assign(storage,JSON.parse(JSON.stringify(o)));},async remove(k){delete storage[k];}}}};
let activeUrl=sourceMeta;const tabMessages=[];
chrome.tabs.get=async id=>({id,url:activeUrl});
chrome.tabs.query=async()=>[{id:1,url:activeUrl}];
chrome.tabs.sendMessage=(id,msg,reply)=>{
 tabMessages.push(msg.type);
 if(msg.type==="PING")return reply({success:true});
 if(msg.type==="SCAN_META_AD_LIBRARY")return reply({success:true,data:[richMeta,{...meta,"Ad ID":"666666666","Library ID":"666666666"}],meta:{extractionMethod:"meta-ad-page-scan",recordCount:2}});
 if(msg.type==="SCAN_PAGE")return reply({success:true,data:[{Title:"Ordinary scan"}],meta:{extractionMethod:"normal"}});
 return reply({success:false,error:"unexpected"});
};
const bCtx=vm.createContext({URL,console,chrome,structuredClone,setTimeout,clearTimeout});
load(bCtx,"background.js");
async function send(message,sender={}){
 return await new Promise(resolve=>handlers.msg(message,sender,resolve));
}
(async()=>{
 let response=await send({type:"SAVE_DATASET",mode:"append",payload:{data:[meta],meta:{extractionMethod:"ad-manual"}}});
 assert.ok(response.success,JSON.stringify(response));
 assert.equal(response.state.data.length,1);
 response=await send({type:"SAVE_DATASET",mode:"append",payload:{data:[google],meta:{extractionMethod:"ad-manual"}}});
 assert.ok(response.success,JSON.stringify(response));
 assert.equal(response.state.data.length,2);
 response=await send({type:"SAVE_DATASET",mode:"append",payload:{data:[{...meta,"Captured at":"later"}],meta:{extractionMethod:"ad-manual"}}});
 assert.ok(response.success,JSON.stringify(response));
 assert.equal(response.state.data.length,2);
 assert.ok(response.state.selectedFields.includes("Ad ID"));
 response=await send({type:"SAVE_DATASET",mode:"append",payload:{data:[richMeta],meta:{extractionMethod:"ad-manual"}}});
 assert.equal(response.state.data.length,2);
 assert.equal(response.state.data[0]["Ad spend (as displayed)"],"₹1,000 – ₹4,999");
 assert.equal(response.state.data[0]["Status"],"Inactive");
 const more=A.parse(A.META_TEMPLATE,"Library ID: 123456789012345",sourceMeta,{videoCandidates:["https://example.test/new.mp4"]});
 response=await send({type:"SAVE_DATASET",mode:"append",payload:{data:[more],meta:{extractionMethod:"ad-manual"}}});
 assert.equal(response.state.data[0]["Ad spend (as displayed)"],"₹1,000 – ₹4,999");
 assert.equal(response.state.data[0]["Status"],"Inactive");
 assert.ok(response.state.data[0]["Video URLs"].includes("https://example.test/new.mp4"));
 assert.ok(response.state.data[0]["Video URLs"].includes("https://example.test/video.mp4"));
 const meta2={...meta,"Ad ID":"555555555","Library ID":"555555555"};
 response=await send({type:"SELECTION_RESULT",success:true,data:[meta2],meta:{extractionMethod:"ad-selected"}},{tab:{id:1}});
 assert.ok(response.success,JSON.stringify(response));
 assert.equal(response.state.data.length,3);
 response=await send({type:"SAVE_DATASET",mode:"replace",payload:{data:[{Title:"Ordinary webpage record"}],meta:{extractionMethod:"normal"}}});
 assert.ok(response.success);
 assert.equal(response.state.data.length,1);
 assert.equal(response.state.data[0].Title,"Ordinary webpage record");
 response=await send({type:"SCAN_PAGE",authorizedMetaScan:false});assert.equal(response.success,false);assert.ok(!tabMessages.includes("SCAN_META_AD_LIBRARY"));
 response=await send({type:"SCAN_PAGE",authorizedMetaScan:true});assert.equal(response.success,true,JSON.stringify(response));assert.equal(response.result.meta.recordCount,2);assert.equal(response.state.data.length,3);assert.ok(tabMessages.includes("SCAN_META_AD_LIBRARY"));assert.ok(response.state.selectedFields.includes("Library ID"));
 response=await send({type:"SCAN_PAGE",authorizedMetaScan:true});assert.equal(response.state.data.length,3);
 activeUrl="https://example.test/";response=await send({type:"SCAN_PAGE"});assert.equal(response.success,true);assert.equal(response.state.data.length,1);assert.equal(response.state.data[0].Title,"Ordinary scan");
 console.log("PASS: Scan Page dispatch, authorization gate, append, repeat-scan dedup and normal-site fallback.");
 console.log("PASS: real background message handler with mocked Chrome storage, append, distinct platform IDs, deduplication and ordinary replacement.");

 // Exercise the real popup controller with a mocked document and extension APIs.
 const ids=["adsPanel","adsMeta","adsGoogle","adsOpen","adsAllowed","adsAdd","adsSelect","adsExport","adsCount","adsUrl","adsText","adsHelp","adsStatus","adsAdvertiser","adsCopy","adsHeadline","adsDescription","adsImage","adsVideo","adsCreative","adsLanding"];
 const els=Object.fromEntries(ids.map(id=>[id,{value:"",checked:false,disabled:false,textContent:"",classList:{toggle(){}},setAttribute(){},addEventListener(k,f){this[k]=f;}}]));
 let savedRows=[],downloaded=null;
 class BlobMock {constructor(parts){this.parts=parts;}}
 class UrlMock extends URL {static createObjectURL(blob){downloaded=JSON.parse(blob.parts[0]);return "blob:fixture";}static revokeObjectURL(){}}
 const pCtx=vm.createContext({URL:UrlMock,Blob:BlobMock,console,document:{getElementById:id=>els[id]},chrome:{tabs:{query:async()=>[{url:sourceGoogle}],create:async()=>{}},downloads:{download:async()=>1}},appState:{data:[]},multiScanActive:false,loadingState:false,setTimeout:()=>{},sendMessage:async msg=>{
   if(msg.type==="SAVE_DATASET"){savedRows.push(msg.payload.data[0]);return {success:true,state:{data:savedRows.slice()}};}
   if(msg.type==="SCAN_SELECTION")return {success:true};throw new Error(msg.type);
 },applyState(state){pCtx.appState.data=state.data;},renderAll(){}});
 load(pCtx,"ad-evidence.js");load(pCtx,"ads-popup.js");
 pCtx.Web2SheetAdsPopup.setup();
 await new Promise(r=>setImmediate(r));await new Promise(r=>setImmediate(r));
 assert.equal(els.adsUrl.value,sourceGoogle);
 els.adsText.value=googleRaw;await els.adsAdd.click();
 assert.equal(savedRows[0]["Creative ID"],google["Creative ID"]);
 els.adsMeta.click();els.adsUrl.value=sourceMeta;els.adsText.value=metaRaw;await els.adsAdd.click();
 assert.equal(savedRows.length,2);
 assert.equal(els.adsCount.textContent,"2 saved ads");
 els.adsAllowed.checked=true;els.adsAllowed.change();assert.equal(els.adsSelect.disabled,false);
 pCtx.appState.data.push({Title:"Unrelated non-ad"});await els.adsExport.click();
 assert.equal(downloaded.length,2);
 console.log("PASS: real popup controller with mocked Chrome APIs, provider switch, manual saves, count and ad-only JSON export.");
})().catch(e=>{console.error(e);process.exitCode=1;});
