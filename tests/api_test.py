"""Server/API regression tests for FileTriage.
Usage: api_test.py PROJECT_ROOT FIXTURE STATE_DIR PORT   (normally run via tests/run.sh)"""
import json, os, re, subprocess, sys, time, urllib.request, urllib.error
from urllib.parse import urlencode

try: sys.stdout.reconfigure(encoding="utf-8")  # check names contain emoji; Windows consoles default to cp1252
except Exception: pass
ROOT, FX, STATE, PORT = sys.argv[1:5]
os.environ["FILETRIAGE_STATE_DIR"] = STATE  # the server module imported below must use the test state, never yours
sys.path.insert(0, ROOT)
results = []
WIN = os.name == "nt"
HAS_LINK = os.path.islink(os.path.join(FX, "link.txt"))  # Windows may not allow symlinks


same = lambda a, b: os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))  # Windows temp dirs have short/long spellings


def check(name, cond, detail=""):
    results.append((bool(cond), name, detail))


env = dict(os.environ, PORT=PORT, NO_BROWSER="1", FILETRIAGE_STATE_DIR=STATE)
srv = subprocess.Popen([sys.executable, "-m", "filetriage", FX], cwd=ROOT, env=env, stdout=subprocess.PIPE, text=True)
url = ""
while "Open:" not in url:
    url = srv.stdout.readline()
T = re.search(r"t=(\S+)", url).group(1)
B = f"http://127.0.0.1:{PORT}"


def get(path, raw=False, headers=None, **q):
    req = urllib.request.Request(f"{B}{path}?{urlencode({'t': T, **q})}", headers=headers or {})
    try:
        with urllib.request.urlopen(req) as r:
            body = r.read()
            return r.status, dict(r.headers), (body if raw else json.loads(body))
    except urllib.error.HTTPError as e:
        b = e.read()
        return e.code, dict(e.headers), (b if raw else json.loads(b or b"{}"))


def post(path, body, token=True):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"X-Token": T if token else "nope", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


try:
    # ---------- security ----------
    req = urllib.request.Request(B + "/")
    try:
        urllib.request.urlopen(req); code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    check("page without token is refused (403)", code == 403)
    try:
        urllib.request.urlopen(f"{B}/api/list?t=wrong&p={FX}"); code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    check("API with wrong token is refused (403)", code == 403)
    check("POST with wrong token is refused (403)", post("/api/delete", {"p": FX + "/note.txt"}, token=False)[0] == 403)
    check("server listens on 127.0.0.1 only", "127.0.0.1" in url)
    code, _, page = get("/", raw=True)
    check("page loads with token", code == 200 and b"__TOKEN__" not in page and b"__HOME__" not in page)
    check("theme: dark by default", b'data-theme="dark"' in page)
    check("theme: switching to light is saved", post("/api/settings", {"theme": "light"})[1].get("theme") == "light"
          and b'data-theme="light"' in get("/", raw=True)[2] and os.path.exists(os.path.join(STATE, "settings.json")))
    check("theme: invalid values ignored", post("/api/settings", {"theme": "pink"})[1].get("theme") == "light")
    post("/api/settings", {"theme": "dark"})

    # ---------- listing ----------
    code, _, r = get("/api/list", p=FX)
    names = [i["name"] for i in r["items"]]
    check("list: folders first, then files A-Z", names[:2] == ["Alpha", "Beta"] and names.index("big.txt") < names.index("note.txt"), names[:5])
    check("list: includes hidden files, flagged hidden (page hides them)",
          next(i for i in r["items"] if i["name"] == ".hidden.txt")["hidden"] and not next(i for i in r["items"] if i["name"] == "note.txt")["hidden"])
    check("list: ~ is expanded", get("/api/list", p="~")[2].get("path") == os.path.expanduser("~"))
    check("list: relative path refused", "error" in get("/api/list", p="Desktop")[2])
    check("list: a file is not a folder", "Not a folder" in get("/api/list", p=FX + "/note.txt")[2].get("error", ""))
    root = os.path.abspath(os.sep)  # "/" or "C:\\"
    check("list: filesystem root works", get("/api/list", p=root)[2].get("path") == root)

    # ---------- previews ----------
    kinds = {f: get("/api/preview", p=f"{FX}/{f}")[2].get("kind") for f in
             ["note.txt", "page.html", "pic.png", "pic.svg", "doc.pdf", "sound.wav", "bin.dat", "big.txt", "run.sh"] + (["link.txt"] if HAS_LINK else [])}
    expect = {"note.txt": "text", "page.html": "html", "pic.png": "image", "pic.svg": "image", "doc.pdf": "pdf",
              "sound.wav": "audio", "bin.dat": "binary", "big.txt": "text", "run.sh": "text", **({"link.txt": "text"} if HAS_LINK else {})}
    for f, k in expect.items():
        check(f"preview kind: {f} -> {k}", kinds[f] == k, kinds[f])
    big = get("/api/preview", p=f"{FX}/big.txt")[2]
    check("preview: big text is truncated at 2 MB", big["truncated"] and len(big["text"]) == 2 * 1024 * 1024)
    check("preview: text includes mtime (for safe saving)", "mtime" in get("/api/preview", p=f"{FX}/note.txt")[2])

    # ---------- raw / streaming ----------
    code, h, body = get("/api/raw", raw=True, p=f"{FX}/pic.png")
    check("raw: image served with type", code == 200 and h["Content-Type"] == "image/png" and body[:4] == b"\x89PNG")
    code, h, _ = get("/api/raw", raw=True, p=f"{FX}/pic.svg")
    check("raw: SVG gets script-blocking CSP", "sandbox" in h.get("Content-Security-Policy", ""))
    code, h, _ = get("/api/raw", raw=True, p=f"{FX}/doc.pdf")
    check("raw: PDF served as application/pdf", h["Content-Type"] == "application/pdf")
    code, h, body = get("/api/raw", raw=True, headers={"Range": "bytes=100-199"}, p=f"{FX}/sound.wav")
    check("raw: range request -> 206 partial", code == 206 and len(body) == 100 and h["Content-Range"] == "bytes 100-199/16044")
    check("raw: text files not served raw", get("/api/raw", raw=True, p=f"{FX}/note.txt")[0] == 400)

    # ---------- save ----------
    m = get("/api/preview", p=f"{FX}/crlf.txt")[2]["mtime"]
    check("save: ok", post("/api/save", {"p": f"{FX}/crlf.txt", "text": "a\nb\nc\n", "mtime": m})[1].get("ok"))
    check("save: Windows line endings kept", open(f"{FX}/crlf.txt", "rb").read() == b"a\r\nb\r\nc\r\n")
    check("save: refused if file changed since opened", "changed" in post("/api/save", {"p": f"{FX}/crlf.txt", "text": "x", "mtime": m})[1].get("error", ""))
    m = get("/api/preview", p=f"{FX}/run.sh")[2]["mtime"]
    post("/api/save", {"p": f"{FX}/run.sh", "text": "#!/bin/sh\necho bye\n", "mtime": m})
    if not WIN:
        check("save: permissions kept (script stays executable)", oct(os.stat(f"{FX}/run.sh").st_mode & 0o777) == "0o755")
    check("save: binary files refused", "Only text" in post("/api/save", {"p": f"{FX}/bin.dat", "text": "x", "mtime": "0"})[1].get("error", ""))
    check("save: no temp files left behind", not [f for f in os.listdir(FX) if f.endswith(".tmp")])

    # ---------- rename ----------
    check("rename: ok", post("/api/rename", {"p": f"{FX}/Beta/b1.txt", "name": "b2.txt"})[1].get("ok") and os.path.exists(f"{FX}/Beta/b2.txt"))
    check("rename: refuses to overwrite", "exists" in post("/api/rename", {"p": f"{FX}/note.txt", "name": "page.html"})[1].get("error", ""))
    check("rename: refuses names with /", "Invalid" in post("/api/rename", {"p": f"{FX}/note.txt", "name": "a/b"})[1].get("error", ""))
    from filetriage import server as mod
    s0, _ = mod.start(None); check("opens in the home folder by default", mod.START == os.path.realpath(mod.HOME)); s0.shutdown()
    check("protect: /, /usr, home refused; files inside home allowed",
          all(mod.protected(p) for p in ["/", "/usr", "/home", mod.HOME]) and not mod.protected(mod.HOME + "/Desktop/x"))

    # ---------- move, undo move, new folder ----------
    def mk(rel, text="x"):
        full = os.path.join(FX, *rel.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        open(full, "w").write(text)
        return full
    J = lambda *a: os.path.join(FX, *a)
    m1, m2 = mk("mv/one.txt", "one"), mk("mv/two.txt", "two")
    mk("mv/sub/inner.txt"); os.makedirs(J("dest"))
    code, r = post("/api/mkdir", {"p": FX, "name": "dest2"})
    check("mkdir: creates a folder", r.get("ok") and os.path.isdir(J("dest2")) and same(r["path"], J("dest2")))
    check("mkdir: refuses existing name", "exists" in post("/api/mkdir", {"p": FX, "name": "dest2"})[1].get("error", ""))
    check("mkdir: refuses invalid name", "Invalid" in post("/api/mkdir", {"p": FX, "name": "a/b"})[1].get("error", ""))
    code, r = post("/api/move", {"paths": [m1, m2, J("mv", "sub")], "dest": J("dest")})
    check("move: files and a folder moved", r.get("ok") and len(r["moved"]) == 3 and os.path.exists(J("dest", "one.txt"))
          and os.path.exists(J("dest", "sub", "inner.txt")) and not os.path.exists(m1), r)
    check("move: destination remembered as recent", get("/api/list", p=FX) and same(mod.settings_read()["recent"][0], J("dest")))
    moves = r["moved"]
    code, r = post("/api/unmove", {"moves": moves})
    check("undo move: everything back in place", r.get("ok") and len(r["restored"]) == 3 and open(m1).read() == "one"
          and os.path.isdir(J("mv", "sub")) and not os.listdir(J("dest")), r)
    mk("dest/one.txt", "other one")
    code, r = post("/api/move", {"paths": [m1, m2], "dest": J("dest")})
    check("move: name clash is reported and nothing moves", r.get("conflicts") == ["one.txt"] and os.path.exists(m1) and os.path.exists(m2), r)
    code, r = post("/api/move", {"paths": [m1, m2], "dest": J("dest"), "conflict": "skip"})
    check("move: 'skip' leaves the clashing item, moves the rest", r["skipped"] == ["one.txt"] and os.path.exists(m1)
          and open(J("dest", "one.txt")).read() == "other one" and os.path.exists(J("dest", "two.txt")), r)
    code, r = post("/api/move", {"paths": [m1], "dest": J("dest"), "conflict": "keep"})
    check("move: 'keep both' adds (2) and never overwrites", os.path.exists(J("dest", "one (2).txt")) and open(J("dest", "one (2).txt")).read() == "one"
          and open(J("dest", "one.txt")).read() == "other one", r)
    post("/api/unmove", {"moves": r["moved"]})
    check("undo 'keep both': original name restored", open(m1).read() == "one" and not os.path.exists(J("dest", "one (2).txt")))
    check("move: folder into itself refused", "into itself" in post("/api/move", {"paths": [J("mv")], "dest": J("mv", "sub")})[1].get("error", ""))
    check("move: into the folder it's already in does nothing", post("/api/move", {"paths": [m1], "dest": J("mv")})[1].get("already") == ["one.txt"] and os.path.exists(m1))
    check("move: protected folders refused", "Refusing" in post("/api/move", {"paths": [mod.HOME], "dest": FX})[1].get("error", ""))
    check("move: destination must be a folder", "Not a folder" in post("/api/move", {"paths": [m1], "dest": J("note.txt")})[1].get("error", ""))
    check("move: missing item reported", "no longer exists" in post("/api/move", {"paths": [J("nope.txt")], "dest": J("dest")})[1].get("error", ""))
    mk("mv/one.txt", "one")
    code, r = post("/api/unmove", {"moves": [{"from": m1, "to": J("dest", "two.txt")}]})
    check("undo move: never overwrites", r["errors"] and open(m1).read() == "one" and os.path.exists(J("dest", "two.txt")), r)
    # another drive: os.rename fails with EXDEV, so it copies and then removes the original
    import errno as _errno
    real_rename = mod.os.rename
    def fake_rename(a, b):
        raise OSError(_errno.EXDEV, "Invalid cross-device link")
    mod.os.rename = fake_rename
    try:
        mk("xdev/f.txt", "f"); mk("xdev/d/g.txt", "g")
        mod.move_one(J("xdev", "f.txt"), J("dest", "f.txt")); mod.move_one(J("xdev", "d"), J("dest", "d"))
        check("move to another drive: copied, then original removed", open(J("dest", "f.txt")).read() == "f" and open(J("dest", "d", "g.txt")).read() == "g"
              and not os.path.exists(J("xdev", "f.txt")) and not os.path.exists(J("xdev", "d")))
    finally:
        mod.os.rename = real_rename

    # ---------- folder size / summary ----------
    mk("st/a.txt", "a" * 1000); mk("st/deep/b.txt", "b" * 5000); mk("st/.h.txt", "h" * 10)
    os.utime(J("st", "a.txt"), (1000000000, 1000000000))
    code, _, r = get("/api/dirstats", p=J("st"))
    check("dirstats: total size includes hidden and nested files", r.get("size") == 6010 and r["files"] == 3 and r["folders"] == 1, r)
    check("dirstats: largest files first", [os.path.basename(f["path"]) for f in r["largest"]] == ["b.txt", "a.txt", ".h.txt"])
    check("dirstats: oldest and newest file", os.path.basename(r["oldest"]["path"]) == "a.txt" and r["newest"]["mtime"] > 1000000000)
    check("dirstats: empty folder", get("/api/dirstats", p=J("dest2"))[2].get("files") == 0)
    check("dirstats: a file is refused", "Not a folder" in get("/api/dirstats", p=J("note.txt"))[2].get("error", ""))
    if HAS_LINK:
        os.symlink(J("st"), J("st", "loop"))
        check("dirstats: links are not followed (no loops)", get("/api/dirstats", p=J("st"))[2].get("files") == 4)
    # a newer request in the same slot cancels the running one
    mod.STATS_GEN["t"] = 0
    for i in range(1200):
        open(J("st", f"n{i}.txt"), "w").close()
    orig_scandir = mod.os.scandir
    def scandir_bumping(d):  # simulate a newer request arriving mid-walk
        mod.STATS_GEN["t"] += 1
        return orig_scandir(d)
    mod.os.scandir = scandir_bumping
    try:
        check("dirstats: cancelled by a newer request", mod.dir_stats(J("st"), "t").get("cancelled"))
    finally:
        mod.os.scandir = orig_scandir

    # ---------- settings: recent Move folders, 🗑 list last seen ----------
    check("settings: when the 🗑 list was last seen is saved", post("/api/settings", {"seen": "2026-12-14T10:00:00"})[1].get("seen") == "2026-12-14T10:00:00")
    check("settings: sort is not saved (no sorting by default)", "sort" not in post("/api/settings", {"sort": "date"})[1])
    page = get("/", raw=True)[2].decode()
    check("page gets saved settings (recent folders, seen)", '"seen": "2026-12-14T10:00:00"' in page and json.dumps(mod.settings_read()["recent"][0]) in page)
    post("/api/settings", {"seen": ""})

    # ---------- delete / log / restore ----------
    if HAS_LINK:
        code, r = post("/api/delete", {"p": f"{FX}/link.txt"})
        check("delete symlink: only the link goes, target stays", r.get("ok") and not os.path.lexists(f"{FX}/link.txt") and os.path.exists(f"{FX}/note.txt"))
    code, r = post("/api/delete", {"p": f"{FX}/fb-test-del1.txt"})
    check("delete: moved to Trash with an id for Undo", r.get("how") == "trash" and len(r.get("id", "")) == 32)
    log = get("/api/deleted")[2]["items"]
    check("log: newest deletion listed first with date/time", log[0]["name"] == "fb-test-del1.txt" and re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", log[0]["deleted"]))
    check("log: status 'trash' while restorable", log[0]["status"] == "trash")
    del_id = r["id"]
    open(f"{FX}/fb-test-del1.txt", "w").write("new file, same name")
    check("restore: refuses when the name is taken again", "already exists" in post("/api/restore", {"id": del_id})[1].get("error", ""))
    os.remove(f"{FX}/fb-test-del1.txt")
    code, r = post("/api/restore", {"id": del_id})
    check("restore: ok, back in place", r.get("ok") and open(f"{FX}/fb-test-del1.txt").read() == "delete me 1\n")
    log = get("/api/deleted")[2]["items"]
    check("log: marked restored with time", log[0]["status"] == "restored" and log[0].get("restored"))
    check("restore: refuses unknown ids", "Unknown" in post("/api/restore", {"id": "nope"})[1].get("error", ""))
    check("restore: refuses restoring twice", "Already" in post("/api/restore", {"id": del_id})[1].get("error", ""))
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:  # old "desktop-browser" log is carried over once
        old = os.path.join(tmp, "desktop-browser", "deleted.json"); os.makedirs(os.path.dirname(old))
        json.dump([{"name": "kept-from-before.txt"}], open(old, "w"))
        saved = (mod.LOG_FILE, mod.OLD_LOG_FILE)
        mod.LOG_FILE, mod.OLD_LOG_FILE = os.path.join(tmp, "filetriage", "deleted.json"), old
        try:
            check("old deleted-items history carried over after rename", mod.log_read()[0]["name"] == "kept-from-before.txt" and os.path.exists(mod.LOG_FILE))
        finally:
            mod.LOG_FILE, mod.OLD_LOG_FILE = saved
    check("log file written to state dir", os.path.exists(os.path.join(STATE, "deleted.json")))

    # ---------- names, protection, trash format (pure functions / this OS's trash) ----------
    check("valid names", all(mod.valid_name(n) for n in ["a.txt", "My File (2).pdf", ".env"]) and
          not any(mod.valid_name(n) for n in ["", ".", "..", "a/b"]))
    if WIN:
        check("Windows: names Windows can't use are refused", not any(mod.valid_name(n) for n in ["a:b", "a?", "CON", "nul.txt", "x.", "a\\b"]))
    if sys.platform.startswith("linux"):
        from filetriage import trash as tb
        open(f"{FX}/fb-test-fmt.txt", "w").write("x")
        rec = tb.move_to_trash(f"{FX}/fb-test-fmt.txt")
        info = open(rec["info"]).read()
        check("Linux Trash: standard .trashinfo written (visible to the Files app)",
              info.startswith("[Trash Info]\nPath=") and "DeletionDate=" in info and FX.replace(" ", "%20") in info and tb.in_trash(rec))
        rec2 = tb.move_to_trash(open(f"{FX}/fb-test-fmt.txt", "w").close() or f"{FX}/fb-test-fmt.txt")
        check("Linux Trash: same name twice gets a unique slot", rec2["file"] != rec["file"] and tb.in_trash(rec) and tb.in_trash(rec2))
        try:
            import subprocess as sp
            g = sp.run(["gio", "list", "-a", "trash::orig-path", "trash:///"], capture_output=True, text=True)
            if g.returncode == 0 and g.stdout.strip():  # needs a desktop session (gvfs); CI machines have none
                check("Linux Trash: system Trash (gio) sees our items", f"{FX}/fb-test-fmt.txt" in g.stdout)
        except FileNotFoundError:
            pass
        tb.restore(rec2, f"{FX}/fb-test-fmt.txt")
        check("Linux Trash: restore puts it back and removes the .trashinfo", os.path.exists(f"{FX}/fb-test-fmt.txt") and not os.path.exists(rec2["info"]))
        try:
            tb.restore(rec, f"{FX}/fb-test-fmt.txt"); clash = False
        except tb.TrashError as e:
            clash = "already exists" in str(e)
        check("Linux Trash: restore refuses to overwrite", clash)
        os.remove(rec["file"]); os.remove(rec["info"]); os.remove(f"{FX}/fb-test-fmt.txt")
        old = tb.record_from_gio_uri("trash:///my%20file.txt")
        check("old gio entries map to the home Trash", old["file"].endswith("/Trash/files/my file.txt") and old["info"].endswith("/Trash/info/my file.txt.trashinfo"))
finally:
    srv.terminate()

ok = sum(r[0] for r in results)
for passed, name, detail in results:
    print(("  PASS " if passed else "  FAIL ") + name + ("" if passed or not detail else f"   -> {detail}"))
print(f"API ({sys.platform}): {ok}/{len(results)} passed")
sys.exit(0 if ok == len(results) else 1)
