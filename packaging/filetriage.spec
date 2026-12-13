# PyInstaller recipe for FileTriage. Build with:  pyinstaller packaging/filetriage.spec
# Output: dist/FileTriage/ (Linux, Windows) or dist/FileTriage.app (macOS).
import os, sys

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
a = Analysis([os.path.join(ROOT, "packaging", "launch.py")], pathex=[ROOT],
             datas=[(os.path.join(ROOT, "filetriage", "ui"), os.path.join("filetriage", "ui"))],
             hiddenimports=["filetriage.window"], excludes=["tkinter"],
             # Linux: use the desktop's own GTK icons/themes/translations instead of bundling ~260 MB of them
             hooksconfig={"gi": {"icons": [], "themes": [], "languages": []}})
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="FileTriage", console=False,
          icon=os.path.join(ROOT, "packaging", "icon.ico" if sys.platform == "win32" else "icon.icns")
          if os.path.exists(os.path.join(ROOT, "packaging", "icon.ico")) else None)
coll = COLLECT(exe, a.binaries, a.datas, name="FileTriage")
if sys.platform == "darwin":
    app = BUNDLE(coll, name="FileTriage.app", bundle_identifier="io.github.filetriage",
                 info_plist={"NSHighResolutionCapable": True, "CFBundleShortVersionString": "0.1.0"})
