import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
export const ROOT_DIR = path.resolve(__dirname, '..');

export function loadSpecs() {
  const readJson = (name) =>
    JSON.parse(fs.readFileSync(path.join(ROOT_DIR, 'specs', name), 'utf8'));
  return {
    iaRoutes: readJson('ia-routes.json'),
    designTokens: readJson('design-tokens.json'),
    flows: readJson('flows.json'),
  };
}

function collectFiles(targetPath, excludeNames = new Set()) {
  if (!fs.existsSync(targetPath)) return [];
  const stat = fs.statSync(targetPath);
  if (stat.isFile()) return [targetPath];
  const files = [];
  for (const entry of fs.readdirSync(targetPath, { withFileTypes: true })) {
    if (['node_modules', 'dist', '.git', '.DS_Store'].includes(entry.name)) continue;
    if (excludeNames.has(entry.name)) continue;
    const full = path.join(targetPath, entry.name);
    if (entry.isDirectory()) files.push(...collectFiles(full, excludeNames));
    else if (entry.isFile()) files.push(full);
  }
  return files;
}

export function computeSpecRev() {
  const specFiles = collectFiles(path.join(ROOT_DIR, 'specs'))
    .filter((f) => f.endsWith('.json'))
    .sort();
  const hash = crypto.createHash('sha256');
  for (const file of specFiles) {
    hash.update(path.relative(ROOT_DIR, file).split(path.sep).join('/'));
    hash.update('\0');
    hash.update(fs.readFileSync(file));
    hash.update('\0');
  }
  return hash.digest('hex').slice(0, 16);
}

/**
 * Strictly content-addressed build ID (never embeds git HEAD so committed
 * handoff manifests remain verifiable after git commit / clone).
 */
export function computeBuildId() {
  const targets = [
    path.join(ROOT_DIR, 'prototype'),
    path.join(ROOT_DIR, 'specs'),
    path.join(ROOT_DIR, 'scripts', 'sync-tokens.mjs'),
  ];
  const exclude = new Set(['sample', 'CHARTER.md']);
  const allFiles = targets.flatMap((t) => collectFiles(t, exclude)).sort();
  const hash = crypto.createHash('sha256');
  for (const file of allFiles) {
    hash.update(path.relative(ROOT_DIR, file).split(path.sep).join('/'));
    hash.update('\0');
    hash.update(fs.readFileSync(file));
    hash.update('\0');
  }
  return `build-${hash.digest('hex').slice(0, 12)}`;
}

export function readPngDimensions(filePath) {
  const buf = fs.readFileSync(filePath);
  if (buf.length < 24 || buf.subarray(0, 8).toString('hex') !== '89504e470d0a1a0a') {
    throw new Error(`Invalid PNG file: ${filePath}`);
  }
  return { width: buf.readUInt32BE(16), height: buf.readUInt32BE(20) };
}

export function isSafeRelativePosixPath(p) {
  if (!p || typeof p !== 'string') return false;
  if (p.startsWith('/') || p.includes('\\') || /^(https?:|file:|data:)/i.test(p)) return false;
  return !p.split('/').some((seg) => seg === '..' || seg === '');
}

if (process.argv.includes('--json')) {
  console.log(JSON.stringify({
    root_dir: ROOT_DIR,
    build_id: computeBuildId(),
    spec_rev: computeSpecRev(),
  }));
}
