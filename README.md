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

### نسخة ٢: خلفية من عندك، عنوان ثابت، مساحة سكرين، تسميات

كل البارامترات دي اختيارية. من غيرها الخرج مطابق للنسخة الأولى بالحرف.

```sh
python3 commands/idea_to_video.py examples/idea.txt --out out \
  --bg photo1.jpg --bg photo2.jpg --bg-mode per-scene --bg-blur 8 \
  --screen shot.png --screen-in all --screen-frame auto \
  --fixed-title --labels auto
```

- `--bg` (يتكرر): صور خلفية من عندك. بتتنسخ في `renderer/public/images/custom/`.
- `--bg-mode per-scene|single`: صورة لكل كارت أو صورة واحدة للكل.
- `--bg-blur N`: تغبيش الخلفية بالبكسل.
- `--screen`: سكرين شوت أو تسجيل شاشة (صورة أو mp4/mov/webm). المقاس بيتقري من الملف،
  فمفيش قص ولا تمديد، والمكان في نص الكادر بين العنوان والكابشن.
- `--screen-in all|2,3`: الكروت اللي يظهر فيها السكرين.
- `--screen-frame auto|desktop|phone`: إطار المتصفح أو إطار الموبايل.
- `--fixed-title`: العنوان بحجم ثابت 76 وفي مكانه من غير حركة.
- `--labels auto`: تسمية ورقم لكل كارت (`scene.step` + بادج + رقم جوه الكابشن).
- `--label 3=اسم`: تسمية يدوية لكارت معيّن.
- `--watermark-off`: مفيش علامة مائية خالص (مستقل عن نص الاسم).
- `--watermark-pos top|middle|bottom`: مكان العلامة.
- `--watermark-size small|medium|large`: حجم العلامة.
- `--watermark-image logo.png`: لوجو PNG شفاف بدل النص.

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

### قياس التزامن

بعد الرندر، ولو فيه صوت:

```sh
python3 commands/check_sync.py out/audio/cards.audio.json --video renderer/out/reel.mp4
```

بيقيس أول لحظة كلام في كل كارت مقابل بداية الكارت في الفيديو النهائي، والفرق العام
بين صوت الفيديو والميكس. الحد ٨٠ مللي لكل كارت و٣٣ مللي للفرق العام، وأي تجاوز
بيرجّع كود خروج 1 ويكتب `sync.json` جنب الفيديو.

## English

A local Egyptian Arabic video toolkit. It creates a draft script, `cards.json`, and a vertical Remotion video, with optional narration, music and effects. No social publishing or comment replies.

Use Python 3.10+ and Node.js 22/npm. Run `npm ci` in `renderer`, then `python3 commands/preflight.py` at the root. Fonts ship with the code. Remotion may download a browser on the first render. Follow the first command block for the offline text/cards-to-video path. Add your own optional `image` paths relative to `renderer/public`; missing images use a color background. The public repo does not include the channel's assets.

For audio, install NumPy from `requirements-audio.txt` and FFmpeg with `loudnorm` and `libmp3lame`. Follow the second block using local 24 kHz mono 16-bit PCM WAVs, one per scene in playback order. To use Achird TTS, set your own `GEMINI_API_KEY` and omit `--wavs`; Gemini needs a working account and available quota. Caption cues within a scene are estimates, not word-level alignment.

The desktop shortcut opens a local web UI served from `127.0.0.1` (Python's http.server, files in
`webui/`). It replaces the Tk window, which had no Arabic shaping or bidi. The Tk window is still
available with `--tk`. Chosen files are copied into `desktop/uploads`.

Version 2 adds optional per-card backgrounds (`--bg`), a fixed title band (`--fixed-title`),
a screenshot/screen-recording slot (`--screen`, `--screen-in`, `--screen-frame`), per-card
labels and numbering (`--labels auto`), full watermark control (`--watermark-off`,
`--watermark-pos`, `--watermark-size`, `--watermark-image`), and a sync check
(`commands/check_sync.py`: 80 ms per card, 33 ms global, 50 ms caption lead). All of
them are opt-in; without the flags the output is byte-identical to version 1.

The toolkit code is MIT-licensed. The bundled fonts have separate OFL notices under `renderer/public/fonts`. See [Remotion's license](https://www.remotion.dev/license) for the renderer dependency.
على Windows، شغّل `install-techno-maker.bat` بعد تجهيز المتطلبات عشان تضيف أيقونة تشغيل «تكنو ميكر» على الديسكتوب.
الأيقونة بتشغّل واجهة محلية (`techno_maker.py`) بتفتح صفحة في المتصفح على `127.0.0.1` (سيرفر بايثون صغير،
ملفات الواجهة في `webui/`). مفيش إنترنت ولا رفع لأي مكان. الملفات اللي تختارها بتتنسخ في `desktop/uploads`.
النافذة القديمة بـTk لسه موجودة: `techno_maker.py --tk`، ومحتاجة `tkinter`.
