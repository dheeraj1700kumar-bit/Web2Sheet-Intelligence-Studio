const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path'),assert=require('node:assert/strict');
const context=vm.createContext({URL,console,NodeFilter:{SHOW_TEXT:4},setTimeout:f=>{f();},getComputedStyle:()=>({display:'block',visibility:'visible',opacity:'1'}),location:{href:'https://www.facebook.com/ads/library/?q=massager&country=IN'}});
function el(tag,raw,parent=null,attrs={},children=[]){
 return {tagName:tag.toUpperCase(),innerText:raw,parentElement:parent,attrs,children,
  matches:s=>s.split(',').includes(tag),getBoundingClientRect:()=>({width:400,height:250}),
  getAttribute:k=>attrs[k]||null,
  querySelectorAll(s){return children.filter(n=>s==='img,video,iframe'?['IMG','VIDEO','IFRAME'].includes(n.tagName):s==='a[href]'?n.tagName==='A':s.includes('aria-label')?!!n.attrs['aria-label']:false);},
  querySelector(s){return this.querySelectorAll(s)[0]||null;}
 };
}
const body=el('body',''),main=el('main','',body);
const raw1='Active\nLibrary ID: 123456789\nStarted running on 20 December 2026\nPlatforms\nThis ad has multiple versions\nSee ad details\nNon EU-targeted ad\nAd Spend N/A Reach N/A\nFlexnest\nSponsored\nTired feet? Try this.\nDescription: Quiet foot massager\nShop now';
const raw2='Inactive\nLibrary ID: 987654321\nStarted running on 19 December 2026\nPlatforms: Facebook, Instagram\nEU-targeted ad\nTransparency by location\nGermany: 230\nAd spend: €30 - €50\nEU total reach: 240\nEU impressions: 1,100\nSee ad details\nExample brand\nSponsored\nRecover faster.\nLearn more';
const raw3='Active\nLibrary ID: 555555555\nStarted running on 22 December 2026\nPlatforms: Messenger\nNon EU-targeted ad\nThird brand\nSponsored\nNew creative\nShop now';
const img=el('img','',null);img.src='https://example.test/creative.jpg';
const video=el('video','',null);video.src='https://example.test/clip.mp4';video.poster='https://example.test/poster.jpg';
const platform=el('span','',null,{'aria-label':'Instagram'});
const a=el('article',raw1,main,{},[img,platform]),b=el('article',raw2,main,{},[video]),c=el('article',raw3,main);
const aId=el('span','Library ID: 123456789',a),bId=el('span','Library ID: 987654321',b),cId=el('span','Library ID: 555555555',c);
const initial=[aId,bId,aId], final=[...initial,cId];let loaded=false,top=20;
const scrolling={get scrollTop(){return top;},set scrollTop(v){top=v;if(v>100)loaded=true;},get scrollHeight(){return 900;},clientHeight:300};
context.document={body,documentElement:scrolling,scrollingElement:scrolling,title:'Meta Ad Library',createTreeWalker(){const nodes=(loaded?final:initial).map(parentElement=>({nodeValue:parentElement.innerText,parentElement}));return {nextNode:()=>nodes.shift()||null};}};
for(const file of ['ad-evidence.js','ads-content.js'])vm.runInContext(fs.readFileSync(path.join(__dirname,'..',file),'utf8'),context);
(async()=>{
 const A=context.Web2SheetAds,S=context.Web2SheetAdSelection;
 const initialScan=await S.scanMetaPage({scroll:false});assert.equal(initialScan.data.length,2);
 const result=await S.scanMetaPage({scroll:true,maxSteps:20});assert.equal(result.success,true);assert.equal(result.data.length,3);assert.equal(result.meta.detectedLibraryIds,3);assert.equal(result.meta.partial,false);assert.equal(result.meta.scanStopReason,'end-of-loaded-results');assert.equal(top,20);
 const one=result.data.find(v=>v['Library ID']==='123456789'),two=result.data.find(v=>v['Library ID']==='987654321');
 assert.equal(one['Status'],'Active');assert.equal(one['Start date (as displayed)'],'20 December 2026');assert.equal(one['Multiple versions'],'Yes');assert.equal(one['Platforms (as displayed)'],'Instagram');
 assert.equal(one['Ad spend (as displayed)'],A.DISPLAYED_NA);assert.equal(one['Reach (as displayed)'],A.DISPLAYED_NA);assert.equal(one['Ad spend observed at'],undefined);
 assert.equal(one['Ad URL'],'https://www.facebook.com/ads/library/?id=123456789');assert.equal(one['Image URLs'],img.src);assert.equal(one['Description'],'Quiet foot massager');
 assert.equal(two['Status'],'Inactive');assert.equal(two['EU targeting (as displayed)'],'EU-targeted ad');assert.equal(two['EU reach (as displayed)'],'240');assert.equal(two['EU impressions (as displayed)'],'1,100');assert.equal(two['Ad spend (as displayed)'],'€30 - €50');assert.equal(two['Transparency by location'],'Section shown');assert.ok(two['Transparency by location (visible details)'].includes('Germany: 230'));assert.equal(two['Video URLs'],video.src);
 console.log('PASS: page scan collects multiple cards, deduplicates Library IDs, discovers dynamically loaded ads, restores scroll, extracts requested fields and distinguishes missing from N/A.');
})().catch(e=>{console.error(e);process.exitCode=1;});
