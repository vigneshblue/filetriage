# Changelog

Every change to the file browser, newest first.
Times are IST (+05:30). Elapsed time is measured from the first request (2026-12-13 15:48:58).

## 2026-12-14 — Demo video

Request: Make a demo video and put it on the website.

- 72-second narrated demo with captions and key hints (`site/demo.mp4`, 1080p, 3.6 MB), shown in a "See it in action" section on the website

## 2026-12-14 — .deb package and apt repository (version 0.1.1)

Request: Release it to apt.

- `packaging/build_deb.sh` builds `filetriage_<version>_all.deb` (uses the system's Python, GTK and WebKitGTK; ~0.5 MB); attached to each release
- `packaging/build_apt_repo.sh` builds a signed apt repository from all releases' .deb files; published with the website at `/apt/`
- Website and README show how to add the repository

## 2026-12-14 — App icon

Request: Make an app icon and use it.

- New icon: blue folder with a check mark on a dark rounded square (`packaging/icon.svg`, plus `icon.png`, `icon.ico`, `icon.icns`)
- Used for the Windows .exe, the macOS app (the build recipe also now sets it on the .app), the app's browser tab and the website (logo, tab icon, phone home-screen icon)

## 2026-12-14 — Website images fixed

Request: Website app images looked squashed; use the right quality and size, and show the newer UI.

- Cause: images had a fixed height with a shrinking width, so they were squeezed; they now keep their proportions
- All five screenshots retaken at 2x (2400×1400, high-quality WebP) showing "Move" and no 🗑 count; social preview image updated

## 2026-12-14 — "Move" label, no count bubble on 🗑

Request: Rename "Move to another folder" to "Move"; remove the number bubble on the trash icon.

- Button reads "Move" (or "Move 3" with several selected); README and website say "Move"
- The 🗑 button no longer shows a count; the list itself is unchanged

## 2026-12-14 — Website and stable download links

Request: Add a website with downloads, published through GitHub Pages.

- New site in `site/` (screenshots, per-OS download buttons that detect your system), deployed by `.github/workflows/pages.yml` whenever it changes
- Release files no longer carry the version in their name (`FileTriage-linux-x64.tar.gz`, `FileTriage-windows-x64.zip`, `FileTriage-macos-arm64.zip`), so `/releases/latest/download/<name>` always gives the newest build
- README links to the website and the direct downloads; clearer macOS first-launch steps

## 2026-12-14 15:09:49 (+23:20:51) — Plainer dates, time/size column, clearer light-mode selection, path shown once

Request: Only today's dates in colour; all others plain grey. Hide the time in the list, but show it when sorting
by date, in the same column that shows sizes when sorting by size. Make the light-mode selection colours easier to
see. Show the folder location only once at the top.

- List dates show the date only ("Today", "Yesterday", "12 Dec", "5 Mar 2023"); today's in green, everything else grey.
  The header chip is plain too, green only for today
- The column after the date is always there: empty normally, the time while sorting by date, the size while sorting
  by size
- Light mode: stronger blue for the selected row (and a visible grey when the list isn't focused), slightly stronger
  green for ticked rows
- The top shows the location once, in the path box (starting with ~ inside your home folder); the second
  "home › user › …" path is gone
- Tests: 22 path + 87 API + 144 UI + 7 window checks passing

## 2026-12-14 13:38:21 (+21:49:24) — Collapse all; sort only inside the expanded folder; size column only when sorting by size

Request: Add a way to collapse all expanded folders. When the selection is inside an expanded folder, sort only
that folder. Don't leave an empty size column unless sorting by size.

- *⊟ Collapse all* next to the filter (shown while any folder is expanded): closes every expanded folder and moves the
  selection up to its top-level folder
- Sorting with the selection inside an expanded folder (or on an expanded folder) sorts only that folder; the sort bar
  says "in <folder>". Collapsing that folder, Collapse all, or opening another folder ends that sort
- The list has no size column unless sorting by size (then files and measured folders show their size); sizes are
  always in the header next to the selected item's name
- Tests: 22 path + 87 API + 143 UI + 7 window checks passing

## 2026-12-14 13:25:21 (+21:36:23) — Simpler: folder size only, sort tucked away, 🗑 count clears, close button on messages

Request: Keep the app simple. Remove the folder summary; show only the size next to the name. Put sorting behind
a button, off by default, with a way to clear it. Clear the 🗑 count once the list is opened. Add a close button to
the "deleted" / "moved" messages.

- Folders: the right side no longer shows the summary (counts, newest/oldest, largest files); the header shows just
  the folder's total size next to its name ("calculating size…" while it's measured)
- Sort: off by default (folders first, then A to Z). *Sort ▾* opens Name / Date / Size; click again to reverse;
  ✕ closes it and goes back to the usual order. The S shortcut is gone, and the sort isn't remembered between runs.
  Folder sizes appear in the list only while sorting by size
- 🗑 count shows only deletions you haven't looked at yet; opening the list clears it (remembered between runs)
- The Undo message ("Moved … to Trash", "Moved … to …") has a × close button; Ctrl+Z still works for 10 seconds
- Tests: 22 path + 87 API + 136 UI + 7 window checks passing

## 2026-12-14 13:17:30 (+21:28:32) — 🗑 list shows only what can be restored

Request: Don't show restored files in the 🗑 list; show only deleted files with the option to restore.

- The 🗑 list now shows only items still in the Trash, each with its Restore button and deletion date and time
- Restored items drop off the list straight away (the next Restore button gets the focus); items no longer in
  the Trash (Trash emptied) are hidden too, since they can't be restored
- Empty list: "Nothing to restore…"; the full history is still kept in deleted.json
- Tests: 131 UI checks passing

## 2026-12-14 13:01:28 (+21:12:30) — Move to folder, folder sizes, dates with time, select several, sort

Request: Everything stays free and open source (no Pro version). Add Move (no Copy), folder sizes, more prominent
date and time, selecting several items, and sorting.

- **Move** (M key or Move… button): recent destinations, folders here and one level up; type to filter, or type any
  path (Tab goes into a folder); "New folder" when the name doesn't exist. Undo / Ctrl+Z for 10 seconds puts
  everything back. Never overwrites: name clashes ask Skip or Keep both ("name (2).ext"). Refuses protected folders
  and moving a folder into itself. Across drives it copies, then removes the original only after the copy completes
- **Folder sizes:** the header shows "📁 2.4 GB · 1,318 files" for the selected folder (measured in the background,
  hidden files included, links not followed, stops after 60 s for huge folders); the folder's preview shows total size,
  file and folder counts, newest and oldest file and its 10 largest files (click to jump to one). Measured folders
  show their size in the list
- **Dates:** every row shows date and time, coloured by age (today / last 7 days / last 12 months / older);
  the header adds "3 years ago"
- **Select several:** Space, Shift+↑/↓, Ctrl+click, Shift+click, Ctrl+A; Esc clears. A bar shows
  "3 selected · 1.39 GB"; Delete and Move act on all of them, with one Undo
- **Sort** by name, date or size (S cycles; click again to reverse); folders stay on top; sorting by size measures
  the folders too. Sort order and recent Move folders are saved in settings.json
- Wider file list; keyboard hints updated
- Tests: 22 path + 87 API + 130 UI + 7 window checks passing. The test run now also removes the browser tests'
  items from the Trash (they were left behind when running all tests)

## 2026-12-14 00:26:35 (+08:37:37) — Proper app id on Linux for the menu shortcut and dock

Request: Open the app from the applications menu.

- On Linux the window now identifies itself as "filetriage" (it showed up as "__main__.py"), so docks and
  app switchers group it with its menu shortcut
- (Outside the repo: a menu shortcut was added at ~/.local/share/applications/filetriage.desktop on this machine)
- CI: all tests pass on Linux, Windows and macOS

## 2026-12-14 00:21:54 (+08:32:56) — Fix Windows restore with short (8.3) paths; portable test checks

Request: Publish on GitHub (fixes from the first test run on Linux, Windows and macOS).

- Fix (Windows): Undo/restore couldn't find a deleted item in the Recycle Bin when its path used short
  8.3 folder names (e.g. C:\Users\RUNNER~1); paths are now compared in their full long form
- Tests: the "system Trash sees our items" check is skipped where there is no desktop session (CI);
  date checks accept any date format (US Chrome writes "Dec 13, 2026")
- macOS passed on the first run, including moving to and restoring from its Trash

## 2026-12-14 00:17:10 (+08:28:12) — Remove the app name from the top bar

Request: Remove the "FileTriage" text at the top left, next to Home.

- Removed the app name from the top bar (the window title already shows it), giving the path box more room

## 2026-12-14 00:13:21 (+08:24:23) — Dark theme by default with a light option; open in the home folder

Request: Open in the home folder; dark theme by default (as it looked in Chrome) with an option to switch to light.

- Opens in your home folder by default (was the Desktop); a folder can still be given on the command line
- Dark theme by default in the app window too (it used to follow the system, which is light in the GTK window)
- ☀️ / 🌙 button next to Home switches theme; the choice is saved in settings.json next to the deleted-items log
- App window background matches the theme while loading (no white flash)
- Project folder renamed from desktop-browser to filetriage
- Tests: 22 path + 60 API + 90 UI + 7 window checks passing

## 2026-12-14 00:07:48 (+08:18:50) — Packaging, CI builds for 3 systems, MIT license, README

Request: Package and publish the free version on GitHub as open source (stage 5 of 5).

- LICENSE (MIT) and README: what FileTriage is for, features, keyboard, downloads, privacy, development
- packaging/filetriage.spec: PyInstaller build for Linux, Windows and macOS (Linux build: ~49 MB compressed,
  uses the desktop's own GTK icons/themes); the built Linux app passes the window self-test
- .github/workflows/ci.yml: every push runs path + server tests on Linux, Windows and macOS (exercising each
  system's Trash / Recycle Bin) and browser tests on Linux; a version tag also builds all three apps,
  self-tests each build, and attaches them to a GitHub Release
- Tests made portable: make_fixture.py (replaces the bash version), bundled tests/fixtures/doc.pdf,
  Windows-aware checks; window_test.py can check a packaged build (--exe)

## 2026-12-14 00:00:50 (+08:11:52) — Native app window

Request: Open as its own app window, not a browser tab (stage 4 of 5).

- `python3 -m filetriage [FOLDER]` now opens FileTriage in its own window (pywebview, BSD-3), using the
  system's web engine: Edge WebView2 on Windows, WebKit on macOS, WebKitGTK on Linux
- `--browser` opens it in the web browser as before; also used automatically if pywebview isn't installed
- Closing the window with unsaved edits asks first
- PDF viewer draws the first page immediately (later pages as you scroll)
- New tests/window_test.py drives the real (hidden) app window: list, text, PDF, image, keyboard focus
- requirements.txt (pywebview); .venv/, build/, dist/ ignored by git

## 2026-12-13 23:54:04 (+08:05:06) — Built-in PDF viewer (pdf.js)

Request: Prepare FileTriage for distribution (stage 3 of 5: built-in PDF viewer).

- PDFs are drawn inside the page by pdf.js (bundled, Apache-2.0, in filetriage/ui/vendor/pdfjs)
  instead of the browser's own PDF viewer, which the Linux app window doesn't have
- Same look on every OS; pages are drawn as you scroll; shows the page count
- PDFs can no longer take over the arrow keys; Tab into the preview and ↑/↓ scroll the pages
- The server now serves any file inside filetriage/ui (scripts/styles only, never outside that folder)
- Tests: 22 path + 56 API + 86 UI checks passing

## 2026-12-13 23:49:46 (+08:00:48) — Windows and macOS support: paths, hidden files, Trash/Recycle Bin

Request: Make FileTriage work on Windows and macOS (stage 2 of 5).

- New filetriage/trash.py: Trash with restore on every system, no external tools
  - Linux: standard freedesktop Trash format (items still show in the Files app's Trash), per-drive Trash folders
  - Windows: Recycle Bin (restore via its $I/$R files); asks instead of silently destroying files that can't be recycled
  - macOS: Trash via NSFileManager; restore moves the item back
  - Never deletes permanently: if something can't go to the Trash, the delete is refused with a message
- Paths work for both "/home/you" and "C:\Users\you" styles (new ui/paths.js); Windows gets a "This PC" drive list
- Hidden files: dot-files, plus Windows "hidden" attribute and macOS hidden flag
- Rename refuses names Windows can't use; protection covers drive roots and top-level system folders on every OS
- Deleted-items log lives in the usual place per OS (Linux ~/.local/state/filetriage,
  macOS ~/Library/Application Support/FileTriage, Windows %LOCALAPPDATA%\FileTriage); old entries carried over
- Undo/restore now use the app's own ids instead of gio trash:// links
- Tests: new paths_test.mjs (22), API 56, UI 86, all passing on Linux.
  Windows and macOS code is not yet tested on those systems (stage 5 adds CI runs there)

## 2026-12-13 23:44:53 (+07:55:55) — Rename to FileTriage and split into a package

Request: Name the app FileTriage and prepare it for distribution (stage 1 of 5: rename and restructure).

- The app is now called FileTriage (window title and header)
- Split the single desktop_browser.py into a package:
  filetriage/server.py, filetriage/ui/index.html, app.css, app.js; run with `python3 -m filetriage [FOLDER]`
- Starts in ~/Desktop if it exists, otherwise the home folder
- Deleted-items history moves from ~/.local/state/desktop-browser to ~/.local/state/filetriage (copied once, automatically)
- Tests updated (48 server + 86 browser checks passing)

## 2026-12-13 22:51:47 (+07:02:49) — Add the regression test suite to the project

Request: Keep the tests in the project.

- tests/run.sh runs everything (or `api` / `ui` only) and exits non-zero on any failure
- api_test.py: 47 server checks; ui_test.mjs: 86 browser checks in headless Chrome
- make_fixture.sh builds fresh test files in a temporary folder each run; free ports,
  separate deleted-items log and Chrome profile; clean_trash.py removes only test items from the Trash
- tests/README.md explains what's covered and what's needed

## 2026-12-13 22:48:13 (+06:59:15) — Fix quick successive deletes (found in full retest)

Request: Retest all functionality (found during the full regression run).

- Fix: deleting a second file within 3 seconds of another sometimes needed a third
  press, because the first delete's leftover timer reset the "Click again" state
- Full regression run: 47 server checks and 86 browser checks, all passing 3 times in a row

## 2026-12-13 22:18:35 (+06:29:37) — 10-second Undo and a list of deleted items

Request: Undo should only work for a few seconds; add a small icon listing items deleted from this app,
with date and time, so they can be restored easily.

- Undo button and Ctrl+Z now work for 10 seconds after a delete, then expire with a hint
- Small 🗑 icon next to the filter box, with a badge counting restorable items
- It opens a list of everything deleted from this app, newest first: name, original folder,
  date and time deleted, and a Restore button while the item is still in the Trash
  (otherwise "Restored <date, time>", "No longer in Trash" or "Deleted permanently")
- Keyboard: ↑/↓ between Restore buttons, Enter restores, Esc closes
- The list is kept in ~/.local/state/desktop-browser/deleted.json, so it survives restarts

## 2026-12-13 22:10:18 (+06:21:20) — Select '..' with arrows; PDFs no longer steal the arrow keys

Request: (1) Let arrow keys reach the ".." row and Enter go up a folder. (2) Selecting a PDF while
arrowing through files made the arrows control the PDF instead of the list.

- ↑ from the first item selects the ".." row; Enter on it goes up and lands on the folder you came from
- PDF (and HTML) previews can no longer steal keyboard focus when they load; the arrows stay on the list
- You can still use the preview on purpose: click inside it, or press Tab / → / Enter

## 2026-12-13 21:59:59 (+06:11:01) — Remove the Trash view, keep Undo

Request: Undo button and Ctrl+Z are enough; remove the Trash button and Trash view.

- Removed the Trash button, the Trash view and its Restore button
- Kept: Undo button after a delete, and Ctrl+Z to restore the last deleted item

## 2026-12-13 21:58:03 (+06:09:05) — Undo delete and restore from Trash

Request: Restore accidentally deleted files from inside the browser instead of going to the system Trash.

- After a delete, the message has an Undo button; Ctrl+Z also restores the last deleted item
- New Trash view (button next to Home) lists everything in the system Trash, newest first,
  with original folder and deletion time; filter works on names and original folders
- Restore with the button, double-click, Enter or R; "Show it" jumps to the restored file
- Never overwrites: if a file with the same name is back in that folder, restore is refused with a message
- Esc / Backspace / "Back to files" leaves the Trash view

## 2026-12-13 21:50:50 (+06:01:52) — Fix arrow keys and Esc in the rename box

Request: In the rename box, left/right arrows moved focus to the content instead of moving the cursor.

- Arrow keys now move the cursor inside the rename box
- Esc in the rename box cancels the rename (it used to save it by accident)

## 2026-12-13 21:33:32 (+05:44:34) — Expandable folder tree in the file list

Request: Expand folders in place with a down arrow and collapse them again; keep double-click to open a folder as a new view.

- ▸ / ▾ arrow next to each folder expands its contents in place (indented), and collapses them again
- Folders can be nested to any depth; contents load only when expanded
- Double-click (or Enter) still opens a folder as a new view
- Keyboard: → expands a folder (again: steps into it), ← collapses it (or jumps to the parent folder)
- Filter also searches inside expanded folders, keeping the folders that lead to a match
- Rename, delete and save work on files inside expanded folders; expanded folders stay open after changes
- Fix: text files over 2 MB showed "Binary file — no preview" instead of their first 2 MB

## 2026-12-13 21:25:00 (+05:36:02) — Put the project under git

Request: Initialise git and log every change as a separate commit with its time.

- Rebuilt history from the session transcript, one commit per step, at the original times
- Added this changelog and a .gitignore

## 2026-12-13 16:18:13 (+00:29:15) — Use Tab to switch between list and preview

Request: Shortcut is not working. Try some other shortcut.

- Tab toggles list ⇄ preview from anywhere, including the editor and media players
- Editor stays open with unsaved changes when tabbing to the list
- Stronger visual cue for the active pane

## 2026-12-13 16:16:16 (+00:27:18) — Reset preview scroll when switching files

Request: (found while testing the previous step)

- Each new file's preview starts at the top

## 2026-12-13 16:15:35 (+00:26:37) — Keyboard switching between list and preview

Request: Need a shortcut to switch from the files list to the preview.

- → / Enter moves focus into the preview; Esc / ← returns to the list
- Arrows / PgUp / PgDn / Space scroll the preview while it has focus
- Esc also works inside HTML previews and media players
- Accent line shows which pane is active

## 2026-12-13 16:08:40 (+00:19:42) — Remove Parent and Desktop buttons

Request: Remove parent and desktop on the top buttons. Only home is enough.

- Top bar now has only Home and the path box
- Going up still works with Backspace or the `..` row

## 2026-12-13 16:05:35 (+00:16:37) — Highlight dates; browse any folder

Request: Make the date highlighted. Add the option to select the parent folder / any folder.

- Modified date shown as a coloured badge; dates added to the file list
- Browse any folder: Parent, Home, Desktop buttons, editable path box, clickable path
- Show-hidden-files toggle (off by default)
- Rename/Delete refuse /, top-level system folders, and the home folder
- Fix: deleting a symlink no longer trashes the file it points to

## 2026-12-13 15:59:35 (+00:10:37) — Edit text files in place

Request: Option to edit text files.

- Edit button for text and HTML files; Ctrl+S saves, Esc closes
- Unsaved-changes guard (Discard needs two clicks; warns on tab close)
- Refuses to save if the file changed on disk since it was opened
- Atomic save; keeps Windows line endings and file permissions
- Files over 2 MB are not editable (preview is truncated)

## 2026-12-13 15:55:53 (+00:06:55) — Keep keyboard selection after delete; better audio/video

Request: After deleting, arrows stopped working without a mouse click. Also add audio and video support.

- After delete, the next file (or previous, if last) is selected automatically
- Arrow keys work with nothing selected; selected row scrolls into view
- Enter opens a selected folder
- Streaming with HTTP Range requests so seeking works in media
- Extra media types registered (mkv, webm, m4a, flac, opus, ...)
- Friendly message when the browser can't play a format

## 2026-12-13 15:52:27 (+00:03:29) — Preview HTML pages, PDFs, SVG, video and audio

Request: Add a preview option for files other than text: HTML, images, PDFs.

- HTML rendered in a sandboxed iframe with Preview / Source tabs
- PDFs shown in the browser's built-in viewer
- SVG images allowed (scripts blocked by Content-Security-Policy)
- Basic video and audio players

## 2026-12-13 15:49:51 (+00:00:53) — Initial version: two-pane Desktop file browser

Request: Open desktop files: list on the left, file contents on the right, delete and rename.

- Local-only web app (127.0.0.1) with a per-run secret token
- File list on the left with filter; text and image preview on the right
- Rename (inline, F2) and Delete (click twice; moves to Trash via `gio trash`)
- Arrow-key navigation through the list
