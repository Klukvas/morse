#!/usr/bin/env node
// Scans a project for the 20 "AI slop" design tells (rules.mjs) and the extended ones (rules-extended.mjs).
// Usage: node scan.mjs [--root <dir>] [--scope <name>] [--kind app|marketing] [--json] [--strict]
// Root: the git top level of the working directory unless --root is given. An optional .ai-slop.json at the root sets
// scopes (with kind "marketing" or "app"), ignored paths, the allowlist and the soft budget (see SKILL.md).
// Exit codes: 0 done (and, with --strict, every scope passed); 1 --strict and a scope failed; 2 the scan itself failed.
import { readFileSync } from "node:fs";
import { relative } from "node:path";
import { extendedRules } from "./rules-extended.mjs";
import { rules as sourceRules } from "./rules.mjs";
import {
  autoKind, declarations,
  expandScopes,
  findRoot,
  isImport,
  joinClassBlocks,
  jsonCopy,
  lineCopy,
  listFiles,
  loadConfig,
  stripComments,
} from "./sources.mjs";

const ALL_RULES = [...sourceRules, ...extendedRules];
const MAX_LINES_PER_RULE = 8;

function parseArgs(argv) {
  const args = { root: null, scope: null, json: false, strict: false };
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === "--json") args.json = true;
    else if (argv[i] === "--strict") args.strict = true;
    else if (["--scope","--kind","--files"].includes(argv[i])) {
      const key=argv[i].slice(2);
      if (!argv[i+1] || argv[i+1].startsWith("--")) throw Error("Missing "+key);
      args[key]=argv[++i];
    }
    else if (argv[i] === "--root") {
      if (!argv[i+1] || argv[i+1].startsWith("--")) throw Error("Missing root");
      args.root = argv[++i];
    }
    else throw new Error(`Unknown argument: ${argv[i]}`);
  }
  return args;
}

// The rules as they apply to a scope: an "app" scope turns some off and makes some soft.
function rulesFor(kind) {
  if (kind !== "app") return ALL_RULES;
  return ALL_RULES.filter((rule) => rule.app !== "off").map((rule) =>
    rule.app === "soft" ? { ...rule, severity: "soft", severityFor: undefined } : rule,
  );
}

function scanJson(path, source, rules, warnings) {
  let data;
  try {
    data = JSON.parse(source.replace(/^﻿/, ""));
  } catch (error) {
    warnings.push(`skipped, not valid JSON: ${path} (${error.message})`);
    return [];
  }
  return jsonCopy(data).flatMap(({ key, text }) =>
    rules
      .filter((rule) => !rule.skipKey?.test(key))
      .filter((rule) => rule.copy?.test(text) || (rule.copyKey?.test(key) && text.trim() !== ""))
      .map((rule) => ({ rule: rule.id, source: "copy", path, where: key, text })),
  );
}

function scanSource(path, source, rules) {
  const raw = source.split("\n");
  const lines = joinClassBlocks(stripComments(raw));
  const copy = lines.map((text) => (isImport(text) ? [] : lineCopy(text)));
  const hits = new Map();
  const add = (rule, index, kind) => {
    const key = `${rule.id}:${index}`;
    if (!hits.has(key)) hits.set(key, { rule: rule.id, source: kind, path, where: `${index + 1}`, text: raw[index].trim() });
  };
  for (const rule of rules) {
    if (rule.pathFilter && !rule.pathFilter.test(path)) continue;
    lines.forEach((text, index) => {
      if (!text.trim()) return;
      const isSkippedImport = isImport(text) && !rule.matchImports;
      if (rule.code && !isSkippedImport && rule.code.test(text)) add(rule, index, "code");
      if (rule.copy && copy[index].some((piece) => rule.copy.test(piece))) add(rule, index, "copy");
      if (rule.token && declarations(text).some(({ name, value }) => rule.token(name, value))) add(rule, index, "token");
    });
    rule.file?.(lines, path).forEach((index) => add(rule, index, "code"));
  }
  return [...hits.values()];
}

function matchingEntry(hit, allowlist) {
  return allowlist.find(
    (entry) =>
      entry.rule === hit.rule && hit.path.startsWith(entry.path) && (!entry.contains || hit.text.includes(entry.contains)),
  );
}

function scanScope(root, scope, config, warnings, usedEntries) {
  const rules = rulesFor(scope.kind);
  const byId = new Map(rules.map((rule) => [rule.id, rule]));
  const start = warnings.length;
  const files = scope.files ?? listFiles(root, scope.paths, config.ignore, warnings);
  const hits = files.flatMap((file) => {
    const path = relative(root, file);
    const source = readFileSync(file, "utf8");
    return path.endsWith(".json") ? scanJson(path, source, rules, warnings) : scanSource(path, source, rules);
  });
  const open = [];
  for (const hit of hits) {
    const entry = matchingEntry(hit, config.allowlist);
    if (entry) usedEntries.add(entry);
    else open.push({ ...hit, severity: byId.get(hit.rule).severityFor?.(hit) ?? byId.get(hit.rule).severity });
  }
  const present = rules.filter((rule) => open.some((hit) => hit.rule === rule.id));
  const hard = present.filter((rule) => open.some((hit) => hit.rule === rule.id && hit.severity === "hard"));
  const soft = present.filter((rule) => !hard.includes(rule));
  const isEmpty = files.length === 0;
  const incomplete = isEmpty || warnings.length > start || scope.incomplete === true;
  const isPass = !incomplete && !isEmpty && hard.length === 0 && soft.length <= config.softBudget;
  return { scope: scope.name, kind: scope.kind ?? "marketing", files: files.length, incomplete, isEmpty, allowed: hits.length - open.length, open, hard, soft, isPass };
}

function printReport(result, softBudget) {
  const verdict = result.incomplete ? "INCOMPLETE" : result.isPass ? "PASS" : "FAIL";
  console.log(`\n## ${result.scope} (${result.kind}): ${verdict}`);
  if (result.isEmpty) {
    console.log("  no files found: check the scope paths and --root");
    return;
  }
  console.log(
    `files ${result.files} · hard ${result.hard.length}/0 · soft ${result.soft.length}/${softBudget} · allowlisted hits ${result.allowed}`,
  );
  for (const rule of [...result.hard, ...result.soft]) {
    const hits = result.open.filter((hit) => hit.rule === rule.id);
    const severity = result.hard.includes(rule) ? "hard" : "soft";
    console.log(`\n[${severity}] ${rule.n}. ${rule.title} (${rule.id}): ${hits.length} hit(s)`);
    console.log(`  look: ${rule.hint}`);
    console.log(`  fix:  ${rule.fix}`);
    for (const hit of hits.slice(0, MAX_LINES_PER_RULE)) {
      console.log(`  ${hit.severity === severity ? " " : "~"} ${hit.path}:${hit.where}  ${hit.text.slice(0, 110)}`);
    }
    if (hits.length > MAX_LINES_PER_RULE) {
      console.log(`    … ${hits.length - MAX_LINES_PER_RULE} more (--json for all)`);
    }
  }
}

function main() {
  const args = parseArgs(process.argv.slice(2));
  const root = findRoot(args.root);
  const config = loadConfig(root, new Set(ALL_RULES.map((rule) => rule.id)));
  if (args.kind && !["marketing","app"].includes(args.kind)) throw Error("Invalid --kind");
  const warnings = [];
  const selected = config.scopes.filter(scope => {
    if (!args.scope || config.automatic || scope.name === args.scope) return true;
    if (!scope.name.includes("{*}")) return false;
    const [prefix, suffix] = scope.name.split("{*}");
    return args.scope.startsWith(prefix) && args.scope.endsWith(suffix);
  });
  const exact = selected.filter(s => s.name === args.scope && !s.name.includes("{*}"));
  let scopes = expandScopes(root, exact.length ? exact : selected);
  if (args.files || config.automatic) {
    const names = args.files ? JSON.parse(readFileSync(args.files,"utf8")) : null;
    if (names && (!Array.isArray(names) || !names.length)) throw Error("Missing target files");
    const files = listFiles(root,names || ["."],config.ignore,warnings);
    if (names && files.length!==new Set(names).size) warnings.push("Missing or unsupported changed source");
    const groups = new Map();
    for (const file of files) {
      const name = relative(root,file);
      const explicit = config.automatic ? [] : scopes.filter(s=>s.paths.some(p=> p==="." || name===p || name.startsWith(p.replace(/\/$/,"")+"/")));
      const inferred=autoKind(root.split("/").slice(-2).join("/")+"/"+name,readFileSync(file,"utf8"));
      const targets = explicit.length ? explicit : [{name:args.kind || inferred,kind:inferred}];
      for(const match of targets) {
        const kind=args.kind || match.kind || "marketing";
        const key=match.name+"-"+kind;
        if(!groups.has(key)) groups.set(key,{name:match.name,kind,files:[]});
        groups.get(key).files.push(file);
      }
    }
    scopes = [...groups.values()].map(s=>({...s,incomplete:warnings.length>0}));
    if (!scopes.length) throw Error("No eligible files");
  }
  if(args.kind) scopes=scopes.map(s=>({...s,kind:args.kind}));
  if(args.scope && !(args.scope==="project" && config.automatic)) scopes=scopes.filter(s=>s.name===args.scope);
  if (scopes.length === 0) throw new Error(`No scope to scan${args.scope ? ` named ${args.scope}` : ""} in ${root}`);
  const usedEntries = new Set();
  const results = scopes.map((scope) => scanScope(root, scope, config, warnings, usedEntries));
  if (!args.scope && !args.files) {
    config.allowlist
      .filter((entry) => !usedEntries.has(entry))
      .forEach((entry) => warnings.push(`allowlist entry matches nothing: ${entry.rule} ${entry.path}`));
  }

  if (args.json) {
    const strip = (key, value) => (["hint", "fix", "copy", "code", "file", "token"].includes(key) ? undefined : value);
    console.log(JSON.stringify({ root, softBudget: config.softBudget, warnings, results }, strip, 2));
  } else {
    console.log(`root ${root}`);
    results.forEach((result) => printReport(result, config.softBudget));
    if (warnings.length > 0) console.log(`\nwarnings:\n${warnings.map((warning) => `  ${warning}`).join("\n")}`);
  }
  if (args.strict && results.some(result=>result.incomplete)) return 2;
  return args.strict && results.some((result) => !result.isPass) ? 1 : 0;
}

try {
  process.exitCode = main();
} catch (error) {
  console.error(`ai-slop-check: ${error.message}`);
  process.exitCode = 2;
}
