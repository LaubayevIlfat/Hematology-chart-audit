#!/usr/bin/env python3
"""Локальный запуск страницы «Внутренняя экспертиза качества» через API Claude.

Страница открывается в браузере по адресу http://127.0.0.1:8765, запросы к модели идёт через этот сервер.
Ключ API берётся из переменной окружения ANTHROPIC_API_KEY или из файла local/.env и в браузер не передаётся.
Тексты запросов и ответов не сохраняются и не выводятся в журнал (только размеры).
Только стандартная библиотека Python 3.9+.
"""
import json, os, subprocess, sys, threading, time, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)


def load_env():
    p = os.path.join(HERE, ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip().strip('"').strip("'")  # значения из local/.env важнее системных переменных


load_env()
API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
BASE = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/")
PORT = int(os.environ.get("PORT", "8765"))
MAX_PROMPT_BYTES = int(os.environ.get("MAX_PROMPT_BYTES", "600000"))   # лимит запроса для страницы; для моделей с окном 200 тыс. токенов около 600 КБ кириллицы
MAX_OUTPUT_TOKENS = int(os.environ.get("MAX_OUTPUT_TOKENS", "16000"))
MODELS = {
    "complex": os.environ.get("MODEL_COMPLEX", "claude-opus-5-5"),
    "default": os.environ.get("MODEL_DEFAULT", "claude-sonnet-5-5"),
    "quick": os.environ.get("MODEL_QUICK", "claude-haiku-5-5"),
}
BUILD = os.path.join(ROOT, "webapp", "build.py")
PAGE = os.path.join(HERE, "page.html") if os.path.exists(os.path.join(HERE, "page.html")) else os.path.join(ROOT, "webapp", "page.html")
LOCK = threading.Lock()
STATS = {"requests": 0, "in_bytes": 0, "out_chars": 0}


def build_page():
    """В репозитории страница пересобирается при каждом запуске; в готовой поставке (рядом лежит page.html) сборка не нужна."""
    if os.path.exists(BUILD) and not os.path.exists(os.path.join(HERE, "page.html")):
        subprocess.run([sys.executable, BUILD], check=True, cwd=ROOT, stdout=subprocess.DEVNULL)


def page_html():
    html = open(PAGE, encoding="utf-8").read()
    shim = open(os.path.join(HERE, "shim.js"), encoding="utf-8").read().replace("__MAX_PROMPT_BYTES__", str(MAX_PROMPT_BYTES))
    tag = "<script>" + shim + "</script>"
    i = html.find("<script")
    return (html[:i] + tag + html[i:]) if i >= 0 else (tag + html)


def classify(status, body):
    """Код ошибки для страницы: prompt_too_large, rate_limited, not_granted или прочее."""
    msg = ""
    try:
        msg = json.loads(body).get("error", {}).get("message", "")
    except Exception:
        msg = body[:200] if isinstance(body, str) else ""
    low = msg.lower()
    if status == 413 or "too long" in low or "too large" in low or "exceed" in low and "token" in low:
        return "prompt_too_large", msg
    if status == 429:
        return "rate_limited", msg
    if status in (401, 403):
        return "not_granted", "Ключ API не принят или нет доступа к модели: " + msg
    if status == 400 and "credit" in low:
        return "not_granted", "Недостаточно средств на счёте API: " + msg
    return "api_error", "ответ API " + str(status) + ": " + msg


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # без содержимого запросов
        pass

    def _send(self, code, body, ctype="text/html; charset=utf-8"):
        b = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.split("?")[0] in ("/", "/index.html"):
            try:
                self._send(200, page_html())
            except Exception as e:
                self._send(500, "Не удалось собрать страницу: %s" % e, "text/plain; charset=utf-8")
        elif self.path == "/api/status":
            self._send(200, json.dumps({"key": bool(API_KEY), "models": MODELS, "stats": STATS}), "application/json")
        else:
            self._send(404, "not found", "text/plain; charset=utf-8")

    def _line(self, obj):
        self.wfile.write(json.dumps(obj, ensure_ascii=False).encode("utf-8") + b"\n")
        self.wfile.flush()

    def do_POST(self):
        if self.path != "/api/sample":
            return self._send(404, "not found", "text/plain; charset=utf-8")
        n = int(self.headers.get("Content-Length") or 0)
        req = json.loads(self.rfile.read(n).decode("utf-8"))
        prompt, tier = req.get("prompt", ""), req.get("tier", "default")
        model = MODELS.get(tier, MODELS["default"])
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
        except (BrokenPipeError, ConnectionResetError):
            return
        self.close_connection = True
        if not API_KEY:
            return self._line({"error": "not_granted", "message": "Не задан ключ API: укажите ANTHROPIC_API_KEY (см. local/README.md)"})
        body = json.dumps({"model": model, "max_tokens": MAX_OUTPUT_TOKENS, "stream": True,
                           "messages": [{"role": "user", "content": prompt}]}).encode("utf-8")
        r = urllib.request.Request(BASE + "/v1/messages", data=body, method="POST", headers={
            "x-api-key": API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
        t0, out_chars, stop = time.time(), 0, ""
        try:
            with urllib.request.urlopen(r, timeout=900) as resp:
                self._line({"meta": {"tier": tier, "model": model}})
                ev = ""
                for raw in resp:
                    line = raw.decode("utf-8", "replace").rstrip("\r\n")
                    if line.startswith("event:"):
                        ev = line[6:].strip()
                    elif line.startswith("data:"):
                        try:
                            d = json.loads(line[5:].strip())
                        except Exception:
                            continue
                        if ev == "message_start":
                            m = d.get("message", {}).get("model")
                            if m:
                                self._line({"meta": {"tier": tier, "model": m}})
                        elif ev == "content_block_delta" and d.get("delta", {}).get("type") == "text_delta":
                            t = d["delta"].get("text", "")
                            out_chars += len(t)
                            self._line({"t": t})
                        elif ev == "message_delta":
                            stop = d.get("delta", {}).get("stop_reason") or stop
                        elif ev == "error":
                            et = d.get("error", {}).get("type", "")
                            code = "rate_limited" if "rate" in et else "overloaded"
                            return self._line({"error": code, "message": d.get("error", {}).get("message", et)})
            if stop == "max_tokens":
                self._line({"t": "\n\n[Ответ обрезан по лимиту длины. Увеличьте MAX_OUTPUT_TOKENS в local/.env или разберите документы по частям.]"})
        except urllib.error.HTTPError as e:
            code, msg = classify(e.code, e.read().decode("utf-8", "replace"))
            try:
                self._line({"error": code, "message": msg})
            except Exception:
                pass
        except (BrokenPipeError, ConnectionResetError):
            return  # страница остановила запрос
        except Exception as e:
            try:
                self._line({"error": "network", "message": "нет связи с API: %s" % e})
            except Exception:
                pass
        finally:
            with LOCK:
                STATS["requests"] += 1
                STATS["in_bytes"] += len(prompt.encode("utf-8"))
                STATS["out_chars"] += out_chars
            sys.stderr.write("запрос: %s, вход %d КБ, ответ %d знаков, %.0f с, остановка: %s\n" % (model, len(prompt.encode("utf-8")) // 1024, out_chars, time.time() - t0, stop or "-"))


def main():
    build_page()
    if not API_KEY:
        sys.stderr.write("ВНИМАНИЕ: ключ API не задан. Создайте local/.env со строкой ANTHROPIC_API_KEY=... (см. local/README.md)\n")
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    sys.stderr.write("Страница: http://127.0.0.1:%d  (остановка: Ctrl+C)\nМодели: %s\nЛимит запроса: %d КБ, ответ до %d токенов\n"
                     % (PORT, MODELS, MAX_PROMPT_BYTES // 1024, MAX_OUTPUT_TOKENS))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
