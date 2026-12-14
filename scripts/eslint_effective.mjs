// Effective ESLint config for chosen files, as seen from one or more working directories.
//   node scripts/eslint_effective.mjs <repoRoot> <file>... [--cwd <dir relative to repoRoot>]...
// For each (cwd, file) it loads the `eslint` that the file's own workspace resolves, asks it which config file applies
// and for the effective config, and prints one JSON document. Nothing is written. Used by scripts/make_eslint_case.py.
import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import path from "node:path";

const args = process.argv.slice(2);
const root = path.resolve(args.shift());
const cwds = [], files = [];
while (args.length) {
  const a = args.shift();
  if (a === "--cwd") cwds.push(path.resolve(root, args.shift()));
  else files.push(a);
}
if (!cwds.length) cwds.push(root);

const canon = (v) => JSON.stringify(v, (_, x) => (x && typeof x === "object" && !Array.isArray(x) ? Object.fromEntries(Object.entries(x).sort(([a], [b]) => (a < b ? -1 : 1))) : x));
const sha = (v) => createHash("sha256").update(canon(v)).digest("hex").slice(0, 16);

function loadEslint(from) {
  const req = createRequire(path.join(from, "package.json"));
  return { mod: req("eslint"), version: req("eslint/package.json").version };
}

function summarise(config) {
  const rules = Object.fromEntries(Object.entries(config.rules ?? {}).filter(([, v]) => v !== undefined));
  const lo = config.languageOptions ?? {};
  const parser = lo.parser ? (lo.parser.meta?.name ?? "custom") + "@" + (lo.parser.meta?.version ?? "?") : null;
  const view = {
    rules,
    plugins: Object.keys(config.plugins ?? {}).sort(),
    parser,
    ecmaVersion: lo.ecmaVersion ?? null,
    sourceType: lo.sourceType ?? null,
    projectService: Boolean(lo.parserOptions?.projectService),
    reportUnusedDisableDirectives: config.linterOptions?.reportUnusedDisableDirectives ?? null,
  };
  return { ruleCount: Object.keys(rules).length, rulesOn: Object.values(rules).filter((r) => (Array.isArray(r) ? r[0] : r) !== 0 && (Array.isArray(r) ? r[0] : r) !== "off").length, digest: sha(view), view };
}

const out = { runs: [] };
for (const cwd of cwds) {
  for (const file of files) {
    const abs = path.resolve(root, file);
    const run = { cwd: path.relative(root, cwd) || ".", file };
    try {
      const workspace = path.join(root, file.split("/").slice(0, 2).join("/")); // apps/nextjs, packages/api
      const { mod, version } = loadEslint(workspace);
      run.eslintVersion = version;
      const eslint = new mod.ESLint({ cwd });
      try { const found = await eslint.findConfigFile(abs); run.configFile = found ? path.relative(root, found) : null; } catch (e) { run.configFile = null; run.findError = String(e.message).split("\n")[0]; }
      try { run.effective = summarise(await eslint.calculateConfigForFile(abs)); } catch (e) { run.error = String(e.message).split("\n")[0]; }
    } catch (e) {
      run.error = String(e.message).split("\n")[0];
    }
    out.runs.push(run);
  }
}
console.log(JSON.stringify(out, null, 1));
