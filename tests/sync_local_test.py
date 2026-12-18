#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""اختبار محلي لمسار الصوت والتزامن من غير رندر Remotion.

بيبني كارتات، بيولّد WAVs فيها سكتة في الأول، بيشغل add_audio، بيعمل
فيديو وهمي من الميكس بـffmpeg، وبعدها يشغل check_sync ويتأكد من الأرقام.
"""
import json
import math
import tempfile
import struct
import subprocess
import sys
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORK = Path(tempfile.gettempdir()) / 'audiotest'
SR = 24000


def make_wav(path: Path, lead: float, dur: float, seed: int = 0):
    n_lead = int(lead * SR)
    n = int(dur * SR)
    frames = bytearray()
    for i in range(n_lead):
        frames += struct.pack('<h', 0)
    for i in range(n):
        t = i / SR
        env = 1.0 if t < 0.5 else 0.5 + 0.5 * math.sin(2 * math.pi * 3.1 * t + seed)
        # مقاطع كلام وسكتات (أول ١٥٠ مللي كلام واضح عشان البداية تبان)
        speech = 1.0 if (t < 0.5 or math.sin(2 * math.pi * 1.7 * t + seed * 2) > -0.4) else 0.0
        v = int(9000 * env * speech * math.sin(2 * math.pi * 210 * t + seed))
        frames += struct.pack('<h', max(-32000, min(32000, v)))
    with wave.open(str(path), 'wb') as fh:
        fh.setnchannels(1)
        fh.setsampwidth(2)
        fh.setframerate(SR)
        fh.writeframes(bytes(frames))


def main() -> int:
    WORK.mkdir(parents=True, exist_ok=True)
    idea = WORK / 'idea.txt'
    idea.write_text('تجربة التزامن الصوتي\nأول نقطة في الشرح\nتاني نقطة في الشرح\nتالت نقطة في الشرح\n', encoding='utf-8')
    out = WORK / 'out'
    subprocess.run([sys.executable, 'commands/idea_to_video.py', str(idea), '--out', str(out),
                    '--fixed-title', '--labels', 'auto'], cwd=ROOT, check=True,
                   capture_output=True, text=True)
    cards = json.loads((out / 'cards.json').read_text(encoding='utf-8'))
    ids = [s['id'] for s in cards['scenes']]
    print('scenes:', ids)

    wavs = WORK / 'wavs'
    wavs.mkdir(exist_ok=True)
    for i, sid in enumerate(ids):
        make_wav(wavs / f'{sid}.wav', lead=0.30, dur=2.2 + 0.4 * (i % 3), seed=i)

    audio_out = out / 'audio'
    r = subprocess.run([sys.executable, 'commands/add_audio.py', str(out / 'cards.json'),
                        '--out', str(audio_out), '--wavs', str(wavs),
                        '--public-audio', 'renderer/public/audio'],
                       cwd=ROOT, capture_output=True, text=True)
    print(r.stdout.strip()[-600:])
    if r.returncode != 0:
        print('ADD_AUDIO FAILED', r.stderr[-1500:])
        return 1

    mix = audio_out / 'mix.wav'
    fake = WORK / 'reel.mp4'
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-f', 'lavfi', '-i',
                    'color=c=0x050B18:s=1080x1920:r=30', '-i', str(mix),
                    '-shortest', '-c:v', 'libx264', '-pix_fmt', 'yuv420p',
                    '-c:a', 'aac', '-b:a', '160k', str(fake)], check=True)

    print('--- check_sync (لازم يعدي) ---')
    r = subprocess.run([sys.executable, 'commands/check_sync.py', str(audio_out / 'cards.audio.json'),
                        '--video', str(fake)], cwd=ROOT, capture_output=True, text=True)
    print(r.stdout.strip())
    ok = r.returncode == 0

    # حالة فشل: نزوّد بداية الكروت ٢٠٠ مللي في التايم لاين ونشوف هل بيقفل
    shifted = json.loads((audio_out / 'cards.audio.json').read_text(encoding='utf-8'))
    for mark in shifted['audio']['timeline']:
        mark['start'] = round(mark['start'] + 0.2, 3)
    bad = WORK / 'bad.cards.json'
    bad.write_text(json.dumps(shifted, ensure_ascii=False), encoding='utf-8')
    # نحتاج مجلد narration جنبه
    (WORK / 'narration').mkdir(exist_ok=True)
    for sid in ids:
        (WORK / 'narration' / f'{sid}.wav').write_bytes((audio_out / 'narration' / f'{sid}.wav').read_bytes())
    (WORK / 'mix.wav').write_bytes(mix.read_bytes())
    print('--- check_sync (لازم يفشل) ---')
    r2 = subprocess.run([sys.executable, 'commands/check_sync.py', str(bad), '--video', str(fake)],
                        cwd=ROOT, capture_output=True, text=True)
    print(r2.stdout.strip()[:800])
    caught = r2.returncode != 0
    print('PASS' if ok and caught else 'FAIL', '| passed_normal =', ok, '| caught_shift =', caught)
    return 0 if (ok and caught) else 1


if __name__ == '__main__':
    raise SystemExit(main())
