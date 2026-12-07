import fs from 'node:fs';
import path from 'node:path';
import { ROOT_DIR, isSafeRelativePosixPath, loadSpecs, readPngDimensions } from './meta.mjs';

function fail(code, reason, details = {}) {
  console.log(JSON.stringify({ check: 'PR-01', ok: false, exit_code: code, reason, details }));
  process.exit(code);
}

function main() {
  const { iaRoutes } = loadSpecs();
  const manifestPath = path.join(ROOT_DIR, 'handoff', 'manifest.json');
  if (!fs.existsSync(manifestPath)) fail(3, 'Missing handoff/manifest.json');

  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  const entries = new Map((manifest.pages || []).map((e) => [`${e.page_id}::${e.state}`, e]));

  const errors = [];
  let checked = 0;

  for (const asset of manifest.assets || []) {
    if (!isSafeRelativePosixPath(asset)) errors.push(`Unsafe asset path: ${asset}`);
    else if (!fs.existsSync(path.join(ROOT_DIR, 'handoff', asset))) errors.push(`Missing asset: ${asset}`);
  }

  for (const pageSpec of iaRoutes.pages) {
    const vp = iaRoutes.viewports[pageSpec.end];
    for (const state of pageSpec.capture_states) {
      const key = `${pageSpec.page_id}::${state}`;
      const entry = entries.get(key);
      if (!entry) {
        errors.push(`Missing capture state ${key}`);
        continue;
      }
      if (!isSafeRelativePosixPath(entry.screenshot)) {
        errors.push(`Unsafe screenshot path: ${entry.screenshot}`);
        continue;
      }
      const absShot = path.join(ROOT_DIR, 'handoff', entry.screenshot);
      if (!fs.existsSync(absShot)) {
        errors.push(`Missing PNG file: ${entry.screenshot}`);
        continue;
      }
      const dims = readPngDimensions(absShot);
      if (dims.width !== vp.width || dims.height !== vp.height) {
        errors.push(`Dimension mismatch ${key}: got ${dims.width}x${dims.height}, expected ${vp.width}x${vp.height}`);
      }
      if (entry.demo_shell_count !== 0) {
        errors.push(`Demo shell pollution on ${key}: demo_shell_count=${entry.demo_shell_count}`);
      }
      if (entry.overflow_x) {
        errors.push(`Horizontal overflow detected on ${key}`);
      }
      checked += 1;
    }
  }

  if (errors.length > 0) fail(2, 'PR-01 handoff integrity violations', { checked, errors });
  console.log(JSON.stringify({ check: 'PR-01', ok: true, exit_code: 0, checked_states: checked }));
}

main();
