import React from 'react';
import {Composition} from 'remotion';
import {Reel} from './Reel';

// القيم الافتراضية بتتبدّل من cards.json عن طريق --props (شكل الحزمة: fps/width/height/totalFrames/scenes)
const FALLBACK = {
  fps: 30,
  width: 1080,
  height: 1920,
  totalFrames: 150,
  scenes: [
    {
      id: 's01',
      image: '',
      kicker: 'تكنو بالمصري',
      headline: 'شوف الفيديو ده',
      captions: [{text: 'شوف الفيديو ده', start: 0, end: 5}],
      panel: null,
      frames: 150,
      duration: 5,
    },
  ],
};

export const RemotionRoot: React.FC = () => (
  <Composition
    id="Reel"
    component={Reel as React.FC<any>}
    durationInFrames={FALLBACK.totalFrames}
    fps={FALLBACK.fps}
    width={FALLBACK.width}
    height={FALLBACK.height}
    defaultProps={FALLBACK as any}
    calculateMetadata={({props}: any) => {
      const cards = {...FALLBACK, ...(props || {})};
      const fps = cards.fps ?? 30;
      const scenes = cards.scenes || [];
      const total =
        cards.totalFrames ??
        scenes.reduce(
          (sum: number, s: any) => sum + (s.frames ?? Math.round((s.duration ?? 2.5) * fps)),
          0
        );
      return {
        durationInFrames: Math.max(1, total),
        fps,
        width: cards.width ?? 1080,
        height: cards.height ?? 1920,
        props: cards,
      } as any;
    }}
  />
);
