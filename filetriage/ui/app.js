// FileTriage page script. Config (token, start folder, home, saved settings) comes from window.FT, set by the server.
const T=FT.token,START=FT.start,HOME=FT.home,SET=FT.settings||{};
// cwd = folder shown at the top level; items = its entries; kids = loaded subfolder entries; open = expanded folders
let cwd="",items=[],sel=null,anchor=null;const kids=new Map(),open=new Set();
const marked=new Map();  // selected (ticked) items: path -> item; Delete and Move act on these
const stats=new Map(),inflight=new Map();  // folder sizes/summaries: path -> result (from /api/dirstats)
let sortKey=SET.sort||"name",sortDesc=!!SET.desc,recent=SET.recent||[];
const $=id=>document.getElementById(id);
const api=(path,params)=>fetch(path+"?"+new URLSearchParams({t:T,...params})).then(r=>r.json());
const post=(path,body)=>fetch(path,{method:"POST",headers:{"X-Token":T,"Content-Type":"application/json"},body:JSON.stringify(body)}).then(r=>r.json());
const {SEP,DRIVES,isRoot,joinP,parentOf,baseName,isInside,pretty,expand,ancestors}=makePaths(FT.sep,FT.win,FT.home);  // see paths.js
// ----- dates, sizes -----
const hm=d=>d.toLocaleTimeString([], {hour:"2-digit",minute:"2-digit"});
const fmtDate=t=>{const d=new Date(t*1000),now=new Date(),same=d.toDateString()===now.toDateString();
 return same?"Today, "+hm(d):d.toLocaleDateString([], {day:"numeric",month:"short",year:"numeric"})+", "+hm(d)};
// list rows: date and time, as short as it can be while staying clear
const rowDate=t=>{if(!t)return "";const d=new Date(t*1000),now=new Date(),y=new Date(now);y.setDate(now.getDate()-1);
 if(d.toDateString()===now.toDateString())return "Today, "+hm(d);
 if(d.toDateString()===y.toDateString())return "Yesterday, "+hm(d);
 return d.toLocaleDateString([], d.getFullYear()===now.getFullYear()?{day:"numeric",month:"short"}:{day:"numeric",month:"short",year:"numeric"})+", "+hm(d)};
const DAY=86400000;
// colour by age: today / last 7 days / last 12 months / older
const age=t=>{const d=new Date(t*1000),now=new Date();
 return d.toDateString()===now.toDateString()?"today":now-d<7*DAY?"week":now-d<365*DAY?"year":"old"};
const AGE_LABEL={today:"Changed today",week:"Changed in the last 7 days",year:"Changed in the last 12 months",old:"Not changed for over a year"};
function ago(t){const s=(Date.now()-t*1000)/1000;if(s<60)return "just now";
 let u=[60,"minute"];for(const x of [[60,"minute"],[3600,"hour"],[86400,"day"],[604800,"week"],[2629800,"month"],[31557600,"year"]])if(s>=x[0])u=x;
 const n=Math.floor(s/u[0]);return u[1]==="day"&&n===1?"yesterday":n+" "+u[1]+(n>1?"s":"")+" ago"}
const fmt=b=>b<1024?b+" B":b<1048576?(b/1024).toFixed(1)+" KB":b<1073741824?(b/1048576).toFixed(1)+" MB":b<1099511627776?(b/1073741824).toFixed(2)+" GB":(b/1099511627776).toFixed(2)+" TB";
const num=n=>n.toLocaleString();
const plural=(n,w)=>num(n)+" "+w+(n===1?"":"s");
function toast(m){const t=$("toast");t.textContent=m;t.style.opacity=1;clearTimeout(t._h);t._h=setTimeout(()=>t.style.opacity=0,2200)}
function el(tag,props={},kids=[]){const e=Object.assign(document.createElement(tag),props);kids.forEach(k=>k!=null&&k!==false&&e.append(k));return e}
function crumbs(){const c=$("crumbs");c.replaceChildren();
 ancestors(cwd).forEach(([label,p],i)=>{if(i)c.append(" › ");c.append(el("a",{textContent:label,title:p,onclick:()=>load(p)}))});
 c.title=cwd;$("path").value=pretty(cwd);document.title=baseName(cwd)+" — FileTriage"}
async function fetchDir(p){const r=await api("/api/list",{p});if(r.error)return r;r.items.forEach(i=>i.path=joinP(r.path,i.name));return r}
// open a folder as the new top-level view (double-click / Enter / path box / Home)
async function load(p,keep){if(editing&&!keep){if(busy())return;closeEditor(true)}
 const r=await fetchDir(p);if(r.error)return toast(r.error);
 if(r.path!==cwd){$("filter").value="";open.clear();kids.clear();marked.clear();anchor=null}
 cwd=r.path;items=r.items;crumbs();if(!keep)clearSel();render();updateSelBar();pump()}
// re-read the top level and every expanded folder (after rename/delete/move/save)
async function refresh(){await load(cwd,true);
 for(const p of [...open]){const r=await fetchDir(p);if(r.error){open.delete(p);kids.delete(p)}else kids.set(p,r.items)}
 const now=new Map();[items,...kids.values()].forEach(l=>l.forEach(i=>now.set(i.path,i)));
 for(const p of [...marked.keys()])now.has(p)?marked.set(p,now.get(p)):marked.delete(p);  // drop ticks on items that are gone
 render();updateSelBar();updateButtons()}
async function toggle(i,want){const isOpen=open.has(i.path);if(want===isOpen)return;
 if(isOpen){open.delete(i.path);if(sel&&isInside(sel,i.path)){const it=findRow(i.path);if(it)select(it.i)}render();return}
 const r=await fetchDir(i.path);if(r.error)return toast(r.error);kids.set(i.path,r.items);open.add(i.path);render();pump()}
// ----- sorting: folders always first, then by name / date / size -----
const SORT_DESC_FIRST={name:false,date:true,size:true};
const SORT_SAY={name:["A to Z","Z to A"],date:["oldest first","newest first"],size:["smallest first","largest first"]};
const sizeOf=i=>i.dir?((stats.get(i.path)||{}).size??-1):i.size;
function sorted(list){const dir=sortDesc?-1:1,byName=(a,b)=>a.name.localeCompare(b.name,undefined,{numeric:true,sensitivity:"base"});
 const cmp={name:byName,date:(a,b)=>a.mtime-b.mtime,size:(a,b)=>sizeOf(a)-sizeOf(b)}[sortKey]||byName;
 return [...list].sort((a,b)=>(b.dir-a.dir)||dir*cmp(a,b)||byName(a,b))}
function showSort(){document.querySelectorAll("#sortbar button").forEach(b=>{const on=b.dataset.k===sortKey;
 b.className=on?"on":"";b.textContent=b.dataset.label+(on?(sortDesc?" ↓":" ↑"):"");
 b.title=on?"Sorted "+SORT_SAY[b.dataset.k][+sortDesc]+" — click to reverse":"Sort by "+b.dataset.label.toLowerCase()})}
function setSort(k,desc){sortKey=k;sortDesc=desc;showSort();post("/api/settings",{sort:k,desc});render();pump()}
document.querySelectorAll("#sortbar button").forEach(b=>b.onclick=()=>{const k=b.dataset.k;setSort(k,k===sortKey?!sortDesc:SORT_DESC_FIRST[k]);focusList()});
function cycleSort(){const ks=Object.keys(SORT_DESC_FIRST),k=ks[(ks.indexOf(sortKey)+1)%ks.length];setSort(k,SORT_DESC_FIRST[k]);
 toast("Sorted by "+k+", "+SORT_SAY[k][+sortDesc])}
// flattened tree in display order: [{i, depth}]
function rows(){const f=$("filter").value.toLowerCase(),h=$("hidden").checked,out=[];
 const walk=(list,depth)=>{for(const i of sorted(list)){if(!h&&i.hidden)continue;
  const start=out.length;out.push({i,depth});let child=0;
  if(i.dir&&open.has(i.path)){walk(kids.get(i.path)||[],depth+1);child=out.length-start-1}
  if(f&&!i.name.toLowerCase().includes(f)&&child===0)out.length=start}};  // keep a folder if a child matches
 walk(items,0);return out}
const findRow=p=>rows().find(r=>r.i.path===p);
function render(){const ul=$("list");ul.replaceChildren();
 if(parentOf(cwd)!==null){const up=el("li",{className:sel===UP?"sel":"",title:"Parent folder: "+pretty(parentOf(cwd)),onclick:()=>goUp()},[el("span",{className:"tw"}),el("span",{className:"ic",textContent:"⬆"}),el("span",{className:"n",textContent:".."})]);
  if(sel===UP)requestAnimationFrame(()=>up.scrollIntoView({block:"nearest"}));ul.append(up)}
 rows().forEach(({i,depth})=>{const isOpen=open.has(i.path),m=marked.has(i.path),st=i.dir&&stats.get(i.path);
  const tw=el("span",{className:"tw"+(i.dir?" on":""),textContent:i.dir?(isOpen?"▾":"▸"):"",title:i.dir?(isOpen?"Collapse":"Expand"):""});
  if(i.dir)tw.onclick=e=>{e.stopPropagation();toggle(i);focusList()};
  tw.ondblclick=e=>e.stopPropagation();
  const li=el("li",{className:(sel===i.path?"sel":"")+(m?" mark":""),style:"padding-left:"+(6+depth*18)+"px",title:i.path},[tw,
   el("span",{className:"ic",textContent:m?"☑":i.dir?(isOpen?"📂":"📁"):"📄",title:m?"Selected (Space to untick)":""}),
   el("span",{className:"n",textContent:i.name}),
   el("span",{className:"d"+(i.mtime?" "+age(i.mtime):""),textContent:rowDate(i.mtime),title:i.mtime?fmtDate(i.mtime)+" · "+ago(i.mtime)+"\n"+AGE_LABEL[age(i.mtime)]:""}),
   el("span",{className:"s",textContent:i.dir?(st&&!st.error?fmt(st.size):""):fmt(i.size),title:i.dir&&st&&!st.error?plural(st.files,"file")+" inside":""})]);
  li.onclick=e=>{if(e.ctrlKey||e.metaKey){toggleMark(i);select(i,true);focusList();return}
   if(e.shiftKey&&anchor){markRange(anchor,i.path);select(i,true);focusList();return}
   select(i);focusList()};
  if(sel===i.path)requestAnimationFrame(()=>li.scrollIntoView({block:"nearest"}));
  li.ondblclick=e=>!e.ctrlKey&&!e.shiftKey&&i.dir&&load(i.path).then(focusList);ul.append(li)})}
// ----- ticking several items (Space, Shift+↑/↓, Ctrl+click, Shift+click, Ctrl+A) -----
function marksChanged(){render();updateSelBar();updateButtons();pump()}
function toggleMark(i,on){(on??!marked.has(i.path))?marked.set(i.path,i):marked.delete(i.path);marksChanged()}
function markRange(a,b){const v=rows(),x=v.findIndex(r=>r.i.path===a),y=v.findIndex(r=>r.i.path===b);if(x<0||y<0)return;
 for(let k=Math.min(x,y);k<=Math.max(x,y);k++)marked.set(v[k].i.path,v[k].i);marksChanged()}
function clearMarks(){if(!marked.size)return;marked.clear();marksChanged()}
// what Delete / Move act on: the ticked items (minus ones inside a ticked folder), else the selected item
function targets(){if(marked.size){const ps=[...marked.keys()];return ps.filter(p=>!ps.some(q=>isInside(p,q)))}
 return sel&&sel!==UP?[sel]:[]}
function updateSelBar(){const b=$("selbar");if(!marked.size){b.hidden=true;return}
 const ts=targets();let size=0,waiting=0;
 for(const p of ts){const i=marked.get(p);if(!i.dir)size+=i.size;else{const s=stats.get(p);if(s&&!s.error)size+=s.size;else if(!s)waiting++}}
 b.firstChild.textContent="☑ "+ts.length+" selected · "+fmt(size)+(waiting?" + measuring "+plural(waiting,"folder")+"…":"");b.hidden=false}
function updateButtons(){const n=targets().length,ed=!!editing,many=marked.size>0&&n>1,b=$("btnDelete");
 $("btnRename").disabled=ed||!sel||sel===UP;$("btnMove").disabled=b.disabled=ed||!n;
 $("btnMove").textContent=many?"Move "+n+"…":"Move…";if(!b.dataset.confirm)b.textContent=many?"Delete "+n:"Delete"}
$("selClear").onclick=()=>{clearMarks();focusList()};
// ----- folder sizes: measured in the background by the server; a newer request in the same slot cancels the older -----
async function measure(p,slot){if(stats.has(p))return stats.get(p);
 if(inflight.has(p)){const r=await inflight.get(p);if(r)return r}
 const pr=api("/api/dirstats",{p,slot}).then(r=>{if(r.cancelled)return null;const v=r.error?{error:r.error}:r;v.at=Date.now();stats.set(p,v);return v})
  .catch(()=>null).finally(()=>{if(inflight.get(p)===pr)inflight.delete(p)});
 inflight.set(p,pr);return pr}
// forget sizes that a change to p makes wrong: p itself, the folders it's in, and anything inside it
function invalidate(p){for(const k of [...stats.keys()])if(k===p||isInside(p,k)||isInside(k,p))stats.delete(k)}
// one folder at a time: ticked folders first, then (when sorting by size) every folder in view
let pumping=false;
function nextToMeasure(){for(const [p,i] of marked)if(i.dir&&!stats.has(p))return p;
 if(sortKey==="size"&&cwd!==DRIVES)for(const {i} of rows())if(i.dir&&!stats.has(i.path))return i.path;return null}
async function pump(){if(pumping)return;pumping=true;
 try{for(let p;(p=nextToMeasure());){const r=await measure(p,"bg");if(!r&&!stats.has(p))stats.set(p,{error:"couldn't measure",at:Date.now()});
  render();updateSelBar()}}finally{pumping=false}}
const UP="..";  // pseudo-selection for the ".." (parent folder) row
function selectUp(){if(editing){if(busy())return;closeEditor(true)}sel=UP;render();
 const t=$("title");t.className="";t.replaceChildren(el("span",{className:"fname",textContent:".."}),el("span",{className:"chip",textContent:"parent folder"}));
 $("btnEdit").hidden=true;updateButtons();const c=$("content");c.className="";c.scrollTop=0;
 c.replaceChildren(el("div",{className:"empty",textContent:"Parent folder: "+pretty(parentOf(cwd))+" — press Enter to go up."}))}
function clearSel(){sel=null;$("btnEdit").hidden=true;$("content").className="";$("title").textContent="Select a file";$("title").className="empty";updateButtons();
 $("content").replaceChildren(el("div",{className:"empty",textContent:"Select a file on the left to see its contents."}))}
const reportDirty=d=>{try{window.pywebview&&window.pywebview.api&&window.pywebview.api.set_dirty(d)}catch(_){}};  // app window asks before closing
let editing=null; // {path,mtime,dirty}
const busy=()=>{if(editing&&editing.dirty){toast("Unsaved changes — Save or Discard first");return true}return false};
window.addEventListener("beforeunload",e=>{if(editing&&editing.dirty){e.preventDefault();e.returnValue=""}});
// ----- PDF preview: pdf.js renders pages into this page itself (same look on every OS, never steals the keyboard) -----
let pdfDoc=null,pdfTask=null,pdfjs=null;
function closePdf(){const t=pdfTask;pdfTask=null;pdfDoc=null;if(t)try{t.destroy()}catch(_){}}
async function showPdf(c,url,path){
 const info=el("div",{className:"pdfinfo",textContent:"Opening PDF…"}),pages=el("div",{className:"pdfpages"});
 c.replaceChildren(info,pages);
 try{
  if(!pdfjs){pdfjs=await import("/ui/vendor/pdfjs/pdf.min.mjs");pdfjs.GlobalWorkerOptions.workerSrc="/ui/vendor/pdfjs/pdf.worker.min.mjs"}
  const task=pdfjs.getDocument({url,isEvalSupported:false});
  const doc=await task.promise;
  if(sel!==path){task.destroy();return}
  closePdf();pdfTask=task;pdfDoc=doc;info.textContent=doc.numPages+(doc.numPages===1?" page":" pages");
  const width=Math.max(200,c.clientWidth-40),dpr=window.devicePixelRatio||1;
  const first=await doc.getPage(1),vp1=first.getViewport({scale:1}),scale=width/vp1.width;
  const draw=async(n,canvas)=>{if(canvas.dataset.done||pdfDoc!==doc)return;canvas.dataset.done=1;
   const page=n===1?first:await doc.getPage(n),vp=page.getViewport({scale:scale*dpr});
   canvas.width=vp.width;canvas.height=vp.height;await page.render({canvasContext:canvas.getContext("2d"),viewport:vp,canvas}).promise};
  // draw pages as they scroll into view
  const io=new IntersectionObserver(es=>es.forEach(e=>{if(e.isIntersecting){io.unobserve(e.target);draw(+e.target.dataset.n,e.target)}}),{root:c,rootMargin:"600px"});
  for(let n=1;n<=doc.numPages;n++){const cv=el("canvas",{className:"pdfpage"});cv.dataset.n=n;
   cv.style.width=width+"px";cv.style.height=Math.round(vp1.height*scale)+"px";pages.append(cv);n===1?draw(1,cv):io.observe(cv)}
 }catch(e){if(sel===path)c.replaceChildren(el("div",{className:"empty",textContent:"Couldn't open this PDF"+(e&&e.name==="PasswordException"?" (it's password-protected).":".")}))}}
const dateChip=t=>el("span",{className:"chip date "+age(t),title:"Last modified · "+AGE_LABEL[age(t)],textContent:"🕒 "+fmtDate(t)+" · "+ago(t)});
async function select(i,keepAnchor){if(editing){if(busy())return;closeEditor(true)}closePdf();sel=i.path;if(!keepAnchor)anchor=i.path;overFrame=false;$("btnEdit").hidden=true;render();const t=$("title");t.className="";
 t.replaceChildren(el("span",{className:"fname",textContent:i.name,title:i.path}),i.mtime?dateChip(i.mtime):null,el("span",{className:"chip sz",textContent:i.dir?"📁 …":fmt(i.size)}));
 updateButtons();const c=$("content");
 c.className="";c.scrollTop=0;if(i.dir)return showFolder(i);
 const r=await api("/api/preview",{p:i.path});if(sel!==i.path)return;
 const raw="/api/raw?"+new URLSearchParams({t:T,p:i.path});c.className="";
 const pre=()=>el("pre",{textContent:r.text+(r.truncated?"\n\n… (truncated)":"")});
 if(r.error)c.replaceChildren(el("div",{className:"empty",textContent:r.error}));
 else if(r.kind==="html"){c.className="full";
  // srcdoc + sandbox: page runs in an isolated origin with no access to this app or its token
  const view=()=>{const f=el("iframe",{sandbox:"allow-scripts allow-popups allow-forms",srcdoc:'<script>addEventListener("keydown",e=>{if(e.key==="Escape"||(e.key==="Tab"&&!e.ctrlKey&&!e.altKey&&!e.metaKey)){e.preventDefault();parent.postMessage("fb-esc","*")}},true)<\/script>'+r.text});return guardFrame(f)};
  const pane=el("div",{className:"pane flush"});const bP=el("button",{textContent:"Preview"}),bS=el("button",{textContent:"Source"});
  const show=v=>{bP.className=v?"on":"";bS.className=v?"":"on";pane.className="pane"+(v?" flush":"");pane.replaceChildren(v?view():pre())};
  bP.onclick=()=>show(true);bS.onclick=()=>show(false);c.replaceChildren(el("div",{className:"tabs"},[bP,bS]),pane);show(true)}
 else if(r.kind==="text")c.replaceChildren(pre());
 else if(r.kind==="image")c.replaceChildren(el("img",{src:raw}));
 else if(r.kind==="pdf")showPdf(c,raw,i.path);
 else if(r.kind==="video"||r.kind==="audio"){
  const m=el(r.kind,{src:raw,controls:true,preload:"metadata"});if(r.kind==="audio")m.style.width="100%";
  m.onerror=()=>c.replaceChildren(el("div",{className:"empty",textContent:"Your browser can't play this "+r.kind+" format ("+r.mime+")."}));
  c.replaceChildren(m)}
 else c.replaceChildren(el("div",{className:"empty",textContent:"Binary file ("+(r.mime||"unknown type")+") — no preview."}));
 if((r.kind==="text"||r.kind==="html")&&!r.truncated){const b=$("btnEdit");b.hidden=false;b.onclick=()=>openEditor(i,r)}}
// ----- folder preview: size, counts, newest/oldest file, largest files -----
const FOLDER_HINT="→ expands it here · Enter opens it · sizes include hidden files";
function showFolder(i){const c=$("content"),chip=$("title").querySelector(".chip.sz");
 const paint=s=>{if(sel!==i.path)return;
  chip.textContent=s.error?"📁 folder":"📁 "+fmt(s.size)+" · "+plural(s.files,"file");c.replaceChildren(folderPane(i,s))};
 const s=stats.get(i.path);
 if(s&&Date.now()-s.at<60000)return paint(s);  // measured in the last minute: show it straight away
 chip.textContent="📁 calculating…";
 c.replaceChildren(el("div",{className:"fstats"},[el("div",{className:"calc",textContent:"Calculating the size of “"+i.name+"”…"}),el("div",{className:"hint",textContent:FOLDER_HINT})]));
 stats.delete(i.path);measure(i.path,"sel").then(r=>{if(r){paint(r);render();updateSelBar()}})}
function folderPane(i,s){
 if(s.error)return el("div",{className:"empty",textContent:"Couldn't read this folder: "+s.error});
 const rel=p=>{const d=parentOf(p);return d===i.path?"":"in "+d.slice(i.path.length+(i.path.endsWith(SEP)?0:1))};
 const card=(k,v)=>el("div",{className:"card"},[el("div",{className:"k",textContent:k}),el("div",{className:"v",textContent:v})]);
 const fline=(label,f)=>f&&el("div",{className:"fline",title:"Show "+f.path,onclick:()=>reveal(f.path)},[el("span",{className:"k",textContent:label}),
  el("span",{className:"fn"},[baseName(f.path),el("span",{className:"fd",textContent:"  "+rel(f.path)})]),el("span",{className:"d "+age(f.mtime),textContent:fmtDate(f.mtime)+" · "+ago(f.mtime)})]);
 return el("div",{className:"fstats"},[
  el("div",{className:"cards"},[card("Total size",fmt(s.size)),card("Files",num(s.files)),card("Folders",num(s.folders))]),
  s.partial&&el("div",{className:"note",textContent:"⚠ Stopped after 60 seconds: the folder is very large, so these numbers are only part of it."}),
  s.unreadable?el("div",{className:"note",textContent:"⚠ "+plural(s.unreadable,"folder")+" inside couldn't be read (no permission), so "+(s.unreadable===1?"it isn't":"they aren't")+" counted."}):null,
  !s.files&&el("div",{className:"calc",textContent:s.folders?"No files here, only empty folders.":"This folder is empty."}),
  fline("Newest file",s.newest),s.files>1&&fline("Oldest file",s.oldest),
  s.largest.length>0&&el("h4",{textContent:"Largest files"}),
  s.largest.length>0&&el("ol",{className:"big"},s.largest.map(f=>el("li",{title:"Show "+f.path,onclick:()=>reveal(f.path)},[
   el("span",{className:"fn"},[baseName(f.path),el("div",{className:"fd",textContent:rel(f.path)||"in this folder"})]),
   el("span",{className:"d "+age(f.mtime),textContent:rowDate(f.mtime)}),el("span",{className:"fs",textContent:fmt(f.size)})]))),
  el("div",{className:"hint",textContent:FOLDER_HINT})])}
// show a file deep inside the current view by expanding the folders on the way to it
async function reveal(p){if(editing&&busy())return;if(!isInside(p,cwd))return showPath(p);$("filter").value="";
 const chain=[];for(let q=parentOf(p);q&&q!==cwd;q=parentOf(q))chain.unshift(q);
 for(const q of chain)if(!open.has(q)){const r=await fetchDir(q);if(r.error)return toast(r.error);kids.set(q,r.items);open.add(q)}
 let it=findRow(p);if(!it&&!$("hidden").checked){$("hidden").checked=true;it=findRow(p)}
 render();if(it){select(it.i);focusList()}}
function openEditor(i,r){
 const c=$("content");c.className="full";editing={path:i.path,mtime:r.mtime,dirty:false};
 $("btnEdit").hidden=true;updateButtons();
 const ta=el("textarea",{id:"editor",value:r.text,spellcheck:false});
 const status=el("span",{className:"dirty",textContent:""});
 const bSave=el("button",{className:"primary",textContent:"Save",title:"Ctrl+S"}),bClose=el("button",{textContent:"Close",title:"Esc"});
 const mark=d=>{editing.dirty=d;reportDirty(d);status.textContent=d?"● Unsaved changes":"Saved";bClose.textContent=d?"Discard":"Close";bClose.dataset.confirm=""};
 ta.oninput=()=>{if(!editing.dirty)mark(true)};
 const save=async()=>{const res=await post("/api/save",{p:editing.path,text:ta.value,mtime:editing.mtime});
  if(res.error)return toast(res.error);editing.mtime=res.mtime;r.text=ta.value;mark(false);toast("Saved");invalidate(editing.path);
  const it=findRow(editing.path);if(it){it.i.size=res.size}};
 bSave.onclick=save;
 bClose.onclick=()=>{if(editing.dirty&&bClose.dataset.confirm!=="1"){bClose.dataset.confirm="1";bClose.textContent="Click again to discard";return}closeEditor()};
 ta.onkeydown=e=>{
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="s"){e.preventDefault();save()}
  else if(e.key==="Escape"){e.preventDefault();bClose.click()}};
 c.replaceChildren(el("div",{className:"tabs"},[bSave,bClose,el("span",{className:"dirty",style:"margin-left:8px"},["Ctrl+S to save · Esc to close"]),status]),ta);
 ta.focus();ta.setSelectionRange(0,0);ta.scrollTop=0}
function closeEditor(silent){const path=editing&&editing.path;editing=null;reportDirty(false);updateButtons();if(!silent)focusList();
 if(silent)return;refresh().then(()=>{const it=findRow(path);it?select(it.i):clearSel()})}
// keep expanded folders / selection pointing at the right place after a rename
function remap(oldP,newP){const fix=p=>p===oldP?newP:isInside(p,oldP)?newP+p.slice(oldP.length):p;
 for(const p of [...open]){open.delete(p);open.add(fix(p))}for(const [p,v] of [...kids]){kids.delete(p);kids.set(fix(p),v)}
 for(const [p,v] of [...marked]){marked.delete(p);marked.set(fix(p),v)}if(sel)sel=fix(sel)}
$("btnRename").onclick=()=>{if(!sel||sel===UP)return;const t=$("title"),old=sel,oldName=baseName(old);const inp=el("input",{id:"rename",value:oldName});t.replaceChildren(inp);inp.focus();
 const dot=oldName.lastIndexOf(".");inp.setSelectionRange(0,dot>0?dot:oldName.length);let done=false;
 const finish=async ok=>{if(done)return;done=true;const n=inp.value.trim();
  if(ok&&n&&n!==oldName){const r=await post("/api/rename",{p:old,name:n});if(r.error){toast(r.error)}else{toast("Renamed to "+n);invalidate(old);remap(old,joinP(parentOf(old),n))}}
  await refresh();const it=findRow(sel);it?select(it.i):clearSel();focusList()};
 inp.onkeydown=e=>{if(e.key==="Enter")finish(true);if(e.key==="Escape")finish(false)};inp.onblur=()=>finish(true)};
// after items disappear from the list (delete / move), select what is now in the first one's place
const firstIndex=paths=>{const v=rows(),ks=paths.map(p=>v.findIndex(r=>r.i.path===p)).filter(k=>k>=0);return ks.length?Math.min(...ks):0};
async function selectAfterRemoval(idx){focusList();await refresh();const nv=rows(),next=nv[Math.min(idx,nv.length-1)];next?select(next.i):clearSel()}
const forget=paths=>paths.forEach(p=>{open.delete(p);marked.delete(p);invalidate(p)});
$("btnDelete").onclick=async()=>{const ts=targets();if(!ts.length)return;const b=$("btnDelete"),key=ts.join("\n");
 clearTimeout(b._t);  // a timer left over from an earlier delete must not cancel this one
 if(b.dataset.confirm!==key){b.dataset.confirm=key;b.textContent=ts.length>1?"Click again to delete "+ts.length:"Click again to delete";
  b._t=setTimeout(()=>{b.dataset.confirm="";updateButtons()},3000);return}
 b.dataset.confirm="";const idx=firstIndex(ts),done=[],errs=[];
 for(const p of ts){const r=await post("/api/delete",{p});r.error?errs.push(baseName(p)+": "+r.error):done.push({id:r.id,path:p})}
 updateBadge();forget(done.map(d=>d.path));updateButtons();
 if(done.length){lastAct={kind:"delete",items:done,at:Date.now()};
  actionToast("Moved "+(done.length>1?done.length+" items":"\""+baseName(done[0].path)+"\"")+" to Trash"+(errs.length?" · "+errs.length+" failed":""),"Undo  (Ctrl+Z)",()=>undo(),UNDO_MS)}
 if(errs.length)toast(errs.length>1?errs.length+" items couldn't be deleted. "+errs[0]:errs[0]);
 if(done.length)selectAfterRemoval(idx)};
$("filter").oninput=render;
// ----- Undo (delete or move), for 10 seconds -----
const UNDO_MS=10000;let lastAct=null;  // {kind:"delete",items:[{id,path}],at} or {kind:"move",moves:[{from,to}],at}
function actionToast(msg,label,fn,ms=8000){const a=$("atoast");a.firstChild.textContent=msg;const b=a.lastChild;b.textContent=label;
 b.onclick=()=>{a.hidden=true;fn()};a.hidden=false;clearTimeout(a._h);a._h=setTimeout(()=>a.hidden=true,ms)}
async function restoreId(id){const r=await post("/api/restore",{id});if(r.error){toast(r.error);return null}
 if(lastAct&&lastAct.kind==="delete")lastAct.items=lastAct.items.filter(x=>x.id!==id);updateBadge();invalidate(r.path);return r.path}
async function showPath(p){await load(parentOf(p));const it=findRow(p);if(it)select(it.i);focusList()}
async function undo(){const u=lastAct;
 if(!u||Date.now()-u.at>UNDO_MS){lastAct=null;return toast("Undo is only available for 10 seconds"+(u&&u.kind==="move"?"":" — use 🗑 next to the filter to restore older deletions"))}
 lastAct=null;$("atoast").hidden=true;let back=[],errs=[];
 if(u.kind==="delete"){for(const x of u.items){const r=await post("/api/restore",{id:x.id});r.error?errs.push(r.error):back.push(r.path)}updateBadge()}
 else{const r=await post("/api/unmove",{moves:u.moves});if(r.error)errs.push(r.error);else{back=r.restored;errs=r.errors}}
 back.forEach(invalidate);if(u.kind==="move")u.moves.forEach(m=>invalidate(m.to));
 if(errs.length)toast((back.length?"Undone, except: ":"Couldn't undo: ")+errs[0]);
 if(!back.length)return refresh();
 if(!errs.length)toast(back.length>1?"Put back "+back.length+" items":(u.kind==="move"?"Moved back":"Restored")+" \""+baseName(back[0])+"\"");
 const p=back[0];
 if(parentOf(p)===cwd||open.has(parentOf(p))){await refresh();const it=findRow(p);if(it)select(it.i);focusList()}else showPath(p)}
// ----- Move to folder -----
let mv=null;  // the open Move box: {paths, opts, hi, dirs (folder listings), seq}
const looksLikePath=v=>/^[~/\\]/.test(v)||/^[A-Za-z]:/.test(v)||v.includes(SEP);
function openMove(){const ts=targets();if(!ts.length||editing)return;closeDeleted();
 mv={paths:ts,opts:[],hi:0,dirs:new Map(),seq:0};
 $("moveTitle").textContent="Move "+(ts.length>1?ts.length+" items":"“"+baseName(ts[0])+"”")+" to…";
 $("moveInput").value="";$("moveConflict").hidden=true;$("movepanel").hidden=false;$("moveInput").focus();moveOptions()}
function closeMove(){if(!mv)return;mv=null;$("movepanel").hidden=true;focusList()}
function listDirs(d){if(!mv.dirs.has(d))mv.dirs.set(d,fetchDir(d).then(r=>r.error?null:r.items.filter(i=>i.dir)));return mv.dirs.get(d)}
async function moveOptions(){if(!mv)return;const m=mv,seq=++m.seq,v=$("moveInput").value.trim(),lv=v.toLowerCase(),showHidden=$("hidden").checked;
 const from=new Set(m.paths.map(parentOf)),opts=[];
 const ok=p=>!m.paths.some(s=>s===p||isInside(p,s))&&!(from.size===1&&from.has(p));  // not into itself, not where it already is
 const add=o=>{if(o.path&&(!ok(o.path)||opts.some(x=>x.path===o.path)))return;opts.push(o)};
 const visible=(i,part="")=>showHidden||!i.hidden||part.startsWith(".");
 const here=cwd===DRIVES?[]:(await listDirs(cwd))||[];
 if(!v){recent.forEach(p=>add({path:p,group:"Recent"}));
  here.filter(i=>visible(i)).forEach(i=>add({path:i.path,group:"Folders in "+baseName(cwd)}));
  const up=parentOf(cwd);if(up&&up!==DRIVES)add({path:up,group:"One level up"})}
 else if(looksLikePath(v)){const ex=expand(v),endsSep=/[\\/]$/.test(ex);
  const dir=endsSep?(isRoot(ex)||ex.length===1?ex:ex.replace(/[\\/]+$/,"")):parentOf(ex),part=endsSep?"":baseName(ex);
  const subs=dir&&dir!==DRIVES?await listDirs(dir):null;
  if(subs){const lp=part.toLowerCase(),match=subs.filter(i=>visible(i,part)&&i.name.toLowerCase().startsWith(lp));
   if(!part)add({path:dir,group:"This folder"});
   match.forEach(i=>add({path:i.path,group:"Folders in "+pretty(dir)}));
   if(part&&!subs.some(i=>i.name.toLowerCase()===lp))add({create:{parent:dir,name:part},group:"New folder"})}}
 else{recent.filter(p=>baseName(p).toLowerCase().includes(lv)).forEach(p=>add({path:p,group:"Recent"}));
  here.filter(i=>visible(i,v)&&i.name.toLowerCase().includes(lv)).forEach(i=>add({path:i.path,group:"Folders in "+baseName(cwd)}));
  if(cwd!==DRIVES&&!here.some(i=>i.name.toLowerCase()===lv))add({create:{parent:cwd,name:v},group:"New folder"})}
 if(mv!==m||seq!==m.seq)return;m.opts=opts;m.hi=0;renderMove()}
function renderMove(){const L=$("moveList");L.replaceChildren();let g="";
 if(!mv.opts.length)L.append(el("div",{className:"mempty",textContent:"No matching folders. Type a full path, e.g. ~/Documents"}));
 mv.opts.forEach((o,k)=>{if(o.group!==g){g=o.group;L.append(el("div",{className:"mg",textContent:g}))}
  const row=el("div",{className:"mo"+(k===mv.hi?" on":""),title:o.path||"",onmousedown:e=>e.preventDefault(),onclick:()=>{mv.hi=k;chooseMove()}},
   o.create?[el("span",{textContent:"➕"}),el("span",{className:"mn",textContent:"New folder “"+o.create.name+"”"}),el("span",{className:"mp",textContent:"\u200Ein "+pretty(o.create.parent)+"\u200E"})]
    :[el("span",{textContent:"📁"}),el("span",{className:"mn",textContent:baseName(o.path)}),el("span",{className:"mp",textContent:"\u200E"+pretty(o.path)+"\u200E"})]);
  L.append(row);if(k===mv.hi)requestAnimationFrame(()=>row.scrollIntoView({block:"nearest"}))})}
async function chooseMove(){const o=mv&&mv.opts[mv.hi];if(!o)return;let dest=o.path;
 if(o.create){const r=await post("/api/mkdir",{p:o.create.parent,name:o.create.name});if(r.error)return toast(r.error);dest=r.path;
  if(mv)mv.dirs.delete(o.create.parent)}
 doMove(dest,"ask")}
function showConflict(dest,names){const C=$("moveConflict");
 const what=names.length===1?"“"+names[0]+"” already exists":"“"+names[0]+"” and "+plural(names.length-1,"other item")+" already exist";
 const skip=el("button",{textContent:"Skip "+(names.length===1?"it":"those"),title:"Leave "+(names.length===1?"it":"them")+" where "+(names.length===1?"it is":"they are")+"; move the rest",onclick:()=>doMove(dest,"skip")});
 const keep=el("button",{className:"primary",textContent:"Keep both",title:"Move "+(names.length===1?"it":"them")+" too, adding (2) to the name",onclick:()=>doMove(dest,"keep")});
 C.replaceChildren(el("span",{className:"mq",textContent:what+" in "+baseName(dest)+"."}),skip,keep,el("button",{textContent:"Cancel",onclick:()=>{C.hidden=true;$("moveInput").focus()}}));
 C.hidden=false;skip.focus()}
async function doMove(dest,conflict){if(!mv)return;const paths=mv.paths,idx=firstIndex(paths);
 const r=await post("/api/move",{paths,dest,conflict});if(r.error)return toast(r.error);
 if(r.conflicts)return showConflict(dest,r.conflicts);
 closeMove();recent=[dest,...recent.filter(p=>p!==dest)].slice(0,8);
 forget(r.moved.map(x=>x.from));r.moved.forEach(x=>invalidate(x.to));updateButtons();
 const extra=[r.skipped.length&&r.skipped.length+" skipped",r.already.length&&r.already.length+" already there",r.errors.length&&r.errors.length+" failed"].filter(Boolean).join(", ");
 if(r.moved.length){lastAct={kind:"move",moves:r.moved,at:Date.now()};
  actionToast("Moved "+(r.moved.length>1?r.moved.length+" items":"\""+baseName(r.moved[0].from)+"\"")+" to "+baseName(dest)+(extra?" ("+extra+")":""),"Undo  (Ctrl+Z)",()=>undo(),UNDO_MS)}
 else toast(r.errors.length?r.errors[0]:"Nothing moved"+(extra?" ("+extra+")":""));
 if(r.errors.length&&r.moved.length)setTimeout(()=>toast(r.errors[0]),2500);
 if(r.moved.length)selectAfterRemoval(idx);else{refresh();focusList()}}
$("btnMove").onclick=openMove;$("moveClose").onclick=closeMove;
$("moveInput").oninput=()=>{$("moveConflict").hidden=true;moveOptions()};
$("moveInput").onkeydown=e=>{if(!mv)return;e.stopPropagation();const n=mv.opts.length;
 if(e.key==="ArrowDown"||e.key==="ArrowUp"){e.preventDefault();if(n){mv.hi=(mv.hi+(e.key==="ArrowDown"?1:-1)+n)%n;renderMove()}}
 else if(e.key==="Enter"){e.preventDefault();chooseMove()}
 else if(e.key==="Tab"&&!e.shiftKey){e.preventDefault();const o=mv.opts[mv.hi];
  if(o&&o.path){const s=pretty(o.path);$("moveInput").value=/[\\/]$/.test(s)?s:s+SEP;moveOptions()}}
 else if(e.key==="Escape"){e.preventDefault();closeMove()}};
$("movepanel").addEventListener("keydown",e=>{if(e.key==="Escape"){e.preventDefault();closeMove()}e.stopPropagation()});
document.addEventListener("mousedown",e=>{if(mv&&!$("movepanel").contains(e.target)&&!$("btnMove").contains(e.target))closeMove()});
// ----- 🗑 Deleted from this app -----
const fullDate=s=>{const d=new Date(s);return d.toLocaleDateString([], {weekday:"short",day:"numeric",month:"short",year:"numeric"})+", "+d.toLocaleTimeString([], {hour:"numeric",minute:"2-digit",second:"2-digit"})};
async function updateBadge(){const r=await api("/api/deleted",{});if(r.error)return;$("btnDeleted").querySelector(".badge").textContent=r.items.filter(x=>x.status==="trash").length||""}
async function openDeleted(focusIdx){const r=await api("/api/deleted",{});if(r.error)return toast(r.error);
 const L=$("dellist");L.replaceChildren();
 if(!r.items.length)L.append(el("div",{className:"empty",style:"margin:30px 0",textContent:"Nothing deleted from this app yet."}));
 r.items.forEach(x=>{const ok=x.status==="trash";
  const act=ok?el("button",{className:"primary",textContent:"↩ Restore",title:"Restore to "+x.orig,onclick:()=>restoreFromPanel(x)})
   :el("span",{className:"st",textContent:{restored:"Restored "+(x.restored?fullDate(x.restored):""),gone:"No longer in Trash",permanent:"Deleted permanently"}[x.status]});
  L.append(el("div",{className:"drow"+(ok?"":" done"),title:x.orig},[el("span",{textContent:x.dir?"📁":"📄"}),el("span",{className:"dn",textContent:x.name}),act,
   el("span",{className:"df",textContent:"from "+pretty(parentOf(x.orig)||SEP)}),el("span",{className:"dt",textContent:"🕒 Deleted "+fullDate(x.deleted)})]))});
 const P=$("delpanel"),b=$("btnDeleted").getBoundingClientRect();P.style.left=Math.max(10,b.left)+"px";P.style.top=(b.bottom+6)+"px";P.hidden=false;
 const btns=[...L.querySelectorAll("button")];(btns[Math.min(focusIdx||0,btns.length-1)]||$("delClose")).focus();
 $("btnDeleted").querySelector(".badge").textContent=r.items.filter(x=>x.status==="trash").length||""}
function closeDeleted(){if($("delpanel").hidden)return;$("delpanel").hidden=true;focusList()}
async function restoreFromPanel(x){const idx=[...$("dellist").querySelectorAll("button")].findIndex(b=>b.title==="Restore to "+x.orig);
 const p=await restoreId(x.id);if(!p)return;
 actionToast("Restored \""+x.name+"\" to "+pretty(parentOf(p)||SEP),"Show it",()=>{closeDeleted();showPath(p)});
 await openDeleted(idx);if(parentOf(p)===cwd||open.has(parentOf(p)))refresh()}
$("btnDeleted").onclick=()=>$("delpanel").hidden?openDeleted():closeDeleted();
$("delClose").onclick=closeDeleted;
document.addEventListener("mousedown",e=>{if(!$("delpanel").hidden&&!$("delpanel").contains(e.target)&&!$("btnDeleted").contains(e.target))closeDeleted()});
$("delpanel").addEventListener("keydown",e=>{const btns=[...$("delpanel").querySelectorAll("#dellist button")],k=btns.indexOf(document.activeElement);
 if(e.key==="Escape"){e.preventDefault();closeDeleted()}
 if(e.key==="ArrowDown"&&btns.length){e.preventDefault();btns[Math.min(k+1,btns.length-1)].focus()}
 if(e.key==="ArrowUp"&&btns.length){e.preventDefault();btns[Math.max(k-1,0)].focus()}
 e.stopPropagation()});
function goUp(){const p=parentOf(cwd);if(!p)return;const from=cwd;
 load(p).then(()=>{const it=findRow(from);if(it&&cwd===p)select(it.i);focusList()})}  // land on the folder we came from
$("btnHome").onclick=()=>load(HOME);
// ----- theme: dark by default; the choice is saved by the app (settings.json) -----
function showThemeButton(){const dark=document.documentElement.dataset.theme!=="light",b=$("btnTheme");
 b.textContent=dark?"☀️":"🌙";b.title=dark?"Switch to light theme":"Switch to dark theme"}
$("btnTheme").onclick=()=>{const t=document.documentElement.dataset.theme==="light"?"dark":"light";
 document.documentElement.dataset.theme=t;showThemeButton();post("/api/settings",{theme:t});focusList()};
showThemeButton();showSort();
$("hidden").onchange=()=>{render();pump()};
$("path").onkeydown=e=>{if(e.key==="Enter"){const v=$("path").value.trim();load(expand(v)).then(()=>$("path").blur())}
 if(e.key==="Escape"){$("path").value=pretty(cwd);$("path").blur()}};
function focusList(){wantPreview=false;$("list").focus({preventScroll:true})}
// Chrome's PDF viewer (and pages with autofocus) grab keyboard focus when they load.
// Only let a preview frame keep focus if you clicked into it, or moved there with Tab / → / Enter.
let wantPreview=false,overFrame=false;
function guardFrame(f){f.addEventListener("mouseenter",()=>overFrame=true);f.addEventListener("mouseleave",()=>overFrame=false);return f}
const reclaim=()=>{const a=document.activeElement;if(a&&a.tagName==="IFRAME"&&$("content").contains(a)&&!overFrame&&!wantPreview)focusList()};
window.addEventListener("blur",()=>{setTimeout(reclaim,0);setTimeout(reclaim,300)});
const inPreview=()=>$("right").contains(document.activeElement)&&document.activeElement!==document.body;
function focusPreview(){wantPreview=true;const c=$("content");
 const t=c.querySelector("textarea,video,audio,iframe");
 if(t){t.focus();if(t.tagName==="IFRAME"){try{t.contentWindow.focus()}catch(_){}}}else c.focus({preventScroll:true})}
document.addEventListener("keydown",e=>{
 if(e.key!=="Tab"||e.ctrlKey||e.altKey||e.metaKey)return;
 if(["filter","path","rename","hidden"].includes(e.target.id)||$("delpanel").contains(e.target)||$("movepanel").contains(e.target))return;  // normal Tab in inputs / panels
 e.preventDefault();e.stopPropagation();
 if(inPreview())focusList();else if(sel)focusPreview();else focusList()},true);
window.addEventListener("message",e=>{if(e.data==="fb-esc"&&[...document.querySelectorAll("#content iframe")].some(f=>f.contentWindow===e.source))focusList()});
// capture phase so it runs before video/audio controls swallow the key
document.addEventListener("keydown",e=>{if(!inPreview())return;const tag=e.target.tagName;
 if(tag==="TEXTAREA"||tag==="INPUT")return;  // editor and rename box handle their own Esc and arrows
 if(e.key==="Escape"||(e.key==="ArrowLeft"&&!["VIDEO","AUDIO"].includes(tag))){e.preventDefault();e.stopPropagation();focusList()}},true);
document.addEventListener("keydown",e=>{if(["INPUT","VIDEO","AUDIO","TEXTAREA"].includes(e.target.tagName))return;
 const plain=!e.ctrlKey&&!e.metaKey&&!e.altKey,k1=e.key.length===1?e.key.toLowerCase():e.key;
 if((e.ctrlKey||e.metaKey)&&!e.shiftKey&&k1==="z"){e.preventDefault();undo();return}
 if(inPreview()){  // arrows scroll the preview; nothing else
  const c=$("content");if(e.key==="ArrowDown"||e.key==="ArrowUp"){e.preventDefault();c.scrollBy({top:e.key==="ArrowDown"?60:-60})}
  if(e.key==="PageDown"||e.key===" "){e.preventDefault();c.scrollBy({top:c.clientHeight*.9})}if(e.key==="PageUp"){e.preventDefault();c.scrollBy({top:-c.clientHeight*.9})}
  return}
 if(e.target.tagName==="BUTTON"&&(e.key==="Enter"||e.key===" "))return;
 if(plain&&k1==="m"){e.preventDefault();openMove();return}
 if(plain&&k1==="s"){e.preventDefault();cycleSort();return}
 if(e.key==="Escape"&&marked.size){e.preventDefault();clearMarks();return}
 const v=rows(),k=v.findIndex(r=>r.i.path===sel),cur=k>=0?v[k]:null;
 if((e.ctrlKey||e.metaKey)&&k1==="a"){e.preventDefault();v.forEach(r=>marked.set(r.i.path,r.i));marksChanged();return}
 if(e.key===" "&&plain){e.preventDefault();if(cur){toggleMark(cur.i);if(v[k+1])select(v[k+1].i)}else if(v[0]&&sel!==UP)select(v[0].i);return}
 if(e.shiftKey&&(e.key==="ArrowDown"||e.key==="ArrowUp")){e.preventDefault();if(!cur)return;
  const n=v[k+(e.key==="ArrowDown"?1:-1)];marked.set(cur.i.path,cur.i);if(n)marked.set(n.i.path,n.i);marksChanged();if(n)select(n.i,true);return}
 if(sel===UP){  // on the ".." row
  if(e.key==="ArrowDown"){e.preventDefault();if(v[0])select(v[0].i)}
  if(e.key==="ArrowUp")e.preventDefault();
  if(e.key==="Enter"){e.preventDefault();goUp()}}
 else{
 if(e.key==="ArrowDown"){e.preventDefault();const n=k<0?v[0]:v[k+1];if(n)select(n.i)}
 if(e.key==="ArrowUp"){e.preventDefault();if(k===0&&parentOf(cwd)!==null)selectUp();else{const n=k<0?v[v.length-1]:v[k-1];if(n)select(n.i)}}}
 if(e.key==="Backspace"){e.preventDefault();goUp()}
 if(e.key==="Delete")$("btnDelete").click();
 if(!cur)return;
 if(e.key==="ArrowRight"){e.preventDefault();
  if(!cur.i.dir)focusPreview();                       // file: into the preview
  else if(!open.has(cur.i.path))toggle(cur.i,true);   // closed folder: expand
  else if(v[k+1]&&v[k+1].depth>cur.depth)select(v[k+1].i)}  // open folder: step into it
 if(e.key==="ArrowLeft"){e.preventDefault();
  if(cur.i.dir&&open.has(cur.i.path))toggle(cur.i,false);  // open folder: collapse
  else{const p=findRow(parentOf(cur.i.path));if(p)select(p.i)}}  // otherwise: jump to its folder
 if(e.key==="Enter"){e.preventDefault();cur.i.dir?load(cur.i.path).then(focusList):focusPreview()}
 if(e.key==="F2")$("btnRename").click()});
load(START).then(focusList);updateBadge();
