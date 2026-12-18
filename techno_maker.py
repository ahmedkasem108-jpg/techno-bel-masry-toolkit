#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تكنو ميكر — نافذة واحدة: تلزق النص، تدوس زرار، الفيديو يطلع.

بيشتغل مع أداة techno-bel-masry-toolkit اللي على الجهاز:
  1. بيكتب النص في ملف video.txt
  2. commands/idea_to_video.py --writer template  -> out/real/script.md + cards.json
  3. commands/validate_cards.py
  4. npm --prefix renderer run render             -> renderer/out/reel.mp4
  5. بيفتح الفيديو

من غير مفتاح Gemini ومن غير أي حساب. الفيديو بيطلع صامت.
الاستخدام: techno_maker.py            (النافذة)
           techno_maker.py --install  (يعمل أيقونة على الديسكتوب)
"""
from __future__ import annotations

import http.server
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from urllib.parse import parse_qs, urlparse
from pathlib import Path

APP_NAME = "تكنو ميكر"
DEFAULT_WATERMARK = "تكنو بالمصري"
HERE = Path(__file__).resolve().parent
CONFIG_PATH = HERE / "config.json"
ICON_NAME = "techno-maker.ico"
IS_WIN = os.name == "nt"

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
SKIP_DIRS = {"node_modules", ".venv", ".git", "out", "build", "__pycache__"}


# ------------------------------------------------------------------ helpers

def strip_ansi(text: str) -> str:
    return ANSI.sub("", text or "")


def load_config() -> dict:
    """إعدادات الأداة: مكان مجلد الأداة والاسم اللي بيتكتب على الفيديو."""
    if CONFIG_PATH.is_file():
        try:
            cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(cfg, dict):
                return cfg
        except (OSError, ValueError):
            pass
    return {}


def save_config(**patch) -> None:
    """بيحدّث المفاتيح المطلوبة وبيسيب الباقي زي ما هو."""
    cfg = load_config()
    cfg.update({k: v for k, v in patch.items() if v is not None})
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n",
                               encoding="utf-8")
    except OSError:
        pass


def is_tool_dir(path: Path) -> bool:
    try:
        return ((path / "renderer" / "package.json").is_file()
                and (path / "commands" / "idea_to_video.py").is_file())
    except OSError:
        return False


def home_dirs() -> list[Path]:
    home = Path.home()
    dirs = [home / "Downloads", home / "Desktop", home / "Documents", home]
    return [d for d in dirs if d.is_dir()]


def find_tool_dir(explicit: str | None = None) -> Path | None:
    """يدور على مجلد الأداة: من الإعدادات، من مكان الملف، وبعدها من مجلدات المستخدم."""
    if explicit:
        p = Path(explicit)
        if is_tool_dir(p):
            return p
    if CONFIG_PATH.is_file():
        try:
            p = Path(load_config().get("tool_dir", ""))
            if is_tool_dir(p):
                return p
        except (OSError, ValueError):
            pass
    for p in [HERE, *HERE.parents]:
        if is_tool_dir(p):
            return p
    for root in home_dirs():
        for dirpath, dirnames, _files in os.walk(root):
            depth = len(Path(dirpath).relative_to(root).parts)
            if depth > 4:
                dirnames[:] = []
                continue
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            if "renderer" in dirnames and is_tool_dir(Path(dirpath)):
                return Path(dirpath)
    return None


def tool_python(tool: Path) -> Path:
    for rel in (".venv/Scripts/python.exe", ".venv/Scripts/pythonw.exe", ".venv/bin/python"):
        p = tool / rel
        if p.is_file():
            return p
    return Path(sys.executable)


def find_npm() -> Path | None:
    for name in ("npm.cmd", "npm.exe", "npm"):
        found = shutil.which(name)
        if found:
            return Path(found)
    bases = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
             os.environ.get("LOCALAPPDATA"), os.environ.get("APPDATA")]
    for base in bases:
        if not base:
            continue
        for rel in ("nodejs/npm.cmd", "Programs/nodejs/npm.cmd"):
            p = Path(base) / rel
            if p.is_file():
                return p
    return None


def find_chrome() -> Path | None:
    bases = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
             os.environ.get("LOCALAPPDATA")]
    rels = ("Google/Chrome/Application/chrome.exe",)
    for base in bases:
        if not base:
            continue
        for rel in rels:
            p = Path(base) / rel
            if p.is_file():
                return p
    return None


def child_env(extra_path: Path | None = None) -> dict:
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"
    env["NO_COLOR"] = "1"
    env["FORCE_COLOR"] = "0"
    if extra_path:
        env["PATH"] = str(extra_path) + os.pathsep + env.get("PATH", "")
    return env


def popen_kwargs() -> dict:
    kwargs = {}
    if IS_WIN:
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    return kwargs


# ------------------------------------------------------------------ running

class Cancelled(Exception):
    pass


def kill_tree(proc: subprocess.Popen) -> None:
    try:
        if IS_WIN:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, **popen_kwargs())
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def run_step(cmd: list[str], cwd: Path, env: dict, on_line, cancel: threading.Event,
             label: str, timeout: float | None = None) -> tuple[int, list[str]]:
    """يشغل أمر ويرجّع (كود الخروج، آخر السطور). بيمرّر كل سطر لـon_line."""
    import queue as _queue
    proc = subprocess.Popen(
        cmd, cwd=str(cwd), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1, **popen_kwargs(),
    )
    box: "_queue.Queue[str | None]" = _queue.Queue()

    def reader() -> None:
        try:
            for line in proc.stdout:  # type: ignore[union-attr]
                box.put(line)
        except Exception:
            pass
        finally:
            box.put(None)

    threading.Thread(target=reader, daemon=True).start()
    started = time.time()
    lines: list[str] = []
    while True:
        try:
            item = box.get(timeout=0.25)
        except _queue.Empty:
            item = ""
        if item is None:
            break
        if item:
            line = strip_ansi(item.rstrip("\r\n"))
            lines.append(line)
            if line.strip():
                on_line(line)
        if cancel.is_set():
            kill_tree(proc)
            raise Cancelled()
        if timeout and (time.time() - started) > timeout:
            kill_tree(proc)
            return 124, lines
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        kill_tree(proc)
    return proc.returncode or 0, lines


def tail(lines: list[str], n: int = 8) -> str:
    clean = [l.strip() for l in lines if l.strip()]
    return "\n".join(clean[-n:])


def explain(step: str, code: int, lines: list[str]) -> str:
    blob = "\n".join(lines).lower()
    detail = tail(lines)
    if step == "idea":
        msg = "مشكلة في تحضير النص من اللي كتبته."
    elif step == "validate":
        msg = "الكروت اللي اتولدت فيها حاجة مش مظبوطة، فالرندر وقف قبل ما يبدأ."
    elif step == "render":
        if "cannot find module" in blob or "err_module_not_found" in blob or "npm error code e404" in blob:
            msg = "مكتبات الرندر مش موجودة جوه مجلد الأداة. لازم يتعمل تثبيت للمكتبات مرة واحدة."
        elif "headless shell" in blob or "browser" in blob or "chrome" in blob or "executable" in blob:
            msg = ("محرك الرندر محتاج متصفح Chrome. لو Chrome متثبت، اضغط الزرار تاني "
                   "والبرنامج هيحاول يستخدمه.")
        elif any(k in blob for k in ("enotfound", "etimedout", "econnrefused", "getaddrinfo",
                                     "eai_again", "network", "socket hang up")):
            msg = "الرندر محتاج إنترنت أول مرة بس (بينزّل حاجة صغيرة). اتأكد من النت وجرب تاني."
        elif code == 124 or "timed out" in blob or "timeout" in blob:
            msg = "الرندر خد وقت أطول من المسموح. جرب نص أقصر أو جرب تاني."
        elif "spawn" in blob and "enoent" in blob:
            msg = "مش لاقي Node أو npm على الجهاز."
        else:
            msg = "الرندر وقف قبل ما يخلص الفيديو."
    else:
        msg = "حصلت مشكلة."
    if code and code != 1:
        msg += f" (كود {code})"
    return msg + (("\n\nآخر اللي طلع:\n" + detail) if detail else "")


RENDER_VERSION = "4.0.550"
OLD_TOOL_NO_WATERMARK = (
    "النسخة اللي عندك من الأداة مش بتعرف تغيّر الاسم اللي على الفيديو.\n"
    "حدّث حزمة الأداة الكبيرة الأول (نفس لينك درايف)، وبعدها شغّل install-techno-maker.bat تاني.\n"
    "مفيش رندر حصل."
)
RENDER_PACKAGES = ("remotion", "@remotion/cli", "@remotion/fonts")


def require_verified_renderer(tool: Path) -> None:
    """Fail closed before bundling if the verified version isn't installed."""
    renderer = tool / "renderer"
    error = (
        "النسخة قديمة وفيها ثغرات، أو مش قادر أتأكد من الإصدار المصلح. حدّثها الأول.\n"
        "تكنو ميكر محتاج Remotion 4.0.550، ومفيش رندر حصل.\n\n"
        "افتح نسخة الأداة المصلحة من:\n"
        r"Downloads\techno-bel-masry-toolkit-computer\techno-bel-masry-toolkit"
        "\nواتأكد إنك ثبّت مكتبات النسخة المصلحة."
    )
    try:
        manifest = json.loads((renderer / "package.json").read_text(encoding="utf-8-sig"))
        lock = json.loads((renderer / "package-lock.json").read_text(encoding="utf-8-sig"))
        for name in RENDER_PACKAGES:
            package = "node_modules/" + name
            actual = json.loads((renderer / package / "package.json").read_text(encoding="utf-8-sig"))
            if not (manifest["dependencies"][name] == lock["packages"][package]["version"]
                    == actual["version"] == RENDER_VERSION):
                raise RuntimeError(error)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError(error) from exc


def tool_supports_flag(tool: Path, flag: str) -> bool:
    """هل نسخة الأداة دي بتقبل البارامتر ده؟ (عشان النسخة القديمة تقف برسالة واضحة)"""
    try:
        src = (tool / "commands" / "idea_to_video.py").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return f'"{flag}"' in src or f"'{flag}'" in src


def tool_supports_watermark(tool: Path) -> bool:
    """هل نسخة الأداة دي بتقبل تغيير الاسم اللي على الفيديو؟"""
    return tool_supports_flag(tool, "--watermark")


OLD_TOOL_NO_V2 = (
    "النسخة اللي عندك من الأداة مش بتعرف الخلفية أو مساحة السكرين أو التسميات.\n"
    "حدّث حزمة الأداة الكبيرة الأول (نفس لينك درايف)، وبعدها شغّل install-techno-maker.bat تاني.\n"
    "مفيش رندر حصل."
)
OLD_TOOL_NO_WM_OPTIONS = (
    "النسخة اللي عندك من الأداة مش بتعرف تغيّر مكان أو حجم العلامة المائية، ولا تحط لوجو صورة.\n"
    "حدّث حزمة الأداة الكبيرة الأول (نفس لينك درايف)، وبعدها شغّل install-techno-maker.bat تاني.\n"
    "مفيش رندر حصل."
)


def v2_flags(tool: Path, options: dict) -> list[str]:
    """يبني بارامترات النسخة الجديدة، ويقف برسالة واضحة لو الأداة قديمة."""
    flags: list[str] = []
    wanted: list[tuple[str, str]] = []
    if options.get("bg"):
        flags += ["--bg", *[str(p) for p in options["bg"]], "--bg-mode", options.get("bg_mode", "per-scene")]
        if options.get("bg_blur"):
            flags += ["--bg-blur", str(int(options["bg_blur"]))]
        wanted.append(("--bg", OLD_TOOL_NO_V2))
    if options.get("screen"):
        flags += ["--screen", str(options["screen"]),
                  "--screen-in", str(options.get("screen_in") or "all"),
                  "--screen-frame", options.get("screen_frame") or "auto"]
        wanted.append(("--screen", OLD_TOOL_NO_V2))
    if options.get("fixed_title"):
        flags.append("--fixed-title")
        wanted.append(("--fixed-title", OLD_TOOL_NO_V2))
    if options.get("labels"):
        flags += ["--labels", "auto"]
        wanted.append(("--labels", OLD_TOOL_NO_V2))
    # ---- العلامة المائية: كل خيار بيتفعّل بس لو اتغيّر عن الافتراضي
    if options.get("wm_on") is False:
        flags.append("--watermark-off")
        wanted.append(("--watermark-off", OLD_TOOL_NO_WM_OPTIONS))
    if options.get("wm_pos") and options["wm_pos"] != "top":
        flags += ["--watermark-pos", options["wm_pos"]]
        wanted.append(("--watermark-pos", OLD_TOOL_NO_WM_OPTIONS))
    if options.get("wm_size") and options["wm_size"] != "medium":
        flags += ["--watermark-size", options["wm_size"]]
        wanted.append(("--watermark-size", OLD_TOOL_NO_WM_OPTIONS))
    if options.get("wm_logo"):
        flags += ["--watermark-image", str(options["wm_logo"])]
        wanted.append(("--watermark-image", OLD_TOOL_NO_WM_OPTIONS))
    for flag, message in wanted:
        if not tool_supports_flag(tool, flag):
            raise RuntimeError(message)
    return flags


def run_pipeline(tool: Path, idea_text: str, emit, cancel: threading.Event,
                 watermark: str | None = None, options: dict | None = None) -> Path:
    """يشغل الخطوات كلها. emit(kind, text): status | log | ok.

    watermark: النص اللي بيتكتب على الفيديو. None يعني الافتراضي من brand.json،
    والنص الفاضي يعني من غير أي علامة.
    options: إعدادات نسخة ٢ (خلفية، سكرين، تسميات، صوت). كلها اختيارية.
    """
    options = options or {}
    require_verified_renderer(tool)
    python = tool_python(tool)
    npm = find_npm()
    env = child_env(npm.parent if npm else None)
    idea_file = HERE / "video.txt"
    idea_file.write_text(idea_text.strip() + "\n", encoding="utf-8")
    out_dir = tool / "out" / "real"
    cards = out_dir / "cards.json"
    reel = tool / "renderer" / "out" / "reel.mp4"
    if cards.exists():
        try:
            cards.unlink()
        except OSError:
            pass

    emit("status", "١/٣ بحوّل النص لمشاهد وكروت…")
    idea_cmd = [str(python), "commands/idea_to_video.py", str(idea_file),
                "--writer", "template", "--out", "out/real"]
    if watermark is not None:
        if tool_supports_watermark(tool):
            idea_cmd += ["--watermark", watermark]
        elif watermark.strip() == "":
            raise RuntimeError(OLD_TOOL_NO_WATERMARK)
        elif watermark.strip() != DEFAULT_WATERMARK:
            raise RuntimeError(OLD_TOOL_NO_WATERMARK)
        # الاسم الافتراضي: النسخة القديمة بتكتبه لوحدها، فمفيش داعي للبارامتر
    idea_cmd += v2_flags(tool, options)
    code, lines = run_step(idea_cmd,
                           tool, env, lambda l: emit("log", l), cancel, "idea", timeout=180)
    if cancel.is_set():
        raise Cancelled()
    if code != 0 or not cards.is_file():
        raise RuntimeError(explain("idea", code, lines))

    # ---- الصوت (اختياري): ملفات المستخدم أو توليد تلقائي، ومدة كل كارت تتبع الصوت
    cards_for_render = cards
    audio_mode = options.get("audio_mode") or "none"
    if audio_mode != "none":
        emit("status", "٢/٣ بظبط الصوت على الكروت…")
        audio_dir = out_dir / "audio"
        audio_cmd = [str(python), "commands/add_audio.py", str(cards),
                     "--out", str(audio_dir),
                     "--public-audio", "renderer/public/audio"]
        if audio_mode == "wavs":
            if not options.get("wav_dir"):
                raise RuntimeError("اختار مجلد التسجيلات الأول (ملفات باسم s01.wav و s02.wav …).")
            audio_cmd += ["--wavs", str(options["wav_dir"])]
        elif audio_mode == "file":
            if not options.get("wav_file"):
                raise RuntimeError("اختار ملف الصوت الأول.")
            audio_cmd += ["--wavs-file", str(options["wav_file"])]
        elif audio_mode == "tts":
            key = (options.get("gemini_key") or "").strip()
            if not key:
                raise RuntimeError("التوليد التلقائي محتاج مفتاح Gemini في قسم الصوت. "
                                   "من غير مفتاح، اختار «من غير صوت».")
            env = dict(env)
            env["GEMINI_API_KEY"] = key
            audio_cmd += ["--tts"]
        code, lines = run_step(audio_cmd, tool, env, lambda l: emit("log", l), cancel,
                               "audio", timeout=900)
        if cancel.is_set():
            raise Cancelled()
        audio_cards = audio_dir / "cards.audio.json"
        if code != 0 or not audio_cards.is_file():
            blob = "\n".join(lines).lower()
            quota_hit = any(k in blob for k in (
                "exceeded your current quota", "resource_exhausted", "rate-limits",
                "quota", "rate limit", "429"))
            if quota_hit:
                raise RuntimeError(
                    "الحصة اليومية لتوليد الصوت (Gemini) خلصت — جوجل رفضت الطلب. "
                    "جرّب تاني بعد ما الحصة تتجدد (بعد نص الليل بتوقيت المحيط الهادي)، "
                    "أو حط مفتاح Gemini بتاعك في قسم الصوت، أو اختار «من غير صوت».\n\n"
                    "تفاصيل: حصة الحساب المجاني بتتحسب على المشروع كله مش على المفتاح، "
                    "وبتتجدد كل يوم الساعة 12 بالليل بتوقيت المحيط الهادي (PT).\n"
                    "مفتاح خاص بيك: https://aistudio.google.com/apikey\n\n"
                    + tail(lines))
            raise RuntimeError("مشكلة في تجهيز الصوت.\n\n" + tail(lines))
        cards_for_render = audio_cards

    emit("status", "٢/٣ براجع الكروت…" if audio_mode == "none" else "بعد الصوت: براجع الكروت…")
    code, lines = run_step([str(python), "commands/validate_cards.py", str(cards_for_render)],
                           tool, env, lambda l: emit("log", l), cancel, "validate", timeout=120)
    if cancel.is_set():
        raise Cancelled()
    if code != 0:
        raise RuntimeError(explain("validate", code, lines))

    if npm is None:
        raise RuntimeError("مش لاقي npm على الجهاز. تأكد إن Node.js متثبت.")

    def render(extra: list[str]):
        cmd = [str(npm), "--prefix", "renderer", "run", "render", "--",
               f"--props=../out/real/{'audio/cards.audio.json' if audio_mode != 'none' else 'cards.json'}",
               "--timeout=120000", *extra]
        emit("log", "> npm --prefix renderer run render " + " ".join(extra))
        return run_step(cmd, tool, env, lambda l: emit("log", l), cancel, "render", timeout=1800)

    emit("status", "٣/٣ برندر الفيديو… ده اللي بياخد وقت (تقريبًا ٣–٤ دقايق لكل دقيقة فيديو).")
    code, lines = render([])
    if cancel.is_set():
        raise Cancelled()
    if code != 0:
        blob = "\n".join(lines).lower()
        chrome = find_chrome()
        if chrome and any(k in blob for k in ("browser", "chrome", "headless", "executable")):
            emit("status", "بحاول تاني بمتصفح Chrome اللي على الجهاز…")
            code, lines = render([f"--browser-executable={chrome}"])
            if cancel.is_set():
                raise Cancelled()
        if code != 0:
            raise RuntimeError(explain("render", code, lines))

    if not reel.is_file() or reel.stat().st_size < 1000:
        raise RuntimeError("الرندر خلص من غير ما يطلع ملف فيديو.\n\n"
                           "المفروض يكون في: renderer\\out\\reel.mp4")

    # ---- قياس التزامن: مش بنقول «جاهز» غير لما الأرقام تعدي
    if audio_mode != "none":
        emit("status", "بقيس التزامن بين الصوت والكروت…")
        code, lines = run_step(
            [str(python), "commands/check_sync.py", str(cards_for_render), "--video", str(reel)],
            tool, env, lambda l: emit("log", l), cancel, "sync", timeout=600)
        if cancel.is_set():
            raise Cancelled()
        if code != 0:
            detail = tail(lines, 6)
            raise RuntimeError("الفيديو اترندر، بس التزامن مش مظبوط جوه الحد المسموح (٨٠ مللي).\n\n"
                               + detail)
    return reel


# ------------------------------------------------------------------ web ui

JOB: dict = {"busy": False, "status": "جاهز.", "lines": [], "done": False,
             "error": None, "reel": None, "silent": True}
JOB_LOCK = threading.Lock()
CANCEL = threading.Event()
LAST_SEEN = {"t": time.time()}
TOOL_REF: dict = {"tool": None}


def ui_dir() -> Path:
    for candidate in (HERE / "webui", HERE.parent / "webui", HERE / "desktop" / "webui"):
        if (candidate / "index.html").is_file():
            return candidate
    return HERE / "webui"


def natural_key(name: str) -> list:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


def safe_name(name: str, fallback: str = "file") -> str:
    base = Path(name or "").name
    cleaned = re.sub(r"[^A-Za-z0-9._\u0600-\u06FF-]", "_", base).strip("._") or fallback
    return cleaned[:120]


def parse_multipart(body: bytes, boundary: bytes) -> tuple[dict, list]:
    """فكّ body بتاع الفورم: بيرجّع (حقول نصية، [(اسم الحقل، اسم الملف، البايتات)])."""
    fields: dict[str, str] = {}
    files: list[tuple[str, str, bytes]] = []
    for chunk in body.split(b"--" + boundary):
        if not chunk:
            continue
        if chunk.startswith(b"--"):
            break
        if chunk.startswith(b"\r\n"):
            chunk = chunk[2:]
        if b"\r\n\r\n" not in chunk:
            continue
        head, data = chunk.split(b"\r\n\r\n", 1)
        if data.endswith(b"\r\n"):
            data = data[:-2]
        name = filename = None
        for line in head.decode("utf-8", "replace").split("\r\n"):
            if line.lower().startswith("content-disposition"):
                for token in line.split(";"):
                    token = token.strip()
                    if token.startswith("name="):
                        name = token[5:].strip('"')
                    elif token.startswith("filename="):
                        filename = token[9:].strip('"')
        if not name:
            continue
        if filename:
            files.append((name, filename, data))
        else:
            fields[name] = data.decode("utf-8", "replace")
    return fields, files


def config_for_ui() -> dict:
    cfg = load_config()
    text = ""
    try:
        if (HERE / "last_input.txt").is_file():
            text = (HERE / "last_input.txt").read_text(encoding="utf-8")
    except OSError:
        pass
    return {
        "text": text,
        "watermark": cfg.get("watermark", DEFAULT_WATERMARK),
        "wm_on": cfg.get("wm_on", True),
        "wm_pos": cfg.get("wm_pos", "top"),
        "wm_size": cfg.get("wm_size", "medium"),
        "bg_mode": cfg.get("bg_mode", "per-scene"),
        "bg_blur": cfg.get("bg_blur", True),
        "screen_in": cfg.get("screen_in", "all"),
        "screen_frame": cfg.get("screen_frame", "auto"),
        "audio_mode": cfg.get("audio_mode", "none"),
        "gemini_key": cfg.get("gemini_key", ""),
        "labels": cfg.get("labels", False),
        "fixed_title": cfg.get("fixed_title", False),
        "tool_dir": str(TOOL_REF["tool"] or ""),
    }


def save_upload(job_dir: Path, filename: str, data: bytes, subdir: str = "") -> Path:
    target_dir = job_dir / subdir if subdir else job_dir
    target_dir.mkdir(parents=True, exist_ok=True)
    path = target_dir / safe_name(filename)
    path.write_bytes(data)
    return path


def start_job(tool: Path, text: str, watermark: str, options: dict) -> None:
    with JOB_LOCK:
        JOB.update(busy=True, status="بدأت…", lines=[], done=False, error=None, reel=None,
                   silent=(options.get("audio_mode") in (None, "", "none")))
    CANCEL.clear()

    def emit(kind: str, payload) -> None:
        with JOB_LOCK:
            if kind == "status":
                JOB["status"] = str(payload)
            elif kind == "log":
                JOB["lines"].append(str(payload))

    def work() -> None:
        try:
            reel = run_pipeline(tool, text, emit, CANCEL, watermark=watermark, options=options)
            with JOB_LOCK:
                JOB.update(busy=False, done=True, reel=str(reel),
                           status="الفيديو جاهز ✓")
        except Cancelled:
            with JOB_LOCK:
                JOB.update(busy=False, done=True, status="اتلغى. مفيش فيديو اتطلع.",
                           error=None, reel=None)
        except Exception as exc:  # noqa: BLE001
            message = str(exc) or "حصلت مشكلة."
            with JOB_LOCK:
                JOB.update(busy=False, done=True, error=message,
                           status=message.split("\n")[0])

    threading.Thread(target=work, daemon=True).start()


class _Handler(http.server.BaseHTTPRequestHandler):
    server_version = "TechnoMaker/2"

    def log_message(self, *args) -> None:  # noqa: D401 - بيقفل لوج الكونسول
        pass

    def _send(self, code: int, payload, content_type: str = "application/json; charset=utf-8") -> None:
        data = payload if isinstance(payload, (bytes, bytearray)) else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except OSError:
            pass

    # ------------------------------------------------ GET
    def do_GET(self) -> None:
        LAST_SEEN["t"] = time.time()
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            index = ui_dir() / "index.html"
            if not index.is_file():
                self._send(500, {"error": "ملف الواجهة مش موجود."})
                return
            self._send(200, index.read_bytes(), "text/html; charset=utf-8")
            return
        if path == "/fonts/Cairo.ttf":
            tool = TOOL_REF["tool"]
            font = (tool / "renderer" / "public" / "fonts" / "Cairo.ttf") if tool else None
            if font and font.is_file():
                self._send(200, font.read_bytes(), "font/ttf")
            else:
                self._send(404, {"error": "الخط مش موجود."})
            return
        if path == "/api/config":
            self._send(200, config_for_ui())
            return
        if path == "/api/state":
            query = parse_qs(urlparse(self.path).query)
            try:
                since = int((query.get("since") or ["0"])[0])
            except ValueError:
                since = 0
            with JOB_LOCK:
                lines = JOB["lines"][since:]
                payload = {
                    "busy": JOB["busy"],
                    "done": JOB["done"],
                    "status": JOB["status"],
                    "error": JOB["error"],
                    "reel": JOB["reel"],
                    "silent": JOB["silent"],
                    "lines": lines,
                }
            self._send(200, payload)
            return
        self._send(404, {"error": "مش موجود."})

    # ------------------------------------------------ POST
    def do_POST(self) -> None:
        LAST_SEEN["t"] = time.time()
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        body = self.rfile.read(length) if length else b""

        if path == "/api/cancel":
            CANCEL.set()
            self._send(200, {"ok": True})
            return

        if path == "/api/open":
            target = "folder"
            try:
                target = (json.loads(body or b"{}") or {}).get("target", "folder")
            except (ValueError, TypeError):
                pass
            tool = TOOL_REF["tool"]
            with JOB_LOCK:
                reel = JOB["reel"]
            opened = False
            try:
                if target == "reel" and reel and Path(reel).is_file() and IS_WIN:
                    os.startfile(str(reel))  # type: ignore[attr-defined]
                    opened = True
                elif target == "folder" and tool and (tool / "out" / "real").is_dir() and IS_WIN:
                    os.startfile(str(tool / "out" / "real"))  # type: ignore[attr-defined]
                    opened = True
            except Exception:
                opened = False
            self._send(200, {"ok": opened})
            return

        if path == "/api/quit":
            self._send(200, {"ok": True})
            threading.Thread(target=lambda: (time.sleep(0.3), os._exit(0)), daemon=True).start()
            return

        if path != "/api/run":
            self._send(404, {"error": "مش موجود."})
            return

        # ---- تشغيل جديد
        with JOB_LOCK:
            busy = JOB["busy"]
        if busy:
            self._send(200, {"ok": False, "error": "فيه فيديو بيتعمل دلوقتي. استنى أو الغيه."})
            return
        tool = TOOL_REF["tool"]
        if tool is None:
            self._send(200, {"ok": False, "error": "مش لاقي مجلد الأداة. شغّل install-techno-maker.bat تاني."})
            return

        content_type = self.headers.get("Content-Type") or ""
        if "boundary=" not in content_type:
            self._send(400, {"ok": False, "error": "الطلب مش مظبوط."})
            return
        boundary = content_type.split("boundary=", 1)[1].strip().strip('"').encode("utf-8")
        fields, files = parse_multipart(body, boundary)
        try:
            payload = json.loads(fields.get("payload") or "{}")
        except ValueError:
            self._send(400, {"ok": False, "error": "بيانات الطلب مش مظبوطة."})
            return

        text = (payload.get("text") or "").strip()
        if not text:
            self._send(200, {"ok": False, "error": "اكتب العنوان والنقط الأول."})
            return

        job_dir = HERE / "uploads" / time.strftime("%Y%m%d-%H%M%S")
        try:
            job_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self._send(200, {"ok": False, "error": f"مش قادر أعمل مجلد للملفات: {exc}"})
            return

        saved: dict[str, list[Path]] = {"bg": [], "screen": [], "logo": [], "wavs": [], "wavfile": []}
        for field, filename, data in files:
            if field == "bg":
                saved["bg"].append(save_upload(job_dir, filename, data))
            elif field == "screen":
                saved["screen"].append(save_upload(job_dir, filename, data))
            elif field == "logo":
                saved["logo"].append(save_upload(job_dir, filename, data))
            elif field == "wavs":
                saved["wavs"].append((filename, data))  # type: ignore[arg-type]
            elif field == "wavfile":
                saved["wavfile"].append(save_upload(job_dir, filename, data))

        # ملفات الصوت بتتسمى s01.wav, s02.wav … بالترتيب عشان add_audio يعرف يوزّعها
        wav_dir = None
        wav_items = sorted(saved["wavs"], key=lambda item: natural_key(item[0]))  # type: ignore[index]
        if wav_items:
            wav_dir = job_dir / "wavs"
            wav_dir.mkdir(parents=True, exist_ok=True)
            for index, (filename, data) in enumerate(wav_items, start=1):
                (wav_dir / f"s{index:02d}.wav").write_bytes(data)

        audio_mode = payload.get("audio_mode") or "none"
        if audio_mode == "wavs" and not wav_dir:
            self._send(200, {"ok": False, "error": "اختار ملفات الصوت الأول."})
            return
        if audio_mode == "file" and not saved["wavfile"]:
            self._send(200, {"ok": False, "error": "اختار ملف الصوت الأول."})
            return
        if audio_mode == "tts" and not (payload.get("gemini_key") or "").strip():
            self._send(200, {"ok": False, "error": "التوليد التلقائي محتاج مفتاح Gemini، أو اختار «من غير صوت»."})
            return

        options = {
            "bg": [str(p) for p in saved["bg"]] if payload.get("bg_on") else [],
            "bg_mode": payload.get("bg_mode") or "per-scene",
            "bg_blur": 8 if payload.get("bg_blur") else 0,
            "screen": str(saved["screen"][0]) if payload.get("screen_on") and saved["screen"] else None,
            "screen_in": (payload.get("screen_in") or "all").strip(),
            "screen_frame": payload.get("screen_frame") or "auto",
            "fixed_title": bool(payload.get("fixed_title")),
            "labels": bool(payload.get("labels")),
            "audio_mode": audio_mode,
            "wav_dir": str(wav_dir) if wav_dir else None,
            "wav_file": str(saved["wavfile"][0]) if saved["wavfile"] else None,
            "gemini_key": (payload.get("gemini_key") or "").strip(),
            "wm_on": bool(payload.get("wm_on", True)),
            "wm_pos": payload.get("wm_pos") or "top",
            "wm_size": payload.get("wm_size") or "medium",
            "wm_logo": str(saved["logo"][0]) if saved["logo"] else None,
        }
        watermark = payload.get("watermark")
        watermark = DEFAULT_WATERMARK if watermark is None else str(watermark).strip()

        save_config(tool_dir=str(tool), watermark=watermark,
                    bg_mode=options["bg_mode"], bg_blur=bool(options["bg_blur"]),
                    screen_in=options["screen_in"], screen_frame=options["screen_frame"],
                    fixed_title=options["fixed_title"], labels=options["labels"],
                    audio_mode=options["audio_mode"], gemini_key=options["gemini_key"],
                    wm_on=options["wm_on"], wm_pos=options["wm_pos"], wm_size=options["wm_size"],
                    wm_logo=options["wm_logo"] or "")
        try:
            (HERE / "last_input.txt").write_text(text + "\n", encoding="utf-8")
        except OSError:
            pass

        start_job(tool, text, watermark, options)
        self._send(200, {"ok": True})

    # ------------------------------------------------ HEAD
    def do_HEAD(self) -> None:
        self._send(200, b"", "text/plain; charset=utf-8")


def _cleanup_uploads(keep: int = 5) -> None:
    root = HERE / "uploads"
    try:
        folders = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name)
    except OSError:
        return
    for folder in folders[:-keep]:
        shutil.rmtree(folder, ignore_errors=True)


def start_server(tool: Path | None, port: int = 0, open_browser: bool = True) -> int:
    TOOL_REF["tool"] = tool
    _cleanup_uploads()
    try:
        httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    except OSError as exc:
        _fatal(f"مش قادر أفتح الواجهة على الجهاز: {exc}")
        return 1
    real_port = httpd.server_address[1]
    url = f"http://127.0.0.1:{real_port}/"
    try:
        (HERE / "server.json").write_text(
            json.dumps({"port": real_port, "pid": os.getpid()}, ensure_ascii=False),
            encoding="utf-8")
    except OSError:
        pass
    import atexit

    def _cleanup_info() -> None:
        try:
            (HERE / "server.json").unlink()
        except OSError:
            pass

    atexit.register(_cleanup_info)

    def watchdog() -> None:
        # لو مفيش حد بيسأل ولا شغل شغال، الأداة بتقفل نفسها بعد ١٠ دقايق
        while True:
            time.sleep(60)
            with JOB_LOCK:
                busy = JOB["busy"]
            if not busy and (time.time() - LAST_SEEN["t"]) > 600:
                os._exit(0)

    threading.Thread(target=watchdog, daemon=True).start()

    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    print(f"{APP_NAME}: {url}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


# ------------------------------------------------------------------ install


def tool_pythonw(tool: Path) -> Path:
    for rel in (".venv/Scripts/pythonw.exe", ".venv/Scripts/python.exe"):
        p = tool / rel
        if p.is_file():
            return p
    return Path(sys.executable)


def desktop_dir() -> Path:
    if IS_WIN:
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 "[Environment]::GetFolderPath('Desktop')"],
                capture_output=True, text=True, timeout=25, **popen_kwargs())
            p = Path(out.stdout.strip().splitlines()[-1]) if out.stdout.strip() else None
            if p and p.is_dir():
                return p
        except Exception:
            pass
    return Path.home() / "Desktop"


def make_shortcut(target: Path, arguments: str, workdir: Path, lnk: Path,
                  icon: str) -> tuple[bool, str]:
    env = dict(os.environ)
    env.update({"TM_T": str(target), "TM_A": arguments, "TM_W": str(workdir),
                "TM_L": str(lnk), "TM_I": icon})
    script = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:TM_L);"
              "$s.TargetPath=$env:TM_T;$s.Arguments=$env:TM_A;"
              "$s.WorkingDirectory=$env:TM_W;"
              "if($env:TM_I){$s.IconLocation=$env:TM_I};"
              "$s.Description='Techno Maker';$s.Save()")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           env=env, capture_output=True, text=True, timeout=90, **popen_kwargs())
    except Exception as exc:
        return False, str(exc)
    return (r.returncode == 0 and lnk.is_file()), (r.stderr or r.stdout).strip()


def notify(message: str, error: bool = False) -> None:
    """رسالة ويندوز مقروءة، لأن خط الكونسول ساعات مش بيعرض العربي كويس."""
    if os.environ.get("TM_QUIET") == "1":
        return
    try:
        import ctypes
        if IS_WIN:
            ctypes.windll.user32.MessageBoxW(None, message[:900], APP_NAME, 0x10 if error else 0x40)
    except Exception:
        pass


def do_install(tool: Path) -> int:
    print(f"{APP_NAME}: بهيّئ الأيقونة…")
    dest = tool / "desktop"
    try:
        dest.mkdir(parents=True, exist_ok=True)
        gui_dest = dest / "techno_maker.py"
        if HERE.resolve() != dest.resolve():
            shutil.copy2(HERE / "techno_maker.py", gui_dest)
        web_src = HERE / "webui"
        if web_src.is_dir():
            web_dest = dest / "webui"
            web_dest.mkdir(parents=True, exist_ok=True)
            for item in web_src.rglob("*"):
                if item.is_file():
                    target = web_dest / item.relative_to(web_src)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(item, target)
        icon_src = HERE / ICON_NAME
        icon_dest = dest / ICON_NAME
        if icon_src.is_file() and icon_src.resolve() != icon_dest.resolve():
            shutil.copy2(icon_src, icon_dest)
        (dest / "config.json").write_text(
            json.dumps({**load_config(), "tool_dir": str(tool)}, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
    except OSError as exc:
        msg = f"مش قدرت أنسخ الملفات جوه مجلد الأداة:\n{exc}"
        print(msg)
        notify(msg, error=True)
        return 1

    pythonw = tool_pythonw(tool)
    lnk = desktop_dir() / f"{APP_NAME}.lnk"
    icon = str(icon_dest) if icon_dest.is_file() else ""
    ok, err = make_shortcut(pythonw, f'"{gui_dest}"', dest, lnk, icon)
    if not ok:
        msg = "مش قدرت أعمل الأيقونة على الديسكتوب.\n" + (err or "")
        print(msg)
        notify(msg, error=True)
        return 1
    done = ("تم. أيقونة «تكنو ميكر» بقت على الديسكتوب وهتفتح لوحدها دلوقتي.\n\n"
            f"مجلد الأداة: {tool}\n\n"
            "لو نقلت مجلد الأداة بعد كده، شغّل ملف الإعداد تاني وهو هيصلّح الأيقونة.")
    print(done)
    notify(done)
    try:
        if IS_WIN:
            os.startfile(str(lnk))  # type: ignore[attr-defined]
    except Exception:
        pass
    return 0


# ------------------------------------------------------------------ gui

def main_gui(tool: Path | None) -> int:
    import queue as _queue
    try:
        import tkinter as tk
        from tkinter import filedialog, ttk
    except ImportError:
        _fatal("مش لاقي واجهة الرسومات (tkinter) في نسخة بايثون اللي جوه الأداة.\n\n"
               "الحل: فك ضغط الـZIP تاني كامل (مجلد .venv لازم يكون جواه)، وبعدها شغّل "
               "install-techno-maker.bat مرة تانية.")
        return 1

    cfg = load_config()
    root = tk.Tk()
    root.title(APP_NAME)

    # ---- مقاس النافذة بيتحسب من الشاشة، عشان ما تطلعش أطول من الشاشة
    try:
        screen_w = root.winfo_screenwidth()
        screen_h = root.winfo_screenheight()
    except Exception:
        screen_w, screen_h = 1366, 768
    win_w = min(720, max(560, screen_w - 100))
    win_h = min(940, max(520, screen_h - 90))
    pos_x = max(0, (screen_w - win_w) // 2)
    pos_y = max(0, (screen_h - win_h) // 2 - 20)
    root.geometry(f"{win_w}x{win_h}+{pos_x}+{pos_y}")
    root.minsize(min(560, win_w), min(460, win_h))
    try:
        ico = HERE / ICON_NAME
        if ico.is_file():
            root.iconbitmap(default=str(ico))
    except Exception:
        pass

    font_ui = ("Segoe UI", 11)
    font_big = ("Segoe UI", 13, "bold")
    font_small = ("Segoe UI", 9)
    font_mono = ("Consolas", 9)
    state = {"tool": tool, "cancel": threading.Event(), "busy": False, "reel": None}
    events: "_queue.Queue[tuple[str, object]]" = _queue.Queue()

    # ================================================ الجزء الثابت فوق
    head = tk.Label(root, text="تكنو ميكر", font=("Segoe UI", 20, "bold"), anchor="e")
    head.pack(fill="x", padx=16, pady=(10, 0))
    sub = tk.Label(root, text="من نص لفيديو رأسي بضغطة واحدة", font=font_ui, fg="#555", anchor="e")
    sub.pack(fill="x", padx=16)

    wm_row = tk.Frame(root)
    wm_row.pack(fill="x", padx=16, pady=(6, 0))
    tk.Label(wm_row, text="الاسم على الفيديو", font=font_ui, anchor="e").pack(side="right", padx=(0, 8))
    watermark_var = tk.StringVar(value=cfg.get("watermark", DEFAULT_WATERMARK))
    tk.Entry(wm_row, font=font_ui, justify="right", relief="solid", bd=1,
             textvariable=watermark_var).pack(side="right", fill="x", expand=True, ipady=4)
    tk.Label(root, text="امسحها لو عايز الفيديو يطلع من غير أي اسم.",
             font=font_small, fg="#777", anchor="e").pack(fill="x", padx=16)

    tk.Label(root, text="اكتب في أول سطر العنوان، وكل سطر بعده نقطة واحدة قصيرة.",
             font=font_ui, anchor="e", justify="right",
             wraplength=max(400, win_w - 60)).pack(fill="x", padx=16, pady=(6, 3))
    text = tk.Text(root, height=5, font=("Segoe UI", 12), wrap="word",
                   undo=True, relief="solid", bd=1, padx=10, pady=8)
    text.pack(fill="x", padx=16)
    text.tag_configure("align_right", justify="right")

    def align_input(_event=None) -> None:
        if text.edit_modified():
            text.tag_add("align_right", "1.0", "end")
            text.edit_modified(False)

    text.bind("<<Modified>>", align_input)
    text.tag_add("align_right", "1.0", "end")
    saved = HERE / "last_input.txt"
    if saved.is_file():
        try:
            text.insert("1.0", saved.read_text(encoding="utf-8"))
        except OSError:
            pass

    # ================================================ منطقة بتسكرول للأقسام
    body = tk.Frame(root)
    body.pack(fill="both", expand=True, padx=12, pady=(6, 0))
    canvas = tk.Canvas(body, highlightthickness=0, bd=0, background=root.cget("background"))
    vbar = tk.Scrollbar(body, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=vbar.set)
    canvas.pack(side="right", fill="both", expand=True)
    vbar.pack(side="left", fill="y")
    inner = tk.Frame(canvas, background=root.cget("background"))
    inner_id = canvas.create_window((0, 0), window=inner, anchor="nw")

    def sync_scroll(_event=None) -> None:
        canvas.configure(scrollregion=canvas.bbox("all"))

    def fit_width(event) -> None:
        canvas.itemconfigure(inner_id, width=event.width)

    inner.bind("<Configure>", sync_scroll)
    canvas.bind("<Configure>", fit_width)

    def on_wheel(event) -> None:
        step = int(-1 * (event.delta / 120)) if getattr(event, "delta", 0) else 0
        if not step:
            step = -1 if getattr(event, "num", 0) == 4 else 1
        canvas.yview_scroll(step, "units")

    def bind_wheel(widget) -> None:
        widget.bind("<Enter>", lambda _e: root.bind_all("<MouseWheel>", on_wheel))
        widget.bind("<Leave>", lambda _e: root.unbind_all("<MouseWheel>"))

    bind_wheel(canvas)
    bind_wheel(inner)

    def section(title: str) -> tuple:
        frame = tk.LabelFrame(inner, text=title, font=font_ui, padx=8, pady=6)
        frame.pack(fill="x", padx=4, pady=(0, 6))
        bind_wheel(frame)
        return frame

    # ------------------------------------------------ العلامة المائية
    wm_on = tk.BooleanVar(value=bool(cfg.get("wm_on", True)))
    wm_pos = tk.StringVar(value=cfg.get("wm_pos", "top") or "top")
    wm_size = tk.StringVar(value=cfg.get("wm_size", "medium") or "medium")
    wm_logo = tk.StringVar(value=cfg.get("wm_logo", "") or "")

    wm_frame = section(" العلامة المائية ")
    wm_row1 = tk.Frame(wm_frame)
    wm_row1.pack(fill="x")
    wm_check = tk.Checkbutton(wm_row1, text="علامة مائية", font=font_ui, variable=wm_on, anchor="e")
    wm_check.pack(side="right")
    wm_logo_btn = tk.Button(wm_row1, text="لوجو PNG…", font=font_small, relief="flat", padx=10)
    wm_logo_btn.pack(side="right", padx=8)
    wm_logo_clear = tk.Button(wm_row1, text="امسح اللوجو", font=font_small, relief="flat", padx=8)
    wm_logo_clear.pack(side="right")
    wm_logo_name = tk.Label(wm_row1, text="", font=font_small, fg="#0b6bcb")
    wm_logo_name.pack(side="right")
    wm_row2 = tk.Frame(wm_frame)
    wm_row2.pack(fill="x", pady=(4, 0))
    tk.Label(wm_row2, text="المكان:", font=font_ui).pack(side="right")
    wm_pos_radios = []
    for wm_text, wm_value in (("فوق", "top"), ("وسط", "middle"), ("تحت", "bottom")):
        radio = tk.Radiobutton(wm_row2, text=wm_text, font=font_ui, variable=wm_pos,
                               value=wm_value, anchor="e")
        radio.pack(side="right", padx=6)
        wm_pos_radios.append(radio)
    wm_row3 = tk.Frame(wm_frame)
    wm_row3.pack(fill="x", pady=(4, 0))
    tk.Label(wm_row3, text="الحجم:", font=font_ui).pack(side="right")
    wm_size_radios = []
    for wm_text, wm_value in (("صغير", "small"), ("متوسط", "medium"), ("كبير", "large")):
        radio = tk.Radiobutton(wm_row3, text=wm_text, font=font_ui, variable=wm_size,
                               value=wm_value, anchor="e")
        radio.pack(side="right", padx=6)
        wm_size_radios.append(radio)
    wm_widgets = wm_pos_radios + wm_size_radios + [wm_logo_btn, wm_logo_clear]

    def refresh_wm() -> None:
        path = wm_logo.get()
        wm_logo_name.configure(text=Path(path).name if path else "باستخدام النص اللي فوق")

    refresh_wm()

    def pick_wm_logo() -> None:
        picked = filedialog.askopenfilename(
            parent=root, title="اختار لوجو PNG شفاف",
            filetypes=[("PNG", "*.png"), ("كل الملفات", "*.*")])
        if picked:
            wm_logo.set(picked)
            refresh_wm()
            wm_on.set(True)
            refresh_states()

    def clear_wm_logo() -> None:
        wm_logo.set("")
        refresh_wm()

    # ------------------------------------------------ خلفية الفيديو
    bg_paths: list[str] = [str(p) for p in (cfg.get("bg_paths") or [])]
    bg_on = tk.BooleanVar(value=bool(bg_paths))
    bg_mode = tk.StringVar(value=cfg.get("bg_mode", "per-scene"))
    bg_blur = tk.BooleanVar(value=bool(cfg.get("bg_blur", True)))
    bg_label = tk.StringVar(value=f"{len(bg_paths)} صورة مختارة" if bg_paths else "مفيش صور مختارة")

    bg_frame = section(" خلفية الفيديو ")
    bg_top = tk.Frame(bg_frame)
    bg_top.pack(fill="x")
    bg_check = tk.Checkbutton(bg_top, text="استخدم صور من عندي", font=font_ui, variable=bg_on,
                              anchor="e")
    bg_check.pack(side="right")
    bg_pick_btn = tk.Button(bg_top, text="اختار صور…", font=font_small, relief="flat", padx=10)
    bg_pick_btn.pack(side="right", padx=8)
    tk.Label(bg_top, textvariable=bg_label, font=font_small, fg="#0b6bcb").pack(side="right")
    bg_opts = tk.Frame(bg_frame)
    bg_opts.pack(fill="x", pady=(4, 0))
    bg_per = tk.Radiobutton(bg_opts, text="صورة لكل كارت", font=font_ui, variable=bg_mode,
                            value="per-scene", anchor="e")
    bg_per.pack(side="right")
    bg_one = tk.Radiobutton(bg_opts, text="صورة واحدة للفيديو كله", font=font_ui, variable=bg_mode,
                            value="single", anchor="e")
    bg_one.pack(side="right", padx=12)
    bg_blur_check = tk.Checkbutton(bg_frame, text="غبّش الصورة شوية عشان النص يبان",
                                   font=font_ui, variable=bg_blur, anchor="e")
    bg_blur_check.pack(fill="x", pady=(2, 0))

    def pick_bg() -> None:
        picked = filedialog.askopenfilenames(
            parent=root, title="اختار صور الخلفية",
            filetypes=[("صور", "*.jpg *.jpeg *.png *.webp *.bmp"), ("كل الملفات", "*.*")])
        if picked:
            bg_paths[:] = list(picked)
            bg_label.set(f"{len(bg_paths)} صورة مختارة")
            bg_on.set(True)
            refresh_states()

    # ------------------------------------------------ مساحة السكرين
    screen_on = tk.BooleanVar(value=bool(cfg.get("screen_path")))
    screen_path = tk.StringVar(value=cfg.get("screen_path", "") or "")
    screen_in = tk.StringVar(value=cfg.get("screen_in", "all") or "all")
    screen_frame_var = tk.StringVar(value=cfg.get("screen_frame", "auto") or "auto")

    sc_frame = section(" مساحة السكرين ")
    sc_top = tk.Frame(sc_frame)
    sc_top.pack(fill="x")
    sc_check = tk.Checkbutton(sc_top, text="حط سكرين شوت أو تسجيل شاشة", font=font_ui,
                              variable=screen_on, anchor="e")
    sc_check.pack(side="right")
    sc_pick_btn = tk.Button(sc_top, text="اختار ملف…", font=font_small, relief="flat", padx=10)
    sc_pick_btn.pack(side="right", padx=8)
    sc_name = tk.Label(sc_top, text="", font=font_small, fg="#555")
    sc_name.pack(side="right")

    def refresh_screen_name() -> None:
        path = screen_path.get()
        sc_name.configure(text=Path(path).name if path else "مفيش ملف")

    refresh_screen_name()

    sc_opts = tk.Frame(sc_frame)
    sc_opts.pack(fill="x", pady=(4, 0))
    tk.Label(sc_opts, text="يظهر في:", font=font_ui).pack(side="right")
    sc_in_entry = tk.Entry(sc_opts, font=font_ui, justify="right", relief="solid", bd=1, width=10,
                           textvariable=screen_in)
    sc_in_entry.pack(side="right", padx=(4, 10))
    tk.Label(sc_opts, text="(all أو 2,3)", font=font_small, fg="#777").pack(side="right", padx=(0, 6))
    tk.Label(sc_opts, text="الإطار:", font=font_ui).pack(side="right")
    sc_frame_menu = tk.OptionMenu(sc_opts, screen_frame_var, "auto", "desktop", "phone")
    sc_frame_menu.configure(font=font_small, relief="flat", highlightthickness=0)
    sc_frame_menu.pack(side="right")

    def pick_screen() -> None:
        picked = filedialog.askopenfilename(
            parent=root, title="اختار سكرين شوت أو تسجيل شاشة",
            filetypes=[("صور وفيديو", "*.png *.jpg *.jpeg *.webp *.mp4 *.mov *.m4v *.webm"),
                       ("كل الملفات", "*.*")])
        if picked:
            screen_path.set(picked)
            refresh_screen_name()
            screen_on.set(True)
            refresh_states()

    # ------------------------------------------------ الصوت
    audio_mode = tk.StringVar(value=cfg.get("audio_mode", "none") or "none")
    wav_dir = tk.StringVar(value=cfg.get("wav_dir", "") or "")
    wav_file = tk.StringVar(value=cfg.get("wav_file", "") or "")
    gemini_key = tk.StringVar(value=cfg.get("gemini_key", "") or "")

    au_frame = section(" الصوت ")
    au_row1 = tk.Frame(au_frame)
    au_row1.pack(fill="x")
    au_none = tk.Radiobutton(au_row1, text="من غير صوت", font=font_ui, variable=audio_mode,
                             value="none", anchor="e")
    au_none.pack(side="right")
    au_wavs = tk.Radiobutton(au_row1, text="ملفات صوت من عندي", font=font_ui, variable=audio_mode,
                             value="wavs", anchor="e")
    au_wavs.pack(side="right", padx=10)
    au_dir_btn = tk.Button(au_row1, text="اختار مجلد…", font=font_small, relief="flat", padx=10)
    au_dir_btn.pack(side="right")
    au_row2 = tk.Frame(au_frame)
    au_row2.pack(fill="x", pady=(4, 0))
    au_file = tk.Radiobutton(au_row2, text="ملف واحد يتقطع لوحده", font=font_ui, variable=audio_mode,
                             value="file", anchor="e")
    au_file.pack(side="right")
    au_file_btn = tk.Button(au_row2, text="اختار ملف…", font=font_small, relief="flat", padx=10)
    au_file_btn.pack(side="right", padx=8)
    au_row3 = tk.Frame(au_frame)
    au_row3.pack(fill="x", pady=(4, 0))
    au_tts = tk.Radiobutton(au_row3, text="توليد تلقائي من النص (Gemini)", font=font_ui,
                            variable=audio_mode, value="tts", anchor="e")
    au_tts.pack(side="right")
    tk.Label(au_row3, text="المفتاح:", font=font_ui).pack(side="right", padx=(8, 4))
    au_key_entry = tk.Entry(au_row3, font=font_ui, justify="left", relief="solid", bd=1, width=20,
                            textvariable=gemini_key, show="•")
    au_key_entry.pack(side="right")
    au_hint = tk.Label(au_frame, text="من غير صوت، الفيديو بيطلع صامت زي الأول. المفتاح بيتحفظ على جهازك بس.",
                       font=font_small, fg="#8a6d00", anchor="e")
    au_hint.pack(fill="x", pady=(4, 0))

    def pick_wav_dir() -> None:
        picked = filedialog.askdirectory(parent=root, title="اختار مجلد التسجيلات (s01.wav, s02.wav …)")
        if picked:
            wav_dir.set(picked)
            audio_mode.set("wavs")
            refresh_states()

    def pick_wav_file() -> None:
        picked = filedialog.askopenfilename(
            parent=root, title="اختار ملف الصوت",
            filetypes=[("صوت", "*.wav *.mp3 *.m4a *.ogg"), ("كل الملفات", "*.*")])
        if picked:
            wav_file.set(picked)
            audio_mode.set("file")
            refresh_states()

    # ------------------------------------------------ التسميات
    labels_on = tk.BooleanVar(value=bool(cfg.get("labels", False)))
    fixed_title_var = tk.BooleanVar(value=bool(cfg.get("fixed_title", False)))
    lb_frame = section(" التسميات ")
    lb_row = tk.Frame(lb_frame)
    lb_row.pack(fill="x")
    lb_check = tk.Checkbutton(lb_row, text="تسمية ورقم لكل كارت", font=font_ui,
                              variable=labels_on, anchor="e")
    lb_check.pack(side="right")
    lb_fixed = tk.Checkbutton(lb_row, text="ثبّت العنوان في مكانه", font=font_ui,
                              variable=fixed_title_var, anchor="e")
    lb_fixed.pack(side="right", padx=14)
    tk.Label(lb_frame, text="التسمية بتتولد من أول كلمات كل سطر. عايز تسمية مختلفة؟ اكتب: التسمية | نص النقطة",
             font=font_small, fg="#777", anchor="e", justify="right",
             wraplength=max(400, win_w - 90)).pack(fill="x")

    # ================================================ الجزء الثابت تحت
    bar = tk.Frame(root)
    bar.pack(fill="x", padx=16, pady=(8, 4), side="bottom")
    foot = tk.Frame(root)
    foot.pack(fill="x", padx=16, pady=(0, 8), side="bottom")
    logbox = tk.Text(root, height=3, font=font_mono, wrap="word", bg="#f4f4f4",
                     relief="flat", state="disabled")
    logbox.pack(fill="x", padx=16, pady=(2, 4), side="bottom")
    status = tk.Label(root, text="جاهز.", font=font_ui, anchor="e", justify="right",
                      wraplength=max(400, win_w - 60), fg="#333")
    status.pack(fill="x", padx=16, pady=(2, 0), side="bottom")
    progress = ttk.Progressbar(root, mode="indeterminate")
    progress.pack(fill="x", padx=16, pady=(2, 4), side="bottom")

    run_btn = tk.Button(bar, text="اعمل الفيديو", font=font_big, bg="#0f9d58", fg="white",
                        activebackground="#0b7c45", activeforeground="white", relief="flat", pady=6)
    run_btn.pack(side="right", fill="x", expand=True)
    cancel_btn = tk.Button(bar, text="إلغاء", font=font_ui, relief="flat", padx=14, pady=6)
    open_btn = tk.Button(bar, text="افتح الفيديو", font=font_ui, relief="flat", padx=14, pady=6)

    folder_btn = tk.Button(foot, text="افتح مجلد الملفات", font=font_small,
                           relief="flat", fg="#0b6bcb")
    folder_btn.pack(side="right")
    note = tk.Label(foot, text="", font=font_small, fg="#8a6d00", anchor="e")
    note.pack(side="right", padx=8)

    def refresh_states() -> None:
        """كل قسم بيفعّل خياراته بس لما يكون مفتوح."""
        wm_state = "normal" if wm_on.get() else "disabled"
        for widget in wm_widgets:
            widget.configure(state=wm_state)
        bg_state = "normal" if bg_on.get() else "disabled"
        for widget in (bg_per, bg_one, bg_blur_check):
            widget.configure(state=bg_state)
        sc_state = "normal" if screen_on.get() else "disabled"
        for widget in (sc_in_entry, sc_frame_menu):
            widget.configure(state=sc_state)
        mode = audio_mode.get()
        au_dir_btn.configure(state="normal" if mode == "wavs" else "disabled")
        au_file_btn.configure(state="normal" if mode == "file" else "disabled")
        au_key_entry.configure(state="normal" if mode == "tts" else "disabled")
        note.configure(text="الفيديو هيطلع من غير صوت." if mode == "none" else "الصوت بيتزامن مع الكروت.")

    for widget in (wm_check, bg_check, bg_pick_btn, sc_check, sc_pick_btn, au_none, au_wavs,
                   au_file, au_tts, lb_check, lb_fixed):
        widget.configure(command=refresh_states)
    wm_logo_btn.configure(command=pick_wm_logo)
    wm_logo_clear.configure(command=clear_wm_logo)
    bg_pick_btn.configure(command=pick_bg)
    sc_pick_btn.configure(command=pick_screen)
    au_dir_btn.configure(command=pick_wav_dir)
    au_file_btn.configure(command=pick_wav_file)
    refresh_states()

    # ------------------------------------------------ التشغيل
    def log(line: str) -> None:
        logbox.configure(state="normal")
        logbox.insert("end", line + "\n")
        if int(logbox.index("end-1c").split(".")[0]) > 400:
            logbox.delete("1.0", "100.0")
        logbox.see("end")
        logbox.configure(state="disabled")

    def set_status(msg: str, color: str = "#333") -> None:
        status.configure(text=msg, fg=color)

    def set_busy(busy: bool) -> None:
        state["busy"] = busy
        if busy:
            run_btn.pack_forget()
            cancel_btn.pack(side="right", fill="x", expand=True)
            progress.start(12)
        else:
            cancel_btn.pack_forget()
            run_btn.pack(side="right", fill="x", expand=True)
            progress.stop()

    def collect_options() -> dict:
        return {
            "bg": list(bg_paths) if bg_on.get() else [],
            "bg_mode": bg_mode.get(),
            "bg_blur": 8 if (bg_on.get() and bg_blur.get()) else 0,
            "screen": screen_path.get() if screen_on.get() else None,
            "screen_in": (screen_in.get() or "all").strip(),
            "screen_frame": screen_frame_var.get(),
            "fixed_title": bool(fixed_title_var.get()),
            "labels": bool(labels_on.get()),
            "audio_mode": audio_mode.get(),
            "wav_dir": wav_dir.get() or None,
            "wav_file": wav_file.get() or None,
            "gemini_key": gemini_key.get(),
            "wm_on": bool(wm_on.get()),
            "wm_pos": wm_pos.get(),
            "wm_size": wm_size.get(),
            "wm_logo": wm_logo.get() or None,
        }

    def worker(idea: str, tool_dir: Path, watermark: str, options: dict) -> None:
        try:
            reel = run_pipeline(tool_dir, idea, lambda k, t: events.put((k, t)), state["cancel"],
                                watermark=watermark, options=options)
            events.put(("ok", reel))
        except Cancelled:
            events.put(("cancelled", ""))
        except RuntimeError as exc:
            events.put(("error", str(exc)))
        except Exception as exc:  # noqa: BLE001
            events.put(("error", f"حصلت مشكلة مش متوقعة: {exc}"))

    def pump() -> None:
        try:
            while True:
                kind, payload = events.get_nowait()
                if kind == "status":
                    set_status(str(payload), "#0b6bcb")
                elif kind == "log":
                    log(str(payload))
                elif kind == "ok":
                    reel = payload
                    state["reel"] = reel
                    set_busy(False)
                    silent = audio_mode.get() == "none"
                    set_status("الفيديو جاهز ✓  اتحفظ في renderer\\out\\reel.mp4"
                               + ("  (فيديو صامت)" if silent else "  (بصوت متزامن)"), "#0f7b3f")
                    open_btn.pack(side="right", padx=(8, 0))
                    try:
                        if IS_WIN:
                            os.startfile(str(reel))  # type: ignore[attr-defined]
                    except Exception:
                        pass
                elif kind == "cancelled":
                    set_busy(False)
                    set_status("اتلغى. مفيش فيديو اتطلع.", "#8a6d00")
                elif kind == "error":
                    set_busy(False)
                    msg = str(payload)
                    first = msg.split("\n")[0]
                    set_status(first, "#b3261e")
                    log("")
                    log(msg)
        except _queue.Empty:
            pass
        root.after(150, pump)

    def start() -> None:
        if state["busy"]:
            return
        tool_dir = state["tool"]
        if tool_dir is None:
            choose_tool()
            tool_dir = state["tool"]
            if tool_dir is None:
                return
        idea = text.get("1.0", "end").strip()
        watermark = watermark_var.get().strip()
        options = collect_options()
        save_config(tool_dir=str(tool_dir), watermark=watermark,
                    bg_paths=options["bg"], bg_mode=options["bg_mode"], bg_blur=bool(options["bg_blur"]),
                    screen_path=options["screen"] or "", screen_in=options["screen_in"],
                    screen_frame=options["screen_frame"], fixed_title=options["fixed_title"],
                    labels=options["labels"], audio_mode=options["audio_mode"],
                    wav_dir=options["wav_dir"] or "", wav_file=options["wav_file"] or "",
                    gemini_key=options["gemini_key"], wm_on=options["wm_on"],
                    wm_pos=options["wm_pos"], wm_size=options["wm_size"],
                    wm_logo=options["wm_logo"] or "")
        lines = [l.strip() for l in idea.splitlines() if l.strip()]
        if not lines:
            set_status("اكتب العنوان والنقط الأول، وبعدها اضغط الزرار.", "#b3261e")
            text.focus_set()
            return
        if len(lines) < 3:
            set_status("تمام، بس ٣ نقط أو أكتر بيطلعوا فيديو أحسن. ماشي باللي مكتوب.", "#8a6d00")
        try:
            saved.write_text(idea + "\n", encoding="utf-8")
        except OSError:
            pass
        open_btn.pack_forget()
        logbox.configure(state="normal")
        logbox.delete("1.0", "end")
        logbox.configure(state="disabled")
        state["cancel"].clear()
        set_busy(True)
        set_status("بدأت…")
        threading.Thread(target=worker, args=(idea, tool_dir, watermark, options), daemon=True).start()

    def cancel() -> None:
        state["cancel"].set()
        set_status("بوقف…", "#8a6d00")

    def open_folder() -> None:
        tool_dir = state["tool"]
        target = (tool_dir / "out" / "real") if tool_dir else HERE
        try:
            if IS_WIN and target.exists():
                os.startfile(str(target))  # type: ignore[attr-defined]
        except Exception:
            pass

    def open_reel() -> None:
        reel = state["reel"]
        try:
            if reel and Path(reel).is_file() and IS_WIN:
                os.startfile(str(reel))  # type: ignore[attr-defined]
        except Exception:
            pass

    def choose_tool() -> None:
        picked = filedialog.askdirectory(parent=root, title="اختار مجلد techno-bel-masry-toolkit")
        if not picked:
            return
        p = Path(picked)
        if not is_tool_dir(p):
            set_status("المجلد ده مش مجلد الأداة (لازم يكون فيه renderer و commands).", "#b3261e")
            return
        state["tool"] = p
        save_config(tool_dir=str(p))
        set_status("تمام، لقيت الأداة.", "#0f7b3f")

    run_btn.configure(command=start)
    cancel_btn.configure(command=cancel)
    open_btn.configure(command=open_reel)
    folder_btn.configure(command=open_folder)

    # عجلة الماوس تشتغل فوق أي ويدجت جوه منطقة السكرول
    def bind_wheel_tree(widget) -> None:
        try:
            bind_wheel(widget)
            for child in widget.winfo_children():
                bind_wheel_tree(child)
        except Exception:
            pass

    bind_wheel_tree(inner)

    if state["tool"] is None:
        set_status("مش لاقي مجلد الأداة. اضغط الزرار وهيسألك تختاره.", "#b3261e")
    else:
        set_status(f"جاهز. الأداة في: {state['tool']}")

    root.after(150, pump)
    root.mainloop()
    return 0


def main() -> int:
    args = sys.argv[1:]
    explicit = None
    if "--tool-dir" in args:
        i = args.index("--tool-dir")
        if i + 1 < len(args):
            explicit = args[i + 1]
    tool = find_tool_dir(explicit)
    if "--install" in args:
        if tool is None:
            print("مش لاقي مجلد الأداة. شغّل الإعداد من جوه مجلد techno-bel-masry-toolkit.")
            return 1
        return do_install(tool)
    if "--tk" in args:
        return main_gui(tool)
    port = 0
    if "--port" in args:
        try:
            port = int(args[args.index("--port") + 1])
        except (IndexError, ValueError):
            port = 0
    return start_server(tool, port, open_browser="--no-browser" not in args)


def _fatal(message: str) -> None:
    """لو حصل خطأ قبل ما النافذة تفتح، نظهر رسالة ويندوز بدل ما يختفي من غير أثر."""
    try:
        (HERE / "error-log.txt").write_text(message, encoding="utf-8")
    except OSError:
        pass
    try:
        import ctypes
        if IS_WIN:
            ctypes.windll.user32.MessageBoxW(None, message[:900], APP_NAME, 0x10)
    except Exception:
        pass
    print(message, file=sys.stderr)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception:
        import traceback
        _fatal("تكنو ميكر مش قدر يفتح.\n\n" + traceback.format_exc()[-900:])
        sys.exit(1)
