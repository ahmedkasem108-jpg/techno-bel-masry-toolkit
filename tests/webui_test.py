#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار الواجهة المحلية من غير متصفح: بيشغّل السيرفر ويجرّب الـAPI.

    python3 tests/webui_test.py
"""
import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORT = 8765


def wait_port(port: int, timeout: float = 20.0) -> bool:
    started = time.time()
    while time.time() - started < timeout:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.2)
    return False


def get(url: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def multipart(fields: dict, files: list) -> tuple[bytes, str]:
    boundary = "----technomakertest"
    out = []
    for name, value in fields.items():
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
                   .encode("utf-8") + str(value).encode("utf-8") + b"\r\n")
    for name, filename, data in files:
        out.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
                   f'filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'
                   .encode("utf-8") + data + b"\r\n")
    out.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(out), f"multipart/form-data; boundary={boundary}"


def main() -> int:
    proc = subprocess.Popen(
        [sys.executable, "techno_maker.py", "--no-browser", "--port", str(PORT),
         "--tool-dir", str(ROOT)],
        cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        if not wait_port(PORT):
            print("✗ السيرفر مافتحش")
            print(proc.stdout.read()[:800] if proc.stdout else "")
            return 1

        status, body = get(f"http://127.0.0.1:{PORT}/")
        print(f"/ → {status}, {len(body)} بايت")
        assert status == 200 and b"<html" in body.lower(), "الصفحة مش راجعة"

        status, body = get(f"http://127.0.0.1:{PORT}/api/config")
        cfg = json.loads(body)
        print("config keys:", sorted(cfg)[:6], "…")
        assert "watermark" in cfg, "الإعدادات مش راجعة"

        status, body = get(f"http://127.0.0.1:{PORT}/fonts/Cairo.ttf")
        print(f"/fonts/Cairo.ttf → {status}, {len(body)} بايت")
        assert status == 200 and len(body) > 10000, "الخط مش متحمّل"

        status, body = get(f"http://127.0.0.1:{PORT}/api/state?since=0")
        state = json.loads(body)
        print("state:", state["busy"], state["status"])
        assert state["busy"] is False

        payload = {"text": "تجربة الواجهة\nأول نقطة\nتاني نقطة\nتالت نقطة",
                   "watermark": "تكنو بالمصري", "wm_on": True, "wm_pos": "middle",
                   "wm_size": "large", "bg_mode": "per-scene", "bg_on": False,
                   "screen_on": False, "screen_in": "all", "screen_frame": "auto",
                   "audio_mode": "none", "labels": True, "fixed_title": True}
        files = [
            ("bg", "bg-one.png", b"\x89PNG\r\n\x1a\n" + b"0" * 200),
            ("logo", "logo.png", b"\x89PNG\r\n\x1a\n" + b"1" * 100),
            ("wavs", "s02.wav", b"RIFF" + b"2" * 300),
            ("wavs", "s01.wav", b"RIFF" + b"1" * 300),
        ]
        payload["bg_on"] = True
        body, ctype = multipart({"payload": json.dumps(payload, ensure_ascii=False)}, files)
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/run", data=body,
                                     headers={"Content-Type": ctype})
        with urllib.request.urlopen(req, timeout=30) as resp:
            started = json.loads(resp.read())
        print("run →", started)
        assert started.get("ok") is True, "التشغيل ما بدأش"

        lines = 0
        final = None
        for _ in range(40):
            time.sleep(0.5)
            status, body = get(f"http://127.0.0.1:{PORT}/api/state?since={lines}")
            state = json.loads(body)
            lines += len(state["lines"])
            if not state["busy"]:
                final = state
                break
        print("final:", (final or {}).get("status"))
        if final and final.get("error"):
            print("error (متوقع هنا لأن مفيش node_modules):", final["error"].split("\n")[0][:120])
        assert final is not None, "الوظيفة ما خلصتش"
        assert final["busy"] is False

        status, body = get(f"http://127.0.0.1:{PORT}/api/state?since=0")
        print("إجمالي سطور اللوج:", len(json.loads(body)["lines"]))

        uploads = sorted((ROOT / "uploads").glob("*"))
        latest = uploads[-1] if uploads else None
        assert latest is not None, "مفيش مجلد رفع"
        names = sorted(p.name for p in latest.rglob("*") if p.is_file())
        print("ملفات اترفعت:", names)
        assert "bg-one.png" in names and "logo.png" in names, "الصور مش اترفعت"
        assert (latest / "wavs" / "s01.wav").is_file() and (latest / "wavs" / "s02.wav").is_file(), \
            "ملفات الصوت مش اتسمّت بالترتيب"
        print("PASS")
        return 0
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
