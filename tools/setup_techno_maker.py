#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تسطيب «تكنو ميكر» من الصفر — من غير أي مجلد تسطيب قديم.

اللي بيعمله (مرة واحدة):
  1. يتأكد إن ملفات الأداة كاملة.
  2. يتأكد من نسخة Python (ويقول بالعربي إزاي ينزّلها لو قديمة).
  3. يعمل بيئة معزولة .venv جوه مجلد الأداة وينزّل متطلبات بايثون.
  4. ينزّل مكتبات الرندر بـnpm.
  5. يعمل أيقونة على الديسكتوب.
  6. يفتح الأداة ويتأكد إنها بتردّ فعلًا على المتصفح.

كل اللي بيحصل بيتكتب في install-log.txt جنب الأداة.

الاستخدام:
    python tools/setup_techno_maker.py
    python tools/setup_techno_maker.py --tool "C:\\path\\to\\techno-bel-masry-toolkit"
    python tools/setup_techno_maker.py --no-launch
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

IS_WIN = os.name == "nt"
# النسخ اللي ليها نسخة numpy جاهزة (wheel) على ويندوز — من غير أي كومبايلر.
SUPPORTED_PY = ((3, 12), (3, 13), (3, 11), (3, 10))
PREFERRED_PY = (3, 12)
PY_INSTALLER_URL = "https://www.python.org/ftp/python/3.12.7/python-3.12.7-amd64.exe"
PY_INSTALLER_NAME = "python-3.12.7-amd64.exe"
NODE_URL = "https://nodejs.org/en/download"
PYTHON_URL = "https://www.python.org/downloads/windows/"
TOTAL = 6
LOG_NAME = "install-log.txt"

_LOG: list[str] = []


def _utf8_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass


STEP_EN = {
    1: "Checking the tool files",
    2: "Finding a supported Python",
    3: "Creating the Python environment",
    4: "Installing the render libraries (npm)",
    5: "Creating the desktop shortcut",
    6: "Starting the app and checking it responds",
}


def out(msg: str = "") -> None:
    """رسالة الشاشة: إنجليزي قصير ASCII، لأن كونسول ويندوز مش بيعرض العربي كويس."""
    print(msg, flush=True)


def say(msg: str = "") -> None:
    """رسالة اللوج: عربي كامل في install-log.txt (Notepad بيعرضه صح)."""
    _LOG.append(msg)
    if msg.isascii():
        print(msg, flush=True)


def step(n: int, title: str) -> None:
    say("")
    say(f"[{n}/{TOTAL}] {title}")
    say("-" * 48)
    out("")
    out(f"[{n}/{TOTAL}] {STEP_EN.get(n, '')}")


def save_log(tool: Path) -> None:
    try:
        (tool / LOG_NAME).write_text("\n".join(_LOG) + "\n", encoding="utf-8")
    except OSError:
        pass


def fail(msg: str, detail: str = "") -> int:
    say("")
    say("✗ " + msg)
    if detail.strip():
        say("")
        say("آخر اللي ظهر من الأمر:")
        for line in detail.strip().splitlines()[-15:]:
            say("   " + line)
    say("")
    say("التسطيب وقف. صلّح اللي مكتوب فوق وشغّل install-techno-maker.bat تاني.")
    say("SETUP_FAILED")
    if detail.strip():
        tail = [l for l in detail.strip().splitlines()[-8:]]
        out("")
        out("Last output:")
        for line in tail:
            out("   " + "".join(ch if 32 <= ord(ch) < 127 else "?" for ch in line)[:160])
    out("")
    out("SETUP FAILED - the setup stopped.")
    out("  The reason (in Arabic) is in: install-log.txt")
    out("  Fix the problem and run install-techno-maker.bat again.")
    return 1


def popen_kwargs() -> dict:
    if IS_WIN:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        return {"creationflags": flags} if flags else {}
    return {}


def run(cmd: list[str], cwd: Path, label: str, timeout: int = 1800,
        env: dict | None = None) -> tuple[int, str]:
    """بيشغّل أمر وبيطبع اللي بيطلع منه أول بأول.

    مخرجات الأمر بتتكتب في ملف مؤقت (مش pipe) لأن npm على ويندوز ساعات
    بيتخنق مع الـpipes، وبعدها بنقرا الملف ونطبع الجديد.
    """
    say("> " + " ".join(str(c) for c in cmd))
    try:
        tmp = Path(tempfile.gettempdir()) / f"tm-step-{os.getpid()}-{int(time.time() * 1000)}.log"
        fh = open(tmp, "wb")
    except OSError as exc:
        return 126, f"مش قدرت أجهّز ملف مؤقت للمخرجات: {exc}"
    try:
        proc = subprocess.Popen([str(c) for c in cmd], cwd=str(cwd), env=env,
                                stdin=subprocess.DEVNULL, stdout=fh,
                                stderr=subprocess.STDOUT, **popen_kwargs())
    except FileNotFoundError:
        fh.close()
        return 127, f"مش لاقي الأمر: {cmd[0]}"
    except OSError as exc:
        fh.close()
        return 126, f"مش قدرت أشغّل الأمر: {cmd[0]} ({exc})"
    finally:
        try:
            fh.close()
        except Exception:
            pass

    printed = 0
    lines: list[str] = []
    started = time.time()
    timed_out = False
    while True:
        try:
            content = tmp.read_bytes().decode("utf-8", "replace")
        except OSError:
            content = ""
        if len(content) > printed:
            for line in content[printed:].splitlines():
                line = line.rstrip()
                lines.append(line)
                if line:
                    say("   " + line[:200])
            printed = len(content)
        if proc.poll() is not None:
            break
        if time.time() - started > timeout:
            timed_out = True
            proc.kill()
            break
        time.sleep(0.4)
    try:
        tmp.unlink()
    except OSError:
        pass
    code = proc.wait()
    if timed_out:
        return 124, "\n".join(lines) + f"\n{label}: أخد وقت أطول من المسموح ({timeout} ثانية)."
    return code, "\n".join(lines)


def py_version(exe: str) -> tuple[int, int, int] | None:
    """بيسأل مفسّر بايثون عن نسخته؛ بيرجّع None لو مش شغال."""
    probe = "import sys;print('%d %d %d' % sys.version_info[:3])"
    try:
        out = subprocess.run([exe, "-c", probe], capture_output=True, text=True,
                             timeout=60, **popen_kwargs())
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    parts = (out.stdout or "").strip().split()
    if len(parts) != 3 or not all(x.isdigit() for x in parts):
        return None
    return int(parts[0]), int(parts[1]), int(parts[2])


def python_candidates() -> list[str]:
    """كل أماكن بايثون اللي ممكن تكون على الجهاز، الأكثر ترجيحًا الأول."""
    cands: list[str] = []
    py_launcher = shutil.which("py") or shutil.which("py.exe")
    for ver in ("3.12", "3.13", "3.11", "3.10"):
        if py_launcher:
            cands.append(f"{py_launcher} -{ver}")
    for base in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles"),
                 os.environ.get("ProgramFiles(x86)"), os.environ.get("SystemDrive", "C:") + "\\"):
        if not base:
            continue
        for ver in ("312", "313", "311", "310"):
            for rel in (f"Programs/Python/Python{ver}/python.exe", f"Python{ver}/python.exe"):
                cands.append(str(Path(base) / rel))
    for name in ("python3.12", "python3.13", "python3.11", "python3.10", "python3", "python"):
        found = shutil.which(name)
        if found:
            cands.append(found)
    cands.append(sys.executable)
    return cands


def run_maybe_launcher(cand: str) -> tuple[int, int, int] | None:
    """cand ممكن يكون 'py -3.12' (لانشر + وسيط) أو مسار مباشر."""
    if cand.endswith(".exe") and os.path.isfile(cand):
        return py_version(cand)
    if " " in cand:
        head, _, arg = cand.partition(" ")
        exe = shutil.which(head) or head
        try:
            out = subprocess.run([exe, arg, "-c", "import sys;print('%d %d %d' % sys.version_info[:3])"],
                                 capture_output=True, text=True, timeout=60, **popen_kwargs())
        except (OSError, subprocess.SubprocessError):
            return None
        if out.returncode != 0:
            return None
        parts = (out.stdout or "").strip().split()
        if len(parts) == 3 and all(x.isdigit() for x in parts):
            return int(parts[0]), int(parts[1]), int(parts[2])
        return None
    if os.path.isfile(cand):
        return py_version(cand)
    return None


def resolve_exe(cand: str) -> str:
    """لو cand لانشر زي 'C:\\Windows\\py.exe -3.12'، بنسأله عن python.exe الحقيقي.

    مهم: 'py.exe -3.12' كمسار واحد مش ممكن يتشغّل مباشرة، فلازم نستخرج المسار الحقيقي.
    """
    if " " not in cand:
        return cand
    head, _, arg = cand.partition(" ")
    head = shutil.which(head) or head
    try:
        out = subprocess.run([head, arg, "-c", "import sys;print(sys.executable)"],
                             capture_output=True, text=True, timeout=60, **popen_kwargs())
        if out.returncode == 0:
            lines = [l.strip() for l in (out.stdout or "").splitlines() if l.strip()]
            if lines and os.path.isfile(lines[-1]):
                return lines[-1]
    except (OSError, subprocess.SubprocessError):
        pass
    return head


def pick_interpreter() -> tuple[str, tuple[int, int, int], list[tuple[str, str]], list[str]]:
    """بيرجّع (المسار، النسخة، تقرير بكل اللي لقاه، وقائمة بدائل مدعومة بالترتيب)."""
    seen: list[tuple[str, str]] = []
    found: dict[tuple[int, int], str] = {}
    for cand in python_candidates():
        if not cand:
            continue
        ver = run_maybe_launcher(cand)
        if ver is None:
            continue
        label = f"{ver[0]}.{ver[1]}.{ver[2]}"
        seen.append((cand, label))
        key = (ver[0], ver[1])
        if key in [tuple(x) for x in SUPPORTED_PY] and key not in found:
            found[key] = cand
    ordered: list[str] = []
    for pref in SUPPORTED_PY:
        if pref in found:
            exe = resolve_exe(found[pref])
            if exe and exe not in ordered:
                ordered.append(exe)
    if ordered:
        ver = py_version(ordered[0]) or (0, 0, 0)
        return ordered[0], ver, seen, ordered
    return "", (0, 0, 0), seen, ordered


def install_supported_python() -> tuple[str, str]:
    """بينزّل ويثبّت Python 3.12 رسمي من python.org لو الجهاز مفيهوش نسخة مدعومة."""
    if not IS_WIN:
        return "", "التنزيل التلقائي لبايثون متاح على ويندوز بس."
    tmp = Path(tempfile.gettempdir()) / PY_INSTALLER_NAME
    say(f"بنزّل Python 3.12 من python.org ({PY_INSTALLER_URL})…")
    out("  Downloading Python 3.12 from python.org (about 26 MB) ...")
    try:
        urllib.request.urlretrieve(PY_INSTALLER_URL, tmp)
    except Exception as exc:
        return "", f"فشل تنزيل Python: {exc}"
    say(f"✓ اتنزّل ({tmp.stat().st_size} بايت). بنسطّبه بصمت (مستخدم واحد، من غير PATH)…")
    out("  Installing it for the current user only - no admin rights needed ...")
    code, detail = run([str(tmp), "/quiet", "InstallAllUsers=0", "PrependPath=0",
                        "Include_test=0", "Include_launcher=1", "Include_pip=1"],
                       Path(tempfile.gettempdir()), "python-installer", 1800)
    if code != 0:
        return "", detail
    for rel in ("Programs/Python/Python312/python.exe", "Python312/python.exe"):
        cand = Path(os.environ.get("LOCALAPPDATA", "")) / rel
        if cand.is_file() and py_version(str(cand)):
            return str(cand), ""
        cand = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / rel
        if cand.is_file() and py_version(str(cand)):
            return str(cand), ""
    return "", "التسطيب خلص بس مش لاقي python.exe بعديه."


def venv_python(tool: Path) -> Path:
    return tool / (".venv/Scripts/python.exe" if IS_WIN else ".venv/bin/python")


def find_npm() -> str | None:
    for name in ("npm.cmd", "npm.exe", "npm"):
        found = shutil.which(name)
        if found:
            return found
    bases = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
             os.environ.get("LOCALAPPDATA"), os.environ.get("APPDATA")]
    for base in bases:
        if not base:
            continue
        for rel in ("nodejs/npm.cmd", "Programs/nodejs/npm.cmd", "nodejs/npm"):
            p = Path(base) / rel
            if p.is_file():
                return str(p)
    return None


def npm_cmd(npm: str, args: list[str]) -> list[str]:
    """على ويندوز npm.cmd مش ملف تنفيذي، فلازم يتشغّل عن طريق cmd /c."""
    if IS_WIN:
        return ["cmd", "/c", npm, *args]
    return [npm, *args]


def wait_for_app(tool: Path, proc: subprocess.Popen, timeout: int = 75) -> tuple[int | None, str]:
    """بستنى الأداة تفتح بورت وتردّ عليه فعليًا."""
    server = tool / "server.json"
    deadline = time.time() + timeout
    last = "لسه مفيش server.json"
    while time.time() < deadline:
        if proc.poll() is not None and proc.returncode not in (0, None):
            return None, f"الأداة قفلت فورًا (كود {proc.returncode})."
        port = None
        try:
            data = json.loads(server.read_text(encoding="utf-8"))
            port = int(data.get("port") or 0) or None
        except Exception as exc:
            last = f"server.json لسه مش جاهز ({exc.__class__.__name__})"
        if port:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=3) as resp:
                    body = resp.read(4000)
                    if getattr(resp, "status", 200) == 200 and body:
                        return port, f"{len(body)}+ بايت"
            except Exception as exc:
                last = f"البورت {port} لسه مش بيرد ({exc.__class__.__name__})"
        time.sleep(1.5)
    return None, last


def main() -> int:
    _utf8_streams()
    parser = argparse.ArgumentParser(description="تسطيب تكنو ميكر من الصفر")
    parser.add_argument("--tool", default=None, help="مجلد الأداة (افتراضي: المجلد الأب لمجلد tools)")
    parser.add_argument("--no-launch", action="store_true", help="متفتحش الأداة في الآخر")
    args = parser.parse_args()

    here = Path(__file__).resolve()
    tool = Path(args.tool).resolve() if args.tool else here.parent.parent

    say("تكنو ميكر — التسطيب")
    say("=" * 48)
    say(f"مجلد الأداة: {tool}")

    # ---------------------------------------------------------------- 1) ملفات الأداة
    step(1, "بشوف ملفات الأداة")
    needed = ("techno_maker.py", "renderer/package.json", "commands/idea_to_video.py", "webui/index.html")
    missing = [n for n in needed if not (tool / n).is_file()]
    if missing:
        save_log(tool)
        return fail("المجلد اللي فيه التسطيب مش مجلد الأداة الكامل.\n"
                    "لازم يكون جواه techno_maker.py و commands و renderer و webui.\n"
                    f"الناقص: {', '.join(missing)}\n"
                    "الحل: فك ضغط الـZIP كامل في مجلد جديد، وبعدها شغّل install-techno-maker.bat من جواه.",
                    f"المجلد: {tool}")
    say("✓ ملفات الأداة كاملة.")
    out("  OK - tool files look complete.")

    # ---------------------------------------------------------------- 2) بايثون
    step(2, "بدوّر على نسخة Python مدعومة")
    chosen, chosen_ver, seen, picks = pick_interpreter()
    for cand, label in seen[:12]:
        say(f"  لقيت: {cand} → {label}")
    if chosen:
        say(f"✓ هستخدم: {chosen} (Python {chosen_ver[0]}.{chosen_ver[1]})")
        out(f"  OK - using Python {chosen_ver[0]}.{chosen_ver[1]}")
        if chosen_ver[:2] != PREFERRED_PY:
            say(f"  (النسخة المفضّلة {PREFERRED_PY[0]}.{PREFERRED_PY[1]} مش موجودة، ودي مدعومة برضه.)")
    else:
        if seen:
            say("! النسخ اللي على الجهاز مش مدعومة (محتاجين 3.10 لحد 3.13 عشان numpy يشتغل من غير كومبايلر).")
        else:
            say("! مفيش Python خالص على الجهاز.")
        out("  No supported Python found on this machine.")
        chosen, err = install_supported_python()
        if not chosen:
            save_log(tool)
            return fail("مفيش نسخة Python مدعومة (3.10 لحد 3.13) ومقدرتش أنزّل واحدة.\n"
                        f"نزّل Python 3.12 من: {PYTHON_URL}\n"
                        "وفي أول شاشة علّم على «Add python.exe to PATH»، وبعدها شغّل install-techno-maker.bat تاني.",
                        err)
        chosen_ver = py_version(chosen) or (3, 12, 0)
        say(f"✓ اتسطّبت Python {chosen_ver[0]}.{chosen_ver[1]} وبقت هي المستخدمة: {chosen}")
        out(f"  OK - installed Python {chosen_ver[0]}.{chosen_ver[1]} (no admin needed).")
    say(f"  مسار المفسّر: {chosen}")

    # ---------------------------------------------------------------- 3) البيئة المعزولة
    step(3, "بعمل بيئة بايثون معزولة (.venv) وبنزّل متطلباتها")
    py = venv_python(tool)
    if py.is_file():
        cur = py_version(str(py))
        if cur and (cur[0], cur[1]) in [tuple(x) for x in SUPPORTED_PY]:
            say(f"✓ البيئة موجودة بالفعل (Python {cur[0]}.{cur[1]}).")
        else:
            say(f"! البيئة القديمة بنسخة مش مدعومة ({cur}) — بمسحها وبعمل واحدة جديدة.")
            try:
                shutil.rmtree(tool / ".venv")
            except OSError as exc:
                save_log(tool)
                return fail("مقدرتش أمسح مجلد .venv القديم.\n"
                            "امسحه بإيدك من مجلد الأداة وشغّل install-techno-maker.bat تاني.", str(exc))
    if not py.is_file():
        tried: list[str] = []
        last_detail = ""
        for exe in (picks or [chosen]):
            if exe in tried:
                continue
            tried.append(exe)
            code, detail = run([exe, "-m", "venv", str(tool / ".venv")], tool, "venv", 900)
            if code == 0 and py.is_file():
                break
            last_detail = detail
            if len(picks) > 1:
                say(f"! فشل إنشاء البيئة بـ{exe}، بجرّب مفسّر تاني…")
                out(f"  venv failed with {exe} - trying another Python ...")
                try:
                    shutil.rmtree(tool / ".venv")
                except OSError:
                    pass
        if not py.is_file():
            save_log(tool)
            return fail("مقدرتش أعمل البيئة المعزولة (.venv).\n"
                        "ده بيحصل غالبًا لو نسخة بايثون ناقصة فيها وحدة venv/ensurepip، "
                        "أو لو مضاد الفيروسات بيمنع الكتابة في المجلد.\n"
                        f"نزّل نسخة Python كاملة من: {PYTHON_URL}", last_detail)
        say("✓ البيئة اتعملت.")
    ver = py_version(str(py))
    if not ver:
        save_log(tool)
        return fail("البيئة اتعملت بس مفيش بايثون جواها بيشتغل.\n"
                    "امسح مجلد .venv وشغّل install-techno-maker.bat تاني.")
    say(f"✓ بايثون جوه البيئة: {ver[0]}.{ver[1]}.{ver[2]}")

    code, detail = run([str(py), "-m", "pip", "--version"], tool, "pip", 180)
    if code != 0:
        say("  pip مش موجود في البيئة، بجرّب أظبّطه…")
        code, detail = run([str(py), "-m", "ensurepip", "--upgrade"], tool, "ensurepip", 600)
        if code != 0:
            save_log(tool)
            return fail("مقدرتش أجهّز pip جوه البيئة المعزولة.\n"
                        f"نزّل نسخة Python كاملة من: {PYTHON_URL}", detail)

    req = tool / "requirements-audio.txt"
    if not req.is_file():
        req = tool / "requirements.txt"
    if req.is_file():
        say("بنزّل متطلبات بايثون (ممكن تاخد دقيقة)…")
        code, detail = run([str(py), "-m", "pip", "install", "--disable-pip-version-check",
                         "--no-input", "--only-binary=:all:", "-r", str(req)], tool, "pip", 1800)
        if code != 0:
            save_log(tool)
            return fail("فشل تنزيل متطلبات بايثون.\n"
                        "التسطيب بيستخدم نسخ جاهزة (wheel) بس ومش بيبني من المصدر، "
                        "فلو الرسالة بتقول مفيش نسخة جاهزة يبقى نسخة بايثون مش مدعومة.\n"
                        f"النسخة المستخدمة: {ver[0]}.{ver[1]} — المدعوم: 3.10 لحد 3.13.", detail)
        say("✓ متطلبات بايثون اتسطبت.")
        out("  OK - Python packages installed (from prebuilt wheels, no compiler).")
    else:
        say("مفيش ملف متطلبات، هعدّي الخطوة.")

    code, detail = run([str(py), "-c", "import numpy; print('numpy', numpy.__version__)"],
                       tool, "numpy", 180)
    if code != 0:
        save_log(tool)
        return fail("البيئة اتعملت بس بايثون جواها مش شغال صح (مش لاقي numpy).\n"
                    "امسح مجلد .venv من مجلد الأداة وشغّل install-techno-maker.bat تاني.", detail)
    say("✓ البيئة شغالة: " + detail.strip().splitlines()[-1])

    # ---------------------------------------------------------------- 4) مكتبات الرندر
    step(4, "بنزّل مكتبات الرندر (npm)")
    npm = find_npm()
    if npm is None:
        save_log(tool)
        return fail("مش لاقي Node.js (npm) على الجهاز.\n"
                    f"نزّله من: {NODE_URL}\n"
                    "اختار نسخة LTS وثبّتها، وبعدها شغّل install-techno-maker.bat تاني.")
    say(f"✓ npm: {npm}")
    renderer = tool / "renderer"
    lock = renderer / "package-lock.json"
    flags = ["--ignore-scripts", "--no-audit", "--no-fund"]
    first = ["ci", *flags] if lock.is_file() else ["install", *flags]
    code, detail = run(npm_cmd(npm, first), renderer, "npm", 2400)
    if code != 0 and lock.is_file():
        say("  npm ci فشل، بجرّب npm install…")
        code, detail = run(npm_cmd(npm, ["install", *flags]), renderer, "npm", 2400)
    if code != 0:
        save_log(tool)
        return fail("فشل تنزيل مكتبات الرندر (npm).\n"
                    "اتأكد إن الإنترنت شغال وإن مفيش بروكسي بيمنع npm، وشغّل تاني.", detail)
    if not (renderer / "node_modules" / "remotion" / "package.json").is_file():
        save_log(tool)
        return fail("المكتبات نزلت بس Remotion مش موجود في node_modules.\n"
                    "امسح مجلد renderer\\node_modules وشغّل التسطيب تاني.", detail)
    say("✓ مكتبات الرندر اتسطبت.")
    out("  OK - render libraries installed.")

    # ---------------------------------------------------------------- 5) الأيقونة
    step(5, "بعمل أيقونة على الديسكتوب")
    quiet_env = dict(os.environ, TM_QUIET="1")
    code, detail = run([str(py), str(tool / "techno_maker.py"), "--install", "--tool-dir", str(tool)],
                    tool, "install", 300, env=quiet_env)
    if code != 0:
        say("! مقدرتش أعمل أيقونة الديسكتوب، بس الأداة نفسها جاهزة.")
        say("  هتقدر تشغلها من الملف: techno_maker.py")
    else:
        say("✓ الأيقونة جاهزة على الديسكتوب.")

    # ---------------------------------------------------------------- 6) التشغيل
    step(6, "بفتح الأداة وبتأكد إنها شغالة")
    if args.no_launch:
        say("(اتخطّى فتح الأداة بناءً على الطلب.)")
        say("")
        say("=" * 48)
        say("تم التسطيب بنجاح ✓")
        say("=" * 48)
        say("SETUP_OK")
        out("SETUP OK - everything is installed.")
        save_log(tool)
        return 0

    say("الأداة بتفتح دلوقتي على 127.0.0.1 والمتصفح هيفتح لوحده…")
    launch = [str(py), str(tool / "techno_maker.py")]
    try:
        proc = subprocess.Popen(launch, cwd=str(tool), **popen_kwargs())
    except OSError as exc:
        save_log(tool)
        return fail(f"التسطيب خلص بس مقدرتش أفتح الأداة: {exc}\n"
                    "افتحها من أيقونة «تكنو ميكر» على الديسكتوب.")

    port, info = wait_for_app(tool, proc)
    if port is None:
        save_log(tool)
        return fail("التسطيب خلص بس الأداة ما فتحتش على المتصفح.\n"
                    "افتحها من أيقونة «تكنو ميكر» على الديسكتوب، ولو لسه مش شغالة ابعت install-log.txt.",
                    info)
    say(f"✓ الأداة ردّت على http://127.0.0.1:{port}/ ({info})")
    out(f"  OK - the app answered on http://127.0.0.1:{port}/")
    say("")
    say("=" * 48)
    say("تم التسطيب بنجاح ✓")
    say("=" * 48)
    say("من هنا ورايح: دبل كليك على أيقونة «تكنو ميكر» على الديسكتوب.")
    say(f"مجلد الأداة: {tool}")
    say("SETUP_OK")
    save_log(tool)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        say("\nاتلغى.")
        sys.exit(130)
