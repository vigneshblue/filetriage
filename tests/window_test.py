"""Opens the real FileTriage app window (hidden) with the system's web engine and checks
that the list loads and text, PDF and image previews work in it.
Usage: window_test.py PYTHON PROJECT_ROOT FIXTURE STATE_DIR   (runs `PYTHON -m filetriage`; normally via tests/run.sh)
       window_test.py --exe PATH_TO_BUILT_APP FIXTURE STATE_DIR (checks a packaged build)"""
import json, os, subprocess, sys, tempfile

if sys.argv[1] == "--exe":
    exe, fx, state = sys.argv[2:5]; cmd, root = [exe, fx], None
else:
    py, root, fx, state = sys.argv[1:5]; cmd = [py, "-m", "filetriage", fx]
out = os.path.join(tempfile.mkdtemp(), "selftest.json")
env = dict(os.environ, FILETRIAGE_SELFTEST=out, FILETRIAGE_STATE_DIR=state)
env.pop("NO_BROWSER", None)
p = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=120)
try:
    r = json.load(open(out))
except (OSError, ValueError):
    print("  FAIL window did not start\n" + (p.stderr or p.stdout)[-1500:])
    print("Window: 0/1 passed"); sys.exit(1)
checks = [
    ("window opens with title FileTriage", r.get("title", "").endswith("FileTriage")),
    ("file list loads", "note.txt" in (r.get("rows") or [])),
    ("text preview", (r.get("text_preview") or "").startswith("line 1")),
    ("PDF drawn by pdf.js in the system web engine", (r.get("pdf_pages") or 0) >= 4 and r.get("pdf_drawn")),
    ("image preview", r.get("image_loaded") is True),
    ("keyboard focus stays on the list", r.get("focus") == "list"),
    ("no errors", "error" not in r),
]
if "error" in r:
    print("  app output:\n" + (p.stderr or p.stdout)[-2000:])
for name, ok in checks:
    print(("  PASS " if ok else "  FAIL ") + name + ("" if ok else f"   -> {r}"))
ok = sum(c[1] for c in checks)
print(f"Window: {ok}/{len(checks)} passed")
sys.exit(0 if ok == len(checks) else 1)
