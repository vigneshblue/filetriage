"""FileTriage server: file list on the left, preview on the right; rename, edit, move and delete with undo.

Runs on 127.0.0.1 only. API calls need a random per-run token.
Deleted files go to the system Trash so they can be restored.
"""
import errno, hashlib, heapq, json, mimetypes, os, secrets, shutil, stat, string, sys, threading, time, uuid, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

from filetriage import trash as trashbin

HOME = os.path.expanduser("~")
START = HOME  # folder shown first; set by start()
UI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui")
UI_TYPES = {".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}
TOKEN = secrets.token_urlsafe(24)
MAX_TEXT = 2 * 1024 * 1024  # 2 MB preview limit
for _ext, _type in {".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm", ".mkv": "video/x-matroska",
                    ".mov": "video/quicktime", ".ogv": "video/ogg", ".avi": "video/x-msvideo", ".3gp": "video/3gpp",
                    ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav",
                    ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg", ".flac": "audio/flac",
                    ".weba": "audio/webm", ".svg": "image/svg+xml", ".webp": "image/webp", ".pdf": "application/pdf"}.items():
    mimetypes.add_type(_type, _ext)


WIN = os.name == "nt"
DRIVES = "::drives"  # Windows only: the "This PC" view listing all drives


def safe(path):
    """Absolute, normalised path. Symlinks are NOT resolved, so deleting/renaming a
    link affects the link itself, never its target."""
    path = os.path.expanduser((path or "").strip())
    if path == DRIVES and WIN:
        return DRIVES
    if WIN and len(path) == 2 and path[1] == ":":
        path += "\\"
    if not os.path.isabs(path) or (WIN and not os.path.splitdrive(path)[0]):
        raise ValueError("Please give a full path, e.g. " + ("C:\\Users\\you\\Documents" if WIN else "/home/you/Documents") + " or ~/Documents")
    return os.path.normpath(path)


def protected(p):
    """Never rename/delete a drive or filesystem root, a top-level system folder
    (/usr, /home, C:\\Windows, C:\\Users, /Applications ...) or the home folder itself."""
    if p == DRIVES:
        return True
    parent = os.path.dirname(p)
    return p == parent or os.path.dirname(parent) == parent or os.path.normcase(p) == os.path.normcase(HOME)


BAD_NAME_CHARS = set('<>:"/\\|?*') if WIN else {"/"}
WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def valid_name(n):
    if not n or n in (".", "..") or any(c in BAD_NAME_CHARS for c in n) or "\0" in n:
        return False
    if WIN and (n[-1] in ". " or n.split(".")[0].upper() in WIN_RESERVED):
        return False
    return True


def is_hidden(path, name, st):
    if name.startswith("."):
        return True
    if WIN:
        return bool(getattr(st, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_HIDDEN)
    return bool(getattr(st, "st_flags", 0) & getattr(stat, "UF_HIDDEN", 0))  # macOS "hidden" flag


def list_drives():
    out = []
    for letter in string.ascii_uppercase:
        root = letter + ":\\"
        if os.path.exists(root):
            out.append({"name": root, "dir": True, "size": 0, "mtime": 0, "hidden": False})
    return out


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


# ----- log of items deleted from this app (survives restarts) -----
def _state_dir():
    if os.environ.get("FILETRIAGE_STATE_DIR"):  # override (used by the tests)
        return os.environ["FILETRIAGE_STATE_DIR"]
    if WIN:
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(HOME, "AppData", "Local"), "FileTriage")
    if sys.platform == "darwin":
        return os.path.join(HOME, "Library", "Application Support", "FileTriage")
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local", "state"), "filetriage")


LOG_FILE = os.path.join(_state_dir(), "deleted.json")
SETTINGS_FILE = os.path.join(_state_dir(), "settings.json")
DEFAULT_SETTINGS = {"theme": "dark", "sort": "name", "desc": False, "recent": []}
SORT_KEYS = ("name", "date", "size")


def settings_read():
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            return DEFAULT_SETTINGS | {k: v for k, v in json.load(f).items() if k in DEFAULT_SETTINGS}
    except (OSError, ValueError, AttributeError):
        return dict(DEFAULT_SETTINGS)


SETTINGS_LOCK = threading.Lock()


def settings_write(changes):
    with SETTINGS_LOCK:
        s = settings_read()
        if changes.get("theme") in ("dark", "light"):
            s["theme"] = changes["theme"]
        if changes.get("sort") in SORT_KEYS:
            s["sort"] = changes["sort"]
        if isinstance(changes.get("desc"), bool):
            s["desc"] = changes["desc"]
        if isinstance(changes.get("recent"), list):  # only set by remember_dest()
            s["recent"] = [r for r in changes["recent"] if isinstance(r, str)][:8]
        os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
        tmp = SETTINGS_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(s, f)
        os.replace(tmp, SETTINGS_FILE)
        return s


def settings_for_page():
    s = settings_read()
    s["recent"] = [r for r in s["recent"] if isinstance(r, str) and os.path.isdir(r)]  # folders that still exist
    return s


def remember_dest(dest):
    """Most recent Move destinations first (up to 8)."""
    recent = settings_read()["recent"]
    settings_write({"recent": [dest] + [r for r in recent if os.path.normcase(r) != os.path.normcase(dest)]})


OLD_LOG_FILE = os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(HOME, ".local", "state"),
                            "desktop-browser", "deleted.json")  # Linux, before the rename to FileTriage
LOG_LOCK = threading.Lock()


def log_read():
    if not os.path.exists(LOG_FILE) and os.path.exists(OLD_LOG_FILE):  # one-time move from the old name
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        shutil.copy2(OLD_LOG_FILE, LOG_FILE)
    try:
        with open(LOG_FILE, encoding="utf-8") as f:
            entries = json.load(f)
    except (OSError, ValueError):
        return []
    for e in entries:  # entries written by older versions (which used `gio trash`)
        if "id" not in e:  # stable id derived from the entry itself
            e["id"] = hashlib.sha1(json.dumps([e.get("orig"), e.get("deleted"), e.get("uri")]).encode()).hexdigest()[:32]
        if "trash" not in e and str(e.get("uri") or "").startswith("trash:///"):
            e["trash"] = trashbin.record_from_gio_uri(e["uri"])
    return entries


def log_write(entries):
    os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
    tmp = LOG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(entries[:500], f, indent=1)
    os.replace(tmp, LOG_FILE)


def log_add(entry):
    with LOG_LOCK:
        entries = log_read()
        entries.insert(0, entry)
        log_write(entries)


def log_find(entry_id):
    return next((e for e in log_read() if e["id"] == entry_id), None)


def log_mark_restored(entry_id):
    with LOG_LOCK:
        entries = log_read()
        for e in entries:
            if e["id"] == entry_id:
                e["restored"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        log_write(entries)


def log_list():
    """Logged deletions, newest first, each with a status: trash / restored / gone."""
    out = []
    for e in log_read():
        status = "restored" if e.get("restored") else "trash" if trashbin.in_trash(e.get("trash")) else "gone"
        out.append({k: v for k, v in e.items() if k not in ("trash", "uri")} | {"status": status})
    return out


def delete(p):
    """Move to the system Trash and log it. Raises (and deletes nothing) if that isn't possible."""
    is_dir, size = os.path.isdir(p) and not os.path.islink(p), os.lstat(p).st_size
    record = trashbin.move_to_trash(p)
    entry = {"id": uuid.uuid4().hex, "orig": p, "name": os.path.basename(p), "dir": is_dir, "size": size,
             "deleted": time.strftime("%Y-%m-%dT%H:%M:%S"), "trash": record}
    log_add(entry)
    return entry["id"]


def restore(entry_id):
    e = log_find(entry_id)
    if not e:
        raise ValueError("Unknown item")
    if e.get("restored"):
        raise ValueError("Already restored")
    trashbin.restore(e.get("trash"), e["orig"])
    log_mark_restored(entry_id)
    return e["orig"]


# ----- move (with undo), new folder -----
def _same(a, b):
    return os.path.normcase(a) == os.path.normcase(b)


def _inside(p, folder):
    return os.path.normcase(p).startswith(os.path.join(os.path.normcase(folder), ""))


def unique_target(folder, name, is_dir):
    """'name (2).ext', 'name (3).ext', ... : the first one that doesn't exist yet."""
    stem, ext = (name, "") if is_dir else os.path.splitext(name)
    if not stem:  # ".env" -> ".env (2)"
        stem, ext = name, ""
    n = 2
    while os.path.lexists(os.path.join(folder, f"{stem} ({n}){ext}")):
        n += 1
    return os.path.join(folder, f"{stem} ({n}){ext}")


def _remove(p):
    if os.path.isdir(p) and not os.path.islink(p):
        shutil.rmtree(p)
    else:
        os.remove(p)


def move_one(src, target):
    """Move src to target (which must not exist). Same drive: an instant rename.
    Another drive: copy everything, and only remove the original once the copy is complete."""
    if os.path.lexists(target):
        raise FileExistsError(f"'{os.path.basename(target)}' already exists there")
    try:
        os.rename(src, target)
        return
    except OSError as e:
        if e.errno != errno.EXDEV and getattr(e, "winerror", None) != 17:  # 17: "different disk drive"
            raise
    try:
        if os.path.isdir(src) and not os.path.islink(src):
            shutil.copytree(src, target, symlinks=True)
        else:
            shutil.copy2(src, target, follow_symlinks=False)
    except BaseException:
        if os.path.lexists(target):
            _remove(target)  # never leave half a copy behind
        raise
    _remove(src)


def move_items(paths, dest, conflict="ask"):
    """Move paths into the folder dest. conflict: 'ask' (report name clashes, move nothing),
    'skip' (leave clashing items where they are) or 'keep' (keep both: the moved one gets ' (2)')."""
    dest = safe(dest)
    if dest == DRIVES or not os.path.isdir(dest):
        raise NotADirectoryError(f"Not a folder: {dest}")
    srcs = [safe(p) for p in paths]
    if not srcs:
        raise ValueError("Nothing to move")
    for s in srcs:
        if protected(s):
            raise PermissionError(f"Refusing to move {s}")
        if not os.path.lexists(s):
            raise FileNotFoundError(f"'{os.path.basename(s)}' no longer exists")
        if os.path.isdir(s) and not os.path.islink(s) and (_same(s, dest) or _inside(dest, s)):
            raise ValueError(f"Can't move the folder '{os.path.basename(s)}' into itself")
    todo = [s for s in srcs if not _same(os.path.dirname(s), dest)]
    already = [os.path.basename(s) for s in srcs if s not in todo]
    clashes = [os.path.basename(s) for s in todo if os.path.lexists(os.path.join(dest, os.path.basename(s)))]
    if clashes and conflict not in ("skip", "keep"):
        return {"conflicts": clashes, "already": already}
    moved, skipped, errors = [], [], []
    for s in todo:
        name = os.path.basename(s)
        target = os.path.join(dest, name)
        if os.path.lexists(target):
            if conflict == "skip":
                skipped.append(name)
                continue
            target = unique_target(dest, name, os.path.isdir(s) and not os.path.islink(s))
        try:
            move_one(s, target)
            moved.append({"from": s, "to": target})
        except Exception as e:
            errors.append(f"{name}: {e}")
    if moved:
        remember_dest(dest)
    return {"ok": True, "dest": dest, "moved": moved, "skipped": skipped, "already": already, "errors": errors}


def unmove(moves):
    """Undo a Move: put each item back where it came from (never overwriting anything)."""
    back, errors = [], []
    for m in moves:
        src, orig = safe(m["to"]), safe(m["from"])
        name = os.path.basename(orig)
        try:
            if protected(src):
                raise PermissionError("protected")
            if not os.path.lexists(src):
                raise FileNotFoundError("it's no longer where it was moved to")
            if not os.path.isdir(os.path.dirname(orig)):
                raise FileNotFoundError("its original folder is gone")
            move_one(src, orig)
            back.append(orig)
        except Exception as e:
            errors.append(f"{name}: {e}")
    return {"ok": True, "restored": back, "errors": errors}


def make_folder(parent, name):
    parent = safe(parent)
    name = (name or "").strip()
    if not valid_name(name):
        raise ValueError("Invalid folder name" + (' (these characters aren\'t allowed: < > : " / \\ | ? *)' if WIN else ""))
    p = os.path.join(parent, name)
    if os.path.lexists(p):
        raise FileExistsError(f"'{name}' already exists")
    os.mkdir(p)
    return p


# ----- folder size and contents summary -----
STATS_GEN, STATS_LOCK = {}, threading.Lock()
STATS_TIME_LIMIT = 60  # seconds; after that the result is marked partial


def dir_stats(p, slot="sel"):
    """Total size, file/folder counts, newest/oldest file and the 10 largest files under folder p
    (hidden files included, links not followed). A newer request in the same slot cancels this one."""
    if p == DRIVES or not os.path.isdir(p):
        raise NotADirectoryError(f"Not a folder: {p}")
    slot = str(slot)[:20]
    with STATS_LOCK:
        gen = STATS_GEN[slot] = STATS_GEN.get(slot, 0) + 1
    size = files = folders = unreadable = n = 0
    newest = oldest = None
    largest = []  # min-heap of (size, path, mtime)
    stack, t0, partial = [p], time.monotonic(), False
    while stack:
        d = stack.pop()
        try:
            it = os.scandir(d)
        except OSError:
            unreadable += 1
            continue
        with it:
            for e in it:
                n += 1
                if n % 500 == 0:
                    if STATS_GEN.get(slot) != gen:
                        return {"cancelled": True}
                    if time.monotonic() - t0 > STATS_TIME_LIMIT:
                        partial = True
                        stack.clear()
                        break
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISDIR(st.st_mode):
                    folders += 1
                    if not (hasattr(e, "is_junction") and e.is_junction()):
                        stack.append(e.path)
                    continue
                files += 1
                size += st.st_size
                mt = st.st_mtime
                if newest is None or mt > newest[1]:
                    newest = (e.path, mt)
                if oldest is None or mt < oldest[1]:
                    oldest = (e.path, mt)
                item = (st.st_size, e.path, mt)
                if len(largest) < 10:
                    heapq.heappush(largest, item)
                elif item > largest[0]:
                    heapq.heapreplace(largest, item)
    as_file = lambda t: t and {"path": t[0], "mtime": t[1]}
    return {"path": p, "size": size, "files": files, "folders": folders, "unreadable": unreadable, "partial": partial,
            "newest": as_file(newest), "oldest": as_file(oldest),
            "largest": [{"path": f, "size": sz, "mtime": mt} for sz, f, mt in sorted(largest, reverse=True)]}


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
                         "__SEP__": json.dumps(os.sep), "__WIN__": json.dumps(os.name == "nt"),
                         "__THEME__": settings_read()["theme"], "__SETTINGS__": json.dumps(settings_for_page())}.items():
                page = page.replace(k, v)
            return self.send(200, page, "text/html; charset=utf-8")
        if u.path.startswith("/ui/"):  # the app's own scripts and styles (no secrets in them)
            f = os.path.realpath(os.path.join(UI_DIR, *u.path[4:].split("/")))
            ext = os.path.splitext(f)[1]
            if f.startswith(os.path.join(os.path.realpath(UI_DIR), "")) and ext in UI_TYPES and os.path.isfile(f):
                with open(f, "rb") as fh:
                    return self.send(200, fh.read(), UI_TYPES[ext])
            return self.send(404, {"error": "not found"})
        if not self.authed(q):
            return self.send(403, {"error": "bad token"})
        try:
            if u.path == "/api/deleted":
                return self.send(200, {"items": log_list()})
            rel = q.get("p", [""])[0]
            if u.path == "/api/dirstats":
                return self.send(200, dir_stats(safe(rel), q.get("slot", ["sel"])[0]))
            p = safe(rel)
            if u.path == "/api/list":
                if p == DRIVES:
                    return self.send(200, {"path": DRIVES, "items": list_drives()})
                if not os.path.isdir(p):
                    raise NotADirectoryError(f"Not a folder: {p}")
                items = []
                for name in os.listdir(p):
                    fp = os.path.join(p, name)
                    try:
                        st = os.stat(fp)
                    except OSError:
                        try:
                            st = os.lstat(fp)  # e.g. a broken link: still show it so it can be deleted
                        except OSError:
                            continue
                    items.append({"name": name, "dir": stat.S_ISDIR(st.st_mode), "size": st.st_size,
                                  "mtime": st.st_mtime, "hidden": is_hidden(fp, name, st)})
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
            if u.path == "/api/settings":
                return self.send(200, settings_write(body))
            if u.path == "/api/restore":
                return self.send(200, {"ok": True, "path": restore(body["id"])})
            if u.path == "/api/move":
                return self.send(200, move_items(body.get("paths") or [], body["dest"], body.get("conflict", "ask")))
            if u.path == "/api/unmove":
                return self.send(200, unmove(body.get("moves") or []))
            if u.path == "/api/mkdir":
                return self.send(200, {"ok": True, "path": make_folder(body["p"], body.get("name"))})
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
                return self.send(200, {"ok": True, "how": "trash", "id": delete(p)})
            if u.path == "/api/rename":
                new = body["name"].strip()
                if not valid_name(new):
                    raise ValueError("Invalid name" + (' (these characters aren\'t allowed: < > : " / \\ | ? *)' if WIN else ""))
                dest = os.path.join(os.path.dirname(p), new)
                if os.path.exists(dest):
                    raise FileExistsError(f"'{new}' already exists")
                os.rename(p, dest)
                return self.send(200, {"ok": True})
        except Exception as e:
            return self.send(400, {"error": str(e)})
        self.send(404, {"error": "not found"})


def start(folder=None):
    """Start the server on 127.0.0.1 in a background thread. Returns (server, url)."""
    global START
    START = os.path.realpath(os.path.expanduser(folder or HOME))
    srv = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("PORT", 0))), H)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/?t={TOKEN}"


def run_in_browser(folder=None, open_browser=True):
    """Browser mode: print the link (and open the default browser) and serve until Ctrl+C."""
    srv, url = start(folder)
    print(f"FileTriage: browsing {START}\nOpen: {url}\nCtrl+C to stop.", flush=True)
    if open_browser:
        webbrowser.open(url)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        srv.shutdown()
