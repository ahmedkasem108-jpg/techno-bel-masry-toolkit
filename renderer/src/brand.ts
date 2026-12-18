/**
 * قيم هوية «تكنو بالمصري» في مكان واحد.
 * أي تعديل هنا بيتغيّر في كل الكروت.
 */
export const BRAND = {
  watermark: 'تكنو بالمصري',

  colors: {
    navy: '#0B1B3A',
    neonPurple: '#8B5CF6',
    neonCyan: '#22D3EE',
    headline: '#F2FAFF',
    caption: '#FFFFFF',
    kickerText: '#8FE9FF',
    monoPrompt: '#7DE9FF',
    monoText: '#C9E7FF',
  },

  fonts: {
    headline: 'KufiBlack',
    kicker: 'KufiReg',
    caption: 'CairoX',
    mono: 'monospace',
  },

  /** المساحة الآمنة للريلز الرأسي (بكسل على 1080×1920) */
  safeArea: {top: 220, bottom: 420, side: 72},

  layout: {
    watermarkTop: 96,
    kickerTop: 262,
    headlineTop: 344,
    terminalTop: 820,
    captionBottom: 420, // من أسفل الكادر
  },

  sizes: {
    watermark: 34,
    kicker: 34,
    headline: 84,
    headlineMin: 64,
    caption: 54,
    terminal: 27,
  },

  /**
   * حجم العنوان بيتصغّر لما النص يطول عشان يفضل سطرين كحد أقصى
   * ومايتقطعش عند حدود الكادر.
   */
  headlineSizeFor: (chars: number): number =>
    chars <= 24 ? BRAND.sizes.headline : chars <= 30 ? 76 : 68,

  /** قواعد تقسيم الكابشن من النص المنطوق */
  captionRules: {maxWords: 4, maxChars: 34},

  /** طبقات التعتيم فوق صورة المشهد عشان النص يفضل مقروء */
  overlays: {
    vertical:
      'linear-gradient(180deg, rgba(4,10,22,0.88) 0%, rgba(4,10,22,0.45) 30%, rgba(4,10,22,0.45) 62%, rgba(4,10,22,0.9) 100%)',
    vignette:
      'radial-gradient(ellipse at 50% 42%, rgba(0,0,0,0) 40%, rgba(3,8,18,0.55) 100%)',
  },

  /** حركة الدخول */
  motion: {fadeFrames: 8, risePx: 26, kenBurns: 0.06},

  /**
   * نسخة ٢ — قيم اختيارية بتستخدم بس لما cards.json يطلبها.
   * لو الحقول دي مش موجودة في الملف، الكارت بيرجع لشكل النسخة الأولى بالحرف.
   */
  v2: {
    /** شريط العنوان الثابت: نفس مكان البداية القديم، وطول محجوز لسطرين */
    title: {top: 344, height: 232, size: 76},
    /** مساحة السكرين: بتتحط في نص الكادر بين العنوان والكابشن */
    screen: {
      frameWidth: 1080,
      width: 936,
      maxHeight: 600,
      centerY: 948,
      radius: 26,
      bar: 46,
    },
    /** العلامة المائية: مكان وحجم، والافتراضي هو نفس القديم (فوق ومتوسط) */
    watermark: {middle: 960, bottom: 1560, small: 26, large: 46, logoRatio: 2.6},
    /** بادج التسمية ورقم الكارت */
    label: {pillTop: 262, divider: 'rgba(34,211,238,0.3)', counter: '#5FA8C4', counterSize: 27},
  },
} as const;
