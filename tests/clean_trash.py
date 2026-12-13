# Remove from the Trash / Recycle Bin the items that the tests deleted.
# It reads the test run's own deleted-items log and only touches items whose
# original path was inside the given test folder.
# Usage: clean_trash.py STATE_DIR TEST_FOLDER
import json, os, shutil, sys

state, folder = sys.argv[1], os.path.join(os.path.abspath(sys.argv[2]), "")
try:
    entries = json.load(open(os.path.join(state, "deleted.json"), encoding="utf-8"))
except (OSError, ValueError):
    entries = []
n = 0
for e in entries:
    rec = e.get("trash") or {}
    if not e.get("orig", "").startswith(folder):
        continue
    for key in ("file", "r", "info", "i"):  # the item itself, then its metadata file
        p = rec.get(key)
        if p and os.path.lexists(p):
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
            n += key in ("file", "r")
print(f"cleaned {n} test item(s) from Trash")
