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

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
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


def tool_supports_watermark(tool: Path) -> bool:
    """هل نسخة الأداة دي بتقبل تغيير الاسم اللي على الفيديو؟"""
    try:
        src = (tool / "commands" / "idea_to_video.py").read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return False
    return '"--watermark"' in src or "'--watermark'" in src


def run_pipeline(tool: Path, idea_text: str, emit, cancel: threading.Event,
                 watermark: str | None = None) -> Path:
    """يشغل الخطوات كلها. emit(kind, text): status | log | ok.

    watermark: النص اللي بيتكتب على الفيديو. None يعني الافتراضي من brand.json،
    والنص الفاضي يعني من غير أي علامة.
    """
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
    code, lines = run_step(idea_cmd,
                           tool, env, lambda l: emit("log", l), cancel, "idea", timeout=180)
    if cancel.is_set():
        raise Cancelled()
    if code != 0 or not cards.is_file():
        raise RuntimeError(explain("idea", code, lines))

    emit("status", "٢/٣ براجع الكروت…")
    code, lines = run_step([str(python), "commands/validate_cards.py", "out/real/cards.json"],
                           tool, env, lambda l: emit("log", l), cancel, "validate", timeout=120)
    if cancel.is_set():
        raise Cancelled()
    if code != 0:
        raise RuntimeError(explain("validate", code, lines))

    if npm is None:
        raise RuntimeError("مش لاقي npm على الجهاز. تأكد إن Node.js متثبت.")

    def render(extra: list[str]):
        cmd = [str(npm), "--prefix", "renderer", "run", "render", "--",
               "--props=../out/real/cards.json", "--timeout=120000", *extra]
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
    return reel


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

    root = tk.Tk()
    root.title(APP_NAME)
    root.geometry("640x730")
    root.minsize(560, 650)
    try:
        ico = HERE / ICON_NAME
        if ico.is_file():
            root.iconbitmap(default=str(ico))
    except Exception:
        pass

    font_ui = ("Segoe UI", 11)
    font_big = ("Segoe UI", 13, "bold")
    font_mono = ("Consolas", 9)
    state = {"tool": tool, "cancel": threading.Event(), "busy": False, "reel": None}
    events: "_queue.Queue[tuple[str, object]]" = _queue.Queue()

    head = tk.Label(root, text="تكنو ميكر", font=("Segoe UI", 20, "bold"), anchor="e")
    head.pack(fill="x", padx=16, pady=(14, 2))
    sub = tk.Label(root, text="من نص لفيديو رأسي بضغطة واحدة", font=font_ui, fg="#555", anchor="e")
    sub.pack(fill="x", padx=16)

    wm_row = tk.Frame(root)
    wm_row.pack(fill="x", padx=16, pady=(10, 0))
    wm_label = tk.Label(wm_row, text="الاسم على الفيديو", font=font_ui, anchor="e")
    wm_label.pack(side="right", padx=(0, 8))
    watermark_var = tk.StringVar(value=load_config().get("watermark", DEFAULT_WATERMARK))
    wm_entry = tk.Entry(wm_row, font=font_ui, justify="right", relief="solid", bd=1,
                        textvariable=watermark_var)
    wm_entry.pack(side="right", fill="x", expand=True, ipady=4)
    wm_hint = tk.Label(root, text="امسحها لو عايز الفيديو يطلع من غير أي اسم.",
                       font=("Segoe UI", 9), fg="#777", anchor="e")
    wm_hint.pack(fill="x", padx=16)

    hint = tk.Label(root, text="اكتب في أول سطر العنوان، وكل سطر بعده نقطة واحدة قصيرة.",
                    font=font_ui, anchor="e", justify="right", wraplength=590)
    hint.pack(fill="x", padx=16, pady=(12, 4))

    text = tk.Text(root, height=10, font=("Segoe UI", 12), wrap="word",
                   undo=True, relief="solid", bd=1, padx=10, pady=8)
    text.pack(fill="both", expand=True, padx=16)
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

    bar = tk.Frame(root)
    bar.pack(fill="x", padx=16, pady=(12, 4))
    run_btn = tk.Button(bar, text="اعمل الفيديو", font=font_big, bg="#0f9d58", fg="white",
                        activebackground="#0b7c45", activeforeground="white", relief="flat", pady=8)
    run_btn.pack(side="right", fill="x", expand=True)
    cancel_btn = tk.Button(bar, text="إلغاء", font=font_ui, relief="flat", padx=14, pady=8)
    open_btn = tk.Button(bar, text="افتح الفيديو", font=font_ui, relief="flat", padx=14, pady=8)

    progress = ttk.Progressbar(root, mode="indeterminate")
    progress.pack(fill="x", padx=16, pady=(2, 6))

    status = tk.Label(root, text="جاهز.", font=font_ui, anchor="e", justify="right",
                      wraplength=590, fg="#333")
    status.pack(fill="x", padx=16)

    logbox = tk.Text(root, height=8, font=font_mono, wrap="word", bg="#f4f4f4",
                     relief="flat", state="disabled")
    logbox.pack(fill="both", expand=False, padx=16, pady=(8, 4))

    foot = tk.Frame(root)
    foot.pack(fill="x", padx=16, pady=(0, 12))
    folder_btn = tk.Button(foot, text="افتح مجلد الملفات", font=("Segoe UI", 10),
                           relief="flat", fg="#0b6bcb")
    folder_btn.pack(side="right")
    note = tk.Label(foot, text="النسخة دي بتطلع فيديو صامت — الصوت بيتضاف بعد كده.",
                    font=("Segoe UI", 10), fg="#8a6d00", anchor="e")
    note.pack(side="right", padx=8)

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

    def worker(idea: str, tool_dir: Path, watermark: str) -> None:
        try:
            reel = run_pipeline(tool_dir, idea,
                                lambda k, t: events.put((k, t)), state["cancel"],
                                watermark=watermark)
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
                    set_status("الفيديو جاهز ✓  اتحفظ في renderer\\out\\reel.mp4", "#0f7b3f")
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
        save_config(tool_dir=str(tool_dir), watermark=watermark)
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
        threading.Thread(target=worker, args=(idea, tool_dir, watermark), daemon=True).start()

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
        picked = filedialog.askdirectory(title="اختار مجلد techno-bel-masry-toolkit")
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
    return main_gui(tool)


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
