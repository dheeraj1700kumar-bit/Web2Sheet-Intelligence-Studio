'use strict';
function linesFor(text,width,measure){
  const words=String(text).trim().split(/\s+/).filter(Boolean), lines=[];let line='';
  for(const word of words){
    if(measure(word)>width){if(line){lines.push(line);line='';}let part='';for(const ch of Array.from(word)){if(part&&measure(part+ch)>width){lines.push(part);part='';}part+=ch;}line=part;}
    else if(line&&measure(line+' '+word)>width){lines.push(line);line=word;}
    else line+=(line?' ':'')+word;
  }
  if(line)lines.push(line);return lines;
}
if(typeof module!=='undefined')module.exports={linesFor};
if(typeof document!=='undefined'){
const $=id=>document.getElementById(id), report=JSON.parse($('report').textContent), canvas=$('canvas'),ctx=canvas.getContext('2d');let photo=null,photoRequest=0,selected=0;
$('scope').textContent=report.query+' · '+report.country;
for(const [label,count] of [['Ranked ads',report.research.ad_count],['Distinct copy groups',report.research.copy_groups],['Customer discussions',report.research.discussion_count],['Trends exports',typeof report.research.trend_exports==='number'?report.research.trend_exports:(Array.isArray(report.research.trend_exports)?report.research.trend_exports.length:0)]]){
 const box=document.createElement('div');box.className='fact';const num=document.createElement('strong');num.textContent=count;box.append(num,document.createTextNode(label));$('facts').append(box);
}
report.concepts.forEach((c,i)=>{const opt=document.createElement('option');opt.value=i;opt.textContent=c.concept; $('concept').append(opt);});
function setConcept(){
 selected=Number($('concept').value);const c=report.concepts[selected];
 $('product').value=c.static_product_label;$('headline').value=c.headline;$('detail').value=c.verified_offer||c.verified_feature||c.hook;$('cta').value=c.cta;$('copy').value=c.primary_text;
 $('basis').textContent=c.research_basis;$('direction').textContent=c.visual_direction;$('prompt').textContent=c.image_prompt;$('test').textContent=c.test_hypothesis;
 $('links').replaceChildren();c.source_urls.forEach((url,i)=>{try{const parsed=new URL(url);if(parsed.protocol!=='https:')return;const a=document.createElement('a');a.href=parsed.href;a.target='_blank';a.rel='noopener noreferrer';a.textContent='Evidence '+(i+1);a.style.marginRight='12px';$('links').append(a);}catch{}});
 $('story').replaceChildren();c.silent_storyboard.forEach(s=>{const li=document.createElement('li');li.textContent=s.time+' — '+s.visual+' | Overlay: '+s.overlay;$('story').append(li);});render();
}
function textBox(value,x,y,w,h,maxSize,minSize,color,weight){
 let size=maxSize,lines=[],step=0;for(;size>=minSize;size-=2){ctx.font=weight+' '+size+'px Arial,sans-serif';step=size*1.18;lines=linesFor(value,w,t=>ctx.measureText(t).width);if(lines.length*step<=h)break;}
 if(size<minSize)return false;
 ctx.fillStyle=color;ctx.textBaseline='top';lines.forEach((line,i)=>ctx.fillText(line,x,y+i*step));return true;
}
function render(){
 const c=report.concepts[selected],h=Number($('size').value);canvas.height=h;canvas.width=1080;
 ctx.fillStyle=c.palette[0];ctx.fillRect(0,0,1080,h);ctx.fillStyle=c.palette[1];ctx.fillRect(0,0,1080,16);
 let okay=true;
 okay=textBox($('product').value,76,61,928,92,30,21,'#fff','600')&&okay;
 let headlineH=photo?230:h*.29;
 okay=textBox($('headline').value,76,164,928,headlineH,86,34,'#fff','bold')&&okay;
 const detailY=164+headlineH+20;
 okay=textBox($('detail').value,76,detailY,928,140,39,23,'#f3f2ec','normal')&&okay;
 if(photo){
   const top=detailY+152,boxH=h-172-top;ctx.fillStyle='#f7f5f1';ctx.fillRect(76,top,928,boxH);
   const scale=Math.min(888/photo.width,(boxH-32)/photo.height),w=photo.width*scale,ph=photo.height*scale;
   ctx.drawImage(photo,76+(928-w)/2,top+(boxH-ph)/2,w,ph);
 }else{ctx.fillStyle=c.palette[1];ctx.fillRect(76,h-290,168,10);}
 ctx.fillStyle=c.palette[1];ctx.fillRect(76,h-134,928,82);
 okay=textBox($('cta').value,100,h-115,880,54,38,22,c.palette[0],'bold')&&okay;
 $('err').textContent=okay?'':'Some text is too long for this layout. Shorten it before downloading.';$('download').disabled=!okay;
}
function download(blob,name){const url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000);}
$('download').onclick=()=>{if(!$('download').disabled)canvas.toBlob(blob=>{if(blob)download(blob,'web2sheet-'+report.concepts[selected].key+'.png');},'image/png');};
$('exportCopy').onclick=()=>{const c=report.concepts[selected];download(new Blob([JSON.stringify({...c,static_product_label:$('product').value,headline:$('headline').value,static_supporting_line:$('detail').value,cta:$('cta').value,primary_text:$('copy').value},null,2)],{type:'application/json'}),'creative-brief.json');};
$('photo').onchange=()=>{const file=$('photo').files[0],request=++photoRequest;if(!file)return;if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>20*1024*1024){$('err').textContent='Choose a JPEG, PNG or WebP under 20 MB.';return;}const url=URL.createObjectURL(file),img=new Image();img.onload=()=>{URL.revokeObjectURL(url);if(request!==photoRequest)return;photo=img;render();};img.onerror=()=>{URL.revokeObjectURL(url);if(request===photoRequest)$('err').textContent='Could not load the image.';};img.src=url;};
$('clear').onclick=()=>{photoRequest++;photo=null;$('photo').value='';render();};
for(const id of ['product','headline','detail','cta','size'])$(id).addEventListener('input',render);
$('concept').onchange=setConcept;setConcept();
}
