// The 20 "AI slop" design tells of the source list, as heuristics. A hit is a lead to judge, not proof.
// Extended tells that are not from the source list live in rules-extended.mjs.
//
// severity     "hard": should not appear without an allowlist entry and a reason. "soft": fine in moderation.
// app          how the rule behaves in a scope of kind "app" (admin, dashboard, account, checkout): "off" or "soft".
// severityFor  optional (hit) => severity, when one rule is hard in some places and soft in others.
// code         regex per logical source line (comments stripped; className blocks joined; import lines skipped
//              unless matchImports).
// copy         regex or { test } per piece of user-facing text: JSON copy values, string literals, JSX/HTML text.
//              English, Ukrainian and Russian patterns live together, so no locale detection is needed.
// copyKey      regex per JSON key path whose value is non-empty copy. skipKey: JSON keys the copy test ignores.
// file         (lines, path) => line indexes that hit. token: (name, value) => boolean for CSS-ish declarations.
// fix          one line: what to do instead.
import { hasClippedRun, isCream, isSloganList, nearHeading, word } from "./rule-helpers.mjs";

const ARROW = "[→➜➔⟶↗]";
const MARKETING_PATH = /hero|landing|home|banner|promo|marketing|(^|\/)(index|page)\.\w+$/i;

export const rules = [
  {
    id: "arrows",
    n: 1,
    title: "Arrows on every button",
    severity: "soft",
    hint: "An arrow on one primary CTA is fine; on every button and link it is a tell.",
    fix: "Keep one arrow on the main call to action; give the other buttons plain labels.",
    code: new RegExp(
      `&rarr;|&#8594;|&#x2192;|<\\w*(ArrowRight|ArrowUpRight|MoveRight)\\b|arrow-right|(<button|<Button|<Link|<a\\s|[cC]ta\\b).*${ARROW}`,
    ),
    // A leading or trailing arrow is a button label; one in the middle is a path ("Catalog → Categories") or a change log.
    copy: new RegExp(`^\\s*${ARROW}|${ARROW}\\s*$`),
  },
  {
    id: "dots",
    n: 2,
    title: "Little dots between words",
    severity: "soft",
    hint: 'Middle dots between short slogans ("Fast · Simple · Secure"). Data rows and page titles are fine.',
    fix: "Use real layout (a list or columns) or one sentence instead of dot-separated slogans.",
    code: />\s*(·|•|&middot;|&bull;)\s*</,
    token: (name, value) => name === "content" && /^["'](·|•|\\00B7|\\2022)/i.test(value.trim()),
    copy: { test: isSloganList },
    skipKey: /title|app\.name/i,
  },
  {
    id: "eyebrows",
    n: 3,
    title: "Overusing eyebrows",
    severity: "soft",
    app: "off",
    hint: "Small uppercase tracked label right above a heading. One per page is a choice; one per section is a tell.",
    fix: "One eyebrow per page at most; let the heading carry the section.",
    file: nearHeading(
      /(?=.*\buppercase\b)(?=.*\btracking-)|text-transform:\s*uppercase.*letter-spacing|textTransform:\s*["']uppercase/,
      3,
    ),
    copyKey: /(eyebrow|kicker|overline|tagline)/i,
  },
  {
    id: "cream",
    n: 4,
    title: "Cream backgrounds",
    severity: "soft",
    hint: "Warm off-white page background. Fine for a brand that asked for it; a default for none.",
    fix: "Use a neutral or brand background through a token, set by a deliberate decision.",
    code: /\bbg-(amber|orange|yellow|stone)-50\b|\bbg-(cream|beige|sand|ivory|linen|parchment)\b/,
    token: (name, value) =>
      /background|surface|canvas|(^|-)bg(-|$)|paper|cream|ivory|beige|linen|sand/i.test(name) && isCream(value),
  },
  {
    id: "italic-word",
    n: 5,
    title: "One italic word in the headline",
    severity: "soft",
    hint: "An <em> or italic span inside a heading, usually a serif. Blockquotes and Markdown emphasis are not this.",
    fix: "Emphasize with weight or color from the type scale, or not at all.",
    code: /\bh[1-6]\b[^{]*\b(em|i)\b[^{]*\{/,
    file: nearHeading(
      /<em[\s>]|(?<!not-)\bitalic\b(?!.*blockquote)|font-style:\s*italic|fontStyle:\s*["']italic/,
      2,
    ),
    copy: /<em>|<i>|(^|\s)\*\p{L}[^*]*\p{L}\*(\s|$)/u,
  },
  {
    id: "sparkles",
    n: 6,
    title: "Sparkle icons",
    severity: "hard",
    app: "soft",
    hint: "✨ in copy, or a sparkle in a hero, badge or 'AI' label. A sparkle icon on a control (a sort option) is soft.",
    fix: "Use a specific icon for the meaning (a clock for 'newest') or none.",
    severityFor: (hit) =>
      hit.source === "copy" || MARKETING_PATH.test(hit.path) || /\bAI\b|badge/i.test(hit.text) ? "hard" : "soft",
    code: /sparkle|AutoAwesome|✨|✦|✧|❇/i,
    copy: /✨|✦|✧|❇/,
  },
  {
    id: "cards-everywhere",
    n: 7,
    title: "Everything in a card",
    severity: "soft",
    app: "off",
    hint: "Four or more card containers in one file. Check the page: does every block sit in a bordered box?",
    fix: "Separate sections with spacing and dividers; keep cards for repeated items.",
    file: (lines) => {
      const radius = "rounded-(card|lg|xl|2xl|3xl)";
      const card = new RegExp(`<Card\\b|(?=.*\\b${radius}\\b)(?=.*\\bborder\\b)`);
      const hits = lines.flatMap((text, index) => (card.test(text) ? [index] : []));
      return hits.length >= 4 ? hits : [];
    },
  },
  {
    id: "quiet",
    n: 8,
    title: 'The word "quiet"',
    severity: "soft",
    hint: '"quiet confidence", "quietly powerful". A quiet fan or quiet hours is a real product attribute, not this.',
    fix: 'Name the actual property ("32 dB", "no notifications after 22:00").',
    copy: word("quiet(ly|er|est|ness)?|тих(ий|а|е|о|і|ая|ое|ие)|тихенько|тихонько"),
  },
  {
    id: "numbered-sections",
    n: 9,
    title: "Numbered sections",
    severity: "soft",
    app: "off",
    hint: '"01 / 02 / 03" labels on marketing sections. Real ordered steps are fine.',
    fix: "Use plain headings; keep numbers for real ordered steps.",
    code: /(index|idx|step|i)\s*\+\s*1\s*\)?\s*(\.toString\(\))?\s*\.padStart\(\s*2|`0\$\{\s*\w+\s*\+\s*1\s*\}`|decimal-leading-zero/,
    copy: /^0[1-9]\s*[./—–-]?\s+\p{L}/u,
  },
  {
    id: "pulsing-dots",
    n: 10,
    title: "Pulsing green dots",
    severity: "soft",
    hint: "An animated 'live' dot as decoration. Honest on data that is really live; skeletons are not this.",
    fix: "Use a static status with a text label, and only where the data is live.",
    code: /^(?!.*skeleton)(?=.*\banimate-(pulse|ping)\b)(?=.*\brounded-full\b)|@keyframes\s+[\w-]*(pulse|ping)|^(?!.*skeleton).*animation(-name)?:\s*[\w-]*(pulse|ping)/i,
  },
  {
    id: "glows",
    n: 11,
    title: "Blurry glows behind the hero",
    severity: "hard",
    app: "soft",
    hint: "Big blurred gradient blobs. backdrop-blur on overlays and faint gradients are not this.",
    fix: "Use a flat brand background or a real product image.",
    code: /(?<!backdrop-)\bblur-(xl|2xl|3xl)\b|(?<!backdrop-)\bblur-\[\d{2,}px\]|(?<![\w-])filter:\s*["']?blur\(\s*\d{2,}px|radial-gradient\([^)]*transparent/,
  },
  {
    id: "instrument-serif",
    n: 12,
    title: "Instrument Serif",
    severity: "hard",
    hint: "The default 'tasteful' AI serif. Allowlist it when a brand chose it on purpose.",
    fix: "Use a font chosen for the brand, through the font token.",
    matchImports: true,
    code: /instrument[\s_+-]?serif/i,
  },
  {
    id: "left-borders",
    n: 13,
    title: "Colored left borders",
    severity: "soft",
    app: "off",
    hint: "Cards and sections with an accent stripe on the left. Alerts and blockquotes are fine.",
    fix: "Use a full border or a background tint; keep stripes for alerts and quotes.",
    code: /^(?!.*(blockquote|role="alert"|alert))(?=.*(\bborder-[ls]-(\d|\[)|border-left(-width|-color)?:|border-inline-start(-width|-color)?:|borderLeft(Width|Color)?:))/i,
  },
  {
    id: "three-cards",
    n: 14,
    title: "Three icon cards in a row",
    severity: "soft",
    app: "off",
    hint: "A 3-column grid of icon + title + text. Product grids are not this; feature blocks are.",
    fix: "Show one strong proof point, a screenshot or a comparison instead.",
    file: threeIconCards,
  },
  {
    id: "pills",
    n: 15,
    title: "Pills above the headline",
    severity: "soft",
    hint: "A rounded-full badge ('New: v2 is here') right above the H1.",
    fix: "Put the news in the H1 or in a banner.",
    code: /^(?=.*\brounded-full\b)(?=.*\btext-(xs|sm)\b)(?=.*\bp[xy]?-\d)/,
    pathFilter: MARKETING_PATH,
    copyKey: /(^|\.)pill|hero\w*\.(badge|tag|sticker|pill|label)$/i,
  },
  {
    id: "real",
    n: 16,
    title: 'The word "real"',
    severity: "soft",
    hint: '"real results", "built for real teams". "Enter a real date" is plain copy, not this.',
    fix: 'Say the concrete noun ("400 car washes in Kyiv").',
    copy: new RegExp(
      [
        "\\breal[\\s-]+(people|teams?|results?|impact|world|difference|makers|craft|customers|users|humans|businesses|problems)\\b",
        "справжн\\p{L}*\\s+(люд|команд|результат|клієнт|бізнес)",
        "(настоящ|реальн)\\p{L}*\\s+(люд|команд|результат|клиент|бизнес)",
      ].join("|"),
      "iu",
    ),
  },
  {
    id: "made-up-stats",
    n: 17,
    title: "Made up stats",
    severity: "hard",
    hint: '"10k+ customers", "99.9% uptime", "4.9/5", "3x faster". Mocked dashboards in a screenshot are fine: allowlist them.',
    fix: "Use a sourced number or none.",
    copy: new RegExp(
      [
        "\\d[\\d\\s,.]*\\s?(k|K|M|тис\\.?|тыс\\.?|млн)?\\+\\s+(?!only|years|y\\.o|років|лет|characters|символ)\\p{L}",
        "^\\d+(\\.\\d)?\\s?[kKM]\\+?$",
        "\\b9\\d[.,]\\d+\\s?%",
        "\\d[.,]\\d\\s?(★|\\/\\s?5)",
        "\\b\\d+(\\.\\d)?\\s?[kKM]\\+?\\s+\\p{L}",
        "\\b\\d+(x|%)\\s+(faster|more|better|less|cheaper|швидше|більше|быстрее|больше)",
      ].join("|"),
      "u",
    ),
  },
  {
    id: "two-word-sentences",
    n: 18,
    title: "Two word sentences",
    severity: "soft",
    hint: '"Fast. Simple. Done." Three or more clipped sentences in a row.',
    fix: "Write one full sentence.",
    copy: { test: hasClippedRun },
  },
  {
    id: "fade-on-scroll",
    n: 19,
    title: "Sections fading on a scroll",
    severity: "soft",
    hint: "Reveal-on-scroll animations. Dialog enter animations and lazy-loading observers are not this.",
    fix: "Show content on load; if kept, honor prefers-reduced-motion and start visible without JS.",
    matchImports: true,
    code: /IntersectionObserver|whileInView|useInView|viewport=\{\{|data-aos|AOS\.init|from ["']aos|data-sal|ScrollReveal|ScrollTrigger|animation-timeline:\s*view|className=["'][^"']*\breveal\b|<(Fade|Slide|Reveal)\b/,
  },
  {
    id: "dithering",
    n: 20,
    title: "Dithering",
    severity: "hard",
    hint: "Pixel-dot dithered images or gradients.",
    fix: "Use a clean image.",
    code: /dither|bayer[-_ ]?(matrix|dither|\d)|image-rendering:\s*pixelated|imageRendering:\s*["']pixelated/i,
  },
];

function threeIconCards(lines, path) {
  const isCss = /\.(css|scss|sass|less)$/.test(path);
  const icons = /<(\w*Icon|svg)\b|\bicon:\s*\w|from ["'](lucide-react|@heroicons|react-icons|@tabler|@phosphor)/;
  const grid = isCss ? /repeat\(\s*3\s*,/ : /\bgrid-cols-3\b|repeat\(\s*3\s*,|gridTemplateColumns:\s*["']repeat\(\s*3/;
  // In plain CSS the grid sits away from the markup: count it when its selector names a feature block.
  const isFeatureSelector = (index) =>
    lines.slice(Math.max(0, index - 6), index + 1).some((line) => /(feat|benefit|why|card|perk|value)[\w-]*[^{]*\{/.test(line));
  if (!isCss && !lines.some((text) => icons.test(text))) return [];
  return lines.flatMap((text, index) => (grid.test(text) && (!isCss || isFeatureSelector(index)) ? [index] : []));
}
