# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

FileTriage is a desktop app for going through a messy folder: file list on the left, live preview on the right, then rename, move, edit or delete (to the system Trash, with Undo). It runs on Linux, Windows and macOS. The server is pure Python standard library, the UI is plain HTML/CSS/JS with no build step and no npm, and the only (optional) dependency is `pywebview` for the native window.

## Commands

```
python3 -m filetriage [FOLDER]            # app window (falls back to the browser if pywebview is missing)
python3 -m filetriage --browser [FOLDER]  # serve and open in the default browser
NO_BROWSER=1 PORT=8790 python3 -m filetriage FOLDER   # serve only, print the tokened URL ("Open: ...")

tests/run.sh          # everything: path helpers, API, headless-Chrome UI, app window (~1 min)
tests/run.sh api      # paths_test.mjs + api_test.py (a few seconds)
tests/run.sh ui       # ui_test.mjs in headless Chrome (needs Node 22+ and google-chrome/chromium)
tests/run.sh window   # real pywebview window ($FILETRIAGE_PYTHON, else .venv/bin/python, else python3; skipped if no pywebview)

node tests/paths_test.mjs                 # path helpers alone

pyinstaller packaging/filetriage.spec     # local build into dist/
packaging/build_deb.sh [OUT_DIR]          # .deb that uses the system's python3/GTK/WebKitGTK
```

On Linux, pywebview needs the system's `python3-gi` and `gir1.2-webkit2-4.1`, so a venv must be created with `--system-site-packages` (as `.venv` and CI do). `run.sh` exits with code 2 if it can't find Chrome/Chromium, even for `api`.

There is no per-check filter. To run one suite without `run.sh`, do what CI does (`.github/workflows/ci.yml`): build the fixture, then run the script directly. `api_test.py` starts its own server:

```
W=$(mktemp -d); python3 tests/make_fixture.py "$W/suite/fx"
python3 tests/api_test.py . "$W/suite/fx" "$W/state" 8790
python3 tests/clean_trash.py "$W/state" "$W/suite/fx"
```

Each check prints `PASS`/`FAIL`, and the run ends with `ALL PASSED` or `SOME CHECKS FAILED` (exit code 1). There is no linter or formatter config.

## Architecture

**Three layers, one process.** `__main__.py` parses args and picks the mode. `server.py` starts a `ThreadingHTTPServer` on `127.0.0.1` (port 0 unless `PORT` is set) in a background thread. `window.py` points a pywebview window at that URL; browser mode prints the URL and opens it with `webbrowser` instead.

**Auth.** `TOKEN` is random on every launch. Every `/api/*` call needs it, either as the `?t=` query param (GET, and so media `src` URLs) or as the `X-Token` header (POST). `/` needs it too. `/ui/*` static files are served without it, but only for extensions listed in `UI_TYPES`. If you add a new asset type under `filetriage/ui/`, add it there.

**Page bootstrapping.** `ui/index.html` is a template. The server replaces `__TOKEN__`, `__START__`, `__HOME__`, `__SEP__`, `__WIN__` and `__SETTINGS__`, which become `window.FT` for `app.js` to read, and `__THEME__`, which sets `<html data-theme>` so the page loads in the right theme. `paths.js` (`makePaths(SEP, WIN, HOME)`) handles both POSIX and Windows paths, including the `"::drives"` pseudo-path (Windows "This PC"). It's loaded by the page and also by `tests/paths_test.mjs`, so keep it free of DOM code.

**API surface** (all in `server.py`'s `H` handler):
- GET: `/api/list`, `/api/preview` (decides the kind: image/pdf/video/audio by MIME, then text/html by sniffing, else binary; text is capped at `MAX_TEXT` = 2 MB), `/api/raw` (streams with Range support, only for previewable MIME types), `/api/dirstats` (walks a folder for its total size, file counts and largest files, giving up with `partial` after 60 s; a newer request in the same `slot` cancels the running one, and the UI shows only the size), `/api/deleted`.
- POST: `/api/save`, `/api/rename`, `/api/delete`, `/api/restore`, `/api/move`, `/api/unmove`, `/api/mkdir`, `/api/settings`.
- Errors come back as HTTP 400 `{"error": msg}`, and the message is shown to the user as is, so write it as plain user-facing text.

**Safety invariants.** Tests enforce these. Don't weaken them:
- `safe()` normalises but never resolves symlinks, so acting on a link affects the link, not its target. `protected()` refuses drive/filesystem roots, top-level folders and `$HOME` for rename, move and delete.
- Delete only ever goes through `trash.py`. If an item can't go to the Trash, the delete fails. Nothing is ever removed permanently.
- Move never overwrites. Name clashes return `{"conflicts": [...]}` unless `conflict` is `skip` or `keep` (`keep` gets `unique_target` naming, `name (2).ext`). A move to another drive copies first and removes the source only after the copy completes, and a half-made copy is cleaned up.
- Save is refused if the file's `st_mtime_ns` differs from the value the page got with the preview. Save keeps CRLF line endings and file mode, and writes atomically via a temp file and `os.replace`.
- SVG responses get a sandboxing CSP. HTML previews render in an `<iframe sandbox srcdoc>` without `allow-same-origin`, so the page can't reach the app or its token.

**`trash.py`** has three backends behind `move_to_trash` / `in_trash` / `restore`:
- Linux/BSD: the freedesktop Trash spec, written by hand. It uses the home Trash if the item is on the same device. Otherwise it tries `$topdir/.Trash/$uid`, then `$topdir/.Trash-$uid`, and finally copies into the home Trash.
- macOS: `NSFileManager trashItemAtURL` through ctypes and the objc runtime.
- Windows: `SHFileOperationW`, then a search of `$Recycle.Bin` `$I` files to find the item again for restore.

Each backend returns a JSON-able `record` (`{"os": "fdo"|"mac"|"win", ...}`) that's stored in the deleted log. Restore refuses to overwrite an existing file.

**State.** `deleted.json` (the deleted-items log, capped at 500 entries) and `settings.json` (theme, the 8 most recent Move destinations, `seen`) live in a per-OS state dir. `FILETRIAGE_STATE_DIR` overrides it, and the tests always set it so they never touch real state. `log_read()` also migrates entries from older versions (gio `trash:///` URIs, missing ids).

**Window bridge.** `window.Api.set_dirty` is called from `app.js` (`reportDirty`) so the window can warn about unsaved editor changes on close. If `FILETRIAGE_SELFTEST=<json path>` is set, `window.py` opens the window hidden, `_selftest` drives it with `evaluate_js`, writes the results and exits. `tests/window_test.py` and CI's packaged-build self-test both rely on this. They depend on DOM details (`#list li .n`, `#content`, `canvas.pdfpage[data-done]`, focus on `#list`), so if you change those in the UI, update `_selftest` and `window_test.py` too.

**pdf.js** is vendored, minified, in `filetriage/ui/vendor/pdfjs/`. Don't edit it.

## Tests

- `run.sh` creates a temp dir with the layout `suite/fx`, and `ui_test.mjs` depends on those folder names. It also uses free ports, a private headless Chrome profile and its own state dir. A few fixture files really do pass through the system Trash, and `clean_trash.py` removes only those.
- Tests assert on the exact fixture contents from `make_fixture.py` (for example `note.txt` = "line 1"…"line 400", `crlf.txt`, `link.txt` symlink, 4-page `fixtures/doc.pdf`). If you change the fixture, update the checks.
- `ui_test.mjs` talks to Chrome over the raw DevTools protocol (Node 22's built-in `WebSocket`, no Puppeteer). It also reads app globals directly (`sel`, `cwd`, `UP`), so renaming top-level variables in `app.js` can break it.
- CI runs the path and API tests on Ubuntu, Windows and macOS, and the UI tests on Ubuntu only. Code that touches paths or the Trash must work on all three: think about `os.path.normcase`, Windows short/long path spellings, and missing symlink permission.

## Releases and conventions

- Everything is free and MIT-licensed, with no paid or "Pro" tier (decided in `CHANGELOG.md`, 2026-12-14). Don't add licensing, feature gating or upsells.
- The version lives in two places: `filetriage/__init__.py` (`__version__`) and `packaging/filetriage.spec` (`CFBundleShortVersionString`). Bump both.
- Pushing a `v*` tag makes CI build Linux, Windows and macOS with PyInstaller, self-test each build, build the `.deb` and attach everything to a GitHub Release. CI then triggers the website workflow, which rebuilds the signed apt repo at `site/apt/` from every release's `.deb`, signed with the `APT_GPG_PRIVATE_KEY` repo secret. The `.zip`/`.tar.gz` names carry no version, because the website links to `releases/latest/download/<name>`. Only the `.deb` is versioned.
- `site/` is the GitHub Pages site and is published whenever it changes on `main`.
- `CHANGELOG.md` gets an entry for every user-facing change, newest first: `## YYYY-MM-DD — Title`, then a `Request:` line, then bullets. README and website copy use plain, non-technical language. Keep that style for anything a user sees, including error messages.
