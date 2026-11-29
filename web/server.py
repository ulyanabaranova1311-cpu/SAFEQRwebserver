"""Веб-сервер SAFEQR. Только стандартная библиотека Python + OpenCV/NumPy + ваши core/*.

Запуск из корня проекта:   python3 -m web.server
"""
import ipaddress
import json
import mimetypes
import os
import socket
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urljoin, urlparse

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.analyzer import analyze          # noqa: E402
from core.glossary import hint_for         # noqa: E402
from core.scanner import decode_image      # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"
MAX_UPLOAD = 6 * 1024 * 1024
MAX_JSON = 16 * 1024
MAX_TEXT = 4000
LEVEL_TEXT = {"safe": "БЕЗОПАСНО", "warn": "ОСТОРОЖНО", "danger": "ОПАСНО"}

mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("font/ttf", ".ttf")


class ApiError(Exception):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code, self.detail = code, detail


# ---------- результат -> JSON ----------
def serialize(res) -> dict:
    checks = []
    for c in res.checks:
        h = hint_for(c.title)
        checks.append({"status": c.status, "title": c.title, "why": c.why,
                       "hint": {"term": h[0], "text": h[1]} if h else None})
    return {
        "kind": res.kind, "group": res.group, "raw": res.raw, "score": res.score,
        "title": res.title, "summary": res.summary, "level": res.level,
        "level_text": LEVEL_TEXT[res.level],
        "details": [list(d) for d in res.details],
        "checks": checks, "advice": list(res.advice), "url": res.url,
    }


# ---------- ограничение частоты (на один IP) ----------
_hits = defaultdict(deque)
_hits_lock = threading.Lock()


def rate_limit(ip: str, per_minute: int):
    now = time.time()
    with _hits_lock:
        q = _hits[ip]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= per_minute:
            raise ApiError(429, "Слишком много запросов, подождите минуту.")
        q.append(now)


# ---------- безопасное раскрытие сокращённых ссылок ----------
def _is_public(host: str) -> bool:
    """Защита от SSRF: сервер не должен ходить во внутреннюю сеть."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    return all(ipaddress.ip_address(i[4][0]).is_global for i in infos)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def safe_expand(url: str, max_hops: int = 6, timeout: int = 6) -> str:
    opener = urllib.request.build_opener(_NoRedirect)
    current = url
    for _ in range(max_hops):
        p = urlparse(current)
        if p.scheme not in ("http", "https") or not p.hostname or not _is_public(p.hostname):
            return ""
        req = urllib.request.Request(current, method="HEAD", headers={"User-Agent": "SAFEQR/1.0"})
        try:
            with opener.open(req, timeout=timeout) as resp:
                return resp.geturl()
        except urllib.error.HTTPError as e:
            loc = e.headers.get("Location")
            if e.code in (301, 302, 303, 307, 308) and loc:
                current = urljoin(current, loc)
                continue
            return current
        except Exception:
            return ""
    return current


# ---------- обработчики API ----------
def api_analyze(data: dict) -> dict:
    try:
        return serialize(analyze(_text(data)))
    except ValueError as e:
        raise ApiError(422, str(e) or "Некорректные данные. Проверьте формат и попробуйте снова.") from e


def api_expand(data: dict) -> dict:
    original = _text(data).strip()
    final = safe_expand(original)
    if not final:
        raise ApiError(502, "Не удалось раскрыть ссылку.")
    out = {"original": original, "final": final,
           "changed": final.rstrip("/") != original.rstrip("/")}
    if out["changed"]:
        res = analyze(final)
        res.details.insert(0, ("Раскрыто из", original))
        out["result"] = serialize(res)
    return out


def api_scan(raw: bytes) -> dict:
    img = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        raise ApiError(400, "Не удалось прочитать изображение.")
    h, w = img.shape[:2]
    if max(h, w) > 2400:  # фото с камеры бывают огромными
        k = 2400 / max(h, w)
        img = cv2.resize(img, None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    text = decode_image(img)
    if not text:
        raise ApiError(422, "QR-код на изображении не найден. Попробуйте более чёткое фото или скриншот.")
    try:
        return serialize(analyze(text))
    except ValueError as e:
        raise ApiError(422, str(e) or "QR-код считан, но данные имеют некорректный формат.") from e


def _text(data) -> str:
    t = data.get("text") if isinstance(data, dict) else None
    if not isinstance(t, str) or not t.strip():
        raise ApiError(400, "Пустой запрос.")
    if len(t) > MAX_TEXT:
        raise ApiError(413, "Слишком длинный текст.")
    return t


class Handler(BaseHTTPRequestHandler):
    server_version = "SAFEQR"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass  # тишина в терминале; ошибки печатаем сами

    # --- утилиты ---
    def client_ip(self) -> str:
        fwd = self.headers.get("X-Forwarded-For")
        return fwd.split(",")[0].strip() if fwd else self.client_address[0]

    def send_bytes(self, code, body: bytes, ctype: str, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, code, obj):
        self.send_bytes(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                        "application/json; charset=utf-8", {"Cache-Control": "no-store"})

    # --- GET / HEAD: статика ---
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/healthz":
            return self.send_json(200, {"ok": True})
        rel = "index.html" if path in ("", "/") else path.lstrip("/")
        f = (STATIC / rel).resolve()
        try:
            f.relative_to(STATIC.resolve())      # защита от ../
        except ValueError:
            return self.send_json(404, {"detail": "Не найдено."})
        if not f.is_file():
            return self.send_json(404, {"detail": "Не найдено."})
        ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype.endswith("json"):
            ctype += "; charset=utf-8"
        cache = "no-cache" if f.suffix in (".html", ".js", ".css") else "public, max-age=86400"
        self.send_bytes(200, f.read_bytes(), ctype, {"Cache-Control": cache})

    do_HEAD = do_GET

    # --- POST: API ---
    def do_POST(self):
        path = urlparse(self.path).path
        try:
            routes = {"/api/analyze": (40, MAX_JSON), "/api/expand": (15, MAX_JSON), "/api/scan": (60, MAX_UPLOAD)}
            if path not in routes:
                raise ApiError(404, "Не найдено.")
            per_min, limit = routes[path]
            rate_limit(self.client_ip(), per_min)
            try:
                n = int(self.headers.get("Content-Length", ""))
            except ValueError:
                raise ApiError(411, "Не указан размер запроса.")
            if n <= 0:
                raise ApiError(400, "Пустой запрос.")
            if n > limit:
                self.close_connection = True
                raise ApiError(413, "Слишком большой запрос (для фото максимум 6 МБ).")
            body = self.rfile.read(n)
            if path == "/api/scan":
                out = api_scan(body)
            else:
                try:
                    data = json.loads(body.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    raise ApiError(400, "Некорректный запрос.")
                out = api_analyze(data) if path == "/api/analyze" else api_expand(data)
            self.send_json(200, out)
        except ApiError as e:
            self.send_json(e.code, {"detail": e.detail})
        except Exception:
            traceback.print_exc()
            self.send_json(500, {"detail": "Внутренняя ошибка сервера."})


def main():
    env_port = os.environ.get("PORT")
    ports = [int(env_port)] if env_port else list(range(8000, 8011))
    httpd = None
    for port in ports:
        try:
            httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
            break
        except OSError:
            print(f"Порт {port} занят, пробую следующий...")
    if httpd is None:
        sys.exit("Не удалось занять порт. Закройте другие запущенные серверы (Ctrl+C) и повторите.")
    httpd.daemon_threads = True
    port = httpd.server_address[1]
    print("\nSAFEQR запущен.")
    print(f"Откройте в браузере: http://localhost:{port}")
    print("Остановить сервер: Ctrl+C\n")
    if not env_port:
        threading.Timer(1.0, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nОстановлено.")


if __name__ == "__main__":
    main()
