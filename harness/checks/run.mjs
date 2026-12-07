#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';

function inside(root, candidate) {
  const relative = path.relative(root, candidate);
  return relative !== '..' && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative);
}

function collectFiles(targetPath) {
  if (!fs.existsSync(targetPath)) return [];
  const stat = fs.lstatSync(targetPath);
  if (stat.isFile()) return [targetPath];
  if (!stat.isDirectory()) return [];
  const out = [];
  for (const entry of fs.readdirSync(targetPath, { withFileTypes: true })) {
    if (['node_modules', 'dist', 'build', '.git', '.DS_Store'].includes(entry.name)) continue;
    const full = path.join(targetPath, entry.name);
    if (entry.isDirectory()) out.push(...collectFiles(full));
    else if (entry.isFile()) out.push(full);
  }
  return out;
}

function runStaticUiTokenCheck(repo, roots, rev, caseName, build) {
  const scanPaths = roots.map((root) => {
    const candidate = path.resolve(repo, root);
    if (!fs.existsSync(candidate) || !inside(repo, candidate) ||
        fs.realpathSync(candidate) !== candidate) {
      throw new Error(`Missing or unsafe UI scan root: ${root}`);
    }
    return candidate;
  });
  const UI_EXTS = new Set(['.css', '.scss', '.tsx', '.jsx', '.vue', '.svelte', '.html']);
  const TOKEN_FILE_RE = /(?:^|\/)(?:tokens?|theme|variables|design-tokens)\.[^/]+$/i;
  const HEX_COLOR_RE = /#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b/g;
  const VW100_RE = /\b100vw\b/g;

  const files = [...new Set(scanPaths.flatMap(collectFiles))].sort().filter((f) => UI_EXTS.has(path.extname(f).toLowerCase()));
  if (files.length === 0) {
    return {
      rule: 'PR-UI-01',
      rev,
      build,
      entry: 'harness/checks/run.mjs:PR-UI-01',
      case: caseName,
      exit: 3,
      observed: { status: 'no_ui_files_found' },
      evidence: 'No frontend UI files (.css/.tsx/.jsx/.vue/.svelte/.html) found under configured scan roots',
    };
  }

  const vwViolations = [];
  const rawHexViolations = [];

  for (const file of files) {
    const rel = path.relative(repo, file).split(path.sep).join('/');
    const isTokenFile = TOKEN_FILE_RE.test(rel);
    const lines = fs.readFileSync(file, 'utf8').split(/\r?\n/);

    lines.forEach((line, idx) => {
      const trimmed = line.trim();
      if (trimmed.startsWith('//') || trimmed.startsWith('/*') || trimmed.startsWith('*')) return;
      if (trimmed.includes('pr-ui-allow')) return;

      if (VW100_RE.test(line)) {
        vwViolations.push(`${rel}:${idx + 1}`);
      }
      VW100_RE.lastIndex = 0;

      if (!isTokenFile && HEX_COLOR_RE.test(line)) {
        rawHexViolations.push(`${rel}:${idx + 1}`);
      }
      HEX_COLOR_RE.lastIndex = 0;
    });
  }

  const totalViolations = vwViolations.length + rawHexViolations.length;
  return {
    rule: 'PR-UI-01',
    rev,
    build,
    entry: 'harness/checks/run.mjs:PR-UI-01',
    case: caseName,
    exit: totalViolations > 0 ? 1 : 0,
    observed: {
      scanned_files: files.length,
      assertion: "ui-token-and-overflow-scan",
      vw100_count: vwViolations.length,
      raw_hex_count: rawHexViolations.length,
      sample_vw100: vwViolations.slice(0, 5),
      sample_raw_hex: rawHexViolations.slice(0, 5),
    },
    evidence:
      totalViolations > 0
        ? 'Replace 100vw with 100%/100dvw and move raw hex colors into semantic token files (or mark justified SVG/data literals with pr-ui-allow)'
        : 'All scanned frontend files respect semantic color tokens and avoid 100vw overflow traps',
  };
}

const [, , repoArg, rawRule = '', caseName = 'default', build = '', specRev = '', ...roots] = process.argv;
const match = /^(PR-(?:UI-)?[0-9]{2,})@(v[1-9][0-9]*(?:\.(?:0|[1-9][0-9]*)){0,2})$/.exec(rawRule);
const rule = match?.[1] ?? rawRule;
const rev = match?.[2] ?? '';
const base = { rule, rev, build, spec_rev: specRev, case: caseName, entry: 'harness/checks/run.mjs' };

let result;
try {
  if (!repoArg || !match || !/^build-[0-9a-f]{64}$/.test(build) || !/^[0-9a-f]{64}$/.test(specRev)) {
    throw new Error('Expected repo root, exact rule revision, case, build_id and spec_rev');
  }
  if (rule === 'PR-UI-01') {
    result = runStaticUiTokenCheck(fs.realpathSync(repoArg), roots.length ? roots : ['src'], rev, caseName, build);
  } else {
    throw new Error(rule === 'PR-UI-02' ? 'No render probe registered for the frozen viewports' : 'Rule has no built-in handler');
  }
} catch (error) {
  result = { exit: 3, observed: { status: 'missing_evidence' }, evidence: error.message };
}
process.stdout.write(JSON.stringify({ ...base, ...result }) + '\n');
process.exitCode = result.exit;
