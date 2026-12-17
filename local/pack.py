#!/usr/bin/env python3
"""Собирает готовую папку для запуска без репозитория: python3 local/pack.py [каталог_вывода]
Результат: ekspertiza-local/ (server.py, shim.js, page.html, .env.example, start.*, README.md) и ekspertiza-local.zip."""
import os, shutil, subprocess, sys, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "dist"))
subprocess.run([sys.executable, os.path.join(ROOT, "webapp", "build.py")], check=True, cwd=ROOT, stdout=subprocess.DEVNULL)
d = os.path.join(out, "ekspertiza-local"); shutil.rmtree(d, ignore_errors=True); os.makedirs(d)
for f in ("server.py", "shim.js", ".env.example", "start.bat", "start.sh", "README.md"):
    shutil.copy(os.path.join(HERE, f), d)
shutil.copy(os.path.join(ROOT, "webapp", "page.html"), os.path.join(d, "page.html"))
z = os.path.join(out, "ekspertiza-local.zip")
with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
    for f in sorted(os.listdir(d)):
        zf.write(os.path.join(d, f), "ekspertiza-local/" + f)
print(z, os.path.getsize(z), "bytes")
