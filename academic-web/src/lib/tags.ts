const TAG_EMOJI: Array<[RegExp, string]> = [
  [/judo|nage|katame|throw|pin|choke|lock|ukemi|csju/, '🥋'],
  [/math|algebra|calc|proof|theorem|linear/, '🧮'],
  [/physics|quantum|mechanic/, '⚛️'],
  [/history|date|war|century/, '📜'],
  [/language|vocab|grammar|word|kanji/, '🗣️'],
  [/bio|cell|anatomy|med/, '🧬'],
  [/chem|atom|reaction/, '🧪'],
  [/code|program|algo|js|python|rust/, '💻'],
  [/geo|map|country|capital/, '🌍'],
  [/art|music|paint/, '🎨'],
  [/exam|test|quiz/, '📝'],
  [/weak|again|hard|wrong/, '⚠️'],
  [/good|easy|mastered/, '✅'],
  [/new|unseen/, '✨'],
];

const PALETTE = [
  ['#5b7c99', 'rgba(91,124,153,.14)'],
  ['#7a8c5d', 'rgba(122,140,93,.14)'],
  ['#b06a10', 'rgba(176,106,16,.14)'],
  ['#8b5e5a', 'rgba(139,94,90,.14)'],
  ['#5f7f68', 'rgba(95,127,104,.14)'],
  ['#74638f', 'rgba(116,99,143,.14)'],
  ['#3f6b54', 'rgba(63,107,84,.14)'],
  ['#4b78b5', 'rgba(75,120,181,.14)'],
] as const;

function hash(s: string): number {
  let h = 0;
  for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0;
  return Math.abs(h);
}

export function tagEmoji(tag: string): string {
  const t = tag.toLowerCase();
  for (const [re, emoji] of TAG_EMOJI) if (re.test(t)) return emoji;
  return '🏷️';
}

export function tagStyle(tag: string): string {
  const [fg, bg] = PALETTE[hash(tag.toLowerCase()) % PALETTE.length];
  return `--tag-fg:${fg};--tag-bg:${bg}`;
}

export function tagLabel(tag: string): string {
  return `${tagEmoji(tag)} ${tag}`;
}
