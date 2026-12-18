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


def media_duration(path: Path) -> float:
    """مدة أي ملف صوت/فيديو بالثواني عن طريق ffprobe."""
    probe = os.environ.get("FFPROBE", "ffprobe")
    out = subprocess.run([probe, "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    try:
        return float(out.stdout.strip().splitlines()[0])
    except (ValueError, IndexError):
        sys.exit(f"مش قادر أعرف مدة الملف: {path}")


def ensure_wav24(src: Path, dest: Path) -> Path:
    """يحوّل أي تسجيل لـ24kHz mono 16-bit (زي ما الميكس بيطلب)، ويسيبه لو أصلاً كده."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with wave.open(str(src), "rb") as fh:
            already = (fh.getframerate(), fh.getnchannels(), fh.getsampwidth()) == (SR, 1, 2)
        if already:
            return src
    except (wave.Error, OSError, EOFError):
        pass
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", str(src), "-ac", "1",
                    "-ar", str(SR), "-c:a", "pcm_s16le", str(dest)], check=True)
    return dest


def detect_silences(path: Path, noise_db: int = -32, min_s: float = 0.25) -> list[tuple[float, float, float]]:
    """السكتات في ملف صوت: (بداية، نهاية، طول)."""
    proc = subprocess.run(
        [FFMPEG, "-hide_banner", "-i", str(path), "-af",
         f"silencedetect=noise={noise_db}dB:d={min_s}", "-f", "null", "-"],
        capture_output=True, text=True)
    out: list[tuple[float, float, float]] = []
    start = None
    for line in (proc.stderr or "").splitlines():
        found = re.search(r"silence_start: (-?[0-9.]+)", line)
        if found:
            start = max(0.0, float(found.group(1)))
        found_end = re.search(r"silence_end: ([0-9.]+)", line)
        if found_end and start is not None:
            end = float(found_end.group(1))
            out.append((start, end, end - start))
            start = None
    return out


def cut_at_silences(src: Path, count: int, out_dir: Path) -> Path:
    """يقطع ملف صوت واحد لعدد الكروت عند أطول السكتات، ويرجّع مجلد فيه s01.wav ..."""
    out_dir.mkdir(parents=True, exist_ok=True)
    total = media_duration(src)
    silences = detect_silences(src)
    if len(silences) >= count - 1:
        picked = sorted(silences, key=lambda item: item[2], reverse=True)[: count - 1]
        boundaries = [0.0] + sorted((start + end) / 2 for start, end, _ in picked) + [total]
    else:
        print(f"! لقيت {len(silences)} سكتة بس والكروت {count}. هقسم الملف بالتساوي.")
        boundaries = [round(total * i / count, 3) for i in range(count)] + [total]
    for i in range(count):
        start, end = boundaries[i], boundaries[i + 1]
        dest = out_dir / f"s{i + 1:02d}.wav"
        subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{max(0.05, end - start):.3f}",
             "-i", str(src), "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", str(dest)],
            check=True)
    return out_dir


def speech_envelope(data: np.ndarray, sr: int, hop_ms: int = 10) -> tuple[np.ndarray, float, float]:
    """طاقة الصوت كل ١٠ مللي + الحد اللي نعتبره كلام + طول الخطوة بالثواني."""
    hop = max(1, int(sr * hop_ms / 1000))
    n = len(data) // hop
    if n <= 0:
        return np.zeros(1, dtype=np.float32), 0.0, hop_ms / 1000.0
    frames = np.asarray(data[: n * hop], dtype=np.float32).reshape(n, hop)
    env = np.sqrt(np.mean(frames ** 2, axis=1))
    peak = float(env.max())
    return env, max(0.012, peak * 0.12), hop_ms / 1000.0


def snap_cues(caps: list[dict], data: np.ndarray, sr: int, dur: float,
              back_s: float = 0.03, ahead_s: float = 0.45) -> list[tuple[float, float]]:
    """يخلّي كل كابشن يبدأ مع أول كلام حقيقي، مش في نص سكتة.

    التقسيم بالتساوي بيخلي الكابشن يظهر قبل الجملة لما يكون فيه وقفة في النص،
    وأحمد بيسمع الفرق ده. هنا بنقيس طاقة الصوت وبنحرّك بداية كل كابشن لأول
    لحظة كلام بعد مكانه الأصلي (بسماحية ٣٠ مللي قبل و٤٥٠ مللي بعد).
    """
    if not caps:
        return []
    env, thresh, step = speech_envelope(data, sr)
    count = len(caps)
    starts: list[float] = []
    for i in range(count):
        nominal = dur * i / count
        idx0 = int(max(0.0, nominal - back_s) / step)
        idx1 = max(idx0 + 1, int(min(dur, nominal + ahead_s) / step))
        found = None
        for k in range(idx0, min(len(env), idx1)):
            if env[k] >= thresh:
                found = k * step
                break
        starts.append(round(found if found is not None else nominal, 3))
    out: list[tuple[float, float]] = []
    for i, start in enumerate(starts):
        end = starts[i + 1] if i + 1 < len(starts) else round(dur, 3)
        if end <= start:
            end = round(min(dur, start + 0.2), 3)
        out.append((start, end))
    return out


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
    parser.add_argument("--wavs-file", default=None,
                        help="ملف صوت واحد بيتقطع على أطول السكتات بعدد الكروت")
    parser.add_argument("--tts", action="store_true",
                        help="توليد الصوت من النص بـGemini (محتاج GEMINI_API_KEY في البيئة)")
    parser.add_argument("--public-audio", default=None,
                        help="مجلد renderer/public/audio اللي الفيديو بيقرا منه الميكس")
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
    single_file = Path(args.wavs_file) if args.wavs_file else None
    use_tts = bool(args.tts) or (not wavs_dir and not single_file)
    if single_file and not single_file.is_file():
        sys.exit(f"ملف الصوت مش موجود: {single_file}")
    if use_tts and not api_key:
        sys.exit("محتاج GEMINI_API_KEY للتوليد التلقائي، أو استخدم --wavs / --wavs-file.")
    if single_file:
        wavs_dir = cut_at_silences(single_file, len(scenes), out_dir / "cuts")
        print(f"الصوت: اتقطع من ملف واحد لـ{len(scenes)} جزء عند السكتات")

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
            src = ensure_wav24(src, out_dir / "norm" / f"{sid}.wav")
            data = read_wav(src)
        else:
            pcm_to_wav(tts(scene.get("narration") or " ".join(c["text"] for c in scene.get("captions", [])),
                           args.voice, args.model, api_key), path)
            data = read_wav(path)
        # تقصيص السكتة اللي في أول ونهاية كل ملف، عشان الكلام يبدأ مع الكارت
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
        for cue, (cue_start, cue_end) in zip(caps, snap_cues(caps, data, SR, dur)):
            cue.update(start=cue_start, end=cue_end)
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
        # الكليك بيتحط على بداية كل جملة حقيقية، مش على حدود مقسومة بالتساوي
        for cue in caps[1:]:
            place(track, click_clip, mark["start"] + float(cue.get("start", 0.0)), args.sfx * 0.35)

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
    if args.public_audio:
        public_dir = Path(args.public_audio)
        public_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(mix_wav, public_dir / mix_wav.name)
        print(f"الميكس اتحط في: {public_dir / mix_wav.name}")

    cards["audio"] = {
        "mix": str(mix_wav.name),
        "duration_s": round(total, 2),
        "mode": "tts" if use_tts else ("wavs-file" if single_file else "wavs"),
        "voice": args.voice if use_tts else ("custom-wavs" if wavs_dir else "custom"),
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
