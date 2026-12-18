/**
 * كارت «تكنو بالمصري» — الكومبوننت اللي بيطلع نفس شكل الفيديوهات المعتمدة.
 *
 * لازم يتحط جوه <Sequence> (أو أي حاجة بتدّي إطار محلي)، لأنه بيقرأ
 * useCurrentFrame عشان يغيّر الكابشن والحركة.
 *
 * نسخة ٢: بتضيف أربع حاجات اختيارية، وكلها لو مش موجودة في cards.json
 * بيرجع لنفس شكل النسخة الأولى بالحرف:
 *   - عنوان ثابت في مكانه (meta.title_style.fixed)
 *   - تسمية لكل كارت + رقمه (scene.step)
 *   - مساحة سكرين شوت أو تسجيل شاشة (scene.screen)
 *   - خلفية من صور المستخدم مع تغبيش اختياري (scene.bgBlur)
 */
import React from 'react';
import {
  AbsoluteFill,
  Img,
  OffthreadVideo,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from 'remotion';
import {BRAND} from './brand';

export type CaptionCue = {
  text: string;
  start: number;
  end: number;
};

export type CardScreen = {
  type?: 'image' | 'video';
  src: string;
  w?: number;
  h?: number;
  frame?: 'auto' | 'desktop' | 'phone';
};

export type CardScene = {
  id: string;
  image: string;
  kicker: string;
  headline: string;
  fontSize?: number;
  captions: CaptionCue[];
  panel?: string[] | null;
  step?: {index: number; total: number} | null;
  screen?: CardScreen | null;
  bgBlur?: number;
};

export type CardMeta = {
  title_style?: {fixed?: boolean; size?: number} | null;
  watermark?: {enabled?: boolean; position?: string; size?: string; image?: string} | null;
  labels?: {captionTag?: boolean} | null;
  background?: {blur?: number} | null;
};

/** أرقام عربية-هندية زي باقي الكروت، عشان «٢ من ٦» تتقري من غير لبس */
const AR_DIGITS = ['٠', '١', '٢', '٣', '٤', '٥', '٦', '٧', '٨', '٩'];
const ar = (n: number): string =>
  String(Math.max(0, Math.round(n)))
    .split('')
    .map((d) => AR_DIGITS[Number(d)] ?? d)
    .join('');

/**
 * الواترمارك بياخد النص من cards.json (meta.watermark.text).
 * لو النص فاضي، الطبقة كلها ما بتترسمش — مش نص فاضي ومش مربع فاضي.
 */
const Watermark: React.FC<{text?: string; config?: any}> = ({text, config}) => {
  const cfg = config || {};
  if (cfg.enabled === false) {
    return null;
  }
  const label = (text ?? BRAND.watermark).trim();
  const logo = String(cfg.image || '').trim();
  if (!logo && !label) {
    return null;
  }
  const top =
    cfg.position === 'middle'
      ? BRAND.v2.watermark.middle
      : cfg.position === 'bottom'
        ? BRAND.v2.watermark.bottom
        : BRAND.layout.watermarkTop;
  const fontSize =
    cfg.size === 'small'
      ? BRAND.v2.watermark.small
      : cfg.size === 'large'
        ? BRAND.v2.watermark.large
        : BRAND.sizes.watermark;

  if (logo) {
    return (
      <div style={{position: 'absolute', top, left: 0, right: 0, display: 'flex', justifyContent: 'center'}}>
        <Img
          src={staticFile(logo)}
          style={{height: Math.round(fontSize * BRAND.v2.watermark.logoRatio), opacity: 0.95}}
        />
      </div>
    );
  }

  return (
    <div style={{position: 'absolute', top, left: 0, right: 0, display: 'flex', justifyContent: 'center'}}>
      <div
        style={{
          border: '2px solid rgba(170,235,255,0.6)',
          background: 'rgba(8,18,36,0.62)',
          borderRadius: 999,
          padding: '10px 30px',
          color: BRAND.colors.headline,
          fontFamily: BRAND.fonts.kicker,
          fontSize,
          letterSpacing: 1,
          direction: 'rtl',
          textShadow: `0 0 18px ${BRAND.colors.neonCyan}80`,
        }}
      >
        {label}
      </div>
    </div>
  );
};

const Kicker: React.FC<{text: string; step?: {index: number; total: number} | null}> = ({text, step}) => {
  const f = useCurrentFrame();
  const o = interpolate(f, [0, BRAND.motion.fadeFrames], [0, 1], {extrapolateRight: 'clamp'});
  return (
    <div style={{position: 'absolute', top: BRAND.layout.kickerTop, left: 0, right: 0, display: 'flex', justifyContent: 'center', opacity: o}}>
      <div
        style={{
          display: 'flex',
          alignItems: 'center',
          gap: 14,
          background: 'rgba(9,20,40,0.6)',
          border: `2px solid ${BRAND.colors.neonCyan}73`,
          borderRadius: 999,
          padding: '10px 26px',
        }}
      >
        <div style={{width: 0, height: 0, borderTop: '11px solid transparent', borderBottom: '11px solid transparent', borderRight: `16px solid ${BRAND.colors.neonCyan}`}} />
        <span style={{color: BRAND.colors.kickerText, fontFamily: BRAND.fonts.kicker, fontSize: BRAND.sizes.kicker, direction: 'rtl', lineHeight: 1.15, whiteSpace: 'nowrap'}}>
          {text}
        </span>
        {step ? (
          <>
            <span style={{width: 2, height: 34, background: 'rgba(34,211,238,0.3)'}} />
            <span style={{color: '#5FA8C4', fontFamily: BRAND.fonts.kicker, fontSize: 27, lineHeight: 1, direction: 'rtl', whiteSpace: 'nowrap'}}>
              {ar(step.index)} من {ar(step.total)}
            </span>
          </>
        ) : null}
      </div>
    </div>
  );
};

const Headline: React.FC<{text: string; size: number; fixed?: boolean}> = ({text, size, fixed}) => {
  const f = useCurrentFrame();
  const o = fixed ? 1 : interpolate(f, [0, BRAND.motion.fadeFrames], [0, 1], {extrapolateRight: 'clamp'});
  const y = fixed ? 0 : interpolate(f, [0, BRAND.motion.fadeFrames + 2], [BRAND.motion.risePx, 0], {extrapolateRight: 'clamp'});
  return (
    <div
      style={{
        position: 'absolute',
        top: BRAND.layout.headlineTop,
        left: BRAND.safeArea.side,
        right: BRAND.safeArea.side,
        height: fixed ? BRAND.v2.title.height : undefined,
        textAlign: 'center',
        direction: 'rtl',
        fontFamily: BRAND.fonts.headline,
        fontSize: size,
        lineHeight: 1.22,
        color: BRAND.colors.headline,
        textShadow: `0 0 28px ${BRAND.colors.neonCyan}73, 0 6px 24px rgba(0,0,0,0.7)`,
        opacity: o,
        transform: `translateY(${y}px)`,
      }}
    >
      {text}
    </div>
  );
};

const Caption: React.FC<{text: string; localFrame: number; tag?: string | null}> = ({text, localFrame, tag}) => {
  const o = interpolate(localFrame, [0, 4], [0, 1], {extrapolateRight: 'clamp'});
  return (
    <div style={{position: 'absolute', bottom: BRAND.safeArea.bottom, left: BRAND.safeArea.side, right: BRAND.safeArea.side, display: 'flex', justifyContent: 'center'}}>
      <div
        style={{
          opacity: o,
          background: 'rgba(6,14,30,0.8)',
          border: '2px solid rgba(120,190,255,0.28)',
          borderRadius: 26,
          padding: '18px 30px',
          color: BRAND.colors.caption,
          fontFamily: BRAND.fonts.caption,
          fontWeight: 700,
          fontSize: BRAND.sizes.caption,
          lineHeight: 1.3,
          textAlign: 'center',
          direction: 'rtl',
          maxWidth: 900,
          boxShadow: '0 10px 40px rgba(0,0,0,0.5)',
        }}
      >
        {tag ? (
          <span
            style={{
              display: 'inline-block',
              marginInlineEnd: 18,
              background: 'rgba(34,211,238,0.15)',
              border: `2px solid ${BRAND.colors.neonCyan}59`,
              color: BRAND.colors.kickerText,
              borderRadius: 14,
              padding: '0 14px',
              fontFamily: BRAND.fonts.kicker,
              fontWeight: 400,
              fontSize: 34,
              verticalAlign: 'middle',
            }}
          >
            {tag}
          </span>
        ) : null}
        {text}
      </div>
    </div>
  );
};

const Terminal: React.FC<{lines: string[]}> = ({lines}) => {
  const f = useCurrentFrame();
  const o = interpolate(f, [0, 10], [0, 1], {extrapolateRight: 'clamp'});
  const y = interpolate(f, [0, 12], [20, 0], {extrapolateRight: 'clamp'});
  return (
    <div
      style={{
        position: 'absolute',
        top: BRAND.layout.terminalTop,
        left: 100,
        right: 100,
        opacity: o,
        transform: `translateY(${y}px)`,
        background: 'rgba(4,12,26,0.88)',
        border: `2px solid ${BRAND.colors.neonCyan}73`,
        borderRadius: 18,
        padding: '22px 28px 26px',
        boxShadow: `0 18px 60px rgba(0,0,0,0.6), 0 0 40px ${BRAND.colors.neonCyan}2e`,
      }}
    >
      <div style={{display: 'flex', gap: 8, marginBottom: 14}}>
        {['#FF5F57', '#FEBC2E', '#28C840'].map((c) => (
          <div key={c} style={{width: 14, height: 14, borderRadius: 7, background: c, opacity: 0.85}} />
        ))}
      </div>
      {lines.map((l, i) => (
        <div
          key={i}
          style={{
            fontFamily: BRAND.fonts.mono,
            fontSize: BRAND.sizes.terminal,
            lineHeight: 1.6,
            direction: 'ltr',
            textAlign: 'left',
            whiteSpace: 'pre-wrap',
            color: l.trim().startsWith('$') ? BRAND.colors.monoPrompt : BRAND.colors.monoText,
          }}
        >
          {l}
        </div>
      ))}
    </div>
  );
};

/**
 * مساحة السكرين: العرض والطول بيتحسبوا من مقاس الصورة نفسها بنسبة ثابتة،
 * فمفيش قص ولا تمديد. المكان دايماً في نص الكادر بين العنوان والكابشن.
 */
const ScreenSlot: React.FC<{screen: CardScreen}> = ({screen}) => {
  const srcW = screen.w && screen.w > 0 ? screen.w : 16;
  const srcH = screen.h && screen.h > 0 ? screen.h : 9;
  const ratio = srcH / srcW;
  const scale = Math.min(BRAND.v2.screen.width / srcW, BRAND.v2.screen.maxHeight / srcH);
  const w = Math.round(srcW * scale);
  const h = Math.round(srcH * scale);
  const top = Math.round(BRAND.v2.screen.centerY - h / 2);
  const left = Math.round((BRAND.v2.screen.frameWidth - w) / 2);
  const frame = !screen.frame || screen.frame === 'auto' ? (ratio >= 1.2 ? 'phone' : 'desktop') : screen.frame;
  const isVideo = screen.type === 'video';

  return (
    <div
      style={{
        position: 'absolute',
        top,
        left,
        width: w,
        height: h,
        borderRadius: frame === 'phone' ? 34 : BRAND.v2.screen.radius,
        border: frame === 'phone' ? '10px solid #0A1526' : `3px solid rgba(34,211,238,0.45)`,
        background: '#040B18',
        overflow: 'hidden',
        boxShadow: '0 24px 80px rgba(0,0,0,0.65), 0 0 60px rgba(34,211,238,0.16)',
      }}
    >
      {frame === 'desktop' ? (
        <div style={{height: BRAND.v2.screen.bar, background: '#0A1526', display: 'flex', alignItems: 'center', gap: 9, padding: '0 18px', borderBottom: '1px solid rgba(34,211,238,0.2)'}}>
          {['#FF5F57', '#FEBC2E', '#28C840'].map((c) => (
            <div key={c} style={{width: 14, height: 14, borderRadius: 7, background: c, opacity: 0.9}} />
          ))}
          <div style={{marginInlineStart: 16, flex: 1, height: 26, borderRadius: 13, background: '#122238', color: '#7FA8C9', fontSize: 16, display: 'flex', alignItems: 'center', justifyContent: 'center', direction: 'ltr', fontFamily: BRAND.fonts.mono}}>
            {screen.src.split('/').pop()}
          </div>
        </div>
      ) : null}
      {isVideo ? (
        <OffthreadVideo
          muted
          src={staticFile(screen.src)}
          style={{width: '100%', height: frame === 'desktop' ? h - BRAND.v2.screen.bar : h, objectFit: 'cover', display: 'block'}}
        />
      ) : (
        <Img
          src={staticFile(screen.src)}
          style={{width: '100%', height: frame === 'desktop' ? h - BRAND.v2.screen.bar : h, objectFit: 'cover', objectPosition: 'top center', display: 'block'}}
        />
      )}
    </div>
  );
};

export const CardSceneView: React.FC<{scene: CardScene; watermark?: string; meta?: CardMeta}> = ({scene, watermark, meta}) => {
  const f = useCurrentFrame();
  const {durationInFrames, fps} = useVideoConfig();

  const scale = interpolate(f, [0, durationInFrames], [1, 1 + BRAND.motion.kenBurns]);
  const cues = scene.captions ?? [];
  const active =
    cues.find((c) => f >= Math.round(c.start * fps) && f < Math.round(c.end * fps)) ??
    cues[cues.length - 1];
  const fixedTitle = Boolean(meta?.title_style?.fixed);
  const size = fixedTitle
    ? (meta?.title_style?.size ?? BRAND.v2.title.size)
    : (scene.fontSize ?? BRAND.headlineSizeFor(scene.headline.length));
  const blur = Number(scene.bgBlur ?? meta?.background?.blur ?? 0);
  const tag = meta?.labels?.captionTag && scene.step ? ar(scene.step.index) : null;

  return (
    <AbsoluteFill style={{backgroundColor: '#050B18'}}>
      {scene.image ? <AbsoluteFill style={{transform: `scale(${scale})`}}>
        <Img
          src={staticFile(scene.image)}
          style={{
            width: '100%',
            height: '100%',
            objectFit: 'cover',
            objectPosition: 'center',
            filter: `saturate(1.12) contrast(1.06) brightness(${blur > 0 ? 0.94 : 1.04})${blur > 0 ? ` blur(${blur}px)` : ''}`,
            transform: blur > 0 ? 'scale(1.04)' : undefined,
          }}
        />
      </AbsoluteFill> : <AbsoluteFill style={{background: 'radial-gradient(ellipse at 35% 40%, #3A2468, #0B1B3A 70%)'}} />}
      <AbsoluteFill style={{background: BRAND.overlays.vertical}} />
      <AbsoluteFill style={{background: BRAND.overlays.vignette}} />
      <Watermark text={watermark} config={meta?.watermark} />
      <Kicker text={scene.kicker} step={scene.step} />
      <Headline text={scene.headline} size={size} fixed={fixedTitle} />
      {scene.screen ? <ScreenSlot screen={scene.screen} /> : null}
      {scene.panel ? <Terminal lines={scene.panel} /> : null}
      {active ? <Caption text={active.text} localFrame={f - Math.round(active.start * fps)} tag={tag} /> : null}
    </AbsoluteFill>
  );
};
