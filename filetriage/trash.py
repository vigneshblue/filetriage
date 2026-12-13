"""Move files to the system Trash / Recycle Bin and put them back, on Linux, macOS and Windows.

Every function either succeeds or raises TrashError. Nothing here ever deletes a
file permanently: if something can't go to the Trash, the delete is refused.

move_to_trash(path) -> record     (a small dict describing where the item went)
in_trash(record)    -> bool       (is it still there, i.e. restorable?)
restore(record, original_path)    (moves it back; refuses to overwrite)
"""
import datetime, os, shutil, stat, sys, threading
from urllib.parse import quote, unquote


class TrashError(Exception):
    pass


def _check_can_restore(orig):
    if os.path.lexists(orig):
        raise TrashError(f"Can't restore: '{os.path.basename(orig)}' already exists in "
                         f"{os.path.dirname(orig)}. Rename or move that one first.")
    os.makedirs(os.path.dirname(orig), exist_ok=True)


# ===================== Linux / BSD: freedesktop.org Trash spec =====================
# Same format as GNOME Files, KDE Dolphin, gio etc., so items show up (and can be
# restored) in the system Trash too.

def _home_trash():
    data = os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(data, "Trash")


def _mount_point(path):
    path = os.path.realpath(os.path.dirname(os.path.abspath(path)))
    while not os.path.ismount(path):
        path = os.path.dirname(path)
    return path


def _usable_dir(d):
    try:
        os.makedirs(os.path.join(d, "files"), mode=0o700, exist_ok=True)
        os.makedirs(os.path.join(d, "info"), mode=0o700, exist_ok=True)
        return os.access(os.path.join(d, "files"), os.W_OK) and os.access(os.path.join(d, "info"), os.W_OK)
    except OSError:
        return False


def _fdo_trash_dir(path):
    """(trash_dir, top_dir or None). top_dir set means paths in .trashinfo are relative to it."""
    home = _home_trash()
    os.makedirs(home, exist_ok=True)
    dev = os.lstat(path).st_dev
    if os.stat(home).st_dev == dev and _usable_dir(home):
        return home, None
    top = _mount_point(path)
    uid = os.getuid()
    shared = os.path.join(top, ".Trash")  # method 1: admin-made $topdir/.Trash with sticky bit
    try:
        st = os.lstat(shared)
        if stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode) and st.st_mode & stat.S_ISVTX:
            d = os.path.join(shared, str(uid))
            if _usable_dir(d):
                return d, top
    except OSError:
        pass
    d = os.path.join(top, f".Trash-{uid}")  # method 2: $topdir/.Trash-$uid
    if _usable_dir(d):
        return d, top
    if _usable_dir(home):  # last resort: copy into the home Trash (slower for big files)
        return home, None
    raise TrashError("No usable Trash folder for this drive, so the file was not deleted.")


def _fdo_move(path):
    trash_dir, top = _fdo_trash_dir(path)
    files, info = os.path.join(trash_dir, "files"), os.path.join(trash_dir, "info")
    base = os.path.basename(path.rstrip(os.sep)) or "item"
    stored = os.path.relpath(path, top) if top else path
    text = ("[Trash Info]\nPath=" + quote(os.fsencode(stored), safe="/") +
            "\nDeletionDate=" + datetime.datetime.now().strftime("%Y-%m-%dT%H:%M:%S") + "\n")
    for n in range(1, 10000):  # reserve a unique name by creating the .trashinfo file exclusively
        name = base if n == 1 else f"{base}.{n}"
        info_path = os.path.join(info, name + ".trashinfo")
        if os.path.lexists(os.path.join(files, name)):
            continue
        try:
            fd = os.open(info_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        with os.fdopen(fd, "w") as f:
            f.write(text)
        break
    else:
        raise TrashError("Too many items with this name in the Trash.")
    dest = os.path.join(files, name)
    try:
        if os.lstat(path).st_dev == os.stat(files).st_dev:
            os.rename(path, dest)
        else:
            shutil.move(path, dest)
    except OSError as e:
        os.remove(info_path)
        raise TrashError(f"Could not move to the Trash: {e.strerror or e}")
    return {"os": "fdo", "file": dest, "info": info_path}


def _fdo_restore(rec, orig):
    _check_can_restore(orig)
    try:
        if os.lstat(rec["file"]).st_dev == os.stat(os.path.dirname(orig)).st_dev:
            os.rename(rec["file"], orig)
        else:
            shutil.move(rec["file"], orig)
    except OSError as e:
        raise TrashError(f"Restore failed: {e.strerror or e}")
    try:
        os.remove(rec["info"])
    except OSError:
        pass


def record_from_gio_uri(uri):
    """Older FileTriage versions used `gio trash`; their trash:///NAME items live in the home Trash."""
    name = unquote(uri[len("trash:///"):])
    home = _home_trash()
    return {"os": "fdo", "file": os.path.join(home, "files", name), "info": os.path.join(home, "info", name + ".trashinfo")}


# ===================== macOS: NSFileManager via the Objective-C runtime =====================

_mac_lock = threading.Lock()


def _mac_move(path):
    import ctypes, ctypes.util
    from ctypes import c_void_p, c_char_p, c_bool, POINTER, byref
    with _mac_lock:
        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        ctypes.cdll.LoadLibrary(ctypes.util.find_library("Foundation"))
        objc.objc_getClass.restype = c_void_p; objc.objc_getClass.argtypes = [c_char_p]
        objc.sel_registerName.restype = c_void_p; objc.sel_registerName.argtypes = [c_char_p]

        def send(obj, sel, restype=c_void_p, argtypes=(), *args):
            f = objc.objc_msgSend
            f.restype, f.argtypes = restype, [c_void_p, c_void_p, *argtypes]
            return f(obj, objc.sel_registerName(sel), *args)

        cls = objc.objc_getClass
        pool = send(send(cls(b"NSAutoreleasePool"), b"alloc"), b"init")
        try:
            s = send(cls(b"NSString"), b"stringWithUTF8String:", c_void_p, [c_char_p], os.fsencode(path))
            url = send(cls(b"NSURL"), b"fileURLWithPath:", c_void_p, [c_void_p], s)
            fm = send(cls(b"NSFileManager"), b"defaultManager")
            result, err = c_void_p(), c_void_p()
            ok = send(fm, b"trashItemAtURL:resultingItemURL:error:", c_bool,
                      [c_void_p, POINTER(c_void_p), POINTER(c_void_p)], url, byref(result), byref(err))
            if not ok or not result.value:
                msg = "macOS refused to move it to the Trash"
                if err.value:
                    d = send(err.value, b"localizedDescription")
                    msg = (send(d, b"UTF8String", c_char_p) or b"").decode() or msg
                raise TrashError(msg)
            p = send(result.value, b"path")
            return {"os": "mac", "file": send(p, b"UTF8String", c_char_p).decode()}
        finally:
            send(pool, b"drain")


def _mac_restore(rec, orig):
    _check_can_restore(orig)
    try:
        shutil.move(rec["file"], orig)
    except PermissionError:
        raise TrashError("macOS blocked access to the Trash. Use Finder's \"Put Back\", or give FileTriage "
                         "Full Disk Access in System Settings › Privacy & Security.")
    except OSError as e:
        raise TrashError(f"Restore failed: {e.strerror or e}")


# ===================== Windows: Recycle Bin =====================

def _win_parse_i(path):
    """Original path and deletion time from a Recycle Bin $I file (Vista+ formats 1 and 2)."""
    with open(path, "rb") as f:
        data = f.read()
    ver = int.from_bytes(data[0:8], "little")
    filetime = int.from_bytes(data[16:24], "little")
    if ver == 1:
        orig = data[24:24 + 520].decode("utf-16-le").split("\0")[0]
    elif ver == 2:
        n = int.from_bytes(data[24:28], "little")
        orig = data[28:28 + 2 * n].decode("utf-16-le").rstrip("\0")
    else:
        return None, 0
    return orig, filetime


def _win_long_path(path):
    """Full long form of a path (C:\\Users\\RUNNER~1 -> C:\\Users\\runneradmin): the Recycle Bin stores long names."""
    import ctypes
    buf = ctypes.create_unicode_buffer(32768)
    n = ctypes.windll.kernel32.GetLongPathNameW(path, buf, len(buf))
    return buf.value if 0 < n < len(buf) else path


def _win_find(path):
    """Newest $I/$R pair in this drive's Recycle Bin whose original path is `path` (a long path)."""
    want = os.path.normcase(os.path.normpath(path))
    drive = os.path.splitdrive(path)[0]
    root = drive + "\\$Recycle.Bin"
    best = None
    try:
        sids = os.listdir(root)
    except OSError:
        return None
    for sid in sids:
        d = os.path.join(root, sid)
        try:
            names = os.listdir(d)  # only the current user's folder is readable
        except OSError:
            continue
        for n in names:
            if not n.startswith("$I"):
                continue
            try:
                orig, ft = _win_parse_i(os.path.join(d, n))
            except OSError:
                continue
            if orig and os.path.normcase(os.path.normpath(orig)) == want and (best is None or ft > best[0]):
                best = (ft, os.path.join(d, n), os.path.join(d, "$R" + n[2:]))
    return None if best is None else {"os": "win", "i": best[1], "r": best[2]}


def _win_move(path):
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                    ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                    ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]

    FO_DELETE, FOF_SILENT, FOF_NOCONFIRMATION, FOF_ALLOWUNDO, FOF_NOERRORUI, FOF_WANTNUKEWARNING = 3, 0x4, 0x10, 0x40, 0x400, 0x4000
    op = SHFILEOPSTRUCTW(wFunc=FO_DELETE, pFrom=path + "\0",  # double-NUL terminated list
                         # WANTNUKEWARNING: if Windows can't recycle it (e.g. too big), it asks instead of silently destroying it
                         fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI | FOF_WANTNUKEWARNING)
    long_path = _win_long_path(path)  # must be worked out before the file is gone
    rc = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if rc != 0 or op.fAnyOperationsAborted:
        raise TrashError(f"Windows could not move it to the Recycle Bin (code {rc}). Is it open in another program?")
    rec = _win_find(long_path)
    return rec or {"os": "win", "i": None, "r": None}  # recycled, but we couldn't locate it to offer Undo


def _win_restore(rec, orig):
    if not rec.get("r"):
        raise TrashError("Couldn't locate it in the Recycle Bin. Restore it from the Recycle Bin instead.")
    _check_can_restore(orig)
    try:
        os.rename(rec["r"], orig)
    except OSError as e:
        raise TrashError(f"Restore failed: {e.strerror or e}")
    try:
        os.remove(rec["i"])
    except OSError:
        pass


# ===================== public API =====================

def move_to_trash(path):
    if not os.path.lexists(path):
        raise TrashError(f"Not found: {path}")
    if sys.platform == "darwin":
        return _mac_move(path)
    if os.name == "nt":
        return _win_move(path)
    return _fdo_move(path)


def in_trash(rec):
    if not rec:
        return False
    kind = rec.get("os")
    if kind == "fdo":
        return os.path.lexists(rec["file"]) and os.path.exists(rec["info"])
    if kind == "mac":
        try:
            return os.path.lexists(rec["file"])
        except OSError:
            return False
    if kind == "win":
        return bool(rec.get("r")) and os.path.lexists(rec["r"]) and os.path.exists(rec["i"])
    return False


def restore(rec, orig):
    if not in_trash(rec):
        raise TrashError("That item is no longer in the Trash.")
    {"fdo": _fdo_restore, "mac": _mac_restore, "win": _win_restore}[rec["os"]](rec, orig)
