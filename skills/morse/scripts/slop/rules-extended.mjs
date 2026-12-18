// Extended tells: not from the source list of 20, added by review. Same shape as rules.mjs; they share the soft budget.
import { word } from "./rule-helpers.mjs";

export const extendedRules = [
  {
    id: "gradient-text",
    n: "E1",
    title: "Gradient text and purple-to-blue gradients",
    severity: "soft",
    hint: "Headings filled with a gradient, indigo/violet-to-blue backgrounds.",
    fix: "Use one solid brand color for headings and backgrounds.",
    code: /(?=.*\bbg-clip-text\b)(?=.*\btext-transparent\b)|background-clip:\s*text|backgroundClip:\s*["']text|(?=.*\bfrom-(indigo|violet|purple)-\d)(?=.*\bto-(blue|indigo|cyan|sky|pink|fuchsia|purple)-\d)/,
  },
  {
    id: "fake-social-proof",
    n: "E2",
    title: "Made up social proof",
    severity: "hard",
    hint: "Placeholder avatars, generic testimonials, 'Trusted by' strips with stand-in logos.",
    fix: "Show only real customers, reviews and logos you have permission to use, or nothing.",
    code: /pravatar\.cc|randomuser\.me|ui-avatars\.com|thispersondoesnotexist|xsgames\.co\/randomusers|\bAcme\b/i,
    copy: /^(trusted|loved|used) by\b|\b(trusted|loved) by\s+(\d|thousands|millions|teams|leading)|^нам довіряють|^нам доверяют|\bLorem ipsum\b/i,
  },
  {
    id: "stock-verbs",
    n: "E3",
    title: "Stock AI marketing verbs",
    severity: "soft",
    app: "off",
    hint: "Supercharge, elevate, seamless, effortless, unlock, empower, revolutionize, streamline, game-changer.",
    fix: "Say what the product does, with a verb a customer would use.",
    copy: word(
      [
        "supercharg\\p{L}*",
        "elevat(e|es|ing)",
        "seamless(ly)?",
        "effortless(ly)?",
        "unlock(s|ing)?\\s+(your|the|new)",
        "empower\\p{L}*",
        "revolutioni[sz]\\p{L}*",
        "streamlin\\p{L}*",
        "game[- ]changer",
        "next[- ]level",
        "unleash\\p{L}*",
        "безшовн\\p{L}*",
        "бесшовн\\p{L}*",
        "революційн\\p{L}*",
        "революционн\\p{L}*",
        "розкрий(те)? (свій )?потенціал",
        "раскрой(те)? (свой )?потенциал",
      ].join("|"),
    ),
  },
  {
    id: "untouched-defaults",
    n: "E4",
    title: "Component-kit defaults left untouched",
    severity: "soft",
    hint: "The shadcn/ui default theme values, unchanged.",
    fix: "Set the brand's own primary color and radius through the theme.",
    token: (name, value) =>
      /^--primary$/.test(name) && /^(222\.2 47\.4% 11\.2%|oklch\(0\.205 0 0\)|240 5\.9% 10%)$/.test(value.trim()),
  },
];
