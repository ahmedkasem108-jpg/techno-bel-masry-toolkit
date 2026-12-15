# تكنو بالمصري | أدوات الفيديو

اكتب فكرة فيديو بالعربي المصري. الأداة بتطلع مسودة سكريبت مقسّمة لمشاهد، وملف كروت `cards.json`، وفيديو رأسي 1080×1920 بـRemotion. تقدر تضيف تعليق صوتي وموسيقى ومؤثرات. النسخة دي ما بتنشرش على أي منصة ومش بترد على التعليقات.

## المتطلبات

- Python 3.10+ وNode.js 22 مع npm. الاختبار على Linux بـPython 3.10.12 وNode 22.24.0 وnpm 10.9.9؛ ويندوز وماك ما اتجربوش.
- للرندر: `npm ci` داخل `renderer`، وإنترنت أول مرة لو Remotion هيحمّل Chrome Headless Shell. الخطوط العربية موجودة في الريبو ومش محتاجة تثبيت.
- للصوت: FFmpeg فيه `loudnorm` و`libmp3lame`، ومكتبة NumPy من `requirements-audio.txt`. لو هتولّد التعليق بصوت Achird، محتاج `GEMINI_API_KEY` وحصة TTS كافية. بديل أوفلاين: ملفات WAV جاهزة.
- للتثبيت: Windows عبر `winget` (Python.Python.3.12، OpenJS.NodeJS.LTS، Gyan.FFmpeg)، macOS عبر `brew install python node ffmpeg`، وعلى Linux ثبّت Python وFFmpeg من مدير الحزم وNode 22 من [Node.js](https://nodejs.org/en/download). لو إصدار Node مختلف، راجعه قبل التشغيل.

## تشغيل النسخة المحلية

من المجلد الرئيسي بعد تنزيل الكود. على ويندوز، بدّل `python3` بـ`py -3`:

```sh
cd renderer
npm ci
cd ..
python3 commands/preflight.py
python3 tests/smoke.py
python3 commands/idea_to_video.py examples/idea.txt --writer template --out out
python3 commands/validate_cards.py out/cards.json
cd renderer
npx remotion render src/index.ts Reel out/reel.mp4 --props=../out/cards.json --timeout=120000
```

النتيجة في `renderer/out/reel.mp4`. وضع القالب أوفلاين وبيستخدم السطور اللي كتبتها؛ مش بيبحث عن معلومات ولا بيضمن إن السكريبت كامل. للموديل اختار `--writer gemini` بعد ضبط مفتاحك؛ ده بيبعت الفكرة لـGemini. ضيف صورك في `renderer/public/images/` واكتب مثلاً `"image": "images/my-card.jpg"` في المشهد المناسب. لو مفيش صورة، بيستخدم خلفية لونية. `--cards-images` بيختار من الصور المتوفرة بأسماء المانيفست في `templates/cards_images.json`. صور القناة مش مرفقة. `panel` اختياري لعرض سطور بأسلوب التيرمنال، ومش بينفّذها.

### إضافة الصوت

من المجلد الرئيسي:

```sh
python3 -m pip install -r requirements-audio.txt
python3 commands/add_audio.py out/cards.json --out out/audio --wavs my_wavs
python3 -c "from pathlib import Path; import shutil; d=Path('renderer/public/audio'); d.mkdir(parents=True, exist_ok=True); shutil.copyfile('out/audio/mix.wav', d/'mix.wav')"
cd renderer
npx remotion render src/index.ts Reel out/reel.mp4 --props=../out/audio/cards.audio.json --timeout=120000
```

حط تسجيل كل مشهد في `my_wavs/s01.wav`, `s02.wav` وهكذا (24 kHz، مونو، PCM 16-bit). للتوليد بدل التسجيلات، اضبط `GEMINI_API_KEY` في بيئة التشغيل وشيل `--wavs my_wavs`. لو الخدمة رجّعت 429، راجع الحصة أو استخدم التسجيلات الجاهزة. الماستر بيستهدف -16 LUFS. توقيت الكروت مبني على مدة التسجيل، لكن تقطيع الكابشن داخل المشهد تقديري. مفيش مفتاح API مرفق، ومتحطش المفتاح جوه الملفات.

## English

A local Egyptian Arabic video toolkit. It creates a draft script, `cards.json`, and a vertical Remotion video, with optional narration, music and effects. No social publishing or comment replies.

Use Python 3.10+ and Node.js 22/npm. Run `npm ci` in `renderer`, then `python3 commands/preflight.py` at the root. Fonts ship with the code. Remotion may download a browser on the first render. Follow the first command block for the offline text/cards-to-video path. Add your own optional `image` paths relative to `renderer/public`; missing images use a color background. The public repo does not include the channel's assets.

For audio, install NumPy from `requirements-audio.txt` and FFmpeg with `loudnorm` and `libmp3lame`. Follow the second block using local 24 kHz mono 16-bit PCM WAVs, one per scene in playback order. To use Achird TTS, set your own `GEMINI_API_KEY` and omit `--wavs`; Gemini needs a working account and available quota. Caption cues within a scene are estimates, not word-level alignment.

The toolkit code is MIT-licensed. The bundled fonts have separate OFL notices under `renderer/public/fonts`. See [Remotion's license](https://www.remotion.dev/license) for the renderer dependency.
على Windows، شغّل `install-techno-maker.bat` بعد تجهيز المتطلبات عشان تضيف أيقونة تشغيل «تكنو ميكر» على الديسكتوب.
