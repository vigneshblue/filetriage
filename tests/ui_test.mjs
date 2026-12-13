// Browser regression tests for FileTriage, driven through headless Chrome's DevTools protocol.
// Usage: node ui_test.mjs APP_URL DEVTOOLS_PORT FIXTURE   (normally run via tests/run.sh; needs Node 22+)
// The fixture folder must be named "fx" inside a folder named "suite" (some checks navigate by name).
import fs from "fs";
const [,, url, port, FX] = process.argv;
const t = await (await fetch(`http://127.0.0.1:${port}/json/new?` + encodeURIComponent(url), {method: "PUT"})).json();
const ws = new WebSocket(t.webSocketDebuggerUrl); let id = 0; const pend = {};
ws.onmessage = m => { const d = JSON.parse(m.data); if (d.id && pend[d.id]) { pend[d.id](d); delete pend[d.id]; } };
await new Promise(r => ws.onopen = r);
const cmd = (method, params = {}) => new Promise(r => { pend[++id] = r; ws.send(JSON.stringify({id, method, params})); });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const ev = async x => { const d = await cmd("Runtime.evaluate", {expression: x, returnByValue: true, awaitPromise: true}); if (d.result.exceptionDetails) throw new Error(x + " -> " + JSON.stringify(d.result.exceptionDetails.exception?.description)); return d.result.result.value; };
const VK = {ArrowDown: 40, ArrowUp: 38, ArrowRight: 39, ArrowLeft: 37, Enter: 13, Escape: 27, Tab: 9, Backspace: 8, Delete: 46, F2: 113, z: 90, s: 83};
async function key(k, mods = 0, wait = 350) {
  const p = {key: k, code: k.length === 1 ? "Key" + k.toUpperCase() : k, windowsVirtualKeyCode: VK[k], modifiers: mods};
  await cmd("Input.dispatchKeyEvent", {type: k === "Enter" ? "keyDown" : "rawKeyDown", ...p, ...(k === "Enter" ? {text: "\r"} : {})});
  await cmd("Input.dispatchKeyEvent", {type: "keyUp", ...p}); await sleep(wait);
}
const type = async s => { await cmd("Input.insertText", {text: s}); await sleep(200); };
const results = []; let section = "";
const check = (name, cond, detail = "") => results.push([!!cond, section + name, detail]);
const S = n => { section = n + ": "; };

const names = () => ev(`[...document.querySelectorAll("#list li")].map(li=>li.querySelector(".n")?.textContent).filter(n=>n&&n!=="..")`);
const tree = () => ev(`[...document.querySelectorAll("#list li")].map(li=>(li.querySelector(".tw")?.textContent||"")+li.querySelector(".n")?.textContent).filter(n=>n&&n!==".."&&n!=="undefined")`);
const selName = () => ev(`sel===UP?"..":(sel?sel.split("/").pop():null)`);
const focus = () => ev(`document.activeElement.id||document.activeElement.tagName`);
const cwdName = () => ev(`cwd.split("/").pop()`);
const row = n => `[...document.querySelectorAll("#list li")].find(li=>li.querySelector(".n")?.textContent===${JSON.stringify(n)})`;
const click = async n => { await ev(`${row(n)}.click()`); await sleep(450); };
const dbl = async n => { await ev(`${row(n)}.dispatchEvent(new MouseEvent("dblclick",{bubbles:true}))`); await sleep(500); };
const arrow = async n => { await ev(`${row(n)}.querySelector(".tw").click()`); await sleep(450); };
const toastText = () => ev(`document.getElementById("toast").style.opacity==="1"?document.getElementById("toast").textContent:""`);
const content = () => ev(`document.getElementById("content").innerText`);
const disk = f => fs.existsSync(`${FX}/${f}`);

await cmd("Page.bringToFront"); await cmd("Emulation.setFocusEmulationEnabled", {enabled: true}); await sleep(1500);
try {
S("Start");
check("list has keyboard focus", await focus() === "list");
check("folders first, hidden files hidden", JSON.stringify((await names()).slice(0, 2)) === '["Alpha","Beta"]' && !(await names()).includes(".hidden.txt"));
check("nothing selected yet", await selName() === null);
check("dark theme by default", await ev(`document.documentElement.dataset.theme`) === "dark" && await ev(`getComputedStyle(document.body).backgroundColor`) === "rgb(23, 23, 26)");
await ev(`$("btnTheme").click()`); await sleep(400);
check("☀️ switches to light theme", await ev(`document.documentElement.dataset.theme`) === "light" && await ev(`getComputedStyle(document.body).backgroundColor`) === "rgb(247, 247, 248)" && await ev(`$("btnTheme").textContent`) === "🌙");
await cmd("Page.reload"); await sleep(1500);
check("light theme remembered after reopening", await ev(`document.documentElement.dataset.theme`) === "light");
await ev(`$("btnTheme").click()`); await sleep(400);
check("🌙 switches back to dark", await ev(`document.documentElement.dataset.theme`) === "dark" && await focus() === "list");
check("Home button present, Parent/Desktop/Trash buttons gone", await ev(`!!$("btnHome")&&!$("btnUp")&&!$("btnDesk")&&!$("btnTrash")`));

S("Arrows & preview");
await key("ArrowDown"); check("↓ selects first item", await selName() === "Alpha");
await click("note.txt");
check("text preview shown", (await content()).startsWith("line 1"));
check("date shown as highlighted chip", await ev(`!!document.querySelector("#title .chip.date")&&document.querySelector("#title .chip.date").textContent.includes("🕒")`));
check("list rows show dates", await ev(`!!document.querySelector("#list .d")`));
check("Edit button visible for text", await ev(`!$("btnEdit").hidden`));
await ev(`$("content").scrollTop=400`); await click("page.html"); await click("note.txt");
check("preview scroll resets on new file", await ev(`$("content").scrollTop`) === 0);
await click("page.html");
check("HTML rendered in sandboxed frame", await ev(`(()=>{const f=document.querySelector("#content iframe");return !!f&&f.sandbox.contains("allow-scripts")&&!f.sandbox.contains("allow-same-origin")&&f.srcdoc.includes("Hello page")})()`));
await ev(`[...document.querySelectorAll(".tabs button")].find(b=>b.textContent==="Source").click()`); await sleep(200);
check("HTML Source tab shows code", (await content()).includes("<h1"));
await click("pic.png"); check("PNG shown as image", await ev(`!!document.querySelector("#content img")`));
await click("pic.svg"); check("SVG shown as image", await ev(`!!document.querySelector("#content img")`));
await click("doc.pdf"); await sleep(2500);
check("PDF pages drawn in the page by pdf.js", await ev(`document.querySelectorAll("#content canvas.pdfpage").length`) >= 4 &&
      await ev(`document.querySelector("#content canvas.pdfpage").dataset.done==="1"&&document.querySelector("#content canvas.pdfpage").width>100`) &&
      /\d+ pages/.test(await ev(`document.querySelector(".pdfinfo").textContent`)), await ev(`document.getElementById("content").innerText.slice(0,80)`));
check("PDF has no Edit button", await ev(`$("btnEdit").hidden`));
await click("sound.wav"); check("audio player shown", await ev(`!!document.querySelector("#content audio[controls]")`));
await click("bin.dat"); check("binary: 'no preview' message", (await content()).includes("Binary file"));
await click("big.txt");
check("big text: first 2 MB shown, marked truncated", (await content()).includes("truncated") && !(await content()).includes("Binary file"));
check("big text: no Edit button (would lose data)", await ev(`$("btnEdit").hidden`));

S("Filter & hidden");
await ev(`$("filter").value="note";$("filter").oninput()`); check("filter narrows list", JSON.stringify(await names()) === '["note.txt"]');
await ev(`$("filter").value="";$("filter").oninput()`);
await ev(`$("hidden").click()`); await sleep(200); check("show hidden files", (await names()).includes(".hidden.txt"));
await ev(`$("hidden").click()`); await sleep(200); check("hide hidden files again", !(await names()).includes(".hidden.txt"));

S("Folder tree");
await arrow("Alpha");
check("click ▸ expands in place", JSON.stringify((await tree()).slice(0, 4)) === '["▾Alpha","▸Inner","a1.txt","▸Beta"]', JSON.stringify(await tree()));
await click("Alpha"); await ev(`focusList()`); await key("ArrowDown"); check("↓ into expanded folder", await selName() === "Inner");
await key("ArrowRight"); check("→ expands folder", (await tree()).includes("deep.txt"));
await key("ArrowRight"); check("→ again steps into it", await selName() === "deep.txt");
await key("ArrowLeft"); check("← jumps to parent folder", await selName() === "Inner");
await key("ArrowLeft"); check("← collapses folder", !(await tree()).includes("deep.txt"));
await key("ArrowLeft"); check("← on closed folder jumps up", await selName() === "Alpha");
await arrow("Inner");
await ev(`$("filter").value="deep";$("filter").oninput()`); await sleep(200);
check("filter searches expanded folders, keeps path", JSON.stringify(await tree()) === '["▾Alpha","▾Inner","deep.txt"]', JSON.stringify(await tree()));
await ev(`$("filter").value="";$("filter").oninput()`); await arrow("Alpha");
check("click ▾ collapses", (await tree())[0] === "▸Alpha");

S("Navigation");
await click("Beta"); await key("Enter"); check("Enter opens folder as new view", await cwdName() === "Beta");
await key("Backspace"); check("Backspace goes up, lands on that folder", await cwdName() === "fx" && await selName() === "Beta");
await key("ArrowUp"); await key("ArrowUp"); check("↑ from first item selects '..'", await selName() === "..");
await key("ArrowDown"); check("↓ from '..' back to first item", await selName() === "Alpha");
await key("ArrowUp"); await key("Enter"); check("Enter on '..' goes up", await cwdName() === "suite" && await selName() === "fx");
await dbl("fx"); check("double-click opens folder", await cwdName() === "fx");
await ev(`$("btnHome").click()`); await sleep(500); check("Home button", await ev(`cwd===HOME`));
await ev(`$("path").value=${JSON.stringify(FX)};$("path").dispatchEvent(new KeyboardEvent("keydown",{key:"Enter"}))`); await sleep(600);
check("path box opens typed folder", await cwdName() === "fx");
await ev(`[...document.querySelectorAll("#crumbs a")].find(a=>a.textContent==="suite").click()`); await sleep(500);
check("clickable path at top", await cwdName() === "suite");
await ev(`$("path").value=${JSON.stringify(FX)};$("path").dispatchEvent(new KeyboardEvent("keydown",{key:"Enter"}))`); await sleep(600);
await ev(`[...document.querySelectorAll("#list li")][0].click()`); await sleep(500); check("clicking '..' row goes up", await cwdName() === "suite");
await ev(`$("path").value=${JSON.stringify(FX)};$("path").dispatchEvent(new KeyboardEvent("keydown",{key:"Enter"}))`); await sleep(600);

S("Keyboard focus list⇄preview");
await click("note.txt");
await key("Tab"); check("Tab -> preview", await focus() === "content");
await key("ArrowDown"); await key("ArrowDown"); check("↓ scrolls preview, keeps selection", await ev(`$("content").scrollTop`) > 0 && await selName() === "note.txt");
await key("Tab"); check("Tab -> back to list", await focus() === "list");
await key("ArrowRight"); check("→ on file -> preview", await focus() === "content");
await key("Escape"); check("Esc -> list", await focus() === "list");
await key("Enter"); check("Enter on file -> preview", await focus() === "content");
await key("ArrowLeft"); check("← -> list", await focus() === "list");
await click("page.html"); await key("Tab"); await sleep(300);
check("Tab into HTML preview frame", await focus() === "IFRAME");
await key("Tab"); await sleep(300); check("Tab inside HTML frame -> list", await focus() === "list");
await click("doc.pdf"); await sleep(2000);
check("PDF loading doesn't take the keyboard", await focus() === "list");
await key("ArrowDown"); check("…so ↓ keeps moving through files", await selName() !== "doc.pdf");
await key("ArrowUp"); await sleep(1500); await key("Tab"); await key("ArrowDown"); await key("ArrowDown"); await key("ArrowDown");
check("Tab into PDF, ↓ scrolls its pages", await focus() === "content" && await ev(`$("content").scrollTop`) > 0 && await selName() === "doc.pdf");
await key("Tab");

S("Rename");
await click("fb-test-del2.txt"); await key("F2");
check("F2 opens rename box, name part selected", await focus() === "rename" && await ev(`$("rename").selectionEnd`) === "fb-test-del2".length);
await key("ArrowLeft"); await key("ArrowRight"); await key("ArrowRight");
check("←/→ move cursor inside box (focus stays)", await focus() === "rename" && await ev(`$("rename").selectionStart`) === 2);
await type("Q"); await key("Escape"); await sleep(300);
check("Esc cancels rename", disk("fb-test-del2.txt") && !disk("fQb-test-del2.txt") && await focus() === "list");
await key("F2"); await key("ArrowRight"); await type("-x"); await key("Enter"); await sleep(500);
check("Enter saves rename", disk("fb-test-del2-x.txt") && await selName() === "fb-test-del2-x.txt");
await arrow("Alpha"); await click("a1.txt"); await key("F2"); await key("ArrowRight"); await type("b"); await key("Enter"); await sleep(600);
check("rename inside expanded folder", disk("Alpha/a1b.txt") && (await tree()).includes("a1b.txt") && (await tree())[0] === "▾Alpha", JSON.stringify({tree: await tree(), sel: await selName(), focus: await focus(), disk: fs.readdirSync(FX + "/Alpha")}));
await arrow("Alpha");

S("Editor");
await click("note.txt"); await ev(`$("btnEdit").click()`); await sleep(300);
check("Edit opens editor with focus", await focus() === "editor");
await type("EDITED ");
check("unsaved marker shown", (await content()).includes("Unsaved"));
await key("Tab"); check("Tab -> list, editor stays open", await focus() === "list" && await ev(`!!editing`));
await key("ArrowDown"); check("can't leave with unsaved changes", await selName() === "note.txt" && (await toastText()).includes("Unsaved"));
await key("Tab"); check("Tab -> back to editor", await focus() === "editor");
await key("s", 2, 700); check("Ctrl+S saves to disk", fs.readFileSync(`${FX}/note.txt`, "utf8").startsWith("EDITED line 1"));
await key("Escape"); await sleep(500); check("Esc closes editor, preview updated", !(await ev(`!!editing`)) && (await content()).startsWith("EDITED line 1"));
await ev(`$("btnEdit").click()`); await sleep(300); await type("JUNK ");
await ev(`[...document.querySelectorAll(".tabs button")].find(b=>b.textContent==="Discard").click()`); await sleep(150);
check("Discard asks for a second click", await ev(`!!editing`) && (await content()).includes("Click again to discard"));
await ev(`[...document.querySelectorAll(".tabs button")].find(b=>b.textContent.includes("Click again")).click()`); await sleep(600);
check("second click discards", !(await ev(`!!editing`)) && !fs.readFileSync(`${FX}/note.txt`, "utf8").includes("JUNK"));

S("Delete & undo");
await click("fb-test-del1.txt"); const before = await names();
await key("Delete"); check("Delete key asks to confirm", (await ev(`$("btnDelete").textContent`)).includes("Click again") && disk("fb-test-del1.txt"));
await key("Delete", 0, 900); check("second Delete moves it to Trash", !disk("fb-test-del1.txt"));
check("next file selected, arrows still work", await selName() === before[before.indexOf("fb-test-del1.txt") + 1] && await focus() === "list");
check("Undo message shown", await ev(`!$("atoast").hidden&&$("atoast").innerText.includes("Undo")`));
check("🗑 badge counts it", await ev(`document.querySelector("#btnDeleted .badge").textContent`) === "1");
await key("z", 2, 900); check("Ctrl+Z within 10 s restores and selects it", disk("fb-test-del1.txt") && await selName() === "fb-test-del1.txt");
check("badge cleared", await ev(`document.querySelector("#btnDeleted .badge").textContent`) === "");
await key("Delete"); await key("Delete", 0, 900);
await ev(`document.querySelector("#atoast button").click()`); await sleep(900); check("Undo button restores", disk("fb-test-del1.txt"));
// two deletes in quick succession: a stale 3 s timer from the first must not cancel the second
await click("fb-test-del2-x.txt"); await key("Delete", 0, 150); await key("Delete", 0, 700);
await click("fb-test-del1.txt"); await key("Delete", 0, 150); await sleep(1700); await key("Delete", 0, 900);
check("second delete within 3 s needs only two presses", !disk("fb-test-del2-x.txt") && !disk("fb-test-del1.txt"), JSON.stringify({btn: await ev(`$("btnDelete").textContent`)}));
await ev(`lastDel.at-=11000`); await key("z", 2, 700);
check("Ctrl+Z after 10 s is refused with a hint", !disk("fb-test-del1.txt") && (await toastText()).includes("10 seconds"));

S("Deleted items list");
await ev(`$("btnDeleted").click()`); await sleep(800);
check("🗑 opens list", await ev(`!$("delpanel").hidden`));
const first = await ev(`document.querySelector(".drow").innerText`);
check("newest first, with date and time and folder", first.includes("fb-test-del1.txt") && /Deleted .*\d{4}.*\d:\d\d/.test(first) && first.includes("from "), first);
check("older entries show 'Restored' with time", await ev(`[...document.querySelectorAll(".drow .st")].some(s=>/^Restored .*\\d{4}.*\\d:\\d\\d/.test(s.textContent))`));
check("Restore button focused", await ev(`document.activeElement.textContent`) === "↩ Restore");
await key("Enter", 0, 1200); check("Enter restores from list", disk("fb-test-del1.txt"));
check("row now says Restored", (await ev(`document.querySelector(".drow").innerText`)).includes("Restored"));
await key("Escape"); check("Esc closes list, focus back to list", await ev(`$("delpanel").hidden`) && await focus() === "list");
await ev(`$("btnDeleted").click()`); await sleep(600);
await ev(`document.getElementById("list").dispatchEvent(new MouseEvent("mousedown",{bubbles:true}))`); await sleep(200);
check("click outside closes list", await ev(`$("delpanel").hidden`));
} catch (e) { check("UNEXPECTED ERROR", false, String(e)); }

const ok = results.filter(r => r[0]).length;
for (const [p, n, d] of results) console.log((p ? "  PASS " : "  FAIL ") + n + (p || !d ? "" : "   -> " + d));
console.log(`UI: ${ok}/${results.length} passed`);
process.exit(ok === results.length ? 0 : 1);
