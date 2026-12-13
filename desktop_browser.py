#!/usr/bin/env python3
"""Local Desktop file browser: list on the left, preview on the right, rename/delete.

Runs on 127.0.0.1 only. API calls need a random per-run token.
Deleted files go to the system Trash (via `gio trash`) so they can be restored.
"""
import json, mimetypes, os, secrets, shutil, subprocess, sys, threading, time, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HOME = os.path.expanduser("~")
START = os.path.realpath(os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/Desktop"))
TOKEN = secrets.token_urlsafe(24)
MAX_TEXT = 2 * 1024 * 1024  # 2 MB preview limit
for _ext, _type in {".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm", ".mkv": "video/x-matroska",
                    ".mov": "video/quicktime", ".ogv": "video/ogg", ".avi": "video/x-msvideo", ".3gp": "video/3gpp",
                    ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav",
                    ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg", ".flac": "audio/flac",
                    ".weba": "audio/webm", ".svg": "image/svg+xml", ".webp": "image/webp", ".pdf": "application/pdf"}.items():
    mimetypes.add_type(_type, _ext)


def safe(path):
    """Absolute, normalised path. Symlinks are NOT resolved, so deleting/renaming a
    link affects the link itself, never its target."""
    path = os.path.expanduser((path or "").strip())
    if not os.path.isabs(path):
        raise ValueError("Please give a full path, e.g. /home/you/Documents or ~/Documents")
    return os.path.normpath(path)


def protected(p):
    # never rename/delete "/", top-level system folders like /usr or /home, or the home folder itself
    return p == "/" or os.path.dirname(p) == "/" or p == HOME


def is_text(path):
    with open(path, "rb") as f:
        chunk = f.read(8192)
    if b"\0" in chunk:
        return False
    try:
        chunk.decode("utf-8")
        return True
    except UnicodeDecodeError as e:
        return e.start > len(chunk) - 4  # cut mid-character at chunk end


def trash_items():
    """Everything in the system Trash (all drives), newest first."""
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio
    root = Gio.File.new_for_uri("trash:///")
    attrs = "standard::name,standard::display-name,standard::type,standard::size,trash::orig-path,trash::deletion-date"
    out = []
    for info in root.enumerate_children(attrs, Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, None):
        orig = info.get_attribute_byte_string("trash::orig-path") or ""
        out.append({"uri": root.get_child(info.get_name()).get_uri(), "name": info.get_display_name(),
                    "orig": orig, "deleted": info.get_attribute_string("trash::deletion-date") or "",
                    "dir": info.get_file_type() == Gio.FileType.DIRECTORY, "size": info.get_size()})
    out.sort(key=lambda i: i["deleted"], reverse=True)
    return out


def restore(uri):
    if not uri.startswith("trash:///"):
        raise ValueError("Not a Trash item")
    item = next((i for i in trash_items() if i["uri"] == uri), None)
    if not item:
        raise FileNotFoundError("That item is no longer in the Trash")
    if os.path.lexists(item["orig"]):
        raise FileExistsError(f"Can't restore: '{os.path.basename(item['orig'])}' already exists in "
                              f"{os.path.dirname(item['orig'])}. Rename or move that one first.")
    r = subprocess.run(["gio", "trash", "--restore", uri], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip() or "Restore failed")
    log_mark_restored(uri, item["orig"])
    return item["orig"]


# ----- log of items deleted from this app (survives restarts) -----
LOG_FILE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local", "state"),
                        "desktop-browser", "deleted.json")
LOG_LOCK = threading.Lock()


def log_read():
    try:
        with open(LOG_FILE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def log_write(entries):
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    tmp = LOG_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(entries[:500], f, indent=1)
    os.replace(tmp, LOG_FILE)


def log_add(entry):
    with LOG_LOCK:
        entries = log_read()
        entries.insert(0, entry)
        log_write(entries)


def log_mark_restored(uri, orig):
    with LOG_LOCK:
        entries = log_read()
        for e in entries:
            if e.get("uri") == uri and e.get("orig") == orig and not e.get("restored"):
                e["restored"] = time.strftime("%Y-%m-%dT%H:%M:%S")
                break
        log_write(entries)


def log_list():
    """Logged deletions, newest first, each with a status: trash / restored / gone / permanent."""
    in_trash = {(t["uri"], t["orig"]) for t in trash_items()}
    out = []
    for e in log_read():
        if e.get("restored"):
            status = "restored"
        elif not e.get("uri"):
            status = "permanent"
        elif (e["uri"], e["orig"]) in in_trash:
            status = "trash"
        else:
            status = "gone"  # emptied from the Trash, or restored outside this app
        out.append({**e, "status": status})
    return out


def trash(path):
    if shutil.which("gio") and subprocess.run(["gio", "trash", path]).returncode == 0:
        return "trash"
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        os.remove(path)
    return "deleted"


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json", raw=False):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if raw and ctype == "image/svg+xml":  # never let an SVG run scripts
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
        self.end_headers()
        self.wfile.write(body)

    def stream(self, path, mime):
        size = os.path.getsize(path)
        start, end, code = 0, size - 1, 200
        rng = self.headers.get("Range", "")
        if rng.startswith("bytes=") and "," not in rng:
            a, _, b = rng[6:].partition("-")
            try:
                if a:
                    start, end = int(a), min(int(b), size - 1) if b else size - 1
                else:
                    start, end = max(size - int(b), 0), size - 1
                code = 206
            except ValueError:
                pass
            if code == 206 and (start > end or start >= size):
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if mime == "image/svg+xml":  # never let an SVG run scripts
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with open(path, "rb") as f:
                f.seek(start)
                left = end - start + 1
                while left > 0:
                    chunk = f.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass  # browser cancelled (normal when seeking)

    def authed(self, q):
        return secrets.compare_digest(q.get("t", [""])[0] or self.headers.get("X-Token", ""), TOKEN)

    def do_GET(self):
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path == "/":
            if not self.authed(q):
                return self.send(403, "Forbidden: open the URL printed in the terminal.", "text/plain")
            return self.send(200, PAGE.replace("__TOKEN__", TOKEN).replace("__START__", json.dumps(START)).replace("__HOME__", json.dumps(HOME)), "text/html; charset=utf-8")
        if not self.authed(q):
            return self.send(403, {"error": "bad token"})
        try:
            if u.path == "/api/deleted":
                return self.send(200, {"items": log_list()})
            rel = q.get("p", [""])[0]
            p = safe(rel)
            if u.path == "/api/list":
                if not os.path.isdir(p):
                    raise NotADirectoryError(f"Not a folder: {p}")
                items = []
                for name in os.listdir(p):
                    fp = os.path.join(p, name)
                    try:
                        st = os.stat(fp)
                    except OSError:
                        continue
                    items.append({"name": name, "dir": os.path.isdir(fp), "size": st.st_size, "mtime": st.st_mtime})
                items.sort(key=lambda i: (not i["dir"], i["name"].lower()))
                return self.send(200, {"path": p, "items": items})
            if u.path == "/api/preview":
                mime = mimetypes.guess_type(p)[0] or ""
                size = os.path.getsize(p)
                for prefix, kind in (("image/", "image"), ("application/pdf", "pdf"), ("video/", "video"), ("audio/", "audio")):
                    if mime.startswith(prefix):
                        return self.send(200, {"kind": kind, "size": size, "mime": mime})
                if is_text(p):
                    with open(p, "rb") as f:
                        data = f.read(MAX_TEXT)
                    kind = "html" if mime in ("text/html", "application/xhtml+xml") else "text"
                    return self.send(200, {"kind": kind, "size": size, "mtime": str(os.stat(p).st_mtime_ns), "truncated": size > MAX_TEXT,
                                           "text": data.decode("utf-8", "replace")})
                return self.send(200, {"kind": "binary", "size": size, "mime": mime})
            if u.path == "/api/raw":
                mime = mimetypes.guess_type(p)[0] or "application/octet-stream"
                if not mime.startswith(("image/", "video/", "audio/", "application/pdf")):
                    return self.send(400, {"error": "not previewable"})
                return self.stream(p, mime)
        except Exception as e:
            return self.send(400, {"error": str(e)})
        self.send(404, {"error": "not found"})

    def do_POST(self):
        u = urlparse(self.path)
        if not self.authed({}):
            return self.send(403, {"error": "bad token"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if u.path == "/api/restore":
                return self.send(200, {"ok": True, "path": restore(body["uri"])})
            p = safe(body["p"])
            if protected(p) and u.path in ("/api/delete", "/api/rename"):
                raise PermissionError(f"Refusing to rename or delete {p}")
            if u.path == "/api/save":
                if not os.path.isfile(p) or not is_text(p):
                    raise ValueError("Only text files can be edited")
                if str(os.stat(p).st_mtime_ns) != str(body.get("mtime")):
                    raise RuntimeError("The file was changed by another program since you opened it. Close the editor and reopen the file.")
                with open(p, "rb") as f:
                    crlf = b"\r\n" in f.read(MAX_TEXT)
                data = body["text"]
                if crlf:  # keep Windows line endings if the file had them
                    data = data.replace("\r\n", "\n").replace("\n", "\r\n")
                tmp = os.path.join(os.path.dirname(p), f".{os.path.basename(p)}.{secrets.token_hex(4)}.tmp")
                try:
                    with open(tmp, "w", encoding="utf-8", newline="") as f:
                        f.write(data)
                    shutil.copymode(p, tmp)
                    os.replace(tmp, p)  # atomic: never leaves a half-written file
                finally:
                    if os.path.exists(tmp):
                        os.remove(tmp)
                st = os.stat(p)
                return self.send(200, {"ok": True, "mtime": str(st.st_mtime_ns), "size": st.st_size})
            if u.path == "/api/delete":
                is_dir, size = os.path.isdir(p) and not os.path.islink(p), os.lstat(p).st_size
                how = trash(p)
                # find the Trash entry we just made (newest one from this path), for Undo and the log
                item = next((i for i in trash_items() if i["orig"] == p), None) if how == "trash" else None
                log_add({"uri": item and item["uri"], "orig": p, "name": os.path.basename(p), "dir": is_dir, "size": size,
                         "deleted": (item and item["deleted"]) or time.strftime("%Y-%m-%dT%H:%M:%S")})
                return self.send(200, {"ok": True, "how": how, "uri": item and item["uri"]})
            if u.path == "/api/rename":
                new = body["name"].strip()
                if not new or "/" in new or new in (".", ".."):
                    raise ValueError("Invalid name")
                dest = os.path.join(os.path.dirname(p), new)
                if os.path.exists(dest):
                    raise FileExistsError(f"'{new}' already exists")
                os.rename(p, dest)
                return self.send(200, {"ok": True})
        except Exception as e:
            return self.send(400, {"error": str(e)})
        self.send(404, {"error": "not found"})


PAGE = r"""<!doctype html><html><head><meta charset="utf-8"><title>Desktop Files</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#f7f7f8;--panel:#fff;--line:#e3e3e8;--text:#1d1d22;--muted:#6b6b76;--sel:#e8eefc;--accent:#2f5fd0;--danger:#c03535}
@media (prefers-color-scheme:dark){:root{--bg:#17171a;--panel:#1f1f23;--line:#2e2e35;--text:#e8e8ec;--muted:#9a9aa5;--sel:#26304a;--accent:#7a9bf0;--danger:#ef6b6b}}
*{box-sizing:border-box}body{margin:0;font:14px/1.4 system-ui,sans-serif;background:var(--bg);color:var(--text);height:100vh;display:flex;flex-direction:column}
header{padding:10px 16px;border-bottom:1px solid var(--line);display:flex;gap:12px;align-items:center;background:var(--panel)}
header b{font-size:15px}#crumbs{color:var(--muted);font-size:13px}#crumbs a{color:var(--accent);cursor:pointer;text-decoration:none}
main{flex:1;display:flex;min-height:0}
#list:focus,#content:focus{outline:0}
#left,#right{border-top:3px solid transparent}#left:focus-within:not(:has(#filter:focus,#hidden:focus)),#right:focus-within{border-top-color:var(--accent)}
#list:not(:focus) li.sel{background:var(--bg);box-shadow:inset 3px 0 0 var(--muted)}#list:focus li.sel{box-shadow:inset 3px 0 0 var(--accent)}
.keys{padding:6px 10px;border-top:1px solid var(--line);color:var(--muted);font-size:11px}.keys kbd{font:11px ui-monospace,monospace;border:1px solid var(--line);border-radius:3px;padding:0 4px}
#left{width:340px;min-width:240px;border-right:1px solid var(--line);display:flex;flex-direction:column;background:var(--panel)}
.frow{display:flex;gap:6px;align-items:center;margin:10px}.frow #filter{margin:0;flex:1;min-width:0}
#btnDeleted{padding:5px 8px;position:relative;line-height:1}#btnDeleted .badge{position:absolute;top:-6px;right:-6px;background:var(--danger);color:#fff;border-radius:999px;font-size:10px;padding:1px 5px;font-weight:700}
#btnDeleted .badge:empty{display:none}
#delpanel{position:fixed;z-index:3;width:460px;max-width:calc(100vw - 20px);max-height:65vh;display:flex;flex-direction:column;background:var(--panel);border:1px solid var(--line);border-radius:10px;box-shadow:0 10px 30px rgba(0,0,0,.25)}
#delpanel[hidden]{display:none}#delpanel header{padding:10px 12px;border-bottom:1px solid var(--line);display:flex;justify-content:space-between;align-items:center;background:none}
#delpanel .dl{overflow:auto;padding:4px 0}.drow{display:grid;grid-template-columns:22px 1fr auto;gap:2px 10px;padding:8px 12px;align-items:center;border-bottom:1px solid var(--line)}
.drow:last-child{border-bottom:0}.drow .dn{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.drow .df{grid-column:2;color:var(--muted);font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.drow .dt{grid-column:2;color:var(--accent);font-size:12px}.drow .da{grid-row:1/span 3;grid-column:3}.drow.done{opacity:.6}.drow .st{font-size:12px;color:var(--muted)}
#filter{margin:10px;padding:7px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--text);font:inherit}
#list{flex:1;overflow:auto;list-style:none;margin:0;padding:0 6px 10px}
#list li{padding:6px 10px;border-radius:6px;cursor:pointer;display:flex;gap:8px;align-items:center;white-space:nowrap}
#list li:hover{background:var(--bg)}#list li.sel{background:var(--sel)}
#list .tw{width:14px;flex:none;text-align:center;color:var(--muted);font-size:11px;user-select:none}#list .tw.on{cursor:pointer}#list .tw.on:hover{color:var(--accent)}
#list .n{overflow:hidden;text-overflow:ellipsis;flex:1}#list .s{color:var(--muted);font-size:12px}
#right{flex:1;display:flex;flex-direction:column;min-width:0}
#bar{padding:10px 16px;border-bottom:1px solid var(--line);display:flex;gap:10px;align-items:center;min-height:52px}
#title{flex:1;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;display:flex;align-items:center;gap:8px}
#title .fname{overflow:hidden;text-overflow:ellipsis}
.chip{flex:none;font-size:12px;font-weight:500;padding:2px 8px;border-radius:999px;border:1px solid var(--line);color:var(--muted)}
.chip.date{background:var(--sel);border-color:var(--accent);color:var(--accent);font-weight:600}
#list .d{color:var(--accent);font-size:11px;opacity:.85;min-width:68px;text-align:right}
#nav{display:flex;gap:6px;align-items:center;flex:1;min-width:0}
#path{flex:1;min-width:120px;font:13px ui-monospace,Menlo,Consolas,monospace;padding:6px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--text)}
#path:focus{border-color:var(--accent);outline:0}
#crumbs{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:40%}
.opt{display:flex;gap:6px;align-items:center;margin:0 10px 8px;color:var(--muted);font-size:12px}
button{font:inherit;padding:6px 12px;border-radius:6px;border:1px solid var(--line);background:var(--panel);color:var(--text);cursor:pointer}
button:hover{border-color:var(--muted)}button.danger{color:var(--danger)}button:disabled{opacity:.4;cursor:default}
#content{flex:1;overflow:auto;padding:16px}
pre{margin:0;font:13px/1.5 ui-monospace,Menlo,Consolas,monospace;white-space:pre-wrap;word-break:break-word}
#content img{max-width:100%;max-height:100%}
#content.full{padding:0;display:flex;flex-direction:column}#content iframe{flex:1;border:0;width:100%;background:#fff}
#content video{max-width:100%;max-height:100%}
.tabs{display:flex;gap:4px;padding:8px 16px;border-bottom:1px solid var(--line)}.tabs button{padding:4px 10px}.tabs button.on{background:var(--sel);border-color:var(--accent)}
.pane{flex:1;overflow:auto;padding:16px;display:flex;flex-direction:column}.pane.flush{padding:0}.empty{color:var(--muted);text-align:center;margin-top:20vh}
#editor{flex:1;width:100%;resize:none;border:0;outline:0;padding:16px;margin:0;background:var(--panel);color:var(--text);font:13px/1.5 ui-monospace,Menlo,Consolas,monospace;tab-size:4}
button.primary{background:var(--accent);border-color:var(--accent);color:var(--panel)}.dirty{color:var(--muted);font-size:12px;margin-left:auto}
#rename{flex:1;font:inherit;padding:5px 8px;border:1px solid var(--accent);border-radius:6px;background:var(--bg);color:var(--text)}
#atoast{position:fixed;bottom:16px;left:50%;transform:translateX(-50%);background:var(--text);color:var(--bg);padding:6px 6px 6px 14px;border-radius:6px;display:flex;gap:12px;align-items:center;z-index:2;box-shadow:0 4px 16px rgba(0,0,0,.25)}
#atoast[hidden]{display:none}#atoast button{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
#toast{position:fixed;bottom:16px;left:50%;transform:translateX(-50%);background:var(--text);color:var(--bg);padding:8px 14px;border-radius:6px;opacity:0;transition:opacity .2s;pointer-events:none}
</style></head><body>
<header><b>Files</b>
 <div id="nav">
  <button id="btnHome" title="Home folder">🏠 Home</button>
  <input id="path" placeholder="Type a folder path and press Enter, e.g. ~/Documents" title="Type any folder path and press Enter">
 </div>
 <span id="crumbs"></span></header>
<main>
 <section id="left"><div class="frow"><input id="filter" placeholder="Filter…"><button id="btnDeleted" title="Files deleted from this app — see and restore them">🗑<span class="badge"></span></button></div><label class="opt"><input type="checkbox" id="hidden"> Show hidden files</label><ul id="list" tabindex="0"></ul>
  <div class="keys"><kbd>Tab</kbd> list ⇄ preview · <kbd>→</kbd>/<kbd>←</kbd> expand/collapse · <kbd>Enter</kbd> open folder · <kbd>Ctrl+Z</kbd> undo delete</div></section>
 <section id="right">
  <div id="bar"><div id="title" class="empty" style="margin:0;text-align:left">Select a file</div>
   <button id="btnEdit" hidden>Edit</button><button id="btnRename" disabled>Rename</button><button id="btnDelete" class="danger" disabled>Delete</button></div>
  <div id="content" tabindex="-1"><div class="empty">Select a file on the left to see its contents.</div></div>
 </section>
</main><div id="toast"></div><div id="atoast" hidden><span></span><button></button></div>
<div id="delpanel" hidden role="dialog" aria-label="Deleted from this app"><header><b>Deleted from this app</b><button id="delClose" title="Close (Esc)">×</button></header><div class="dl" id="dellist"></div></div>
<script>
const T="__TOKEN__",START=__START__,HOME=__HOME__;
// cwd = folder shown at the top level; items = its entries; kids = loaded subfolder entries; open = expanded folders
let cwd="",items=[],sel=null;const kids=new Map(),open=new Set();
const $=id=>document.getElementById(id);
const api=(path,params)=>fetch(path+"?"+new URLSearchParams({t:T,...params})).then(r=>r.json());
const post=(path,body)=>fetch(path,{method:"POST",headers:{"X-Token":T,"Content-Type":"application/json"},body:JSON.stringify(body)}).then(r=>r.json());
const joinP=(dir,n)=>dir==="/"?"/"+n:dir+"/"+n;
const parentOf=p=>p==="/"?null:(p.slice(0,p.lastIndexOf("/"))||"/");
const baseName=p=>p.slice(p.lastIndexOf("/")+1);
const pretty=p=>p===HOME?"~":p.startsWith(HOME+"/")?"~"+p.slice(HOME.length):p;
const fmtDate=t=>{const d=new Date(t*1000),now=new Date(),same=d.toDateString()===now.toDateString();
 return same?"Today, "+d.toLocaleTimeString([], {hour:"numeric",minute:"2-digit"}):d.toLocaleDateString([], {day:"numeric",month:"short",year:"numeric"})+", "+d.toLocaleTimeString([], {hour:"numeric",minute:"2-digit"})};
const shortDate=t=>{const d=new Date(t*1000);return d.getFullYear()===new Date().getFullYear()?d.toLocaleDateString([], {day:"numeric",month:"short"}):d.toLocaleDateString([], {day:"numeric",month:"short",year:"2-digit"})};
const fmt=b=>b<1024?b+" B":b<1048576?(b/1024).toFixed(1)+" KB":(b/1048576).toFixed(1)+" MB";
function toast(m){const t=$("toast");t.textContent=m;t.style.opacity=1;clearTimeout(t._h);t._h=setTimeout(()=>t.style.opacity=0,2200)}
function el(tag,props={},kids=[]){const e=Object.assign(document.createElement(tag),props);kids.forEach(k=>e.append(k));return e}
function crumbs(){const c=$("crumbs");c.replaceChildren();const parts=cwd.split("/").filter(Boolean);
 c.append(el("a",{textContent:"/",title:"/",onclick:()=>load("/")}));
 parts.forEach((p,i)=>{if(i)c.append(" / ");c.append(el("a",{textContent:p,onclick:()=>load("/"+parts.slice(0,i+1).join("/"))}))});
 c.title=cwd;$("path").value=pretty(cwd);document.title=(cwd.split("/").pop()||"/")+" — Files"}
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
 if(isOpen){open.delete(i.path);if(sel&&sel.startsWith(i.path+"/")){const it=findRow(i.path);if(it)select(it.i)}render();return}
 const r=await fetchDir(i.path);if(r.error)return toast(r.error);kids.set(i.path,r.items);open.add(i.path);render()}
// flattened tree in display order: [{i, depth}]
function rows(){const f=$("filter").value.toLowerCase(),h=$("hidden").checked,out=[];
 const walk=(list,depth)=>{for(const i of list){if(!h&&i.name.startsWith("."))continue;
  const start=out.length;out.push({i,depth});let child=0;
  if(i.dir&&open.has(i.path)){walk(kids.get(i.path)||[],depth+1);child=out.length-start-1}
  if(f&&!i.name.toLowerCase().includes(f)&&child===0)out.length=start}};  // keep a folder if a child matches
 walk(items,0);return out}
const findRow=p=>rows().find(r=>r.i.path===p);
function render(){const ul=$("list");ul.replaceChildren();
 if(cwd!=="/"){const up=el("li",{className:sel===UP?"sel":"",title:"Parent folder: "+pretty(parentOf(cwd)),onclick:()=>goUp()},[el("span",{className:"tw"}),el("span",{textContent:"⬆"}),el("span",{className:"n",textContent:".."})]);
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
let editing=null; // {path,mtime,dirty}
const busy=()=>{if(editing&&editing.dirty){toast("Unsaved changes — Save or Discard first");return true}return false};
window.addEventListener("beforeunload",e=>{if(editing&&editing.dirty){e.preventDefault();e.returnValue=""}});
async function select(i){if(editing){if(busy())return;closeEditor(true)}sel=i.path;overFrame=false;$("btnEdit").hidden=true;render();const t=$("title");t.className="";t.replaceChildren(el("span",{className:"fname",textContent:i.name,title:i.path}),el("span",{className:"chip date",title:"Last modified",textContent:"🕒 "+fmtDate(i.mtime)}),el("span",{className:"chip",textContent:i.dir?"folder":fmt(i.size)}));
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
 else if(r.kind==="pdf"){c.className="full";c.replaceChildren(guardFrame(el("iframe",{src:raw})))}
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
 const mark=d=>{editing.dirty=d;status.textContent=d?"● Unsaved changes":"Saved";bClose.textContent=d?"Discard":"Close";bClose.dataset.confirm=""};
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
function closeEditor(silent){const path=editing&&editing.path;editing=null;$("btnRename").disabled=$("btnDelete").disabled=false;if(!silent)focusList();
 if(silent)return;refresh().then(()=>{const it=findRow(path);it?select(it.i):clearSel()})}
// keep expanded folders / selection pointing at the right place after a rename
function remap(oldP,newP){const fix=p=>p===oldP?newP:p.startsWith(oldP+"/")?newP+p.slice(oldP.length):p;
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
 updateBadge();if(r.uri){lastDel={uri:r.uri,path,at:Date.now()};actionToast("Moved \""+baseName(path)+"\" to Trash","Undo  (Ctrl+Z)",()=>undoDelete(),UNDO_MS)}
 else toast("Deleted \""+baseName(path)+"\"");
 open.delete(path);focusList();await refresh();const nv=rows();const next=nv[Math.min(idx,nv.length-1)];next?select(next.i):clearSel()};
$("filter").oninput=render;
// ----- Undo delete -----
const UNDO_MS=10000;let lastDel=null;  // {uri,path,at}: Undo / Ctrl+Z only work for 10 s after a delete
function actionToast(msg,label,fn,ms=8000){const a=$("atoast");a.firstChild.textContent=msg;const b=a.lastChild;b.textContent=label;
 b.onclick=()=>{a.hidden=true;fn()};a.hidden=false;clearTimeout(a._h);a._h=setTimeout(()=>a.hidden=true,ms)}
async function restoreUri(uri){const r=await post("/api/restore",{uri});if(r.error){toast(r.error);return null}
 if(lastDel&&lastDel.uri===uri)lastDel=null;updateBadge();return r.path}
async function showPath(p){await load(parentOf(p));const it=findRow(p);if(it)select(it.i);focusList()}
async function undoDelete(){const u=lastDel;
 if(!u||Date.now()-u.at>UNDO_MS){lastDel=null;return toast("Undo is only available for 10 seconds — use 🗑 next to the filter to restore older deletions")}
 const p=await restoreUri(u.uri);if(!p)return;$("atoast").hidden=true;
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
   el("span",{className:"df",textContent:"from "+pretty(parentOf(x.orig)||"/")}),el("span",{className:"dt",textContent:"🕒 Deleted "+fullDate(x.deleted)})]))});
 const P=$("delpanel"),b=$("btnDeleted").getBoundingClientRect();P.style.left=Math.max(10,b.left)+"px";P.style.top=(b.bottom+6)+"px";P.hidden=false;
 const btns=[...L.querySelectorAll("button")];(btns[Math.min(focusIdx||0,btns.length-1)]||$("delClose")).focus();
 $("btnDeleted").querySelector(".badge").textContent=r.items.filter(x=>x.status==="trash").length||""}
function closeDeleted(){if($("delpanel").hidden)return;$("delpanel").hidden=true;focusList()}
async function restoreFromPanel(x){const idx=[...$("dellist").querySelectorAll("button")].findIndex(b=>b.title==="Restore to "+x.orig);
 const p=await restoreUri(x.uri);if(!p)return;
 actionToast("Restored \""+x.name+"\" to "+pretty(parentOf(p)||"/"),"Show it",()=>{closeDeleted();showPath(p)});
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
$("hidden").onchange=render;
$("path").onkeydown=e=>{if(e.key==="Enter"){const v=$("path").value.trim();load(v.startsWith("~")?HOME+v.slice(1):v).then(()=>$("path").blur())}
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
 if(e.key==="ArrowUp"){e.preventDefault();if(k===0&&cwd!=="/")selectUp();else{const n=k<0?v[v.length-1]:v[k-1];if(n)select(n.i)}}}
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
</script></body></html>"""

if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", 0))), H)
    url = f"http://127.0.0.1:{srv.server_address[1]}/?t={TOKEN}"
    print(f"Browsing {START}\nOpen: {url}\nCtrl+C to stop.", flush=True)
    if not os.environ.get("NO_BROWSER"):
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
