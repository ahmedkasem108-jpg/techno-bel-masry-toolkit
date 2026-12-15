import React from 'react';
import {AbsoluteFill, Audio, Sequence, staticFile, useVideoConfig} from 'remotion';
import {CardSceneView} from './Card';
import {Fonts} from './Fonts';

/**
 * الـTimeline: الصوت + ترتيب المشاهد + الكارت من الحزمة (techno-card-kit).
 * شكل الكارت نفسه كله في src/Card.tsx و src/brand.ts — مش هنا.
 */
export const Reel: React.FC<any> = (props) => {
  const cards = props || {};
  const {fps} = useVideoConfig();
  const scenes = cards.scenes || [];

  let cursor = 0;
  const timeline = scenes.map((scene: any) => {
    const frames =
      scene.frames ?? Math.max(1, Math.round((scene.duration ?? 2.5) * fps));
    const entry = {scene, from: cursor, frames};
    cursor += frames;
    return entry;
  });

  return (
    <AbsoluteFill style={{backgroundColor: '#050B18'}}>
      <Fonts />
      {timeline.map(({scene, from, frames}, i) => (
        <Sequence key={scene.id || i} from={from} durationInFrames={frames}>
          <CardSceneView scene={scene} />
        </Sequence>
      ))}
      {cards.audio?.mix ? <Audio src={staticFile(`audio/${cards.audio.mix}`)} /> : null}
    </AbsoluteFill>
  );
};
