# Remove from the Trash only items whose original path is inside the given test folder.
# Usage: clean_trash.py FOLDER
import sys, gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio
prefix = sys.argv[1].rstrip("/") + "/"
root = Gio.File.new_for_uri("trash:///")
n = 0
for info in root.enumerate_children("standard::name,trash::orig-path", Gio.FileQueryInfoFlags.NOFOLLOW_SYMLINKS, None):
    orig = info.get_attribute_byte_string("trash::orig-path") or ""
    if orig.startswith(prefix):
        f = root.get_child(info.get_name()); print("  removing test item:", orig); f.delete(None); n += 1
print(f"cleaned {n} test item(s) from Trash")
