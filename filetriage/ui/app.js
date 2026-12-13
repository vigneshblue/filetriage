// FileTriage page script. Config (token, start folder, home) comes from window.FT, set by the server.
const T=FT.token,START=FT.start,HOME=FT.home;
// cwd = folder shown at the top level; items = its entries; kids = loaded subfolder entries; open = expanded folders
let cwd="",items=[],sel=null;const kids=new Map(),open=new Set();
const $=id=>document.getElementById(id);
const api=(path,params)=>fetch(path+"?"+new URLSearchParams({t:T,...params})).then(r=>r.json());
const post=(path,body)=>fetch(path,{method:"POST",headers:{"X-Token":T,"Content-Type":"application/json"},body:JSON.stringify(body)}).then(r=>r.json());
const {SEP,joinP,parentOf,baseName,isInside,pretty,expand,ancestors}=makePaths(FT.sep,FT.win,FT.home);  // see paths.js
const fmtDate=t=>{const d=new Date(t*1000),now=new Date(),same=d.toDateString()===now.toDateString();
 return same?"Today, "+d.toLocaleTimeString([], {hour:"numeric",minute:"2-digit"}):d.toLocaleDateString([], {day:"numeric",month:"short",year:"numeric"})+", "+d.toLocaleTimeString([], {hour:"numeric",minute:"2-digit"})};
const shortDate=t=>{const d=new Date(t*1000);return d.getFullYear()===new Date().getFullYear()?d.toLocaleDateString([], {day:"numeric",month:"short"}):d.toLocaleDateString([], {day:"numeric",month:"short",year:"2-digit"})};
const fmt=b=>b<1024?b+" B":b<1048576?(b/1024).toFixed(1)+" KB":(b/1048576).toFixed(1)+" MB";
function toast(m){const t=$("toast");t.textContent=m;t.style.opacity=1;clearTimeout(t._h);t._h=setTimeout(()=>t.style.opacity=0,2200)}
function el(tag,props={},kids=[]){const e=Object.assign(document.createElement(tag),props);kids.forEach(k=>e.append(k));return e}
function crumbs(){const c=$("crumbs");c.replaceChildren();
 ancestors(cwd).forEach(([label,p],i)=>{if(i)c.append(" › ");c.append(el("a",{textContent:label,title:p,onclick:()=>load(p)}))});
 c.title=cwd;$("path").value=pretty(cwd);document.title=baseName(cwd)+" — FileTriage"}
async function fetchDir(p){const r=await api("/api/list",{p});if(r.error)return r;r.items.forEach(i=>i.path=joinP(r.path,i.name));return r}
// open a folder as the new top-level view (double-click / Enter / path box / Home)
async function load(p,keep){if(editing&&!keep){if(busy())return;closeEditor(true)}
 const r=await fetchDir(p);if(r.error)return toast(r.error);
 if(r.path!==cwd){$("filter").value="";open.clear();kids.clear()}
 cwd=r.path;items=r.items;crumbs();if(!keep)clearSel();render()}
// re-read the top level and every expanded folder (after rename/delete/save)
async function refresh(){await load(cwd,true);
 for(const p of [...open]){const r=await fetchDir(p);if(r.error){open.delete(p);kids.delete(p)}else kids.set(p,r.items)}
 render()}
async function toggle(i,want){const isOpen=open.has(i.path);if(want===isOpen)return;
 if(isOpen){open.delete(i.path);if(sel&&isInside(sel,i.path)){const it=findRow(i.path);if(it)select(it.i)}render();return}
 const r=await fetchDir(i.path);if(r.error)return toast(r.error);kids.set(i.path,r.items);open.add(i.path);render()}
// flattened tree in display order: [{i, depth}]
function rows(){const f=$("filter").value.toLowerCase(),h=$("hidden").checked,out=[];
 const walk=(list,depth)=>{for(const i of list){if(!h&&i.hidden)continue;
  const start=out.length;out.push({i,depth});let child=0;
  if(i.dir&&open.has(i.path)){walk(kids.get(i.path)||[],depth+1);child=out.length-start-1}
  if(f&&!i.name.toLowerCase().includes(f)&&child===0)out.length=start}};  // keep a folder if a child matches
 walk(items,0);return out}
const findRow=p=>rows().find(r=>r.i.path===p);
function render(){const ul=$("list");ul.replaceChildren();
 if(parentOf(cwd)!==null){const up=el("li",{className:sel===UP?"sel":"",title:"Parent folder: "+pretty(parentOf(cwd)),onclick:()=>goUp()},[el("span",{className:"tw"}),el("span",{textContent:"⬆"}),el("span",{className:"n",textContent:".."})]);
  if(sel===UP)requestAnimationFrame(()=>up.scrollIntoView({block:"nearest"}));ul.append(up)}
 rows().forEach(({i,depth})=>{const isOpen=open.has(i.path);
  const tw=el("span",{className:"tw"+(i.dir?" on":""),textContent:i.dir?(isOpen?"▾":"▸"):"",title:i.dir?(isOpen?"Collapse":"Expand"):""});
  if(i.dir)tw.onclick=e=>{e.stopPropagation();toggle(i);focusList()};
  tw.ondblclick=e=>e.stopPropagation();
  const li=el("li",{className:sel===i.path?"sel":"",style:"padding-left:"+(6+depth*18)+"px",title:i.path},[tw,el("span",{textContent:i.dir?(isOpen?"📂":"📁"):"📄"}),el("span",{className:"n",textContent:i.name}),el("span",{className:"d",textContent:shortDate(i.mtime),title:fmtDate(i.mtime)}),el("span",{className:"s",textContent:i.dir?"":fmt(i.size),style:"min-width:56px;text-align:right"})]);
  li.onclick=()=>{select(i);focusList()};if(sel===i.path)requestAnimationFrame(()=>li.scrollIntoView({block:"nearest"}));
  li.ondblclick=()=>i.dir&&load(i.path).then(focusList);ul.append(li)})}
const UP="..";  // pseudo-selection for the ".." (parent folder) row
function selectUp(){if(editing){if(busy())return;closeEditor(true)}sel=UP;render();
 const t=$("title");t.className="";t.replaceChildren(el("span",{className:"fname",textContent:".."}),el("span",{className:"chip",textContent:"parent folder"}));
 $("btnEdit").hidden=true;$("btnRename").disabled=$("btnDelete").disabled=true;const c=$("content");c.className="";c.scrollTop=0;
 c.replaceChildren(el("div",{className:"empty",textContent:"Parent folder: "+pretty(parentOf(cwd))+" — press Enter to go up."}))}
function clearSel(){sel=null;$("btnEdit").hidden=true;$("content").className="";$("title").textContent="Select a file";$("title").className="empty";$("btnRename").disabled=$("btnDelete").disabled=true;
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
async function select(i){if(editing){if(busy())return;closeEditor(true)}closePdf();sel=i.path;overFrame=false;$("btnEdit").hidden=true;render();const t=$("title");t.className="";t.replaceChildren(el("span",{className:"fname",textContent:i.name,title:i.path}),el("span",{className:"chip date",title:"Last modified",textContent:"🕒 "+fmtDate(i.mtime)}),el("span",{className:"chip",textContent:i.dir?"folder":fmt(i.size)}));
 $("btnRename").disabled=$("btnDelete").disabled=false;const c=$("content");
 c.className="";c.scrollTop=0;if(i.dir){c.replaceChildren(el("div",{className:"empty",textContent:"Folder — click ▸ (or press →) to expand it here, double-click (or Enter) to open it."}));return}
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
function openEditor(i,r){
 const c=$("content");c.className="full";editing={path:i.path,mtime:r.mtime,dirty:false};
 $("btnEdit").hidden=true;$("btnRename").disabled=$("btnDelete").disabled=true;
 const ta=el("textarea",{id:"editor",value:r.text,spellcheck:false});
 const status=el("span",{className:"dirty",textContent:""});
 const bSave=el("button",{className:"primary",textContent:"Save",title:"Ctrl+S"}),bClose=el("button",{textContent:"Close",title:"Esc"});
 const mark=d=>{editing.dirty=d;reportDirty(d);status.textContent=d?"● Unsaved changes":"Saved";bClose.textContent=d?"Discard":"Close";bClose.dataset.confirm=""};
 ta.oninput=()=>{if(!editing.dirty)mark(true)};
 const save=async()=>{const res=await post("/api/save",{p:editing.path,text:ta.value,mtime:editing.mtime});
  if(res.error)return toast(res.error);editing.mtime=res.mtime;r.text=ta.value;mark(false);toast("Saved");
  const it=findRow(editing.path);if(it){it.i.size=res.size}};
 bSave.onclick=save;
 bClose.onclick=()=>{if(editing.dirty&&bClose.dataset.confirm!=="1"){bClose.dataset.confirm="1";bClose.textContent="Click again to discard";return}closeEditor()};
 ta.onkeydown=e=>{
  if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="s"){e.preventDefault();save()}
  else if(e.key==="Escape"){e.preventDefault();bClose.click()}};
 c.replaceChildren(el("div",{className:"tabs"},[bSave,bClose,el("span",{className:"dirty",style:"margin-left:8px"},["Ctrl+S to save · Esc to close"]),status]),ta);
 ta.focus();ta.setSelectionRange(0,0);ta.scrollTop=0}
function closeEditor(silent){const path=editing&&editing.path;editing=null;reportDirty(false);$("btnRename").disabled=$("btnDelete").disabled=false;if(!silent)focusList();
 if(silent)return;refresh().then(()=>{const it=findRow(path);it?select(it.i):clearSel()})}
// keep expanded folders / selection pointing at the right place after a rename
function remap(oldP,newP){const fix=p=>p===oldP?newP:isInside(p,oldP)?newP+p.slice(oldP.length):p;
 for(const p of [...open]){open.delete(p);open.add(fix(p))}for(const [p,v] of [...kids]){kids.delete(p);kids.set(fix(p),v)}if(sel)sel=fix(sel)}
$("btnRename").onclick=()=>{if(!sel)return;const t=$("title"),old=sel,oldName=baseName(old);const inp=el("input",{id:"rename",value:oldName});t.replaceChildren(inp);inp.focus();
 const dot=oldName.lastIndexOf(".");inp.setSelectionRange(0,dot>0?dot:oldName.length);let done=false;
 const finish=async ok=>{if(done)return;done=true;const n=inp.value.trim();
  if(ok&&n&&n!==oldName){const r=await post("/api/rename",{p:old,name:n});if(r.error){toast(r.error)}else{toast("Renamed to "+n);remap(old,joinP(parentOf(old),n))}}
  await refresh();const it=findRow(sel);it?select(it.i):clearSel();focusList()};
 inp.onkeydown=e=>{if(e.key==="Enter")finish(true);if(e.key==="Escape")finish(false)};inp.onblur=()=>finish(true)};
$("btnDelete").onclick=async()=>{if(!sel)return;const b=$("btnDelete");
 clearTimeout(b._t);  // a timer left over from an earlier delete must not cancel this one
 if(b.dataset.confirm!==sel){b.dataset.confirm=sel;b.textContent="Click again to delete";b._t=setTimeout(()=>{b.dataset.confirm="";b.textContent="Delete"},3000);return}
 b.dataset.confirm="";b.textContent="Delete";const path=sel,v=rows(),idx=v.findIndex(r=>r.i.path===path),r=await post("/api/delete",{p:path});
 if(r.error)return toast(r.error);
 updateBadge();if(r.id){lastDel={id:r.id,path,at:Date.now()};actionToast("Moved \""+baseName(path)+"\" to Trash","Undo  (Ctrl+Z)",()=>undoDelete(),UNDO_MS)}
 else toast("Deleted \""+baseName(path)+"\"");
 open.delete(path);focusList();await refresh();const nv=rows();const next=nv[Math.min(idx,nv.length-1)];next?select(next.i):clearSel()};
$("filter").oninput=render;
// ----- Undo delete -----
const UNDO_MS=10000;let lastDel=null;  // {id,path,at}: Undo / Ctrl+Z only work for 10 s after a delete
function actionToast(msg,label,fn,ms=8000){const a=$("atoast");a.firstChild.textContent=msg;const b=a.lastChild;b.textContent=label;
 b.onclick=()=>{a.hidden=true;fn()};a.hidden=false;clearTimeout(a._h);a._h=setTimeout(()=>a.hidden=true,ms)}
async function restoreId(id){const r=await post("/api/restore",{id});if(r.error){toast(r.error);return null}
 if(lastDel&&lastDel.id===id)lastDel=null;updateBadge();return r.path}
async function showPath(p){await load(parentOf(p));const it=findRow(p);if(it)select(it.i);focusList()}
async function undoDelete(){const u=lastDel;
 if(!u||Date.now()-u.at>UNDO_MS){lastDel=null;return toast("Undo is only available for 10 seconds — use 🗑 next to the filter to restore older deletions")}
 const p=await restoreId(u.id);if(!p)return;$("atoast").hidden=true;
 toast("Restored \""+baseName(p)+"\"");
 if(parentOf(p)===cwd||open.has(parentOf(p))){await refresh();const it=findRow(p);if(it)select(it.i);focusList()}else showPath(p)}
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
showThemeButton();
$("hidden").onchange=render;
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
 if(["filter","path","rename","hidden"].includes(e.target.id)||$("delpanel").contains(e.target))return;  // normal Tab in inputs / deleted panel
 e.preventDefault();e.stopPropagation();
 if(inPreview())focusList();else if(sel)focusPreview();else focusList()},true);
window.addEventListener("message",e=>{if(e.data==="fb-esc"&&[...document.querySelectorAll("#content iframe")].some(f=>f.contentWindow===e.source))focusList()});
// capture phase so it runs before video/audio controls swallow the key
document.addEventListener("keydown",e=>{if(!inPreview())return;const tag=e.target.tagName;
 if(tag==="TEXTAREA"||tag==="INPUT")return;  // editor and rename box handle their own Esc and arrows
 if(e.key==="Escape"||(e.key==="ArrowLeft"&&!["VIDEO","AUDIO"].includes(tag))){e.preventDefault();e.stopPropagation();focusList()}},true);
document.addEventListener("keydown",e=>{if(["INPUT","VIDEO","AUDIO","TEXTAREA"].includes(e.target.tagName))return;
 if((e.ctrlKey||e.metaKey)&&!e.shiftKey&&e.key.toLowerCase()==="z"){e.preventDefault();undoDelete();return}
 if(inPreview()){  // arrows scroll the preview; nothing else
  const c=$("content");if(e.key==="ArrowDown"||e.key==="ArrowUp"){e.preventDefault();c.scrollBy({top:e.key==="ArrowDown"?60:-60})}
  if(e.key==="PageDown"||e.key===" "){e.preventDefault();c.scrollBy({top:c.clientHeight*.9})}if(e.key==="PageUp"){e.preventDefault();c.scrollBy({top:-c.clientHeight*.9})}
  return}
 if(e.target.tagName==="BUTTON"&&(e.key==="Enter"||e.key===" "))return;
 const v=rows(),k=v.findIndex(r=>r.i.path===sel),cur=k>=0?v[k]:null;
 if(sel===UP){  // on the ".." row
  if(e.key==="ArrowDown"){e.preventDefault();if(v[0])select(v[0].i)}
  if(e.key==="ArrowUp")e.preventDefault();
  if(e.key==="Enter"){e.preventDefault();goUp()}}
 else{
 if(e.key==="ArrowDown"){e.preventDefault();const n=k<0?v[0]:v[k+1];if(n)select(n.i)}
 if(e.key==="ArrowUp"){e.preventDefault();if(k===0&&parentOf(cwd)!==null)selectUp();else{const n=k<0?v[v.length-1]:v[k-1];if(n)select(n.i)}}}
 if(e.key==="Backspace"){e.preventDefault();goUp()}
 if(!cur)return;
 if(e.key==="ArrowRight"){e.preventDefault();
  if(!cur.i.dir)focusPreview();                       // file: into the preview
  else if(!open.has(cur.i.path))toggle(cur.i,true);   // closed folder: expand
  else if(v[k+1]&&v[k+1].depth>cur.depth)select(v[k+1].i)}  // open folder: step into it
 if(e.key==="ArrowLeft"){e.preventDefault();
  if(cur.i.dir&&open.has(cur.i.path))toggle(cur.i,false);  // open folder: collapse
  else{const p=findRow(parentOf(cur.i.path));if(p)select(p.i)}}  // otherwise: jump to its folder
 if(e.key==="Enter"){e.preventDefault();cur.i.dir?load(cur.i.path).then(focusList):focusPreview()}
 if(e.key==="F2")$("btnRename").click();if(e.key==="Delete")$("btnDelete").click()});
load(START).then(focusList);updateBadge();
