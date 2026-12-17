/* Подмена встроенных возможностей Claude Artifact для локального запуска.
   Страница вызывает window.claude.use("sample") и window.claude.use("downloads").
   Здесь «sample» отправляет запрос на локальный сервер (/api/sample), а он обращается к API Claude с ключом из окружения.
   Ключ в браузер не попадает. */
(function () {
  function mkErr(code, message) { var e = new Error(message || code); e.code = code; return e; }
  var LIMITS = { maxPromptBytes: __MAX_PROMPT_BYTES__ };

  async function sample(input, opts) {
    opts = opts || {};
    var ctrl = new AbortController();
    if (opts.signal) {
      if (opts.signal.aborted) throw mkErr("cancelled", "Остановлено");
      opts.signal.addEventListener("abort", function () { ctrl.abort(); });
    }
    var resp;
    try {
      resp = await fetch("/api/sample", {
        method: "POST", headers: { "Content-Type": "application/json" }, signal: ctrl.signal,
        body: JSON.stringify({ prompt: typeof input === "string" ? input : JSON.stringify(input), tier: opts.modelTier || "default" })
      });
    } catch (e) {
      if (ctrl.signal.aborted) throw mkErr("cancelled", "Остановлено");
      throw mkErr("network", "нет связи с локальным сервером (он запущен?)");
    }
    if (!resp.ok || !resp.body) throw mkErr("server", "локальный сервер ответил кодом " + resp.status);
    var reader = resp.body.getReader(), dec = new TextDecoder("utf-8"), buf = "", text = "", info = {}, err = null;
    // Страница при каждом onText заново отрисовывает отчёт, поэтому обновления не чаще раза в 300 мс (иначе длинный ответ подвешивает вкладку).
    var last = 0, timer = null, finished = false;
    function push() {
      if (typeof opts.onText !== "function" || finished) return;
      var now = Date.now();
      if (now - last >= 300) { last = now; try { opts.onText({ text: text }); } catch (e) {} }
      else if (!timer) timer = setTimeout(function () { timer = null; if (finished) return; last = Date.now(); try { opts.onText({ text: text }); } catch (e) {} }, 300 - (now - last));
    }
    function stop() { finished = true; if (timer) { clearTimeout(timer); timer = null; } }
    function handle(line) {
      if (!line.trim()) return;
      var m; try { m = JSON.parse(line); } catch (e) { return; }
      if (m.t) { text += m.t; push(); }
      else if (m.meta) info = m.meta;
      else if (m.error) err = m;
    }
    try {
      for (;;) {
        var r = await reader.read();
        if (r.done) break;
        buf += dec.decode(r.value, { stream: true });
        var i;
        while ((i = buf.indexOf("\n")) >= 0) { handle(buf.slice(0, i)); buf = buf.slice(i + 1); }
      }
      buf += dec.decode(); handle(buf);
      stop();
    } catch (e) {
      stop();
      if (ctrl.signal.aborted) throw mkErr("cancelled", "Остановлено");
      throw mkErr("network", "соединение с локальным сервером прервано");
    }
    if (err) throw mkErr(err.error, err.message || err.error);
    return { text: text, modelTierApplied: info.tier || opts.modelTier || "", modelApplied: info.model || "" };
  }
  sample.limits = async function () { return LIMITS; };

  var downloads = {
    save: async function (o) {
      var data = o.data, blob = new Blob([data], { type: typeof data === "string" ? "text/markdown;charset=utf-8" : "application/octet-stream" });
      var a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = o.filename; document.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 1500);
      return { status: "saved" };
    }
  };

  window.claude = { use: async function (name) {
    if (name === "sample") return sample;
    if (name === "downloads") return downloads;
    throw mkErr("not_granted", "возможность " + name + " не поддерживается локальной версией");
  } };
})();
