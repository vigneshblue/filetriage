"""Builds a fresh set of test files in FOLDER (deleted and recreated). Works on Linux, macOS and Windows.
Usage: make_fixture.py FOLDER"""
import os, shutil, struct, sys, wave, zlib

F = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))
shutil.rmtree(F, ignore_errors=True)
os.makedirs(os.path.join(F, "Alpha", "Inner")); os.makedirs(os.path.join(F, "Beta"))


def write(rel, data, mode="w", newline="\n"):
    with open(os.path.join(F, *rel.split("/")), mode, **({} if "b" in mode else {"newline": newline, "encoding": "utf-8"})) as f:
        f.write(data)


write("Alpha/a1.txt", "alpha one\n"); write("Alpha/Inner/deep.txt", "deep\n"); write("Beta/b1.txt", "beta\n")
write(".hidden.txt", "secret\n")
write("fb-test-del1.txt", "delete me 1\n"); write("fb-test-del2.txt", "delete me 2\n")
write("note.txt", "".join(f"line {i}\n" for i in range(1, 401)))
write("crlf.txt", b"one\r\ntwo\r\n", "wb")
write("page.html", '<h1 id="h">Hello page</h1><p>para</p>\n')
write("pic.svg", '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>\n')


def chunk(t, d):
    return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)


raw = b"".join(b"\0" + b"\xff\x00\x00" * 4 for _ in range(4))
write("pic.png", b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0)) +
      chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""), "wb")
with wave.open(os.path.join(F, "sound.wav"), "wb") as w:
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\0\0" * 8000)
write("bin.dat", bytes(range(256)) * 4, "wb")
write("big.txt", ("x" * 99 + "\n") * 26000)
write("run.sh", "#!/bin/sh\necho hi\n")
os.chmod(os.path.join(F, "run.sh"), 0o755)
shutil.copy(os.path.join(HERE, "fixtures", "doc.pdf"), os.path.join(F, "doc.pdf"))
try:
    os.symlink("note.txt", os.path.join(F, "link.txt"))
except OSError:  # Windows without symlink rights: the symlink test is skipped
    pass
