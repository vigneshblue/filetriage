"""FileTriage in its own app window (no browser), using pywebview and the system's web engine:
Edge WebView2 on Windows, WebKit on macOS, WebKitGTK on Linux."""
import os, sys

from filetriage import server

TITLE = "FileTriage"


class Api:
    """Called from the page (window.pywebview.api.*)."""
    def __init__(self):
        self.dirty = False

    def set_dirty(self, dirty):  # the page reports when the text editor has unsaved changes
        self.dirty = bool(dirty)


def _set_linux_app_id():
    """Name the window "filetriage" (WM_CLASS) so docks group it with its menu shortcut, not as "__main__.py"."""
    try:
        import gi
        from gi.repository import GLib
        GLib.set_prgname("filetriage")
        GLib.set_application_name(TITLE)
    except Exception:
        pass


def run(folder=None):
    import webview  # pywebview; imported here so browser mode works without it
    if sys.platform.startswith("linux"):
        _set_linux_app_id()

    srv, url = server.start(folder)
    api = Api()
    selftest = os.environ.get("FILETRIAGE_SELFTEST")
    dark = server.settings_read()["theme"] == "dark"
    window = webview.create_window(TITLE, url, width=1280, height=820, min_size=(760, 480), js_api=api,
                                   background_color="#17171a" if dark else "#f7f7f8",  # no white flash while loading
                                   hidden=bool(selftest))

    def on_closing():
        # don't lose edits. (Uses the state the page reported earlier: asking the page now would deadlock.)
        if api.dirty and not window.create_confirmation_dialog(
                "Unsaved changes", "The file you're editing has unsaved changes. Close FileTriage anyway?"):
            return False  # cancel closing
        return True

    window.events.closing += on_closing
    icon = os.path.join(server.UI_DIR, "icon.png")  # used by Linux window managers; Windows/macOS take it from the built app
    opts = {"private_mode": True, "icon": icon} if os.path.exists(icon) else {"private_mode": True}
    webview.start(_selftest, (window, selftest), **opts) if selftest else webview.start(**opts)
    srv.shutdown()


def _selftest(window, out_path):
    """Used by tests/window_test.py: drive the real app window (hidden), write results as JSON, then close."""
    import json, time
    results = {}
    try:
        for _ in range(100):  # wait for the file list
            if window.evaluate_js("document.querySelectorAll('#list li').length") or 0:
                break
            time.sleep(0.1)
        js = window.evaluate_js
        results["title"] = js("document.title")
        results["rows"] = js("[...document.querySelectorAll('#list li .n')].map(n=>n.textContent)")
        js("[...document.querySelectorAll('#list li')].find(li=>li.querySelector('.n')?.textContent==='note.txt').click()")
        time.sleep(0.8)
        results["text_preview"] = js("document.getElementById('content').innerText.slice(0,20)")
        js("[...document.querySelectorAll('#list li')].find(li=>li.querySelector('.n')?.textContent==='doc.pdf').click()")
        for _ in range(60):  # pdf.js inside the system web engine
            if js("!!document.querySelector('#content canvas.pdfpage[data-done]')"):
                break
            time.sleep(0.2)
        results["pdf_pages"] = js("document.querySelectorAll('#content canvas.pdfpage').length")
        results["pdf_drawn"] = js("!!document.querySelector('#content canvas.pdfpage[data-done]')")
        js("[...document.querySelectorAll('#list li')].find(li=>li.querySelector('.n')?.textContent==='pic.png').click()")
        time.sleep(0.8)
        results["image_loaded"] = js("(()=>{const i=document.querySelector('#content img');return !!i&&i.complete&&i.naturalWidth>0})()")
        results["focus"] = js("document.activeElement.id")
    except Exception as e:
        results["error"] = repr(e)
    with open(out_path, "w") as f:
        json.dump(results, f)
    window.destroy()
