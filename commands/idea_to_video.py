#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""idea-to-video — من فكرة لفيديو جاهز: سكريبت مقسم لمشاهد + cards.json.

النسخة الأولى: مفيش رندر ومفيش نشر. الأداة بتطلع:
  1. script.md   — السكريبت مقسم مشاهد (تعليق صوتي + كارت + صورة + كابشن)
  2. cards.json  — ملف الكروت الجاهز لمحرك الرندر (هوية تكنو بالمصري)

الاستخدام:
    python3 commands/idea_to_video.py examples/idea.txt --out examples/out
    GEMINI_API_KEY=... python3 commands/idea_to_video.py idea.txt --writer gemini --out out/
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRAND_PATH = ROOT / "templates" / "brand.json"
PROMPT_PATH = ROOT / "templates" / "prompts.md"
IMAGES_PATH = ROOT / "templates" / "cards_images.json"

BULLET = re.compile(r"^\s*(?:[-*\u2022\u2013\u2014]|\d+[\.\)\-])\s*")


# ---------------------------------------------------------------- helpers

def load_brand() -> dict:
    with open(BRAND_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def read_idea(path: Path) -> list[str]:
    if not path.exists():
        sys.exit(f"ملف الفكرة مش موجود: {path}")
    lines = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = BULLET.sub("", raw).strip()
        if not line or line.startswith("#"):
            continue
        lines.append(line)
    if not lines:
        sys.exit("ملف الفكرة فاضي: اكتب سطر واحد على الأقل.")
    return lines


def split_headline(text: str, max_chars: int = 48) -> tuple[str, str]:
    """يقسم السطر لعنوان كارت + سطر تحت، عند أقرب وقفة طبيعية (نقطتين/فاصلة/شرطة)."""
    text = text.strip()
    if len(text) <= max_chars:
        return text, ""
    for sep in ("\u061b", ":", "\u060c", " \u2014 "):
        idx = text.find(sep)
        if 8 <= idx <= max_chars:
            return text[:idx].strip(), text[idx + len(sep):].strip(" \u060c,")
    cut = text[:max_chars]
    idx = cut.rfind(" ")
    if idx > 16:
        head = text[:idx].rstrip(" \u060c,.")
        rest = text[idx:].strip(" \u060c,.")
    else:
        head = cut.rstrip()
        rest = text[max_chars:].strip(" \u060c,.")
    if len(rest) > 90:
        rest = rest[:90].rsplit(" ", 1)[0] + "\u2026"
    return head, rest


def chunk_caption(text: str, max_words: int, max_chars: int) -> list[str]:
    """يقسم النص لقطع متساوية تقريبًا، وكل قطعة جملة كاملة مش كلمة سايبة."""
    words = text.split()
    if not words:
        return []
    chunks = 1
    while chunks < len(words):
        base, extra = divmod(len(words), chunks)
        sizes = [base + (1 if i < extra else 0) for i in range(chunks)]
        parts, i = [], 0
        for size in sizes:
            parts.append(" ".join(words[i:i + size]))
            i += size
        if all(len(part) <= max_chars for part in parts):
            return parts
        chunks += 1
    return [" ".join(words)]


def estimate_duration(text: str, wps: float, min_s: float, pause: float = 0.35) -> float:
    words = max(1, len(text.split()))
    return round(max(min_s, words / wps + pause), 2)


def text_box(fmt: dict, safe: dict) -> dict:
    width = fmt["width"] - safe["left"] - safe["right"]
    safe_h = fmt["height"] - safe["top"] - safe["bottom"]
    return {
        "x": safe["left"],
        "y": int(safe["top"] + safe_h * 0.30),
        "w": width,
        "h": int(safe_h * 0.38),
    }


def headline_size(headline: str, fmt: dict, box_w: int = 936, max_lines: int = 2) -> int:
    """أكبر حجم خط يخلي العنوان في ٣ سطور بحد أقصى (تقدير عرض الحرف العربي ~0.65em)."""
    chars = max(1, len(headline))
    for size in (96, 88, 80, 72, 66, 60, 54, 48, 44, 40):
        if chars * 0.65 * size <= max_lines * box_w * 0.92:
            return size
    return 48


def watermark_box(fmt: dict, safe: dict, brand: dict) -> dict:
    """الواترمارك بيتحط في المساحة الفاضية فوق بلوك النص، مش فوق الكلام."""
    safe_h = fmt["height"] - safe["top"] - safe["bottom"]
    return {
        "text": brand["watermark"]["text"],
        "opacity": brand["watermark"]["opacity"],
        "color": brand["watermark"]["color"],
        "animation": brand["watermark"]["animation"],
        "placement": brand["watermark"]["placement"],
        "anchor": "empty_space_above_text",
        "x": fmt["width"] // 2,
        "y": int(safe["top"] + safe_h * 0.14),
    }


def image_prompt(scene_hint: str, brand: dict, fmt: dict) -> str:
    ratio = "9:16 vertical" if fmt["height"] > fmt["width"] else "16:9 horizontal"
    return f"{scene_hint}. {brand['image_style']['suffix']}, {ratio}"


def pick_image(scene: dict, manifest: dict, used: set) -> str:
    """يختار أقرب صورة معتمدة للمشهد من وسومها + الـimage_prompt، ومن غير تكرار."""
    prompt = (scene["card"].get("image_prompt", "") + " " + scene["card"].get("headline", "")).lower()
    role = scene.get("role", "point")
    role_default = {"hook": "s04.jpg", "cta": "s07.jpg", "question": "s13.jpg"}.get(role)
    best, best_score = "", 0
    for name, tags in manifest["images"].items():
        if name in used:
            continue
        score = sum(1 for tag in tags if tag.lower() in prompt)
        if role_default == name:
            score += 1
        if score > best_score:
            best, best_score = name, score
    if not best:
        pool = [n for n in manifest["images"] if n not in used]
        best = pool[0] if pool else ""
    return best


def pick(options: list[str], seed_text: str, seed: int) -> str:
    h = hashlib.sha256(f"{seed_text}|{seed}".encode("utf-8")).hexdigest()
    return options[int(h, 16) % len(options)]


# ---------------------------------------------------------------- writers

def build_scenes_template(idea: list[str], brand: dict, fmt: dict, safe: dict,
                          max_scenes: int, seed: int) -> tuple[str, list[dict]]:
    rules = brand["rules"]
    key = idea[0].strip(" .\u060c")
    if len(key) > 60:
        key = key[:60].rsplit(" ", 1)[0]
    title = idea[0]
    kicker = " ".join(key.split()[:3])

    points = idea[1:] if len(idea) > 1 else [idea[0]]
    budget = max(1, max_scenes - 3)
    if len(points) > budget:
        group = -(-len(points) // budget)
        points = [" \u2014 ".join(points[i:i + group]) for i in range(0, len(points), group)]

    scenes: list[dict] = []

    hook = pick(brand["hooks"], key, seed)
    head, sub = split_headline(key)
    scenes.append(make_scene("hook", hook, head, sub,
                             "opening shot, dramatic tech scene with a glowing object in focus",
                             brand, fmt, safe, sfx="whoosh", kicker=kicker))

    for i, point in enumerate(points, start=1):
        head, sub = split_headline(point)
        scenes.append(make_scene("point", point, head, sub,
                                 f"scene {i}, close-up of a screen with abstract glowing UI panels",
                                 brand, fmt, safe, sfx="whoosh", kicker=kicker))

    cta = brand["cta"]
    scenes.append(make_scene("cta", cta["narration"], cta["on_screen"], "",
                             "friendly closing scene, soft neon glow, no faces",
                             brand, fmt, safe, sfx="pop", kicker=kicker))

    question = pick(brand["question_variants"], key, seed + 1)
    scenes.append(make_scene("question", question, brand["closing_question"]["on_screen"], "",
                             "closing scene, single glowing element in the centre",
                             brand, fmt, safe, sfx="pop", kicker=kicker))
    return title, scenes


def build_scenes_gemini(idea: list[str], brand: dict, fmt: dict, safe: dict,
                        max_scenes: int, model: str) -> tuple[str, list[dict]]:
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        sys.exit("GEMINI_API_KEY مش موجود في البيئة. استخدم --writer template أو حدد المفتاح.")
    template = PROMPT_PATH.read_text(encoding="utf-8")
    prompt = (template
              .replace("{{IDEA}}", "\n".join(f"- {line}" for line in idea))
              .replace("{{MAX_SCENES}}", str(max_scenes))
              .replace("{{BRAND}}", json.dumps({
                  "brand": brand["brand"]["name"],
                  "tone": brand["brand"]["tone"],
                  "cta": brand["cta"]["narration"],
                  "closing_question": brand["closing_question"]["narration"],
                  "caption_max_words": brand["rules"]["caption_max_words"],
              }, ensure_ascii=False)))
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.9, "responseMimeType": "application/json"},
    }).encode("utf-8")
    url = (f"https://generativelanguage.googleapis.com/v1beta/models/"
           f"{model}:generateContent?key={api_key}")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        sys.exit(f"Gemini رجّع خطأ {exc.code}: {exc.read().decode('utf-8', 'replace')[:400]}")
    except urllib.error.URLError as exc:
        sys.exit(f"مش قادر أوصل لـ Gemini: {exc.reason}")

    try:
        text = payload["candidates"][0]["content"]["parts"][0]["text"]
        data = json.loads(text)
    except (KeyError, IndexError, json.JSONDecodeError) as exc:
        sys.exit(f"رد Gemini مش JSON متوقع: {exc}")

    scenes_raw = data.get("scenes") or []
    if not scenes_raw:
        sys.exit("Gemini رجّع من غير مشاهد.")
    title = (data.get("title") or idea[0]).strip()

    scenes: list[dict] = []
    for item in scenes_raw[:max_scenes]:
        role = item.get("role") if item.get("role") in {"hook", "point", "cta", "question"} else "point"
        narration = (item.get("narration") or "").strip()
        if not narration:
            continue
        head = (item.get("headline") or "").strip()
        sub = (item.get("subline") or "").strip()
        if not head:
            head, extra = split_headline(narration)
            sub = sub or extra
        scenes.append(make_scene(role, narration, head, sub,
                                 item.get("image_prompt") or "abstract neon tech scene",
                                 brand, fmt, safe, sfx=item.get("sfx") or "whoosh"))
    if not scenes:
        sys.exit("Gemini رجّع مشاهد من غير نص.")
    return title, scenes


def make_scene(role: str, narration: str, headline: str, subline: str,
               hint: str, brand: dict, fmt: dict, safe: dict, sfx: str,
               kicker: str = "") -> dict:
    rules = brand["rules"]
    return {
        "role": role,
        "narration": narration,
        "duration_s": estimate_duration(narration, rules["words_per_second"], rules["min_scene_seconds"]),
        "captions": chunk_caption(narration, rules["caption_max_words"], rules["caption_max_chars"]),
        "sfx": sfx,
        "card": {
            "kicker": kicker,
            "headline": headline,
            "subline": subline,
            "font": brand["fonts"]["headline"],
            "font_size_px": headline_size(headline, fmt, text_box(fmt, safe)["w"]),
            "color": brand["palette"]["text_primary"],
            "align": "center",
            "box": text_box(fmt, safe),
            "image_prompt": image_prompt(hint, brand, fmt),
            "image_hint": hint,
            "image_aspect": "9:16" if fmt["height"] > fmt["width"] else "16:9",
        },
    }



# ---------------------------------------------------------------- شكل الحزمة (techno-card-kit)

def kit_font_size(headline: str) -> int:
    """نفس قاعدة الحزمة: ٨٤ / ٧٦ / ٦٨ حسب طول العنوان، عشان يفضل سطرين."""
    n = len(headline.strip())
    return 84 if n <= 24 else 76 if n <= 30 else 68


def kit_captions(narration: str, duration: float, max_words: int = 4, max_chars: int = 34) -> list[dict]:
    """نفس خوارزمية الحزمة: ٤ كلمات / ٣٤ حرف للقطعة، ومفيش قطعة كلمة واحدة في الآخر."""
    words = narration.split()
    chunks: list[str] = []
    cur: list[str] = []
    for word in words:
        trial = cur + [word]
        if cur and (len(trial) > max_words or len(" ".join(trial)) > max_chars):
            chunks.append(" ".join(cur))
            cur = [word]
        else:
            cur = trial
    if cur:
        chunks.append(" ".join(cur))
    if len(chunks) > 1 and len(chunks[-1].split()) <= 1:
        last = chunks.pop()
        chunks[-1] = f"{chunks[-1]} {last}"
    step = duration / max(1, len(chunks))
    return [
        {"text": text, "start": round(i * step, 3), "end": round((i + 1) * step, 3)}
        for i, text in enumerate(chunks)
    ]


def to_kit_scene(scene: dict, fps: int) -> dict:
    duration = scene["duration_s"]
    image = scene["card"].get("image") or ""
    return {
        "id": scene["id"],
        "image": f"images/{image}" if image else "",
        "kicker": scene["card"].get("kicker", ""),
        "headline": scene["card"]["headline"],
        "fontSize": kit_font_size(scene["card"]["headline"]),
        "frames": max(1, round(duration * fps)),
        "duration": duration,
        "audio": f"audio/{scene['id']}.wav",
        "narration": scene["narration"],
        "captions": kit_captions(scene["narration"], duration),
        "panel": scene["card"].get("panel"),
    }

# ---------------------------------------------------------------- checks

def run_checks(title: str, scenes: list[dict], brand: dict, fmt: dict, safe: dict) -> dict:
    rules = brand["rules"]
    problems: list[str] = []
    warnings: list[str] = []

    if not scenes or scenes[0]["role"] != "hook":
        problems.append("أول مشهد لازم يكون الهوك (الهوك في أول فريم).")
    if scenes and scenes[-1]["role"] != "question":
        problems.append("آخر مشهد لازم يكون سؤال للجمهور.")
    if scenes and "\u061f" not in scenes[-1]["narration"] and "?" not in scenes[-1]["narration"]:
        warnings.append("السؤال الأخير مش فيه علامة استفهام، راجعه.")
    if not any(s["role"] == "cta" for s in scenes):
        problems.append("مفيش مشهد CTA (لايك/حفظ/شير/متابعة).")

    for i, scene in enumerate(scenes, start=1):
        for cap in scene["captions"]:
            if len(cap) > rules["caption_max_chars"]:
                problems.append(f"مشهد {i}: كابشن أطول من {rules['caption_max_chars']} حرف: {cap}")
        box = scene["card"]["box"]
        if not (box["x"] >= safe["left"]
                and box["x"] + box["w"] <= fmt["width"] - safe["right"]
                and box["y"] >= safe["top"]
                and box["y"] + box["h"] <= fmt["height"] - safe["bottom"]):
            problems.append(f"مشهد {i}: صندوق النص برّه المساحة الآمنة.")
        if not scene["card"]["headline"].strip():
            problems.append(f"مشهد {i}: الكارت من غير عنوان.")

    return {
        "passed": not problems,
        "problems": problems,
        "warnings": warnings,
        "hook_first_frame": bool(scenes) and scenes[0]["role"] == "hook",
        "question_at_end": bool(scenes) and scenes[-1]["role"] == "question",
        "cta_present": any(s["role"] == "cta" for s in scenes),
        "safe_area_checked": True,
        "watermark_set": bool(str(brand["watermark"]["text"]).strip()),
    }


# ---------------------------------------------------------------- output

def write_script_md(path: Path, title: str, scenes: list[dict], fmt: dict,
                    total: float, writer: str) -> None:
    lines = [f"# {title}", "",
             f"- الصيغة: {fmt['width']}\u00d7{fmt['height']}",
             f"- عدد المشاهد: {len(scenes)}",
             f"- المدة التقديرية: {total:.1f} ثانية",
             f"- الكاتب: {writer}",
             ""]
    clock = 0.0
    for i, scene in enumerate(scenes, start=1):
        start, end = clock, clock + scene["duration_s"]
        clock = end
        block = [f"## مشهد {i} \u2014 {scene['role']} ({start:.1f}\u2013{end:.1f} ثانية)", "",
                 f"**التعليق الصوتي:** {scene['narration']}", "",
                 f"**الكارت:** {scene['card']['headline']}"]
        if scene["card"]["subline"]:
            block.append(f"**سطر تحت:** {scene['card']['subline']}")
        block += ["",
                  f"**الكابشن:** {' | '.join(scene['captions'])}", "",
                  f"**الصورة:** {scene['card'].get('image_hint', '')} (+ نمط الهوية)", ""]
        lines += block
    path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="من فكرة لفيديو: سكريبت مشاهد + cards.json")
    parser.add_argument("idea", help="ملف الفكرة (سطر أو أكتر)")
    parser.add_argument("--out", default="out", help="مجلد الخرج (افتراضي: out)")
    parser.add_argument("--format", choices=["vertical"], default="vertical")
    parser.add_argument("--writer", choices=["auto", "template", "gemini"], default="template")
    parser.add_argument("--model", help="موديل Gemini (أسماء الموديلات بتتغير؛ عدّلها لو رجّع 404)", default=os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--max-scenes", type=int, default=None)
    parser.add_argument("--terminal", default="", help="سطر أسفل الكادر بستايل التيرمنال (اختياري)")
    parser.add_argument("--cards-images", action="store_true",
                        help="يوزّع صور الكروت المعتمدة على المشاهد حسب image_prompt")
    parser.add_argument("--watermark", default=None,
                        help="النص اللي بيتكتب على الفيديو (الافتراضي من brand.json). سيبها فاضية عشان الفيديو يطلع من غير علامة.")
    args = parser.parse_args()

    brand = load_brand()
    if args.watermark is not None:
        brand["watermark"]["text"] = args.watermark.strip()
    rules = brand["rules"]
    fmt = brand["formats"][args.format]
    safe = brand["safe_area"][args.format]
    max_scenes = args.max_scenes or rules["max_scenes"]

    idea = read_idea(Path(args.idea))

    writer = args.writer
    if writer == "auto":
        writer = "gemini" if os.environ.get("GEMINI_API_KEY") else "template"

    if writer == "gemini":
        title, scenes = build_scenes_gemini(idea, brand, fmt, safe, max_scenes, args.model)
    else:
        title, scenes = build_scenes_template(idea, brand, fmt, safe, max_scenes, args.seed)

    for i, scene in enumerate(scenes, start=1):
        scene["id"] = f"s{i:02d}"

    if args.cards_images:
        manifest = json.loads(IMAGES_PATH.read_text(encoding="utf-8"))
        manifest["images"] = {name: tags for name, tags in manifest["images"].items()
                              if (ROOT / "renderer" / "public" / "images" / name).is_file()}
        used: set = set()
        for scene in scenes:
            name = pick_image(scene, manifest, used)
            if name:
                scene["card"]["image"] = name
                used.add(name)
    if args.terminal:
        for scene in scenes:
            scene["card"]["panel"] = [args.terminal]

    total = round(sum(s["duration_s"] for s in scenes), 2)
    checks = run_checks(title, scenes, brand, fmt, safe)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_script_md(out_dir / "script.md", title, scenes, fmt, total, writer)

    kit_scenes = [to_kit_scene(scene, fmt.get("fps", 30)) for scene in scenes]
    cards = {
        "fps": fmt.get("fps", 30),
        "width": fmt["width"],
        "height": fmt["height"],
        "totalFrames": sum(scene["frames"] for scene in kit_scenes),
        "scenes": kit_scenes,
        "meta": {
            "schema_version": 2,
            "generator": "idea-to-video",
            "writer": writer,
            "title": title,
            "format": args.format,
            "total_duration_s": total,
            "safe_area": safe,
            "watermark": watermark_box(fmt, safe, brand),
            "palette": brand["palette"],
            "checks": checks,
            "notes": "شكل الحزمة (techno-card-kit): الكارت من CardSceneView، والأداة مسؤولة عن الـTimeline والصوت.",
        },
    }
    (out_dir / "cards.json").write_text(
        json.dumps(cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"العنوان: {title}")
    print(f"الكاتب: {writer} | المشاهد: {len(scenes)} | المدة: {total:.1f} ثانية")
    print(f"الخرج: {out_dir / 'script.md'} و {out_dir / 'cards.json'}")
    print("الفحوصات:")
    for name in ("hook_first_frame", "question_at_end", "cta_present", "safe_area_checked", "watermark_set"):
        mark = "\u2713" if checks[name] else "\u2717"
        print(f"  {mark} {name}")
    for warning in checks["warnings"]:
        print(f"  ! {warning}")
    for problem in checks["problems"]:
        print(f"  \u2717 {problem}")
    print("النتيجة:", "كل الفحوصات عدّت" if checks["passed"] else "فيه مشاكل محتاجة تتصلح")
    return 0 if checks["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
