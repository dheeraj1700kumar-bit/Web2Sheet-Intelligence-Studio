/* Local, silent media review. No fetch, uploads, external assets, audio playback or model calls. */
const VisualStats=(()=>{
 function stats(bytes){
   let n=0,lum=0,dark=0,light=0;const bins=new Map();
   for(let i=0;i<bytes.length;i+=4){
     if(bytes[i+3]<128)continue;
     const r=bytes[i],g=bytes[i+1],b=bytes[i+2],y=.2126*r+.7152*g+.0722*b;
     n++;lum+=y;if(y<55)dark++;if(y>=200)light++;
     const k=[r>>6,g>>6,b>>6].join(",");const a=bins.get(k)||[0,0,0,0];a[0]++;a[1]+=r;a[2]+=g;a[3]+=b;bins.set(k,a);
   }
   const palette=[...bins.values()].sort((a,b)=>b[0]-a[0]).slice(0,5).map(a=>({hex:"#"+a.slice(1).map(v=>Math.round(v/a[0]).toString(16).padStart(2,"0")).join(""),sample_percent:Math.round(1000*a[0]/n)/10}));
   return {pixels:n,palette,mean_luminance:n?Math.round(lum/n):null,dark_percent:n?Math.round(1000*dark/n)/10:null,light_percent:n?Math.round(1000*light/n)/10:null};
 }
 function frameDifference(a,b){
   if(a.length!==b.length||!a.length)return null;
   let total=0;for(let i=0;i<a.length;i+=4)total+=Math.abs(a[i]-b[i])+Math.abs(a[i+1]-b[i+1])+Math.abs(a[i+2]-b[i+2]);
   return Math.round(total/(a.length/4*3*255)*1000)/10;
 }
 return {stats,frameDifference};
})();
if(typeof module!=="undefined")module.exports=VisualStats;

function bootCreativeReview(report){
 const $=id=>document.getElementById(id);
 const reviews={},adByKey=new Map(report.ads.map(a=>[a.source+":"+a.id,a]));
 let busy=false,activeKey="",currentStats=null,selectedFile=null;
 function E(tag,value,parent){const x=document.createElement(tag);if(value!==null&&value!==undefined)x.textContent=String(value);if(parent)parent.appendChild(x);return x;}
 const filter=$("relevance"),picker=$("adPicker");
 function opt(value,label,parent){const x=E("option",label,parent);x.value=value;return x;}
 function labelValue(parent,label,value){const p=E("p",null,parent);E("strong",label+": ",p);p.append(document.createTextNode(value==null||value===""?"Not captured":String(value)));}
 function renderPicker(){
   const prev=picker.value;picker.replaceChildren();
   report.ads.filter(a=>filter.value==="all"||a.relevance===filter.value).forEach(a=>opt(a.source+":"+a.id,(a.advertiser||"Unknown")+" · "+(a.age_days??"?")+" days · "+a.id,picker));
   if([...picker.options].some(x=>x.value===prev))picker.value=prev;renderAd();
 }
 function renderAd(){
   activeKey=picker.value;const a=adByKey.get(activeKey),c=a?.creative;
   $("adDetails").replaceChildren();$("claims").replaceChildren();$("signalList").replaceChildren();
   $("file").value="";selectedFile=null;currentStats=null;$("visualStats").replaceChildren();$("visualStatus").textContent="No local media selected.";
   $("visualNotes").value="";$("storyNotes").value="";$("visualHook").value="";$("visualStyle").value="";$("reviewSaved").textContent="";
   if(!a)return;
   const p=$("adDetails");
   labelValue(p,"Advertiser",a.advertiser);labelValue(p,"Relevance",a.relevance);labelValue(p,"Observed age",a.age_days==null?null:a.age_days+" days");labelValue(p,"Research score",a.research_score);
   labelValue(p,"Copy opening candidate",c.copy_opening_candidate);labelValue(p,"Copy basis",c.copy_basis);labelValue(p,"CTA",c.cta);labelValue(p,"Headline",c.separate_headline);labelValue(p,"Description",c.separate_description);
   labelValue(p,"Price / discount text (not ad spend)",c.visible_price_or_discount_candidates.join(" · "));
   labelValue(p,"Media reference",a.creative_media);
   if(a.ad_url){const link=E("a","Open original ad",p);link.href=a.ad_url;link.target="_blank";link.rel="noopener noreferrer";}
   for(const s of c.signals){const node=E("li",null,$("signalList"));E("strong",s.signal,node);E("p",s.evidence_excerpt,node);}
   if(!c.signals.length)E("li","No configured English keyword signals found; review the copy manually.",$("signalList"));
   for(const s of c.claim_flags)E("li",s.evidence_excerpt,$("claims"));
   if(!c.claim_flags.length)E("li","No configured claim flags found. This does not prove claims are accurate.",$("claims"));
   const old=reviews[activeKey];
   if(old){
     $("visualHook").value=old.manual_review.visual_hook||"";$("visualStyle").value=old.manual_review.visual_style||"";
     $("storyNotes").value=old.manual_review.sequence||"";$("visualNotes").value=old.manual_review.notes||"";
     currentStats=old.pixel_analysis||null;renderStats(currentStats);
     $("reviewSaved").textContent="Saved in this report session. Export reviews before closing.";
     $("visualStatus").textContent=currentStats?"Restored local analysis from this report session.":"Manual notes only.";
   }
 }
 function charts(){
   const p=$("cohortInsights");p.replaceChildren();
   for(const c of report.cohorts){
     const section=E("article",null,p);E("h3",c.query+" · "+(c.country||"Unknown region"),section);E("p",c.eligible_ads+" ranked ads / "+c.distinct_normalized_copy_groups+" distinct captured copy groups",section);
     for(const a of c.angle_counts){const line=E("div",null,section);line.className="angle";E("strong",a.angle+" — "+a.copy_groups+" groups",line);const meter=E("meter",null,line);meter.min=0;meter.max=Math.max(c.distinct_normalized_copy_groups,1);meter.value=a.copy_groups;E("p",a.test_hypothesis,line);}
     E("p",c.note,section).className="muted";
   }
 }
 function waitEvent(target,event,ms=9000){
   if(event==="loadeddata"&&target.readyState>=2)return Promise.resolve();
   return new Promise((resolve,reject)=>{
     const done=()=>{clean();resolve();},bad=()=>{clean();reject(Error("Media could not be decoded by this browser."));};
     const timeout=setTimeout(()=>{clean();reject(Error("Media analysis timed out."));},ms);
     function clean(){clearTimeout(timeout);target.removeEventListener(event,done);target.removeEventListener("error",bad);}
     target.addEventListener(event,done,{once:true});target.addEventListener("error",bad,{once:true});
   });
 }
 function sample(element,w,h){
   const canvas=document.createElement("canvas");const scale=Math.min(1,128/Math.max(w,h));
   canvas.width=Math.max(1,Math.round(w*scale));canvas.height=Math.max(1,Math.round(h*scale));
   const ctx=canvas.getContext("2d",{willReadFrequently:true});ctx.drawImage(element,0,0,canvas.width,canvas.height);
   return ctx.getImageData(0,0,canvas.width,canvas.height).data;
 }
 async function reviewFile(file){
   if(!file)throw Error("Choose a local image or video.");
   if(file.size>250*1024*1024)throw Error("Choose a file smaller than 250 MB.");
   const mime=file.type.toLowerCase(),name=file.name.toLowerCase();
   const image=["image/jpeg","image/png","image/webp","image/gif","image/bmp","image/avif"].includes(mime)||(!mime&&/\.(jpg|jpeg|png|webp|gif|bmp|avif)$/.test(name));
   const video=["video/mp4","video/webm","video/quicktime","video/x-m4v","video/ogg"].includes(mime)||(!mime&&/\.(mp4|webm|mov|m4v|ogv)$/.test(name));
   if(!image&&!video)throw Error("Supported local files: common raster images or browser-decodable videos (MP4/WebM, etc.).");
   const url=URL.createObjectURL(file);let v;
   try{
     if(image){
       const img=new Image();const loaded=waitEvent(img,"load");img.src=url;await loaded;
       const w=img.naturalWidth,h=img.naturalHeight;if(!w||!h)throw Error("Invalid image dimensions.");
       return {analysis_type:"local raster sample",filename:file.name,width:w,height:h,aspect_ratio:Number((w/h).toFixed(3)),duration_seconds:null,frames:[{at_seconds:null,...VisualStats.stats(sample(img,w,h))}],frame_differences:[],semantic_analysis:"Not performed"};
     }
     v=document.createElement("video");v.muted=true;v.volume=0;v.preload="auto";v.playsInline=true; // never play audio or video
     const loaded=waitEvent(v,"loadeddata");v.src=url;await loaded;
     if(!Number.isFinite(v.duration)||v.duration<=0||!v.videoWidth||!v.videoHeight)throw Error("Video metadata unavailable.");
     const times=[0,.25,.5,.75,.95].map(f=>v.duration*f),frames=[],diffs=[];let previous=null;
     for(const t of times){
       if(Math.abs(v.currentTime-t)>.015){const sought=waitEvent(v,"seeked");v.currentTime=t;await sought;}
       const bytes=sample(v,v.videoWidth,v.videoHeight);
       frames.push({at_seconds:Number(v.currentTime.toFixed(2)),...VisualStats.stats(bytes)});
       if(previous)diffs.push(VisualStats.frameDifference(previous,bytes));
       previous=bytes;
     }
     return {analysis_type:"silent sampled video frames",filename:file.name,width:v.videoWidth,height:v.videoHeight,aspect_ratio:Number((v.videoWidth/v.videoHeight).toFixed(3)),duration_seconds:Number(v.duration.toFixed(2)),frames,frame_differences:diffs,semantic_analysis:"Not performed"};
   }finally{if(v){v.pause();v.removeAttribute("src");v.load();}URL.revokeObjectURL(url);}
 }
 function renderStats(data){
   const p=$("visualStats");p.replaceChildren();if(!data)return;
   labelValue(p,"File",data.filename);labelValue(p,"Dimensions",data.width+" × "+data.height);labelValue(p,"Aspect ratio (width/height)",data.aspect_ratio);if(data.duration_seconds!==null)labelValue(p,"Duration",data.duration_seconds+" seconds");
   const grid=E("div",null,p);grid.className="frameGrid";
   for(const f of data.frames){const b=E("div",null,grid);b.className="frame";E("strong",f.at_seconds==null?"Image sample":f.at_seconds+" s",b);E("p","Mean brightness: "+(f.mean_luminance??"N/A")+" / 255",b);
     const colors=E("div",null,b);colors.className="palette";for(const s of f.palette){const chip=E("span",s.hex+" · "+s.sample_percent+"%",colors);if(/^#[0-9a-f]{6}$/i.test(s.hex))chip.style.borderLeft="12px solid "+s.hex;}}
   if(data.frame_differences.length)labelValue(p,"Sample-to-sample mean pixel difference (%)",data.frame_differences.join(", "));
   E("p","Sampled colors and frame-change signals only; these do not identify objects, emotion, scene cuts or visual hook automatically.",p).className="muted";
 }
 $("file").addEventListener("change",()=>{selectedFile=$("file").files[0]||null;currentStats=null;renderStats(null);$("visualStatus").textContent=selectedFile?"Selected "+selectedFile.name+" — click Analyze local file.":"No local media selected.";});
 $("analyzeFile").addEventListener("click",async()=>{
   if(busy||!activeKey)return;
   busy=true;picker.disabled=true;filter.disabled=true;$("file").disabled=true;$("analyzeFile").disabled=true;$("saveReview").disabled=true;
   $("visualStatus").textContent="Analyzing local pixel samples…";
   try{currentStats=await reviewFile(selectedFile);renderStats(currentStats);$("visualStatus").textContent="Local visual measurements complete. Add semantic review notes separately.";}
   catch(e){$("visualStatus").textContent=e.message;currentStats=null;renderStats(null);}
   finally{busy=false;picker.disabled=false;filter.disabled=false;$("file").disabled=false;$("analyzeFile").disabled=false;$("saveReview").disabled=false;}
 });
 $("saveReview").addEventListener("click",()=>{
   if(!activeKey||busy)return;
   const a=adByKey.get(activeKey),notes={visual_hook:$("visualHook").value.trim(),visual_style:$("visualStyle").value.trim(),sequence:$("storyNotes").value.trim(),notes:$("visualNotes").value.trim()};
   if(!currentStats&&!Object.values(notes).some(Boolean)){$("reviewSaved").textContent="Attach local media or enter at least one review note first.";return;}
   reviews[activeKey]={source:a.source,id:a.id,ad_url:a.ad_url,reviewed_at:new Date().toISOString(),pixel_analysis:currentStats,manual_review:notes,manual_review_source:"User-entered notes; not model verified."};
   $("reviewSaved").textContent="Saved in memory. Export reviews before closing."; $("reviewCount").textContent=Object.keys(reviews).length+" review(s) saved";
 });
 $("exportReviews").addEventListener("click",()=>{
   if(!Object.keys(reviews).length){$("reviewSaved").textContent="No reviews to export yet.";return;}
   const blob=new Blob([JSON.stringify({reviews:Object.values(reviews)},null,2)],{type:"application/json"});
   const url=URL.createObjectURL(blob),a=E("a",null,document.body);a.href=url;a.download="creative_visual_reviews.json";a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);
 });
 $("importReviews").addEventListener("change",async()=>{
   try{
     if(busy)throw Error("Wait for the current analysis to finish.");
     const file=$("importReviews").files[0];if(!file)return;
     if(file.size>5*1024*1024)throw Error("Review JSON must be less than 5 MB.");
     const obj=JSON.parse(await file.text());if(!Array.isArray(obj.reviews))throw Error("Invalid review export.");
     let n=0;
     for(const review of obj.reviews){
       const key=String(review.source)+":"+String(review.id),a=adByKey.get(key);
       if(!a||!review.manual_review||typeof review.manual_review!=="object")continue;
       const notes={};for(const field of ["visual_hook","visual_style","sequence","notes"])notes[field]=String(review.manual_review[field]||"").slice(0,10000);
       let pixel=null;
       const v=review.pixel_analysis;
       if(v&&Array.isArray(v.frames)&&v.frames.length<=5&&Number.isFinite(v.width)&&Number.isFinite(v.height)&&v.frames.every(f=>Array.isArray(f.palette)&&f.palette.length<=5&&f.palette.every(p=>typeof p.hex==="string"&&/^#[0-9a-f]{6}$/i.test(p.hex)&&Number.isFinite(p.sample_percent)))){
         pixel={analysis_type:String(v.analysis_type||"Imported measurement"),filename:String(v.filename||""),width:v.width,height:v.height,aspect_ratio:Number(v.aspect_ratio),duration_seconds:v.duration_seconds===null?null:Number(v.duration_seconds),frames:v.frames,frame_differences:Array.isArray(v.frame_differences)?v.frame_differences.slice(0,4):[],semantic_analysis:"Not performed; imported review."};
       }
       reviews[key]={source:a.source,id:a.id,ad_url:a.ad_url,reviewed_at:String(review.reviewed_at||""),pixel_analysis:pixel,manual_review:notes,manual_review_source:"Imported user review; not independently verified."};n++;
     }
     $("reviewCount").textContent=Object.keys(reviews).length+" review(s) saved";
     renderAd();$("reviewSaved").textContent="Imported "+n+" matching review(s). Export again after editing.";
   }catch(e){$("reviewSaved").textContent=e.message;}
   finally{$("importReviews").value="";}
 });
 filter.addEventListener("change",renderPicker);picker.addEventListener("change",renderAd);
 charts();renderPicker();
}
