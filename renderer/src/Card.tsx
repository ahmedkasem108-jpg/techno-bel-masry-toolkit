/**
 * كارت «تكنو بالمصري» — الكومبوننت اللي بيطلع نفس شكل الفيديوهات المعتمدة.
 *
 * لازم يتحط جوه <Sequence> (أو أي حاجة بتدّي إطار محلي)، لأنه بيقرأ
 * useCurrentFrame عشان يغيّر الكابشن والحركة.
 */
import React from 'react';
import {
  AbsoluteFill,
  Img,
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

export type CardScene = {
  id: string;
  image: string;
  kicker: string;
  headline: string;
  fontSize?: number;
  captions: CaptionCue[];
  panel?: string[] | null;
};

/**
 * الواترمارك بياخد النص من cards.json (meta.watermark.text).
 * لو النص فاضي، الطبقة كلها ما بتترسمش — مش نص فاضي ومش مربع فاضي.
 */
const Watermark: React.FC<{text?: string}> = ({text}) => {
  const label = (text ?? BRAND.watermark).trim();
  if (!label) {
    return null;
  }
  return (
    <div style={{position: 'absolute', top: BRAND.layout.watermarkTop, left: 0, right: 0, display: 'flex', justifyContent: 'center'}}>
      <div
        style={{
          border: '2px solid rgba(170,235,255,0.6)',
          background: 'rgba(8,18,36,0.62)',
          borderRadius: 999,
          padding: '10px 30px',
          color: BRAND.colors.headline,
          fontFamily: BRAND.fonts.kicker,
          fontSize: BRAND.sizes.watermark,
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

const Kicker: React.FC<{text: string}> = ({text}) => {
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
        <span style={{color: BRAND.colors.kickerText, fontFamily: BRAND.fonts.kicker, fontSize: BRAND.sizes.kicker, direction: 'rtl'}}>
          {text}
        </span>
      </div>
    </div>
  );
};

const Headline: React.FC<{text: string; size: number}> = ({text, size}) => {
  const f = useCurrentFrame();
  const o = interpolate(f, [0, BRAND.motion.fadeFrames], [0, 1], {extrapolateRight: 'clamp'});
  const y = interpolate(f, [0, BRAND.motion.fadeFrames + 2], [BRAND.motion.risePx, 0], {extrapolateRight: 'clamp'});
  return (
    <div
      style={{
        position: 'absolute',
        top: BRAND.layout.headlineTop,
        left: BRAND.safeArea.side,
        right: BRAND.safeArea.side,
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

const Caption: React.FC<{text: string; localFrame: number}> = ({text, localFrame}) => {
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

export const CardSceneView: React.FC<{scene: CardScene; watermark?: string}> = ({scene, watermark}) => {
  const f = useCurrentFrame();
  const {durationInFrames, fps} = useVideoConfig();

  const scale = interpolate(f, [0, durationInFrames], [1, 1 + BRAND.motion.kenBurns]);
  const cues = scene.captions ?? [];
  const active =
    cues.find((c) => f >= Math.round(c.start * fps) && f < Math.round(c.end * fps)) ??
    cues[cues.length - 1];
  const size = scene.fontSize ?? BRAND.headlineSizeFor(scene.headline.length);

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
            filter: 'saturate(1.12) contrast(1.06) brightness(1.04)',
          }}
        />
      </AbsoluteFill> : <AbsoluteFill style={{background: 'radial-gradient(ellipse at 35% 40%, #3A2468, #0B1B3A 70%)'}} />}
      <AbsoluteFill style={{background: BRAND.overlays.vertical}} />
      <AbsoluteFill style={{background: BRAND.overlays.vignette}} />
      <Watermark text={watermark} />
      <Kicker text={scene.kicker} />
      <Headline text={scene.headline} size={size} />
      {scene.panel ? <Terminal lines={scene.panel} /> : null}
      {active ? <Caption text={active.text} localFrame={f - Math.round(active.start * fps)} /> : null}
    </AbsoluteFill>
  );
};
