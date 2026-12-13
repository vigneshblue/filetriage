# Tests

Run them after every change:

```
tests/run.sh          # everything (about a minute)
tests/run.sh api      # server tests only (a few seconds)
tests/run.sh ui       # browser tests only
```

It prints `PASS` / `FAIL` for each check and ends with `ALL PASSED` (exit code 0) or `SOME CHECKS FAILED` (exit code 1).

**What's covered**

- `api_test.py`: server checks. Security (secret token, localhost only), folder listing, preview types, the 2 MB limit, streaming and seeking, saving (line endings, permissions, refusing stale saves), rename, protected folders, delete, restore and the deleted-items log.
- `ui_test.mjs`: the page in headless Chrome. Arrow keys, every preview type, filter and hidden files, the folder tree (▸/▾, →/←), navigation (Enter, Backspace, `..`, Home, path box), Tab/Esc switching, the PDF focus guard, rename, the editor, delete with the 10-second Undo, and the 🗑 deleted-items list.

**How it stays safe**

Each run builds fresh test files (`make_fixture.py`) in a new temporary folder, uses its own deleted-items log, free ports and a private Chrome profile, and deletes it all afterwards. Your real files and your real deleted-items log are never touched. A few test files pass through the system Trash. `clean_trash.py` removes only items that came from the temporary test folder.

**Needs:** python3, Node 22+ and google-chrome (or chromium) for the browser tests, and pywebview for the app-window test.
