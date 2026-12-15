#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""add-audio — يضيف طبقة الصوت لملف الكروت: فويس أوفر + موسيقى + مؤثرات.

بياخد cards.json، وبيعمل:
  1. فويس أوفر لكل مشهد (Gemini TTS بالمصري)، أو بيستخدم WAVs جاهزة بـ--wavs.
  2. موسيقى خلفية هادية + whoosh عند تغيير الكارت + كليك خفيف مع كل كابشن.
  3. ميكس واحد جاهز للرندر + cards.json معدّل بمُدد المشاهد الحقيقية (تزامن بالصوت مش بالتقدير).

الاستخدام:
    GEMINI_API_KEY=... python3 commands/add_audio.py examples/out/cards.json --out out/audio
    python3 commands/add_audio.py cards.json --wavs wavs/ --out out/audio   # من غير TTS
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import re
import subprocess
import time
import sys
import urllib.error
import urllib.request
import wave
from pathlib import Path

try:
    import numpy as np
except ImportError:
    sys.exit("ثبّت NumPy الأول: python -m pip install -r requirements-audio.txt")

FFMPEG = os.environ.get("FFMPEG", "ffmpeg")
FFPROBE = os.environ.get("FFPROBE", "ffprobe")
SR = 24000

STYLE = (
    "اقرأ النص ده بمصري طبيعي دافي، زي صاحب بيشرح حاجة مفيدة لصاحبه: "
    "هادي، مبتسم، مش قارئ نشرة أخبار. من غير مبالغة. النص: "
)


# ------------------------------------------------------------------ TTS

def tts(text: str, voice: str, model: str, api_key: str) -> bytes:
    body = json.dumps({
        "contents": [{"parts": [{"text": STYLE + text}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}
            },
        },
    }).encode("utf-8")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    payload = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < 3:
                time.sleep(20 * (attempt + 1))
                continue
            sys.exit(f"TTS رجّع خطأ {exc.code}: {exc.read().decode('utf-8', 'replace')[:300]}")
        except urllib.error.URLError as exc:
            sys.exit(f"مش قادر أوصل لـ TTS: {exc.reason}")
    try:
        part = payload["candidates"][0]["content"]["parts"][0]["inlineData"]
        return base64.b64decode(part["data"])
    except (KeyError, IndexError) as exc:
        sys.exit(f"رد TTS مش متوقع: {exc}")


def pcm_to_wav(pcm: bytes, path: Path) -> None:
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(SR)
        out.writeframes(pcm)


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as fh:
        frames = fh.readframes(fh.getnframes())
        width = fh.getsampwidth()
        channels = fh.getnchannels()
        if (fh.getframerate(), channels, width) != (SR, 1, 2):
            sys.exit(f"ملف WAV لازم يكون 24 kHz mono 16-bit: {path}")
    data = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    if width != 2:
        data = data.astype(np.float32)
    return data


def trim_silence(data: np.ndarray, thresh: float = 0.01, pad: int = 1200) -> np.ndarray:
    idx = np.where(np.abs(data) > thresh)[0]
    if len(idx) == 0:
        return data
    start = max(0, idx[0] - pad)
    end = min(len(data), idx[-1] + pad)
    return data[start:end]


# ------------------------------------------------------------------ music + sfx

def music_bed(seconds: float, seed: int = 7) -> np.ndarray:
    """باد هادي: أكوردات مينور بطيئة + لفة خفيفة، من غير أي عينة خارجية."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(seed)
    root = 110.0
    chords = [(1.0, 1.2, 1.5), (1.0, 1.2, 1.8), (1.0, 1.335, 1.5), (0.89, 1.12, 1.5)]
    out = np.zeros(n, dtype=np.float32)
    seg = max(1, n // len(chords))
    for i, chord in enumerate(chords):
        start = i * seg
        end = n if i == len(chords) - 1 else (i + 1) * seg
        tt = t[start:end] - t[start]
        env = np.minimum(1.0, tt / 0.8) * np.minimum(1.0, np.maximum(0.0, (end - start) / SR - tt) / 0.8)
        layer = np.zeros(end - start, dtype=np.float32)
        for mult in chord:
            for detune in (-0.0015, 0.0, 0.0015):
                layer += np.sin(2 * np.pi * root * mult * (1 + detune) * tt).astype(np.float32) * 0.33
        layer *= env
        out[start:end] += layer
    # لفة بطيئة + بنية (swell) عشان الموسيقى تبقى ليها ديناميكية مش خط مستوي
    lfo = (0.62 + 0.38 * np.sin(2 * np.pi * 0.11 * t + 0.7)).astype(np.float32)
    out *= lfo
    # رشة إيقاع خفيفة جدًا
    out += rng.normal(0, 0.004, n).astype(np.float32)
    peak = float(np.max(np.abs(out))) or 1.0
    return (out / peak * 0.35).astype(np.float32)


def whoosh(seconds: float = 0.55) -> np.ndarray:
    n = int(seconds * SR)
    rng = np.random.default_rng(3)
    noise = rng.normal(0, 1, n).astype(np.float32)
    tt = np.arange(n) / n
    env = (tt ** 2.2) * np.exp(-3.2 * tt) * 3.0
    out = noise * env
    kernel = np.ones(24, dtype=np.float32) / 24
    out = np.convolve(out, kernel, mode="same").astype(np.float32)
    return out * 0.5


def click(seconds: float = 0.06) -> np.ndarray:
    n = int(seconds * SR)
    tt = np.arange(n) / SR
    out = np.sin(2 * np.pi * 1750 * tt).astype(np.float32) * np.exp(-70 * tt)
    return out * 0.35


# ------------------------------------------------------------------ mix

def place(track: np.ndarray, clip: np.ndarray, at: float, gain: float = 1.0) -> None:
    start = int(at * SR)
    end = min(len(track), start + len(clip))
    if end <= start:
        return
    track[start:end] += clip[: end - start] * gain


def main() -> int:
    parser = argparse.ArgumentParser(description="فويس أوفر + موسيقى + مؤثرات لملف الكروت")
    parser.add_argument("cards", help="ملف cards.json")
    parser.add_argument("--out", default="audio", help="مجلد الصوت")
    parser.add_argument("--voice", default=os.environ.get("TTS_VOICE", "Achird"))
    parser.add_argument("--model", default=os.environ.get("TTS_MODEL", "gemini-2.5-flash-preview-tts"))
    parser.add_argument("--wavs", default=None, help="مجلد WAVs جاهزة (اسمها s01.wav, s02.wav ...)")
    parser.add_argument("--limit", type=int, default=None, help="أول كام مشهد بس")
    parser.add_argument("--music", type=float, default=0.21, help="مستوى الموسيقى (0 يقفلها)")
    parser.add_argument("--sfx", type=float, default=0.62, help="مستوى المؤثرات")
    parser.add_argument("--gap", type=float, default=0.18, help="سكتة صغيرة بعد كل جملة")
    args = parser.parse_args()

    if not shutil.which(FFMPEG):
        sys.exit("ثبّت FFmpeg الأول أو حدد مساره في FFMPEG.")
    cards = json.loads(Path(args.cards).read_text(encoding="utf-8"))
    scenes = cards["scenes"][: args.limit] if args.limit else cards["scenes"]
    out_dir = Path(args.out)
    nar_dir = out_dir / "narration"
    nar_dir.mkdir(parents=True, exist_ok=True)

    api_key = os.environ.get("GEMINI_API_KEY")
    wavs_dir = Path(args.wavs) if args.wavs else None
    if not wavs_dir and not api_key:
        sys.exit("محتاج GEMINI_API_KEY أو --wavs")

    timeline, cursor = [], 0.0
    for scene in scenes:
        sid = scene["id"]
        if not re.fullmatch(r"s[0-9]+", sid):
            sys.exit("اسم المشهد لازم يكون بالشكل s01.")
        path = nar_dir / f"{sid}.wav"
        if wavs_dir:
            src = wavs_dir / f"{sid}.wav"
            if not src.exists():
                sys.exit(f"مفيش WAV للمشهد {sid}: {src}")
            data = read_wav(src)
        else:
            pcm_to_wav(tts(scene.get("narration") or " ".join(c["text"] for c in scene.get("captions", [])),
                           args.voice, args.model, api_key), path)
            data = read_wav(path)
        if not wavs_dir:
            data = trim_silence(data)
        (nar_dir / f"{sid}.wav").parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(path), "wb") as fh:
            fh.setnchannels(1)
            fh.setsampwidth(2)
            fh.setframerate(SR)
            fh.writeframes((np.clip(data, -1, 1) * 32767).astype(np.int16).tobytes())
        dur = len(data) / SR
        fps = cards["fps"]
        scene["frames"] = max(1, int(np.ceil((dur + args.gap) * fps)))
        scene["duration"] = scene["frames"] / fps
        caps = scene.get("captions", [])
        for i, cue in enumerate(caps):
            cue.update(start=round(i * dur / len(caps), 3), end=round((i + 1) * dur / len(caps), 3))
        timeline.append({"id": sid, "start": cursor, "duration": dur})
        cursor += scene["duration"]

    total = cursor
    track = np.zeros(int(total * SR), dtype=np.float32)

    if args.music > 0:
        place(track, music_bed(total), 0.0, args.music)

    whoosh_clip = whoosh()
    click_clip = click()
    for i, (scene, mark) in enumerate(zip(scenes, timeline)):
        data = read_wav(nar_dir / f"{scene['id']}.wav")
        place(track, data, mark["start"], 1.0)
        place(track, whoosh_clip, max(0.0, mark["start"] - 0.12), args.sfx)
        caps = scene.get("captions") or []
        if caps:
            step = mark["duration"] / len(caps)
            for j in range(1, len(caps)):
                place(track, click_clip, mark["start"] + j * step, args.sfx * 0.35)

    peak = float(np.max(np.abs(track))) or 1.0
    if peak > 0.98:
        track *= 0.98 / peak

    mix_wav = out_dir / "mix.wav"
    with wave.open(str(mix_wav), "wb") as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(SR)
        fh.writeframes((track * 32767).astype(np.int16).tobytes())

    # ماستر زي السلسلة: -16 LUFS وأعلى قمة -1.4 dBTP (loudnorm على مرتين)
    master_wav = out_dir / "mix.master.wav"
    probe = subprocess.run(
        [FFMPEG, "-hide_banner", "-i", str(mix_wav), "-af",
         "loudnorm=I=-16:TP=-1.4:LRA=11:print_format=json", "-f", "null", "-"],
        capture_output=True, text=True)
    stats = {}
    blob = probe.stderr[probe.stderr.rfind("{"):probe.stderr.rfind("}") + 1]
    try:
        stats = json.loads(blob)
    except json.JSONDecodeError:
        pass
    if stats:
        flt = ("loudnorm=I=-16:TP=-1.4:LRA=11"
               f":measured_I={stats['input_i']}:measured_TP={stats['input_tp']}"
               f":measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}"
               f":offset={stats['target_offset']}:linear=true")
    else:
        flt = "loudnorm=I=-16:TP=-1.4:LRA=11"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(mix_wav), "-af", flt,
                    "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", str(master_wav)], check=True)
    # تصحيح أخير: loudnorm ساعات بيقف على ٠٫٣ LU من الهدف، فبنظبط بالقياس الفعلي
    for _ in range(2):
        m = subprocess.run(
            [FFMPEG, "-hide_banner", "-i", str(master_wav), "-af",
             "loudnorm=I=-16:TP=-1.4:LRA=11:print_format=json", "-f", "null", "-"],
            capture_output=True, text=True)
        blob = m.stderr[m.stderr.rfind("{"):m.stderr.rfind("}") + 1]
        try:
            cur = json.loads(blob)
        except json.JSONDecodeError:
            break
        gain = -16.0 - float(cur["input_i"])
        if abs(gain) < 0.1:
            break
        fixed = out_dir / "mix.fix.wav"
        subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-i", str(master_wav), "-af",
             f"volume={gain:.2f}dB,alimiter=limit=0.75:attack=5:release=50:level=false",
             "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", str(fixed)], check=True)
        fixed.replace(master_wav)

    master_wav.replace(mix_wav)

    mix_mp3 = out_dir / "mix.mp3"
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(mix_wav),
                    "-c:a", "libmp3lame", "-b:a", "160k", str(mix_mp3)], check=True)

    cards["scenes"] = cards["scenes"][: len(scenes)] if args.limit else cards["scenes"]
    cards["totalFrames"] = sum(s.get("frames", 0) for s in cards["scenes"])
    cards["total_duration_s"] = round(total, 2)
    cards["audio"] = {
        "mix": str(mix_wav.name),
        "duration_s": round(total, 2),
        "voice": args.voice if not wavs_dir else "custom-wavs",
        "music_gain": args.music,
        "sfx_gain": args.sfx,
        "timeline": timeline,
    }
    (out_dir / "cards.audio.json").write_text(
        json.dumps(cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"الصوت: {mix_wav} و {mix_mp3}")
    print(f"المدة: {total:.2f} ثانية | مشاهد: {len(scenes)} | صوت: {cards['audio']['voice']}")
    for mark in timeline:
        print(f"  {mark['id']}: {mark['start']:.2f}s -> {mark['start'] + mark['duration']:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
