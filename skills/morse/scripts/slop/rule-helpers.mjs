// Small predicates shared by the rules.

export const word = (stems) => new RegExp(`(?<![\\p{L}-])(${stems})(?![\\p{L}])`, "iu");

// A rule's own regex, but only for lines that also mention a heading nearby.
const HEADING = /<h[1-6]\b|<Heading\b|headline|\btitle\b|<Title\b/;
export function nearHeading(pattern, distance) {
  return (lines) =>
    lines.flatMap((text, index) => {
      if (!pattern.test(text)) return [];
      const around = lines.slice(Math.max(0, index - distance), index + distance + 1);
      return around.some((line) => HEADING.test(line)) ? [index] : [];
    });
}

export function hasClippedRun(text) {
  const sentences = text.split(/(?<=[.!?])\s+/).filter(Boolean);
  let run = 0;
  for (const sentence of sentences) {
    // Screen-reader announcements with placeholders ("Items: {count}.") are not slogans.
    const isClipped =
      /[.!?]$/.test(sentence) && /\p{L}/u.test(sentence) && !/[{$]/.test(sentence) && sentence.split(/\s+/).length <= 2;
    run = isClipped ? run + 1 : 0;
    if (run >= 3) return true;
  }
  return false;
}

// "New arrivals • Fast delivery •": two or more separators between short, number-free phrases. Data rows
// ("Bay 1 · 14:00 · Olena M.") carry digits or long segments and are ordinary UI.
export function isSloganList(text) {
  const parts = text.split(/\s[·•](?:\s|$)/);
  if (parts.length < 3 || /[\d{]/.test(text)) return false;
  return parts.map((part) => part.trim()).filter(Boolean).every((part) => part.split(/\s+/).length <= 3);
}

export function isCream(value) {
  const text = value.trim();
  const hex = text.match(/^["']?#([0-9a-f]{6}|[0-9a-f]{3})\b/i);
  if (hex) {
    const full = hex[1].length === 3 ? [...hex[1]].map((c) => c + c).join("") : hex[1];
    const [r, g, b] = [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16));
    // Warm means yellow-ish: red over green over blue. A pink (#fef2f2) has green equal to blue and is not cream.
    return Math.min(r, g, b) >= 0xd8 && r >= g && g - b >= 3 && r - b >= 6;
  }
  const oklch = text.match(/oklch\(\s*([\d.]+)(%?)\s+([\d.]+)\s+([\d.]+)/i);
  if (oklch) {
    const lightness = Number(oklch[1]) / (oklch[2] ? 100 : 1);
    const [chroma, hue] = [Number(oklch[3]), Number(oklch[4])];
    return lightness > 0.9 && chroma > 0.005 && chroma < 0.08 && hue >= 40 && hue <= 110;
  }
  // hsl(40 33% 97%) or a shadcn-style bare triplet "40 33% 97%".
  const hsl = text.match(/^(?:hsla?\()?\s*([\d.]+)(?:deg)?[\s,]+([\d.]+)%[\s,]+([\d.]+)%/i);
  if (hsl) {
    const [hue, saturation, lightness] = hsl.slice(1, 4).map(Number);
    return hue >= 25 && hue <= 60 && saturation >= 10 && lightness >= 92 && lightness < 100;
  }
  return false;
}
