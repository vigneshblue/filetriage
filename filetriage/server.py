"""FileTriage server: file list on the left, preview on the right; rename, edit, delete with undo.

Runs on 127.0.0.1 only. API calls need a random per-run token.
Deleted files go to the system Trash so they can be restored.
"""
import json, mimetypes, os, secrets, shutil, subprocess, sys, threading, time, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HOME = os.path.expanduser("~")
START = HOME  # folder shown first; set by main()
UI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
UI_FILES = {"/ui/app.js": "application/javascript; charset=utf-8", "/ui/app.css": "text/css; charset=utf-8"}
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
STATE_DIR = os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local", "state")
LOG_FILE = os.path.join(STATE_DIR, "filetriage", "deleted.json")
OLD_LOG_FILE = os.path.join(STATE_DIR, "desktop-browser", "deleted.json")  # before the rename to FileTriage
LOG_LOCK = threading.Lock()


def log_read():
    if not os.path.exists(LOG_FILE) and os.path.exists(OLD_LOG_FILE):  # one-time move from the old name
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        shutil.copy2(OLD_LOG_FILE, LOG_FILE)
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
            with open(os.path.join(UI_DIR, "index.html"), encoding="utf-8") as f:
                page = f.read()
            for k, v in {"__TOKEN__": TOKEN, "__START__": json.dumps(START), "__HOME__": json.dumps(HOME),
                         "__SEP__": json.dumps(os.sep), "__WIN__": json.dumps(os.name == "nt")}.items():
                page = page.replace(k, v)
            return self.send(200, page, "text/html; charset=utf-8")
        if u.path in UI_FILES:  # the app's own script and styles (no secrets in them)
            with open(os.path.join(UI_DIR, u.path[4:]), "rb") as f:
                return self.send(200, f.read(), UI_FILES[u.path])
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


def main(argv=None):
    global START
    argv = sys.argv[1:] if argv is None else argv
    default = os.path.join(HOME, "Desktop")
    START = os.path.realpath(os.path.expanduser(argv[0] if argv else (default if os.path.isdir(default) else HOME)))
    srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", 0))), H)
    url = f"http://127.0.0.1:{srv.server_address[1]}/?t={TOKEN}"
    print(f"FileTriage: browsing {START}\nOpen: {url}\nCtrl+C to stop.", flush=True)
    if not os.environ.get("NO_BROWSER"):
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
