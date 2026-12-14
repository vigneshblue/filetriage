# FileTriage

**Go through a messy folder: see every file, decide, clear the clutter.**

**Website and downloads: <https://vigneshblue.github.io/filetriage/>**

You have a folder full of files you don't recognise: odd names, mixed types, years of leftovers. FileTriage lets you go through it with just the arrow keys. Each file previews instantly on the right, whether it's text, code, a web page, an image, a PDF, audio or video. You see when it was last changed and how big it is, decide whether it's needed, then rename it, move it to another folder or delete it on the spot and move on.

Deleting is never scary. Everything goes to your system Trash or Recycle Bin. **Undo** (or Ctrl+Z) brings it back within 10 seconds (a Move can be undone the same way), and the 🗑 list shows what you've deleted that is still in the Trash, with date and time, so you can restore it later.

Free and open source (MIT). Runs entirely on your computer. Nothing is uploaded anywhere.

## Features

- **Two panes:** files and folders on the left, live preview on the right
- **Previews:** text and code, HTML (rendered, or as source), images, SVG, PDF (built-in viewer), audio, video. Large text files show their first 2 MB
- **Dates at a glance:** last-modified date on every row (today's in green), with the full date, time and "3 years ago" for the selected item
- **Sizes:** select a file or folder to see its size next to its name (a folder's total is measured in the background)
- **Sort** when you need it: click *Sort ▾*, then Name, Date or Size (click again to reverse). ✕ goes back to the usual order (folders first, then A to Z). With the selection inside an expanded folder, only that folder is sorted. Sorting by date shows each item's time, sorting by size its size
- **Collapse all** expanded folders with one click
- **Select several** items (Space, Shift+↑/↓, Ctrl+click, Shift+click, Ctrl+A) and delete or move them together, with the total size shown. One Undo puts them all back
- **Move:** recent destinations, folders here, or type any path (Tab completes); create a new folder on the way. Never overwrites: if a name is taken, choose Skip or Keep both. Works across drives
- **Keyboard first:** move, preview, expand folders, rename, move, delete and undo without touching the mouse
- **Folder tree:** expand folders in place (▸ / →) or open them (double-click / Enter); *Collapse all* closes them again
- **Rename** in place, and **edit** text files (Ctrl+S). Saving is safe: it won't overwrite changes made by another program, and it keeps line endings and permissions
- **Safe delete:** to the system Trash / Recycle Bin, never permanently. Undo for 10 seconds, then restore from the 🗑 list (it lists what is still in the Trash)
- **Filter** by name and **show/hide hidden files**
- **Dark theme** by default, with a ☀️ / 🌙 switch to light (remembered)
- Works on **Linux, Windows and macOS**, in its own app window

## Keyboard

| Key | What it does |
|---|---|
| ↑ / ↓ | Move through files (↑ on the first item selects `..`) |
| → | Folder: expand it (again: step into it). File: move into the preview |
| ← | Collapse a folder, or jump to the folder it's in |
| Enter | Folder or `..`: open it. File: move into the preview |
| Backspace | Go up one folder |
| Tab | Switch between the file list and the preview |
| Esc | Back to the file list (closes the editor / rename box) |
| Space | Tick the item (select it) and go to the next one |
| Shift+↑ / ↓ | Tick this item and the next / previous one |
| Ctrl+A | Tick everything in the list |
| Esc | Clear the ticks |
| M | Move the selected item(s) to another folder |
| F2 | Rename |
| Delete, Delete | Move to Trash (press twice to confirm) |
| Ctrl+Z | Undo the last delete or move (within 10 seconds) |
| Ctrl+S | Save, in the text editor |

## Download

Download from the **[website](https://vigneshblue.github.io/filetriage/#download)** or the **[Releases](../../releases)** page:

| System | File | How to start |
|---|---|---|
| Windows 10/11 | [`FileTriage-windows-x64.zip`](../../releases/latest/download/FileTriage-windows-x64.zip) | Unzip, run `FileTriage.exe` |
| macOS (Apple silicon) | [`FileTriage-macos-arm64.zip`](../../releases/latest/download/FileTriage-macos-arm64.zip) | Unzip, move `FileTriage.app` to Applications, open it |
| Linux (x64) | [`FileTriage-linux-x64.tar.gz`](../../releases/latest/download/FileTriage-linux-x64.tar.gz) | Extract, run `FileTriage/FileTriage` |

**Ubuntu / Debian / Mint (apt):** add the repository once, then `apt upgrade` keeps it current.

```
curl -fsSL https://vigneshblue.github.io/filetriage/apt/filetriage.gpg | sudo tee /usr/share/keyrings/filetriage.gpg > /dev/null
echo "deb [signed-by=/usr/share/keyrings/filetriage.gpg] https://vigneshblue.github.io/filetriage/apt stable main" | sudo tee /etc/apt/sources.list.d/filetriage.list
sudo apt update && sudo apt install filetriage
```

Or download `filetriage_<version>_all.deb` from the [Releases](../../releases) page and run `sudo apt install ./filetriage_*_all.deb`. Start it from your menu or with `filetriage`.

**First launch warnings:** the builds aren't code-signed yet, so your system may warn you.
- **Windows:** click *More info → Run anyway*.
- **macOS:** open it once, then *System Settings → Privacy & Security → Open Anyway* (older macOS: right-click the app → *Open* → *Open*).
- **Linux:** needs a desktop with GTK 3 and WebKitGTK, which most have. On Ubuntu/Debian: `sudo apt install gir1.2-webkit2-4.1`.

## Run from source

```
git clone <this repository> && cd filetriage
python3 -m pip install -r requirements.txt     # pywebview: the app window
python3 -m filetriage [FOLDER]                 # opens your home folder if no FOLDER; --browser to use your web browser
```

On Linux, pywebview uses the system's GTK and WebKit (`sudo apt install python3-gi gir1.2-webkit2-4.1`). If pywebview isn't installed, FileTriage opens in your web browser instead.

## Privacy and safety

- The app's server listens only on your own computer (127.0.0.1) and needs a secret key that changes every launch, so other programs and websites can't use it.
- It never deletes permanently. If something can't go to the Trash, the delete is refused.
- It refuses to rename, move or delete drive roots, top-level system folders and your home folder.
- Moving never overwrites anything. Moving to another drive copies first and removes the original only after the copy is complete.
- HTML previews run sandboxed, and SVG images can't run scripts.
- The list of deleted items and your settings (theme, recent Move folders) are kept on your computer: `~/.local/state/filetriage` (Linux), `~/Library/Application Support/FileTriage` (macOS) or `%LOCALAPPDATA%\FileTriage` (Windows).

## Development

```
tests/run.sh          # all tests: path helpers, server, browser (headless Chrome), app window
tests/run.sh api      # quick server tests
```

See [tests/README.md](tests/README.md). Every push runs the tests on Linux, Windows and macOS (GitHub Actions). Pushing a version tag (`git tag v0.1.0 && git push --tags`) also builds all three apps, self-tests each build, builds the `.deb`, and publishes them as a Release; the signed apt repository on the website is then rebuilt from every release (`packaging/build_deb.sh`, `packaging/build_apt_repo.sh`). The website in `site/` is published to GitHub Pages whenever it changes. [CHANGELOG.md](CHANGELOG.md) lists every change.

Build locally with `pyinstaller packaging/filetriage.spec` (output in `dist/`).

## License

MIT, see [LICENSE](LICENSE). Includes [pdf.js](https://mozilla.github.io/pdf.js/) (Apache-2.0, in `filetriage/ui/vendor/pdfjs`). Uses [pywebview](https://pywebview.flowrl.com/) (BSD-3) for the app window.
