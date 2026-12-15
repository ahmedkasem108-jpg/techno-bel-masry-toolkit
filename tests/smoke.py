#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار سريع: الأداة تطلع script.md و cards.json سليمين من غير أي اعتماد خارجي.

    python3 tests/smoke.py
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IDEA = ROOT / "examples" / "idea.txt"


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
    print("كل الاختبارات عدّت")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
