"""Собирает webapp/page.html: вшивает текст навыка и шаблона заключения в template.html.

Запуск из корня репозитория: python3 webapp/build.py
Страница публикуется как Claude Artifact с capabilities {"sample": {}, "downloads": true}.
При изменении правил навыка (SKILL.md, references/, шаблон) страницу нужно пересобрать и опубликовать заново.
"""
import base64, gzip, json, os, re, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
base = os.path.join(ROOT, ".claude", "skills", "hematology-chart-audit")

with zipfile.ZipFile(os.path.join(ROOT, "templates", "Shablon_zaklyucheniya_SPPVE.docx")) as z:
    xml = z.read("word/document.xml").decode("utf8")
paras = []
for p in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S):
    t = "".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", p, flags=re.S))
    if t.strip():
        paras.append(t.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">"))

parts = {"SKILL.md": open(os.path.join(base, "SKILL.md"), encoding="utf8").read()}
SKIP = {"fsms-defect-codes.md", "file-mode.md"}  # справочник по запросу эксперта; страница его не использует, место в лимите 256 КиБ экономим
for f in sorted(os.listdir(os.path.join(base, "references"))):
    if f in SKIP:
        continue
    parts["references/" + f] = open(os.path.join(base, "references", f), encoding="utf8").read()
parts["template"] = "ШАБЛОН ЗАКЛЮЧЕНИЯ СППВЭ (текст из Shablon_zaklyucheniya_SPPVE.docx):\n" + "\n".join(paras)

data = base64.b64encode(gzip.compress(json.dumps({"parts": parts}, ensure_ascii=False).encode("utf8"), 9)).decode("ascii")  # распаковывается в браузере (DecompressionStream)
tpl = open(os.path.join(ROOT, "webapp", "template.html"), encoding="utf8").read()
assert "__SKILL_JSON__" in tpl and "__SZ_JS__" in tpl and "__SZ_WASM__" in tpl
# 7-Zip WebAssembly (webapp/vendor, лицензия LGPL + ограничение unRAR): распаковка .7z, .rar и др. внутри страницы. Модуль wasm вшивается сжатым.
vend = os.path.join(ROOT, "webapp", "vendor")
sz_js = open(os.path.join(vend, "7zz.umd.js"), encoding="utf8").read()
assert "</script" not in sz_js.lower()
sz_wasm = base64.b64encode(gzip.compress(open(os.path.join(vend, "7zz.wasm"), "rb").read(), 9)).decode("ascii")
out = os.path.join(ROOT, "webapp", "page.html")
open(out, "w", encoding="utf8").write(tpl.replace("__SKILL_JSON__", data).replace("__SZ_JS__", sz_js).replace("__SZ_WASM__", sz_wasm))
print("written", out, os.path.getsize(out), "bytes")
