"use strict";
/* SAFEQR (веб): тот же интерфейс, что и в настольной версии. Любой текст из QR выводится
   только через textContent / текстовые узлы: содержимое кода контролирует злоумышленник. */

const $ = id => document.getElementById(id);
const COLORS = {safe: "#3DDC97", warn: "#FFB020", danger: "#FF5A5F"};
const LEVEL_TEXT = {safe: "БЕЗОПАСНО", warn: "ОСТОРОЖНО", danger: "ОПАСНО"};
const STATUS = {ok: ["ПРОЙДЕНО", "#3DDC97"], info: ["К СВЕДЕНИЮ", "#D9C7A8"],
                warn: ["ВНИМАНИЕ", "#FFB020"], danger: ["ОПАСНО", "#FF5A5F"]};
const LEGEND = [["0–19", "БЕЗОПАСНО", "safe", "Явных признаков обмана нет."],
  ["20–49", "ОСТОРОЖНО", "warn", "Есть признаки, которым стоит уделить внимание."],
  ["50–100", "ОПАСНО", "danger", "Серьёзные признаки мошенничества, не продолжайте."]];
const TIPS = [
  "Банк никогда не просит назвать код из СМС. Если просят, это мошенники, даже если они знают ваше имя.",
  "QR-код в кафе или на парковке мог быть наклеен поверх настоящего. Сверяйте получателя перед оплатой.",
  "Настоящий приз не требует предоплаты, комиссии или «страховки». Просят заплатить вперёд — это обман.",
  "Сокращённые ссылки прячут адрес. Раскройте её в SAFEQR, прежде чем нажимать.",
  "Спешка главный приём мошенников. Остановитесь, положите трубку и перезвоните в банк сами.",
  "Переводы по реквизитам почти нельзя вернуть. Если сомневаетесь, запросите реквизиты у получателя лично.",
];
const HKEY = "safeqr.history.v2";
const SVGNS = "http://www.w3.org/2000/svg";

let activeTab = "home", current = null, history = [], browserUrl = "", browserReturn = "result";
const panels = [];

// ---------- помощники ----------
function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") e.className = v;
    else if (k === "style") e.style.cssText = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) e.setAttribute(k, v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) e.append(c);
  return e;
}
const rgba = (hex, a) => {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${n >> 16}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
};
const short = (t, n = 42) => { t = t.replace(/\n/g, " "); return t.length <= n ? t : t.slice(0, n - 1) + "…"; };
function toast(msg) {
  const t = $("toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast._t); toast._t = setTimeout(() => { t.hidden = true; }, 4200);
}
function arc(size, r, stroke, pct, color, track) {
  const c = size / 2, len = 2 * Math.PI * r;
  const svg = document.createElementNS(SVGNS, "svg");
  svg.setAttribute("width", size); svg.setAttribute("height", size);
  const mk = (stroke_, dash) => {
    const el = document.createElementNS(SVGNS, "circle");
    for (const [k, v] of Object.entries({cx: c, cy: c, r, fill: "none", stroke: stroke_,
      "stroke-width": stroke, "stroke-linecap": "round", ...(dash ? {"stroke-dasharray": `${len * dash} ${len}`} : {})}))
      el.setAttribute(k, v);
    return el;
  };
  svg.append(mk(track), ...(pct > 0 ? [mk(color, pct / 100)] : []));
  return svg;
}

// ---------- запросы ----------
async function api(path, opts) {
  let r;
  try { r = await fetch(path, opts); }
  catch { throw new Error("Нет соединения с сервером."); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Ошибка сервера.");
  return data;
}
const scanReq = blob => ({method: "POST", headers: {"Content-Type": blob.type || "application/octet-stream"}, body: blob});
const postText = (path, text) => api(path, {method: "POST",
  headers: {"Content-Type": "application/json"}, body: JSON.stringify({text})});

// ---------- история и статистика ----------
function loadHistory() { try { history = JSON.parse(localStorage.getItem(HKEY)) || []; } catch { history = []; } }
function saveHistory() { try { localStorage.setItem(HKEY, JSON.stringify(history.slice(0, 60))); } catch {} }
function addResult(res) {
  history.unshift({raw: res.raw, level: res.level, kind: res.kind, group: res.group});
  history = history.slice(0, 60);
  saveHistory(); refreshAll();
}
function historyRow(it) {
  const color = COLORS[it.level];
  return h("div", {class: "row", onclick: () => reopen(it.raw)},
    h("span", {class: "d", style: `background:${color}`}),
    h("div", {class: "c"},
      h("div", {class: "top", style: `color:${color}`}, `${LEVEL_TEXT[it.level]}  ·  ${it.kind}`),
      h("div", {class: "muted txt"}, short(it.raw))));
}
function refreshAll() {
  document.querySelectorAll(".box").forEach(box => {
    const g = box.dataset.group, n = +box.dataset.limit;
    const shown = history.filter(r => !g || r.group === g).slice(0, n);
    box.replaceChildren(...(shown.length ? shown.map(historyRow)
      : [h("div", {class: "muted"}, "Пока пусто. Результаты ваших проверок появятся здесь.")]));
  });
  const total = history.length, safe = history.filter(r => r.level === "safe").length;
  const pct = total ? Math.round(safe / total * 100) : 100;
  $("stTotal").textContent = total; $("stSafe").textContent = safe; $("stBad").textContent = total - safe;
  $("ringSlot").replaceChildren(h("div", {class: "ring"},
    arc(104, 43, 11, pct, "#FF9A2E", "rgba(255,255,255,.15)"), h("div", {class: "t"}, pct + "%")));
}
$("btnClear").onclick = () => { if (confirm("Очистить историю?")) { history = []; saveHistory(); refreshAll(); } };

// ---------- навигация ----------
function switchTab(name) {
  activeTab = name;
  panels.forEach(p => p.stop());
  document.querySelectorAll(".page[id^=p-]").forEach(p => { p.hidden = p.id !== "p-" + name; });
  document.querySelectorAll(".tab").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
  $("views").scrollTop = 0;
}
document.querySelectorAll(".tab").forEach(b => b.onclick = () => switchTab(b.dataset.tab));
document.querySelectorAll("[data-go]").forEach(b => b.onclick = () => switchTab(b.dataset.go));
$("btnBack").onclick = () => switchTab(activeTab);
$("browserBack").onclick = () => showResult(current);
function normalizeWebUrl(value) {
  let raw = String(value || "").trim();
  if (!raw) return "";
  if (!/^https?:\/\//i.test(raw)) raw = "https://" + raw;
  try { const u = new URL(raw); if (!/^https?:$/.test(u.protocol)) return ""; return u.href; }
  catch { return ""; }
}
function domainOf(url) { try { return new URL(url).hostname.toLowerCase(); } catch { return ""; } }
function setBrowserCheck(message, kind = "info") {
  const el = $("browserCheck"); el.textContent = message; el.className = "browserCheck " + kind;
}
async function browserPreflight(url, openAfter = true) {
  const normalized = normalizeWebUrl(url);
  if (!normalized) return toast("Это не веб-ссылка HTTP/HTTPS.");
  setBrowserCheck("Проверяем адрес и перенаправления…", "loading");
  $("browserDomain").textContent = "АДРЕС: " + domainOf(normalized);
  try {
    // Existing SAFEQR endpoint follows a limited chain of redirects and checks public addresses.
    const data = await postText("/api/expand", normalized);
    const finalUrl = normalizeWebUrl(data.final) || normalized;
    const changed = domainOf(normalized) !== domainOf(finalUrl);
    if (changed) {
      setBrowserCheck("Внимание: ссылка перенаправляет на другой домен: " + domainOf(finalUrl) + ". Проверьте его перед продолжением.", "warn");
      $("browserDomain").textContent = "ИЗНАЧАЛЬНЫЙ: " + domainOf(normalized) + " → ПОСЛЕ ПЕРЕХОДА: " + domainOf(finalUrl);
      if (openAfter && !confirm("Ссылка перенаправляет на другой домен: " + domainOf(finalUrl) + "\n\nОткрыть его в SAFEQR?")) return;
    } else {
      setBrowserCheck("Проверка перенаправлений завершена. Это не гарантирует безопасность сайта.", "ok");
      $("browserDomain").textContent = "АДРЕС: " + domainOf(finalUrl);
    }
    if (openAfter) {
      browserUrl = finalUrl;
      $("browserAddress").value = finalUrl;
      $("browserFrame").src = finalUrl;
    }
  } catch (e) {
    setBrowserCheck("Не удалось проверить перенаправления. Открывайте только если доверяете адресу.", "warn");
    if (openAfter && confirm("Не удалось проверить цепочку перенаправлений. Открыть адрес всё равно?")) {
      browserUrl = normalized; $("browserAddress").value = normalized; $("browserFrame").src = normalized;
    }
  }
}
function openSafeQRBrowser(url) {
  const normalized = normalizeWebUrl(url);
  if (!normalized) return toast("Это не веб-ссылка HTTP/HTTPS.");
  $("browserAddress").value = normalized;
  $("browserFrame").removeAttribute("src");
  document.querySelectorAll(".page[id^=p-]").forEach(p => { p.hidden = p.id !== "p-browser"; });
  $("views").scrollTop = 0;
  browserPreflight(normalized, true);
}
function browserNavigate() { browserPreflight($("browserAddress").value, true); }
$("browserGo").onclick = browserNavigate;
$("browserAddress").addEventListener("keydown", e => { if (e.key === "Enter") browserNavigate(); });
$("browserReload").onclick = () => { if (browserUrl) $("browserFrame").src = browserUrl; };
$("browserExternal").onclick = () => { if (browserUrl) window.open(browserUrl, "_blank", "noopener,noreferrer"); };

// кнопки «ВСТАВИТЬ» / «ПРОВЕРИТЬ» у текстовых полей
document.querySelectorAll("[data-paste]").forEach(b => b.onclick = async () => {
  try { $(b.dataset.paste).value = (await navigator.clipboard.readText()).trim(); }
  catch { toast("Не удалось получить текст из буфера. Вставьте его в поле вручную."); }
});
document.querySelectorAll("[data-check]").forEach(b => b.onclick = () => {
  const t = $(b.dataset.check).value.trim(); if (t) handleText(t);
});
$("linkInput").addEventListener("keydown", e => { if (e.key === "Enter") { const t = e.target.value.trim(); if (t) handleText(t); } });

// ---------- анализ ----------
async function handleText(text) {
  try { const res = await postText("/api/analyze", text); addResult(res); showResult(res); }
  catch (e) { toast(e.message); }
}
async function reopen(raw) {   // из истории: показать, не дублируя запись
  try { showResult(await postText("/api/analyze", raw)); } catch (e) { toast(e.message); }
}

// ---------- сканер (камера, файл, буфер) ----------
function makeScanPanel(slot, hint, camText) {
  let stream = null, running = false, objUrl = null;
  const corners = (() => {
    const s = document.createElementNS(SVGNS, "svg");
    s.setAttribute("class", "corners"); s.setAttribute("viewBox", "0 0 346 220");
    const p = document.createElementNS(SVGNS, "path");
    p.setAttribute("d", "M56 20H20V56M290 20H326V56M20 164V200H56M326 164V200H290");
    p.setAttribute("fill", "none"); p.setAttribute("stroke", "#FF8A1F");
    p.setAttribute("stroke-width", "5"); p.setAttribute("stroke-linecap", "round"); p.setAttribute("stroke-linejoin", "round");
    s.append(p); return s;
  })();
  const placeholder = () => h("div", null, ...hint.flatMap((l, i) => i ? [h("br"), l] : [l]));
  const preview = h("div", {class: "preview"}, placeholder(), corners);
  const setMedia = node => { preview.replaceChildren(node, corners); };
  const btnCam = h("button", {class: "primary"}, camText);
  const file = h("input", {type: "file", accept: "image/*", hidden: ""});
  const btnFile = h("button", {class: "secondary"}, "ФАЙЛ");
  const btnClip = h("button", {class: "secondary"}, "ИЗ БУФЕРА");

  function stop() {
    running = false;
    if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; }
    btnCam.textContent = camText;
  }
  async function feed(blob) {
    stop();
    if (objUrl) URL.revokeObjectURL(objUrl);
    objUrl = URL.createObjectURL(blob);
    setMedia(h("img", {src: objUrl, alt: ""}));
    try { const res = await api("/api/scan", scanReq(blob)); addResult(res); showResult(res); }
    catch (e) { toast(e.message); }
  }
  async function start() {
    if (!navigator.mediaDevices?.getUserMedia) return toast("Камера недоступна. Проверьте разрешение в настройках или загрузите изображение.");
    panels.forEach(p => { if (p !== api_) p.stop(); });
    try { stream = await navigator.mediaDevices.getUserMedia({video: {facingMode: {ideal: "environment"}}, audio: false}); }
    catch { return toast("Камера недоступна. Проверьте разрешение в настройках или загрузите изображение."); }
    const video = h("video", {playsinline: "", autoplay: ""});
    video.muted = true; video.srcObject = stream;
    try { await video.play(); } catch {}
    setMedia(video); btnCam.textContent = "ОСТАНОВИТЬ"; running = true;
    let native = null;
    try { if ("BarcodeDetector" in window) native = new BarcodeDetector({formats: ["qr_code"]}); } catch {}
    const canvas = document.createElement("canvas");
    let busy = false;
    const tick = async () => {
      if (!running) return;
      if (!busy && video.videoWidth) {
        busy = true;
        try {
          if (native) {
            const codes = await native.detect(video);
            if (codes.length) { stop(); return handleText(codes[0].rawValue); }
          } else {
            // iPhone и др.: кадр уходит на сервер и разбирается вашим scanner.py
            canvas.width = 800; canvas.height = Math.round(800 * video.videoHeight / video.videoWidth);
            canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
            const blob = await new Promise(r => canvas.toBlob(r, "image/jpeg", 0.8));
            const r = await fetch("/api/scan", scanReq(blob));
            if (r.ok) { const res = await r.json(); stop(); addResult(res); return showResult(res); }
            await new Promise(res => setTimeout(res, 1500));
          }
        } catch {}
        busy = false;
      }
      if (running) requestAnimationFrame(tick);
    };
    tick();
  }
  btnCam.onclick = () => running ? stop() : start();
  btnFile.onclick = () => file.click();
  file.onchange = () => { const f = file.files[0]; file.value = ""; if (f) feed(f); };
  btnClip.onclick = async () => {
    try {
      for (const it of await navigator.clipboard.read()) {
        const type = it.types.find(t => t.startsWith("image/"));
        if (type) return feed(await it.getType(type));
      }
      toast("В буфере обмена нет изображения. Сделайте скриншот QR-кода и нажмите кнопку снова.");
    } catch { toast("Нет доступа к буферу обмена. Используйте кнопку «ФАЙЛ»."); }
  };
  slot.append(h("div", {class: "scan"}, preview, btnCam, h("div", {class: "btnrow"}, btnFile, btnClip), file));
  const api_ = {stop};
  panels.push(api_);
}
makeScanPanel($("qrPanel"), ["Здесь появится изображение", "с камеры или из файла"], "ВКЛЮЧИТЬ КАМЕРУ");
makeScanPanel($("payPanel"), ["Наведите камеру на платёжный QR", "или загрузите скриншот"], "СКАНИРОВАТЬ ПЛАТЁЖ");

// ---------- экран результата ----------
const label = (text, cls) => h("div", {class: cls}, text);

function alarmCard(c) {
  const [text, color] = STATUS[c.status] || STATUS.info;
  const f = h("div", {class: "alarm", style: `background:${rgba(color, .094)};border:1px solid ${rgba(color, .39)};` +
                                           `border-left:4px solid ${color}`},
    h("span", {class: "spill", style: `color:${color};background:${rgba(color, .15)}`}, text),
    label(c.title, "checkTitle"), label(c.why, "muted"));
  if (c.hint) f.append(h("div", {class: "hint"}, label("СПРАВКА: " + c.hint.term.toUpperCase(), "hintTitle"),
                         label(c.hint.text, "hintText")));
  return f;
}
const okCard = c => h("div", {class: "check okrow"}, h("span", {class: "mk"}, "+"),
  h("div", {class: "bd"}, label(c.title, "checkTitle"), label(c.why, "muted")));
const adviceCard = (i, t) => h("div", {class: "check advrow"}, h("span", {class: "bignum"}, String(i)), label(t, "tx"));

function detailsCard(res) {
  const f = h("div", {class: "check", style: "padding:14px 16px;gap:2px"});
  for (const [k, v] of [...res.details, ["Содержимое кода", res.raw.slice(0, 400)]])
    f.append(label(k.toUpperCase(), "detailKey"), label(v, "detailVal"));
  return f;
}
function legendCard() {
  const f = h("div", {class: "check", style: "padding:14px 16px;gap:8px"});
  for (const [rng, name, level, text] of LEGEND)
    f.append(h("div", {class: "legend"}, h("span", {class: "ld", style: `background:${COLORS[level]}`}),
      h("div", null, h("div", {class: "lt", style: `color:${COLORS[level]}`}, `${rng}  ${name}`), label(text, "muted"))));
  f.append(label("Баллы набираются за каждый найденный признак. Это подсказка, а не гарантия: " +
                 "проверка не может знать намерения владельца кода.", "muted"));
  return f;
}

function renderResult(res) {
  current = res;
  const color = COLORS[res.level], root = $("resBody");
  const alarms = res.checks.filter(c => c.status === "warn" || c.status === "danger");
  const infos = res.checks.filter(c => c.status === "info");
  const oks = res.checks.filter(c => c.status === "ok");
  const out = [];

  const gauge = h("div", {class: "gauge"}, arc(112, 46, 10, Math.max(res.score, 4), color, "rgba(255,255,255,.13)"),
    h("div", {class: "t"}, h("div", {class: "n"}, String(res.score)), h("div", {class: "r"}, "РИСК")));
  out.push(h("div", {class: "verdictCard", style: `background:linear-gradient(to bottom right,${rgba(color, .27)},rgba(255,255,255,.05));` +
                                                 `border:1px solid ${rgba(color, .59)}`},
    h("div", {class: "vtop"}, gauge,
      h("div", {class: "vcol"}, h("div", {class: "verdict", style: `color:${color}`}, LEVEL_TEXT[res.level]),
        label(res.kind, "h2"), label(res.title, "muted"), label(`тревог: ${alarms.length}  ·  в норме: ${oks.length}`, "muted"))),
    label(res.summary, "muted")));

  out.push(label(alarms.length ? `ТРЕВОЖНЫЕ ПРИЗНАКИ  ·  ${alarms.length}` : "ТРЕВОЖНЫЕ ПРИЗНАКИ", "h2"));
  if (alarms.length) alarms.forEach(c => out.push(alarmCard(c)));
  else out.push(h("div", {class: "check", style: "padding:13px 16px 14px"},
    label("Тревожных признаков не найдено. Но всё равно не вводите пароли и данные карты там, где не уверены.", "muted")));
  if (infos.length) { out.push(label("К СВЕДЕНИЮ", "h2")); infos.forEach(c => out.push(alarmCard(c))); }
  if (oks.length) { out.push(label("ЧТО В ПОРЯДКЕ", "h2")); oks.forEach(c => out.push(okCard(c))); }
  out.push(label("ЧТО ДЕЛАТЬ", "h2")); res.advice.forEach((t, i) => out.push(adviceCard(i + 1, t)));
  out.push(label("ДАННЫЕ КОДА", "h2"), detailsCard(res));
  out.push(label("КАК ЧИТАТЬ РЕЗУЛЬТАТ", "h2"), legendCard());

  const copy = h("button", {class: "secondary"}, "КОПИРОВАТЬ");
  copy.onclick = async () => {
    try { await navigator.clipboard.writeText(res.raw); toast("Скопировано."); } catch { toast("Не удалось скопировать."); }
  };
  if (res.group === "link" && res.url) {
    const danger = res.level === "danger";
    const open = h("button", {class: danger ? "secondary" : "primary"}, danger ? "ОТКРЫТЬ В SAFEQR (РИСК)" : "ОТКРЫТЬ В SAFEQR");
    open.onclick = () => {
      if (res.level !== "safe" && !confirm("Ссылка отмечена как потенциально опасная. Всё равно открыть?")) return;
      openSafeQRBrowser(res.url);
    };
    const exp = h("button", {class: "secondary"}, "РАСКРЫТЬ ССЫЛКУ");
    exp.onclick = async () => {
      exp.disabled = true; exp.textContent = "ПРОВЕРКА...";
      try {
        const r = await postText("/api/expand", res.url);
        if (!r.changed) toast("Перенаправлений нет: ссылка ведёт на тот же адрес.");
        else { addResult(r.result); return showResult(r.result); }
      } catch { toast("Не удалось раскрыть ссылку. Проверьте интернет-соединение."); }
      exp.disabled = false; exp.textContent = "РАСКРЫТЬ ССЫЛКУ";
    };
    const share = h("button", {class: "secondary"}, "ПОДЕЛИТЬСЯ");
    share.onclick = async () => {
      try { if (navigator.share) await navigator.share({title: "Проверенная ссылка SAFEQR", url: res.url});
        else { await navigator.clipboard.writeText(res.url); toast("Ссылка скопирована."); } }
      catch (e) { if (e?.name !== "AbortError") toast("Не удалось поделиться ссылкой."); }
    };
    out.push(open, h("div", {class: "btnrow"}, exp, copy), share);
  } else {
    copy.textContent = "КОПИРОВАТЬ СОДЕРЖИМОЕ"; out.push(copy);
  }
  root.replaceChildren(...out);
}
function showResult(res) {
  renderResult(res);
  panels.forEach(p => p.stop());
  document.querySelectorAll(".page[id^=p-]").forEach(p => { p.hidden = p.id !== "p-result"; });
  $("views").scrollTop = 0;
}


// ---------- помощник по сообщениям + доступность ----------
const messageBtn = $("analyzeMessage");
if (messageBtn) messageBtn.onclick = async () => {
  const text = $("messageInput").value.trim();
  if (!text) return toast("Вставьте сообщение или продиктуйте его.");
  if (/\b(?:\d{3,6}|\d{13,19})\b/.test(text) && /код|парол|карта|cvv|cvc|смс|sms/i.test(text)) {
    if (!confirm("В тексте могут быть секретные коды или данные карты. Удалите их перед проверкой. Всё равно продолжить?")) return;
  }
  messageBtn.disabled = true; messageBtn.textContent = "АНАЛИЗИРУЕМ…";
  try {
    const res = await postText("/api/analyze", text);
    addResult(res);
    showMessageAssistant(res);
  } catch (e) { toast(e.message); }
  finally { messageBtn.disabled = false; messageBtn.textContent = "ПРОВЕРИТЬ СООБЩЕНИЕ"; }
};
function showMessageAssistant(res) {
  const slot = $("assistantResult"); if (!slot) return;
  slot.hidden = false; slot.replaceChildren();
  const color = COLORS[res.level] || COLORS.warn;
  const alarms = (res.checks || []).filter(c => ["warn", "danger"].includes(c.status));
  const main = res.level === "danger" ? "Похоже, сообщение может быть опасным." : res.level === "warn" ? "В сообщении есть тревожные признаки." : "Явных признаков мошенничества не найдено.";
  slot.append(h("div", {class:"assistantBubble"},
    h("div", {class:"assistantHeader", style:`color:${color}`}, "SAFEQR · РАЗБОР СООБЩЕНИЯ"),
    h("div", {class:"assistantVerdict"}, main),
    h("div", {class:"muted"}, res.summary || "Оценка выполнена по найденным признакам."),
    h("div", {class:"assistantScore", style:`border-color:${color};color:${color}`}, `Уровень: ${LEVEL_TEXT[res.level]} · ${res.score}/100`)));
  if (alarms.length) {
    slot.append(h("div", {class:"assistantBubble"}, h("b", null,"Что насторожило:"), ...alarms.map(c=>h("div",{class:"assistantBullet"},"• ",c.title," — ",c.why))));
  } else slot.append(h("div", {class:"assistantBubble"}, "Я не заметил типичных тревожных признаков. Но проверка не гарантирует безопасность — особенно если просят перевести деньги или сообщить секретный код."));
  const advice = (res.advice || []).slice(0,5);
  slot.append(h("div", {class:"assistantBubble"}, h("b",null,"Что лучше сделать:"), ...advice.map((a,i)=>h("div",{class:"assistantBullet"},`${i+1}. ${a}`))));
  const speak = h("button", {class:"secondary", onclick:()=>speakText([main,res.summary,...alarms.map(c=>c.title+". "+c.why),"Рекомендации:",...advice].join(" "))}, "🔊 ПРОЧИТАТЬ РЕЗУЛЬТАТ");
  const ask = h("div", {class:"assistantBubble"}, h("b",null,"Нужна дополнительная помощь?"),
    h("div",{class:"btnrow"},
      h("button",{class:"secondary",onclick:()=>speakText("Если просят код из SMS, пароль, данные карты или срочно перевести деньги, не выполняйте просьбу. Позвоните в организацию по официальному номеру." )},"ПРОСЯТ КОД ИЛИ ДЕНЬГИ"),
      h("button", {class:"secondary", onclick:()=>speakText("Не переходите по ссылке из сообщения. Откройте официальный сайт вручную или найдите номер организации самостоятельно.")}, "ЕСТЬ ССЫЛКА")));
  slot.append(speak,ask);
  slot.scrollIntoView({behavior:"smooth",block:"start"});
}
function speakText(text) {
  if (!("speechSynthesis" in window)) return toast("Озвучивание не поддерживается этим браузером.");
  window.speechSynthesis.cancel(); const u=new SpeechSynthesisUtterance(text); u.lang="ru-RU"; u.rate=.88; window.speechSynthesis.speak(u);
}
$("clearMessage")?.addEventListener("click",()=>{ $("messageInput").value=""; $("assistantResult").hidden=true; $("assistantResult").replaceChildren(); });
$("speakTips")?.addEventListener("click",()=>speakText("Если сообщение пугает или торопит: не отвечайте и ничего не нажимайте. Не сообщайте коды, пароли и данные карты. Свяжитесь с организацией по официальному номеру. Попросите близкого человека помочь проверить сообщение."));
$("voiceInput")?.addEventListener("click",()=>{
  const SpeechRecognition=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!SpeechRecognition) return toast("Голосовой ввод недоступен. Используйте диктовку клавиатуры телефона.");
  const rec=new SpeechRecognition(); rec.lang="ru-RU"; rec.interimResults=false; rec.maxAlternatives=1;
  $("voiceInput").textContent="СЛУШАЮ…";
  rec.onresult=e=>{ const t=e.results[0][0].transcript; $("messageInput").value+=($("messageInput").value?" ":"")+t; };
  rec.onerror=()=>toast("Не удалось распознать речь. Проверьте разрешение микрофона.");
  rec.onend=()=>$("voiceInput").textContent="🎙 ДИКТОВАТЬ";
  try{rec.start();}catch{toast("Голосовой ввод уже запущен.");}
});
$("accessToggle")?.addEventListener("click",()=>{document.body.classList.toggle("largeText");const on=document.body.classList.contains("largeText");$("accessToggle").textContent=on?"A−":"A+";toast(on?"Увеличенный текст включён":"Обычный размер текста");});

// ---------- запуск ----------
(function init() {
  const d = new Date(), ordinal = Math.floor(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86400000) + 719163;
  $("tip").textContent = "—  " + TIPS[ordinal % TIPS.length];
  loadHistory(); refreshAll(); switchTab("home");
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
})();
