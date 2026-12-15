/**
 * تحميل الخطوط من ملفات الريبو (مش من النت).
 * لازم يتحط مرة واحدة جوه الكومبوزيشن قبل الكروت.
 */
import React, {useEffect, useState} from 'react';
import {continueRender, delayRender, staticFile} from 'remotion';

const FONT_CSS = `
@font-face{font-family:'KufiBlack';src:url('${staticFile('fonts/NotoKufiArabic-Black.ttf')}') format('truetype');font-weight:900;font-display:block;}
@font-face{font-family:'KufiReg';src:url('${staticFile('fonts/NotoKufiArabic-Regular.ttf')}') format('truetype');font-weight:400;font-display:block;}
@font-face{font-family:'CairoX';src:url('${staticFile('fonts/Cairo.ttf')}') format('truetype');font-weight:700;font-display:block;}
`;

export const Fonts: React.FC = () => {
  const [handle] = useState(() => delayRender('fonts'));
  useEffect(() => {
    const faces = ['900 84px KufiBlack', '400 34px KufiReg', '700 54px CairoX'];
    Promise.all(faces.map((f) => document.fonts.load(f)))
      .then(() => continueRender(handle))
      .catch(() => continueRender(handle));
  }, [handle]);
  return <style dangerouslySetInnerHTML={{__html: FONT_CSS}} />;
};
