#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""preflight — يقولك إيه الناقص على جهازك قبل ما تشغّل الأداة.

    python3 commands/preflight.py

بيطلع جدول: كل حاجة موجودة ولا ناقصة، ولو ناقصة بيقول طريقة تثبيتها على
ويندوز/ماك/لينكس. بيرجع بكود 1 لو فيه حاجة مطلوبة ناقصة.
"""
from __future__ import annotations

import os
import importlib.util
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MIN_PYTHON = (3, 10)
MIN_NODE = 22

OK = "\u2713"
BAD = "\u2717"
WARN = "!"


def run(cmd: list[str]) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return (out.stdout or out.stderr).strip().splitlines()[0] if (out.stdout or out.stderr) else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def first_version(text: str) -> str:
    for token in text.replace("v", " ").split():
        if token[:1].isdigit():
            return token
    return ""


class Check:
    def __init__(self, name: str, required: bool, hint: str = ""):
        self.name = name
        self.required = required
        self.hint = hint
        self.ok = False
        self.detail = ""


def main() -> int:
    checks: list[Check] = []

    # 1) بايثون
    c = Check("Python 3.10+", True)
    v = sys.version_info
    c.ok = (v.major, v.minor) >= MIN_PYTHON
    c.detail = f"{v.major}.{v.minor}.{v.micro}"
    c.hint = ("ويندوز: winget install Python.Python.3.12\n"
              "     ماك: brew install python\n"
              "     لينكس: sudo apt install python3 python3-pip")
    checks.append(c)

    # 2) ffmpeg + ffprobe (لازمين لخطوة الصوت بس)
    ff = shutil.which("ffmpeg") or os.environ.get("FFMPEG")
    fp = shutil.which("ffprobe") or os.environ.get("FFPROBE")
    c = Check("ffmpeg + ffprobe (لخطوة الصوت)", False)
    c.ok = bool(ff and fp)
    if c.ok:
        c.detail = first_version(run([ff, "-version"])) or "موجود"
    else:
        c.hint = ("ويندوز: winget install Gyan.FFmpeg\n"
                  "     ماك: brew install ffmpeg\n"
                  "     لينكس: sudo apt install ffmpeg\n"
                  "     أو حدد المسار: export FFMPEG=/path/to/ffmpeg FFPROBE=/path/to/ffprobe")
    checks.append(c)

    # 3) نود ونpm (للرندر)
    node = shutil.which("node")
    npm = shutil.which("npm")
    c = Check(f"Node.js {MIN_NODE}+", True)
    if node:
        nv = first_version(run([node, "--version"]))
        c.detail = f"v{nv}" if nv else "موجود"
        c.ok = bool(nv) and int(nv.split(".")[0]) >= MIN_NODE
    if not c.ok:
        c.hint = ("ويندوز: winget install OpenJS.NodeJS.LTS\n"
                  "     ماك: brew install node\n"
                  "     لينكس: curl -fsSL https://deb.nodesource.com/setup_lts.x | sudo -E bash - && sudo apt install nodejs")
    checks.append(c)

    c = Check("npm", True)
    c.ok = bool(npm)
    if c.ok:
        c.detail = first_version(run([npm, "--version"])) or "موجود"
    else:
        c.hint = "بييجي مع Node.js — ثبّت Node وهو معاه."
    checks.append(c)

    # 4) مكتبات الرندر
    c = Check("مكتبات الرندر (Remotion)", True)
    modules = ROOT / "renderer" / "node_modules" / "remotion"
    c.ok = modules.exists()
    c.detail = "متسطبة" if c.ok else "مش متسطبة"
    if not c.ok:
        c.hint = "cd renderer && npm install"
    checks.append(c)

    # 5) الخطوط (جوه الريبو، مفيش تسطيب مطلوب)
    fonts = list((ROOT / "renderer" / "public" / "fonts").glob("*.ttf"))
    c = Check("خطوط الهوية (Cairo + Noto Kufi)", True)
    c.ok = len(fonts) >= 2
    c.detail = f"{len(fonts)} خط جوه الريبو" if c.ok else "ناقصة من الريبو"
    if not c.ok:
        c.hint = "الخطوط المفروض تكون في renderer/public/fonts — نزّلها تاني من الريبو."
    checks.append(c)

    c = Check("NumPy (لخطوة الصوت)", False)
    c.ok = importlib.util.find_spec("numpy") is not None
    c.hint = "python -m pip install -r requirements-audio.txt"
    checks.append(c)

    # 6) مفتاح الصوت/الكتابة بالموديل
    c = Check("GEMINI_API_KEY (صوت + كاتب Gemini)", False)
    key = os.environ.get("GEMINI_API_KEY", "")
    c.ok = bool(key)
    c.detail = "موجود" if c.ok else "مش موجود"
    if not c.ok:
        c.hint = ("مش لازم لو هتستخدم --writer template و--wavs (صوت جاهز).\n"
                  "     عايزه؟ هاته من https://aistudio.google.com/apikey وحطه:\n"
                  "     ماك/لينكس: export GEMINI_API_KEY=...\n"
                  "     ويندوز: setx GEMINI_API_KEY \"...\"")
    checks.append(c)

    # 7) متصفح للرندر
    c = Check("متصفح Chrome للرندر", False)
    candidates = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser"]
    found = next((shutil.which(b) for b in candidates if shutil.which(b)), None)
    mac = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if not found and mac.exists():
        found = str(mac)
    c.ok = bool(found)
    c.detail = found or "مش موجود"
    if not c.ok:
        c.hint = ("مش إلزامي: Remotion بينزّل Chrome Headless Shell لوحده أول رندر (محتاج إنترنت مرة واحدة).\n"
                  "     لو عندك Chrome: زوّد --browser-executable=/path/to/chrome")
    checks.append(c)

    # ---------------------------------------------------------------- التقرير
    print(f"فحص جاهزية techno-bel-masry-toolkit — {platform.system()} {platform.release()}")
    print("-" * 62)
    missing_required = []
    for check in checks:
        mark = OK if check.ok else (BAD if check.required else WARN)
        detail = f" — {check.detail}" if check.detail else ""
        print(f"[{mark}] {check.name}{detail}")
        if not check.ok:
            if check.hint:
                print(f"     {check.hint.replace(chr(10), chr(10) + '     ')}")
            if check.required:
                missing_required.append(check.name)

    print("-" * 62)
    if missing_required:
        print(f"ناقص {len(missing_required)} حاجة أساسية: {', '.join(missing_required)}")
        return 1
    warnings = [c.name for c in checks if not c.ok]
    if warnings:
        print("كل الأساسي موجود. تنبيهات اختيارية: " + ", ".join(warnings))
    else:
        print("كل حاجة موجودة. جاهز تشتغل.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
