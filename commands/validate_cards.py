#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""validate-cards — يتأكد إن ملف cards.json مطابق لهوية تكنو بالمصري.

الاستخدام:
    python3 commands/validate_cards.py examples/out/cards.json
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRAND_PATH = ROOT / "templates" / "brand.json"
PUBLIC = ROOT / "renderer" / "public"
REQUIRED_ROLES = {"hook", "cta", "question"}


def check(cards: dict, brand: dict) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    rules = brand["rules"]

    for field in ("fps", "width", "height", "scenes"):
        if field not in cards:
            errors.append(f"ناقص حقل: {field}")
    scenes = cards.get("scenes") or []
    if not scenes:
        return errors + ["مفيش مشاهد."], warnings

    meta = cards.get("meta") or {}
    safe = meta.get("safe_area") or brand["safe_area"]["vertical"]
    if not scenes:
        return errors + ["مفيش مشاهد."], warnings

    watermark = meta.get("watermark")
    if not isinstance(watermark, dict) or not isinstance(watermark.get("text"), str):
        errors.append("الواترمارك ناقص أو مش نص (meta.watermark.text).")
    elif not watermark["text"].strip() and not watermark.get("image"):
        warnings.append("الفيديو هيطلع من غير اسم على الكارت (الواترمارك فاضي).")
    logo = (watermark.get("image") or "") if isinstance(watermark, dict) else ""
    if logo and not (PUBLIC / logo).is_file():
        errors.append(f"ملف لوجو العلامة المائية مش موجود في public: {logo}")
    if isinstance(watermark, dict) and watermark.get("enabled") is False and logo:
        warnings.append("العلامة المائية مقفولة، فملف اللوجو مش هيستخدم.")

    labels = meta.get("labels") or {}
    screen_meta = meta.get("screen") or {}

    for i, scene in enumerate(scenes, start=1):
        sid = scene.get("id") or f"#{i}"
        # ---- نسخة ٢: مساحة السكرين
        screen = scene.get("screen")
        if isinstance(screen, dict) and screen:
            kind = screen.get("type") or "image"
            src = screen.get("src") or ""
            if kind not in ("image", "video"):
                errors.append(f"{sid}: نوع السكرين مش معروف: {kind}")
            if not src:
                errors.append(f"{sid}: السكرين من غير ملف.")
            elif not (PUBLIC / src).is_file():
                errors.append(f"{sid}: ملف السكرين مش موجود في public: {src}")
            if not isinstance(screen.get("w"), int) or not isinstance(screen.get("h"), int):
                warnings.append(f"{sid}: مقاس السكرين مش معروف، هيتحسب 16:9.")
        # ---- نسخة ٢: رقم الكارت
        step = scene.get("step")
        if step is not None:
            index = step.get("index") if isinstance(step, dict) else None
            total = step.get("total") if isinstance(step, dict) else None
            if not isinstance(index, int) or not isinstance(total, int) or not (1 <= index <= total):
                errors.append(f"{sid}: رقم الكارت غلط: {step}")
        elif labels.get("captionTag"):
            warnings.append(f"{sid}: التسميات مفعّلة بس الكارت من غير رقم.")
        if not scene.get("headline"):
            errors.append(f"{sid}: من غير عنوان.")
        if not scene.get("image"):
            warnings.append(f"{sid}: من غير صورة (الكارت هيطلع على خلفية سادة).")
        if not scene.get("kicker"):
            warnings.append(f"{sid}: من غير بادج.")
        if not scene.get("frames"):
            errors.append(f"{sid}: من غير عدد فريمات.")
        caps = scene.get("captions") or []
        if not caps:
            warnings.append(f"{sid}: من غير كابشن.")
        for cue in caps:
            text = cue.get("text", "")
            if len(text) > 34:
                errors.append(f"{sid}: كابشن أطول من ٣٤ حرف: {text}")
            if len(text.split()) > 5:
                errors.append(f"{sid}: كابشن أكتر من ٥ كلمات: {text}")
            elif len(text.split()) == 5:
                warnings.append(f"{sid}: كابشن ٥ كلمات (نتيجة دمج آخر كلمة زي خوارزمية الحزمة).")
            if cue.get("end", 0) <= cue.get("start", 0):
                errors.append(f"{sid}: توقيت كابشن غلط.")
        if scene.get("duration", 0) < rules["min_scene_seconds"]:
            warnings.append(f"{sid}: مدة قصيرة أوي ({scene.get('duration')} ثانية).")

    if screen_meta and not any(isinstance(sc.get("screen"), dict) for sc in scenes):
        warnings.append("meta.screen موجود بس مفيش كارت فيه سكرين.")

    return errors, warnings


def main() -> int:
    if len(sys.argv) != 2:
        print("الاستخدام: python3 commands/validate_cards.py <cards.json>")
        return 2
    cards = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    brand = json.loads(BRAND_PATH.read_text(encoding="utf-8"))
    errors, warnings = check(cards, brand)
    for warning in warnings:
        print(f"! {warning}")
    for error in errors:
        print(f"\u2717 {error}")
    print("سليم: مطابق للهوية" if not errors else f"فيه {len(errors)} مشكلة")
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
