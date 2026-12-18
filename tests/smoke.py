#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار سريع: الأداة تطلع script.md و cards.json سليمين من غير أي اعتماد خارجي.

    python3 tests/smoke.py
"""
import json
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IDEA = ROOT / "examples" / "idea.txt"
PUBLIC = ROOT / "renderer" / "public"


def write_png(path: Path, width: int, height: int, rgb=(30, 60, 120)) -> None:
    """أصغر PNG ممكن من غير أي مكتبة، للاختبار بس."""
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        body = struct.pack(">I", len(data)) + tag + data
        return body + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw))
    png += chunk(b"IEND", b"")
    path.write_bytes(png)


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        proc = subprocess.run(
            [sys.executable, str(ROOT / "commands" / "idea_to_video.py"),
             str(IDEA), "--out", tmp, "--writer", "template"],
            capture_output=True, text=True)
        print(proc.stdout.strip())
        if proc.returncode != 0:
            print(proc.stderr.strip())
            print("فشل: الأداة رجّعت كود", proc.returncode)
            return 1

        cards_path = Path(tmp) / "cards.json"
        script_path = Path(tmp) / "script.md"
        assert cards_path.exists(), "cards.json مش موجود"
        assert script_path.exists(), "script.md مش موجود"

        cards = json.loads(cards_path.read_text(encoding="utf-8"))
        scenes = cards["scenes"]
        assert scenes, "مفيش مشاهد"
        assert cards["fps"] and cards["width"] and cards["height"], "الصيغة ناقصة"
        assert cards["totalFrames"] == sum(s["frames"] for s in scenes), "totalFrames مش مطابق"
        assert cards["meta"]["watermark"]["text"] == "تكنو بالمصري", "الواترمارك غلط"
        assert all(s["captions"] for s in scenes), "فيه مشهد من غير كابشن"
        assert all(s["image"] == "" for s in scenes), "المثال المحلي محتاج صورة"
        assert all(c["end"] > c["start"] for s in scenes for c in s["captions"]), "توقيت كابشن غلط"

        check = subprocess.run(
            [sys.executable, str(ROOT / "commands" / "validate_cards.py"), str(cards_path)],
            capture_output=True, text=True)
        print(check.stdout.strip())
        if check.returncode != 0:
            print("فشل: validate_cards رفض الملف")
            return 1
        # ---------------- نسخة ٢: خلفية + سكرين + عنوان ثابت + تسميات
        before = set(p.name for p in (PUBLIC / "images" / "custom").glob("*")) \
            if (PUBLIC / "images" / "custom").is_dir() else set()
        bg1 = Path(tmp) / "bg1.png"
        bg2 = Path(tmp) / "bg2.png"
        shot = Path(tmp) / "shot.png"
        write_png(bg1, 108, 192, (12, 27, 58))
        write_png(bg2, 108, 192, (58, 27, 90))
        write_png(shot, 144, 72, (10, 20, 40))
        out2 = Path(tmp) / "v2"
        proc2 = subprocess.run(
            [sys.executable, str(ROOT / "commands" / "idea_to_video.py"), str(IDEA),
             "--out", str(out2), "--writer", "template",
             "--bg", str(bg1), "--bg", str(bg2), "--bg-blur", "8",
             "--screen", str(shot), "--screen-in", "all",
             "--fixed-title", "--labels", "auto"],
            capture_output=True, text=True)
        if proc2.returncode != 0:
            print(proc2.stdout, proc2.stderr)
            print("فشل: نسخة ٢ مش بتطلع كارتات")
            return 1
        cards2 = json.loads((out2 / "cards.json").read_text(encoding="utf-8"))
        scenes2 = cards2["scenes"]
        assert cards2["meta"]["title_style"]["fixed"] is True, "العنوان الثابت مش متسجل"
        assert cards2["meta"]["background"]["blur"] == 8, "التغبيش مش متسجل"
        assert cards2["meta"]["labels"]["captionTag"] is True, "التسميات مش متسجلة"
        assert all(s.get("step") for s in scenes2), "مش كل كارت له رقم"
        assert all(s.get("screen") for s in scenes2), "مش كل كارت له سكرين"
        assert all(s["image"].startswith("images/custom/") for s in scenes2), "الخلفية مش من صور المستخدم"
        assert all((PUBLIC / s["image"]).is_file() for s in scenes2), "صورة الخلفية مش متنسخة"
        assert all((PUBLIC / s["screen"]["src"]).is_file() for s in scenes2), "السكرين مش متنسخ"
        assert all(s["screen"]["w"] == 144 and s["screen"]["h"] == 72 for s in scenes2), "مقاس السكرين غلط"
        assert all(s["kicker"] for s in scenes2), "فيه كارت من غير تسمية"
        check2 = subprocess.run(
            [sys.executable, str(ROOT / "commands" / "validate_cards.py"), str(out2 / "cards.json")],
            capture_output=True, text=True)
        if check2.returncode != 0:
            print(check2.stdout)
            print("فشل: validate_cards رفض كارتات نسخة ٢")
            return 1
        print("نسخة ٢: الخلفية والسكرين والعنوان والتسميات كلها اتسجلت")

        # تنظيف الملفات اللي الاختبار نسخها
        after = set(p.name for p in (PUBLIC / "images" / "custom").glob("*"))
        for name in after - before:
            try:
                (PUBLIC / "images" / "custom" / name).unlink()
            except OSError:
                pass

    print("كل الاختبارات عدّت")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
