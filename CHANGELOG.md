# Changelog

Every change to the file browser, newest first.
Times are IST (+05:30). Elapsed time is measured from the first request (2026-12-13 15:48:58).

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
