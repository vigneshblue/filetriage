"""Server/API regression tests for FileTriage.
Usage: api_test.py PROJECT_ROOT FIXTURE STATE_DIR PORT   (normally run via tests/run.sh)"""
import json, os, re, subprocess, sys, time, urllib.request, urllib.error
from urllib.parse import urlencode

ROOT, FX, STATE, PORT = sys.argv[1:5]
sys.path.insert(0, ROOT)
results = []


def check(name, cond, detail=""):
    results.append((bool(cond), name, detail))


env = dict(os.environ, PORT=PORT, NO_BROWSER="1", XDG_STATE_HOME=STATE)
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

    # ---------- listing ----------
    code, _, r = get("/api/list", p=FX)
    names = [i["name"] for i in r["items"]]
    check("list: folders first, then files A-Z", names[:2] == ["Alpha", "Beta"] and names.index("big.txt") < names.index("note.txt"), names[:5])
    check("list: includes hidden files (page hides them)", ".hidden.txt" in names)
    check("list: ~ is expanded", get("/api/list", p="~")[2].get("path") == os.path.expanduser("~"))
    check("list: relative path refused", "error" in get("/api/list", p="Desktop")[2])
    check("list: a file is not a folder", "Not a folder" in get("/api/list", p=FX + "/note.txt")[2].get("error", ""))
    check("list: / works", get("/api/list", p="/")[2].get("path") == "/")

    # ---------- previews ----------
    kinds = {f: get("/api/preview", p=f"{FX}/{f}")[2].get("kind") for f in
             ["note.txt", "page.html", "pic.png", "pic.svg", "doc.pdf", "sound.wav", "bin.dat", "big.txt", "run.sh", "link.txt"]}
    expect = {"note.txt": "text", "page.html": "html", "pic.png": "image", "pic.svg": "image", "doc.pdf": "pdf",
              "sound.wav": "audio", "bin.dat": "binary", "big.txt": "text", "run.sh": "text", "link.txt": "text"}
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
    check("save: permissions kept (script stays executable)", oct(os.stat(f"{FX}/run.sh").st_mode & 0o777) == "0o755")
    check("save: binary files refused", "Only text" in post("/api/save", {"p": f"{FX}/bin.dat", "text": "x", "mtime": "0"})[1].get("error", ""))
    check("save: no temp files left behind", not [f for f in os.listdir(FX) if f.endswith(".tmp")])

    # ---------- rename ----------
    check("rename: ok", post("/api/rename", {"p": f"{FX}/Beta/b1.txt", "name": "b2.txt"})[1].get("ok") and os.path.exists(f"{FX}/Beta/b2.txt"))
    check("rename: refuses to overwrite", "exists" in post("/api/rename", {"p": f"{FX}/note.txt", "name": "page.html"})[1].get("error", ""))
    check("rename: refuses names with /", "Invalid" in post("/api/rename", {"p": f"{FX}/note.txt", "name": "a/b"})[1].get("error", ""))
    from filetriage import server as mod
    check("protect: /, /usr, home refused; files inside home allowed",
          all(mod.protected(p) for p in ["/", "/usr", "/home", mod.HOME]) and not mod.protected(mod.HOME + "/Desktop/x"))

    # ---------- delete / log / restore ----------
    code, r = post("/api/delete", {"p": f"{FX}/link.txt"})
    check("delete symlink: only the link goes, target stays", r.get("ok") and not os.path.lexists(f"{FX}/link.txt") and os.path.exists(f"{FX}/note.txt"))
    code, r = post("/api/delete", {"p": f"{FX}/fb-test-del1.txt"})
    check("delete: moved to Trash with an id for Undo", r.get("how") == "trash" and r.get("uri", "").startswith("trash:///"))
    log = get("/api/deleted")[2]["items"]
    check("log: newest deletion listed first with date/time", log[0]["name"] == "fb-test-del1.txt" and re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", log[0]["deleted"]))
    check("log: status 'trash' while restorable", log[0]["status"] == "trash")
    uri = r["uri"]
    open(f"{FX}/fb-test-del1.txt", "w").write("new file, same name")
    check("restore: refuses when the name is taken again", "already exists" in post("/api/restore", {"uri": uri})[1].get("error", ""))
    os.remove(f"{FX}/fb-test-del1.txt")
    code, r = post("/api/restore", {"uri": uri})
    check("restore: ok, back in place", r.get("ok") and open(f"{FX}/fb-test-del1.txt").read() == "delete me 1\n")
    log = get("/api/deleted")[2]["items"]
    check("log: marked restored with time", log[0]["status"] == "restored" and log[0].get("restored"))
    check("restore: refuses non-trash ids", "Not a Trash" in post("/api/restore", {"uri": "file:///etc/passwd"})[1].get("error", ""))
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
    check("log file written to state dir", os.path.exists(os.path.join(STATE, "filetriage", "deleted.json")))
finally:
    srv.terminate()

ok = sum(r[0] for r in results)
for passed, name, detail in results:
    print(("  PASS " if passed else "  FAIL ") + name + ("" if passed or not detail else f"   -> {detail}"))
print(f"API: {ok}/{len(results)} passed")
sys.exit(0 if ok == len(results) else 1)
