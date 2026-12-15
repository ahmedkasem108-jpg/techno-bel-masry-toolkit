/**
 * تقسيم النص المنطوق لقطع كابشن بنفس قواعد القناة:
 * ٤ كلمات / ٣٤ حرف كحد أقصى للقطعة، ومن غير قطعة من كلمة واحدة في الآخر.
 */
import {BRAND} from './brand';
import type {CaptionCue} from './Card';

export const splitNarration = (
  text: string,
  maxWords: number = BRAND.captionRules.maxWords,
  maxChars: number = BRAND.captionRules.maxChars
): string[] => {
  const words = text.trim().split(/\s+/).filter(Boolean);
  const out: string[] = [];
  let cur: string[] = [];
  for (const w of words) {
    const trial = [...cur, w];
    if (cur.length && (trial.length > maxWords || trial.join(' ').length > maxChars)) {
      out.push(cur.join(' '));
      cur = [w];
    } else {
      cur = trial;
    }
  }
  if (cur.length) out.push(cur.join(' '));
  if (out.length > 1 && out[out.length - 1].split(' ').length <= 1) {
    const last = out.pop() as string;
    out[out.length - 1] = `${out[out.length - 1]} ${last}`;
  }
  return out;
};

/** قطع موزّعة بالتساوي على مدة المشهد، بنفس طريقة الفيديوهات المعتمدة */
export const cuesForScene = (narration: string, durationSeconds: number): CaptionCue[] => {
  const chunks = splitNarration(narration);
  return chunks.map((text, i) => ({
    text,
    start: Number(((i * durationSeconds) / chunks.length).toFixed(3)),
    end: Number((((i + 1) * durationSeconds) / chunks.length).toFixed(3)),
  }));
};
