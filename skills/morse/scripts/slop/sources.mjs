// Project discovery for the scanner: root, optional .ai-slop.json config, scopes, files and the text inside them.
import { execFileSync } from "node:child_process";
import { existsSync, lstatSync, readdirSync, readFileSync } from "node:fs";
import { join, relative, isAbsolute, resolve } from "node:path";

export const CONFIG_FILE = ".ai-slop.json";
const DEFAULT_SOFT_BUDGET = 4;
const MAX_FILE_BYTES = 300_000;
const KINDS = new Set(["marketing", "app"]);

const SKIPPED_DIRS = new Set([
  "node_modules", "dist", "build", "out", ".next", ".nuxt", ".svelte-kit", ".turbo", ".vercel", ".output",
  "coverage", ".git", ".claude", ".github", "vendor", "e2e", "__tests__", "__mocks__", "test-results",
  "playwright-report", "storybook-static", ".storybook", "migrations", "drizzle",
]);
// Skipped only at the project root: src/scripts in an Astro site can hold the reveal code.
const ROOT_ONLY_SKIPPED_DIRS = new Set(["scripts"]);
const SOURCE_FILE = /\.([cm]?[jt]sx?|vue|svelte|astro|html?|mdx|hbs|liquid|ejs|twig|cshtml|razor|css|scss|sass|less|json)$/;
const SKIPPED_FILE =
  /\.(spec|test|stories|testing)\.[cm]?[jt]sx?$|\.d\.[cm]?ts$|\.min\.|\.map$|(^|\/)(package|package-lock|tsconfig[\w.-]*|composer|manifest)\.json$/;
// JSON files that hold user-facing copy: message catalogs, locale and content files (en.json, en-US.json, zh_Hans.json).
const COPY_JSON =
  /(^|\/)(messages[\w-]*|locales?|i18n|lang|translations|content)(\/|\.json$)|(^|\/)[a-z]{2}([-_][A-Za-z]{2,4})?\.json$|content[\w-]*\.json$/;

export function findRoot(explicitRoot) {
  if (explicitRoot) {
    if (!existsSync(explicitRoot)) throw new Error(`--root does not exist: ${explicitRoot}`);
    return explicitRoot;
  }
  try {
    return execFileSync("git", ["rev-parse", "--show-toplevel"], { encoding: "utf8", stdio: "pipe" }).trim();
  } catch {
    // Not a git checkout: the working directory is the project.
    return process.cwd();
  }
}

export function safePath(root, path) {
  if (!path || isAbsolute(path) || path.split("/").includes("..")) throw Error("Scope paths must stay inside the project");
  let current = resolve(root);
  for (const part of path.split("/")) {
    if (part === "*") break;
    current = join(current, part);
    if (existsSync(current) && lstatSync(current).isSymbolicLink()) throw Error("Linked scope path is not auditable: "+path);
  }
  return path;
}

export function autoKind(path, text = "") {
  if (/(^|\/)(admin|dashboard|backoffice|console)\//i.test(path)) return "app";
  if (/(^|[\/._-])(landing|marketing|pricing|hero|storefront|blog|promo|homepage)([\/._-]|$)/i.test(path)) return "marketing";
  if (/(^|[\/._-])(admin|dashboard|settings|checkout|account|console|backoffice|profile|workspace|billing|preferences|auth|login|signup|password|onboarding)([\/._-]|$)/i.test(path)) return "app";
  if (/^(?:Admin|Dashboard|Settings|Checkout|Account|Profile|Login|Signup|Billing)[A-Z]/.test(path.split("/").pop())) return "app";
  if (/type=["']password["']|autocomplete=["']one-time-code["']/i.test(text)) return "app";
  return "marketing";
}

export function loadConfig(root, ruleIds) {
  const file = join(root, safePath(root, CONFIG_FILE));
  const defaults = { scopes: [{ name: "project", paths: ["."] }], ignore: [], allowlist: [], softBudget: DEFAULT_SOFT_BUDGET };
  if (!existsSync(file)) return {...defaults, automatic: true};
  let config;
  try {
    config = JSON.parse(readFileSync(file, "utf8").replace(/^﻿/, ""));
  } catch (error) {
    throw new Error(`${CONFIG_FILE} is not valid JSON: ${error.message}`, { cause: error });
  }
  const scopes = config.scopes ?? defaults.scopes;
  if (!Number.isSafeInteger(config.softBudget ?? 4) || (config.softBudget ?? 4)<0) throw Error("Invalid softBudget");
  for (const scope of scopes) {
    const hasPaths = Array.isArray(scope.paths) && scope.paths.length > 0 && scope.paths.every((p) => typeof p === "string");
    if (typeof scope.name !== "string" || !hasPaths) {
      throw new Error(`${CONFIG_FILE}: every scope needs a name and a non-empty paths array: ${JSON.stringify(scope)}`);
    }
    for (const p of scope.paths) safePath(root,p);
    if (scope.kind && !KINDS.has(scope.kind)) {
      throw new Error(`${CONFIG_FILE}: scope kind must be "marketing" or "app": ${JSON.stringify(scope)}`);
    }
  }
  for (const entry of config.allowlist ?? []) {
    if (!entry.rule || !entry.path || !entry.reason) {
      throw new Error(`${CONFIG_FILE}: every allowlist entry needs rule, path and reason: ${JSON.stringify(entry)}`);
    }
    if (!ruleIds.has(entry.rule)) throw new Error(`${CONFIG_FILE}: unknown rule id in allowlist: ${entry.rule}`);
  }
  return {
    automatic: !config.scopes, scopes,
    ignore: config.ignore ?? [],
    allowlist: config.allowlist ?? [],
    softBudget: config.softBudget ?? DEFAULT_SOFT_BUDGET,
  };
}

function isDirectory(path) {
  try {
    return lstatSync(path).isDirectory();
  } catch {
    // A missing path is reported by the caller as a scope with no files.
    return false;
  }
}

// One "*" segment in a scope path ("clients/*/files") makes one scope per matching folder, "{*}" in the name
// replaced. The scope's other paths stay with every expanded scope.
export function expandScopes(root, scopes) {
  return scopes.flatMap((scope) => {
    const wildcard = scope.paths.find((path) => path.includes("*"));
    if (!wildcard) return [scope];
    const others = scope.paths.filter((path) => path !== wildcard);
    const [before, after] = wildcard.split("*");
    const parent = join(root, before);
    if (!isDirectory(parent)) throw Error("Missing scope parent: "+before);
    const matches = readdirSync(parent)
      .filter((entry) => isDirectory(join(parent, entry)) && existsSync(join(parent, entry, after)))
      .map((entry) => ({ ...scope, name: scope.name.replace("{*}", entry), paths: [`${before}${entry}${after}`, ...others] }));
    if (!matches.length) throw Error("Empty wildcard scope: "+wildcard);
    return matches;
  });
}

export function listFiles(root, paths, ignore, warnings) {
  const isIgnored = (path) => ignore.some((prefix) => path === prefix || path.startsWith(prefix.replace(/\/$/,"") + "/"));
  const keep = (path, size) => {
    if (!SOURCE_FILE.test(path) || SKIPPED_FILE.test(path)) return false;
    if (path.endsWith(".json") && !COPY_JSON.test(path)) return false;
    if (size > MAX_FILE_BYTES) {
      warnings.push(`skipped, larger than ${MAX_FILE_BYTES / 1000} KB: ${path}`);
      return false;
    }
    return true;
  };
  const walk = (full) => {
    const path = relative(root, full);
    if (path && isIgnored(path)) return [];
    let stat;
    try {
      stat = lstatSync(full);
    } catch (error) {
      warnings.push(`cannot read ${path || "."}: ${error.code ?? error.message}`);
      return [];
    }
    // Symlinks are not followed: they loop, break, or point outside the project.
    if (stat.isSymbolicLink()) return [];
    if (stat.isFile()) return keep(path, stat.size) ? [full] : [];
    if (!stat.isDirectory()) return [];
    const name = full.split("/").pop();
    if (path && (SKIPPED_DIRS.has(name) || (ROOT_ONLY_SKIPPED_DIRS.has(name) && path === name))) return [];
    return readdirSync(full).flatMap((entry) => walk(join(full, entry)));
  };
  return [...new Set(paths.flatMap((path) => {
    const found=walk(join(root,safePath(root,path)));
    if (!found.length) warnings.push("No readable UI source under "+path);
    return found;
  }))];
}

// Blanks out comments (block, line, JSX and HTML) while keeping line numbers.
export function stripComments(lines) {
  let isInBlock = false;
  return lines.map((line) => {
    let text = line;
    if (isInBlock) {
      const end = text.search(/\*\/|-->/);
      if (end === -1) return "";
      text = text.slice(end + (text.startsWith("*/", end) ? 2 : 3));
      isInBlock = false;
    }
    text = text.replace(/\{\/\*.*?\*\/\}|\/\*.*?\*\/|<!--.*?-->/g, " ");
    const open = text.search(/\/\*|<!--/);
    if (open !== -1) {
      text = text.slice(0, open);
      isInBlock = true;
    }
    return text.replace(/(^|[^:"'`\\])\/\/.*$/, "$1");
  });
}

// Joins an unclosed className / cn / clsx / cva call with the lines that close it, so that classes split over lines
// are tested together. The joined text is reported at its first line; the lines it swallowed become empty.
export function joinClassBlocks(lines) {
  const joined = [...lines];
  for (let index = 0; index < joined.length; index += 1) {
    if (!/(className=\{|\b(cn|clsx|cva|twMerge|classNames)\()/.test(joined[index])) continue;
    let depth = balance(joined[index]);
    for (let next = index + 1; depth > 0 && next < Math.min(joined.length, index + 8); next += 1) {
      depth += balance(joined[next]);
      joined[index] = `${joined[index]} ${joined[next].trim()}`;
      joined[next] = "";
    }
  }
  return joined;
}

function balance(text) {
  return (text.match(/[({]/g) ?? []).length - (text.match(/[)}]/g) ?? []).length;
}

export function isImport(line) {
  return /^\s*(import\b|export\s+\{[^}]*\}\s+from\b|\}\s+from\s)/.test(line);
}

export function jsonCopy(value, key = "") {
  if (typeof value === "string") return [{ key, text: value }];
  if (Array.isArray(value)) return value.flatMap((item, i) => jsonCopy(item, `${key}[${i}]`));
  if (value && typeof value === "object") {
    return Object.entries(value).flatMap(([k, v]) => jsonCopy(v, key ? `${key}.${k}` : k));
  }
  return [];
}

// User-facing text inside a source line: string literals and text between tags. Identifier-like literals
// (variant="quiet", "ArrowRight", "items.title") are code, not copy.
export function lineCopy(line) {
  const text = line.replace(/\$\{[^}]*\}/g, " ");
  const literals = [...text.matchAll(/"([^"\\]{2,})"|'([^'\\]{2,})'|`([^`\\]{2,})`/g)]
    .map((match) => match[1] ?? match[2] ?? match[3])
    .filter((piece) => !/^[A-Za-z_][\w.\-/:@]*$/.test(piece));
  const tagText = [...text.matchAll(/>([^<>{}]*\p{L}[^<>{}]*)</gu)].map((match) => match[1].trim());
  return [...literals, ...tagText];
}

// CSS-ish declarations for token rules: custom properties, backgrounds, `content`, CSS-in-JS backgroundColor and
// Tailwind arbitrary backgrounds.
export function declarations(line) {
  const css = [...line.matchAll(/(--[\w-]+|background(?:-color)?|content)\s*:\s*([^;]+);/g)].map((match) => ({
    name: match[1],
    value: match[2],
  }));
  const inJs = [...line.matchAll(/\b(backgroundColor|background)\s*:\s*["'](#[0-9a-fA-F]{3,6})["']/g)].map(
    (match) => ({ name: match[1], value: match[2] }),
  );
  const tailwind = [...line.matchAll(/\bbg-\[(#[0-9a-fA-F]{3,6})\]/g)].map((match) => ({ name: "bg", value: match[1] }));
  return [...css, ...inJs, ...tailwind];
}
