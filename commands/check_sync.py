#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check-sync — يقيس التزامن بين الصوت والكروت في الفيديو النهائي، مش بس إن الفيديو طلع.

بيقيس حاجات محددة:
  1. لكل كارت: أول لحظة كلام حقيقية في ملف الصوت بتاعه (كام مللي بعد بداية الكارت).
  2. لكل كارت: أول لحظة كلام فعلية في الفيديو النهائي بعد فريم بداية الكارت.
  3. فرق عام بين صوت الفيديو النهائي والميكس (بمقارنة شكل الطاقة، ±٢٥٠ مللي).
  4. كل نافذة كابشن: فيها كلام فعلًا؟ وبدأت في وقتها؟

الحدود: ٨٠ مللي لكل كارت، ٣٣ مللي للفرق العام، ٥٠ مللي لكابشن قبل الكلام.
أي حاجة تعدّي = فشل (كود خروج 1).

الاستخدام:
    python3 commands/check_sync.py out/real/audio/cards.audio.json --video renderer/out/reel.mp4
"""
from __future__ import annotations

import argparse
import array
import json
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path

MAX_CARD_MS = 80
MAX_GLOBAL_MS = 33
MAX_CAPTION_LEAD_MS = 50
HOP_MS = 10


# ------------------------------------------------------------------ قراءة الصوت

def read_wav(path: Path) -> tuple[array.array, int]:
    """يرجّع (عينات 16-bit، معدل العينة). بياخد القناة الأولى لو ستيريو."""
    with wave.open(str(path), "rb") as fh:
        frames = fh.readframes(fh.getnframes())
        rate = fh.getframerate()
        channels = fh.getnchannels()
        width = fh.getsampwidth()
    if width != 2:
        raise ValueError(f"WAV مش 16-bit: {path} ({width * 8} bit)")
    data = array.array("h")
    data.frombytes(frames)
    if sys.byteorder == "big":
        data.byteswap()
    if channels > 1:
        data = data[::channels]
    return data, rate


def first_speech(data: array.array, rate: int) -> float | None:
    """أول لحظة كلام: أول ١٠ مللي طاقتها واضحة، واللي بعدها كمان."""
    env = envelope(data, rate)
    if not env:
        return None
    peak = max(env)
    if peak < 120:  # أهدأ من إن يكون فيه كلام أصلًا
        return None
    thresh = max(150.0, peak * 0.12)
    for i, value in enumerate(env):
        if value < thresh:
            continue
        window = env[i:i + 3]
        if len(window) == 3 and sum(1 for x in window if x >= thresh * 0.5) >= 2:
            return i * HOP_MS / 1000.0
    return None


def envelope(data: array.array, rate: int, hop_ms: int = HOP_MS) -> list[float]:
    """طاقة الصوت كل ١٠ مللي، عشان نقارن شكل الصوت بين ملفين."""
    hop = max(1, int(rate * hop_ms / 1000))
    out: list[float] = []
    total = 0.0
    for i in range(0, len(data) - hop, hop):
        total = 0.0
        for v in data[i:i + hop]:
            total += v * v
        out.append((total / hop) ** 0.5)
    return out


def best_lag_frames(a: list[float], b: list[float], max_lag: int) -> tuple[int, float]:
    """أفضل إزاحة بين شكلين للطاقة، بالإطار (١٠ مللي). موجب = a متأخر عن b."""
    best_lag, best_corr = 0, -2.0
    n = min(len(a), len(b))
    if n < 20:
        return (0, 0.0)
    for lag in range(-max_lag, max_lag + 1):
        s = sa = sb = 0.0
        for i in range(max(0, lag), min(n, len(b) + lag)):
            x = a[i]
            y = b[i - lag]
            s += x * y
            sa += x * x
            sb += y * y
        if sa > 0 and sb > 0:
            corr = s / ((sa ** 0.5) * (sb ** 0.5))
            if corr > best_corr:
                best_lag, best_corr = lag, corr
    return (best_lag, best_corr)


# ------------------------------------------------------------------ الفيديو

def ffmpeg_path() -> str | None:
    return shutil.which(os.environ.get("FFMPEG", "ffmpeg"))


def ffprobe_path() -> str | None:
    return shutil.which(os.environ.get("FFPROBE", "ffprobe"))


def video_info(video: Path) -> dict:
    """هل فيه مسار صوت؟ وكام مدة الفيديو؟"""
    probe = ffprobe_path()
    if not probe:
        return {"has_audio": None, "duration_s": None}
    out = subprocess.run(
        [probe, "-v", "error", "-show_entries", "stream=codec_type:format=duration",
         "-of", "json", str(video)], capture_output=True, text=True)
    try:
        payload = json.loads(out.stdout or "{}")
    except json.JSONDecodeError:
        return {"has_audio": None, "duration_s": None}
    streams = payload.get("streams") or []
    duration = None
    try:
        duration = float((payload.get("format") or {}).get("duration"))
    except (TypeError, ValueError):
        pass
    return {"has_audio": any(s.get("codec_type") == "audio" for s in streams),
            "duration_s": duration}


def extract_audio(video: Path, dest: Path) -> Path:
    ffmpeg = ffmpeg_path()
    if not ffmpeg:
        raise RuntimeError("محتاج ffmpeg عشان أقيس صوت الفيديو النهائي.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(video), "-vn",
                    "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(dest)], check=True)
    return dest


# ------------------------------------------------------------------ الفحص

def main() -> int:
    parser = argparse.ArgumentParser(description="قياس تزامن الصوت مع الكروت")
    parser.add_argument("cards", help="ملف الكارتات اللي اترندر (فيه audio.timeline)")
    parser.add_argument("--video", default="renderer/out/reel.mp4", help="ملف الفيديو النهائي")
    parser.add_argument("--max-card-ms", type=int, default=MAX_CARD_MS)
    parser.add_argument("--max-global-ms", type=int, default=MAX_GLOBAL_MS)
    parser.add_argument("--json-out", default=None, help="مكان تقرير القياس (افتراضي جنب الفيديو)")
    args = parser.parse_args()

    cards_path = Path(args.cards)
    video = Path(args.video)
    if not cards_path.is_file():
        print(f"✗ ملف الكارتات مش موجود: {cards_path}")
        return 2
    if not video.is_file():
        print(f"✗ الفيديو مش موجود: {video}")
        return 2

    cards = json.loads(cards_path.read_text(encoding="utf-8"))
    audio = cards.get("audio") or {}
    timeline = audio.get("timeline") or []
    if not timeline:
        print("✗ الكارتات دي مالهاش صوت (مفيش audio.timeline). مفيش حاجة أقاسها.")
        return 2

    fps = cards.get("fps") or 30
    out_dir = cards_path.parent
    mix_path = out_dir / (audio.get("mix") or "mix.wav")

    info = video_info(video)
    if info["has_audio"] is False:
        print("✗ الفيديو النهائي مالهوش مسار صوت، والكارتات فيها صوت. ده فشل.")
        return 1

    try:
        video_audio = extract_audio(video, out_dir / "_check_sync_video.wav")
    except (RuntimeError, subprocess.SubprocessError) as exc:
        print(f"✗ مش قادر أطلع صوت الفيديو: {exc}")
        return 3

    video_data, video_rate = read_wav(video_audio)
    video_env = envelope(video_data, video_rate)
    hop_s = HOP_MS / 1000.0

    rows = []
    problems: list[str] = []
    warnings: list[str] = []

    for mark in timeline:
        sid = mark.get("id", "?")
        start = float(mark.get("start", 0.0))
        duration = float(mark.get("duration", 0.0))
        wav_path = out_dir / "narration" / f"{sid}.wav"
        if not wav_path.is_file():
            problems.append(f"{sid}: ملف الصوت مش موجود ({wav_path.name})")
            continue
        data, rate = read_wav(wav_path)
        lead = first_speech(data, rate)
        if lead is None:
            problems.append(f"{sid}: مفيش كلام مسموع في ملف الصوت")
            continue

        # مستوى الكلام في الكارت ده، عشان نعرف نفرّقه عن الموسيقى
        voiced = [abs(v) for v in data if abs(v) > 600]
        level = (sum(voiced) / len(voiced)) if voiced else 0.0
        threshold = max(400.0, level * 0.35)

        # أول كلام في الفيديو النهائي بعد بداية الكارت
        lo = max(0, int((start - 0.15) / hop_s))
        hi = min(len(video_env), int((start + min(1.0, duration + 0.5)) / hop_s))
        onset_video = None
        for idx in range(lo, hi):
            if video_env[idx] >= threshold:
                onset_video = idx * hop_s
                break
        if onset_video is None:
            problems.append(f"{sid}: مفيش كلام في الفيديو بعد بداية الكارت (مشكلة ميكس)")
            continue

        delta_ms = round((onset_video - start) * 1000)
        rows.append({"id": sid, "start_s": round(start, 2), "lead_ms": round(lead * 1000),
                     "video_ms": delta_ms})
        if delta_ms > args.max_card_ms:
            problems.append(f"{sid}: الكلام بيبدأ بعد الكارت بـ {delta_ms} مللي (الحد {args.max_card_ms})")
        elif delta_ms < -30:
            problems.append(f"{sid}: الكلام بيبدأ قبل الكارت بـ {abs(delta_ms)} مللي")
        elif delta_ms > args.max_card_ms // 2:
            warnings.append(f"{sid}: {delta_ms} مللي، جوه الحد بس قريب منه")

        # الكابشن: كل نافذة لازم يبقى فيها كلام
        for cue in (next((s.get("captions") or [] for s in cards.get("scenes", []) if s.get("id") == sid), [])):
            c_start = float(cue.get("start", 0.0))
            c_end = float(cue.get("end", 0.0))
            i0 = int(c_start * rate)
            i1 = min(len(data), int(c_end * rate))
            if i1 - i0 < 10:
                continue
            chunk = data[i0:i1]
            voiced_chunk = sum(1 for v in chunk if abs(v) > 600)
            frac = voiced_chunk / (i1 - i0)
            if frac < 0.15:
                problems.append(f"{sid}: الكابشن «{cue.get('text', '')[:20]}» مفيش فيه كلام ({frac:.0%})")
                continue
            first_in_cue = next((k for k, v in enumerate(chunk) if abs(v) > 600), 0)
            lead_ms = round(first_in_cue / rate * 1000)
            if lead_ms > MAX_CAPTION_LEAD_MS:
                problems.append(
                    f"{sid}: الكابشن «{cue.get('text', '')[:20]}» بيظهر قبل الكلام بـ "
                    f"{lead_ms} مللي (الحد {MAX_CAPTION_LEAD_MS})")

    # الفرق العام: شكل الطاقة في الفيديو مقابل الميكس
    global_ms = None
    if mix_path.is_file():
        mix_data, mix_rate = read_wav(mix_path)
        mix_env = envelope(mix_data, mix_rate)
        lag, corr = best_lag_frames(video_env, mix_env, int(0.25 / hop_s))
        global_ms = round(lag * HOP_MS)
        if abs(global_ms) > args.max_global_ms:
            problems.append(f"الفرق العام بين صوت الفيديو والميكس {global_ms} مللي (الحد {args.max_global_ms})")
        elif corr < 0.5:
            warnings.append(f"الفرق العام {global_ms} مللي، بس التشابه ضعيف ({corr:.2f})")
    else:
        warnings.append("ملف الميكس مش موجود، الفرق العام ماتقاسش")

    if info["duration_s"] is not None:
        expected = cards.get("totalFrames", 0) / fps if fps else None
        if expected and abs(info["duration_s"] - expected) > 0.25:
            warnings.append(f"مدة الفيديو {info['duration_s']:.2f}s مش مطابقة للكارتات {expected:.2f}s")

    print("الكارت | يبدأ     | كلام في الملف | كلام في الفيديو")
    for row in rows:
        print(f"  {row['id']}  | {row['start_s']:6.2f}s | {row['lead_ms']:>8} مللي | {row['video_ms']:>8} مللي")
    if global_ms is not None:
        print(f"الفرق العام: {global_ms} مللي")
    for warning in warnings:
        print(f"! {warning}")
    for problem in problems:
        print(f"✗ {problem}")
    verdict = "التزامن سليم" if not problems else f"فيه {len(problems)} مشكلة في التزامن"
    print(verdict)

    report = {
        "verdict": verdict,
        "passed": not problems,
        "max_card_ms": args.max_card_ms,
        "max_global_ms": args.max_global_ms,
        "max_caption_lead_ms": MAX_CAPTION_LEAD_MS,
        "global_offset_ms": global_ms,
        "cards": rows,
        "problems": problems,
        "warnings": warnings,
        "video": str(video),
        "video_has_audio": info["has_audio"],
    }
    report_path = Path(args.json_out) if args.json_out else video.parent / "sync.json"
    try:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"التقرير: {report_path}")
    except OSError:
        pass
    return 0 if not problems else 1


if __name__ == "__main__":
    raise SystemExit(main())
