#!/usr/bin/env bash
# Builds a fresh set of test files in folder $1 (deleted and recreated).
# Needs: python3, google-chrome (to print a small PDF).
set -e
F=$1; W=$(dirname "$F"); rm -rf "$F"; mkdir -p "$F/Alpha/Inner" "$F/Beta"
echo "alpha one" > "$F/Alpha/a1.txt"; echo "deep" > "$F/Alpha/Inner/deep.txt"; echo "beta" > "$F/Beta/b1.txt"
echo "secret" > "$F/.hidden.txt"
echo "delete me 1" > "$F/fb-test-del1.txt"; echo "delete me 2" > "$F/fb-test-del2.txt"
seq 1 400 | sed 's/^/line /' > "$F/note.txt"
printf 'one\r\ntwo\r\n' > "$F/crlf.txt"
echo '<h1 id="h">Hello page</h1><p>para</p>' > "$F/page.html"
echo '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>' > "$F/pic.svg"
python3 -c "
import zlib,struct
def ch(t,d): return struct.pack('>I',len(d))+t+d+struct.pack('>I',zlib.crc32(t+d)&0xffffffff)
raw=b''.join(b'\0'+b'\xff\x00\x00'*4 for _ in range(4))
open('$F/pic.png','wb').write(b'\x89PNG\r\n\x1a\n'+ch(b'IHDR',struct.pack('>IIBBBBB',4,4,8,2,0,0,0))+ch(b'IDAT',zlib.compress(raw))+ch(b'IEND',b''))
import wave;w=wave.open('$F/sound.wav','wb');w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000);w.writeframes(b'\0\0'*8000);w.close()
import os;open('$F/bin.dat','wb').write(bytes(range(256))*4)
open('$F/big.txt','w').write(('x'*99+'\n')*26000)"
printf '#!/bin/sh\necho hi\n' > "$F/run.sh"; chmod 755 "$F/run.sh"
ln -s note.txt "$F/link.txt"
python3 -c "print('<h1>PDF</h1>'+''.join(f'<p style=\"page-break-after:always\">page {i}</p>' for i in range(4)))" > "$W/doc.html"
google-chrome --headless=new --no-pdf-header-footer --print-to-pdf="$F/doc.pdf" --user-data-dir="$W/pdfprof" "file://$W/doc.html" >/dev/null 2>&1
