import fs from 'node:fs';
import path from 'node:path';
import { ROOT_DIR, computeBuildId, computeSpecRev, loadSpecs } from './meta.mjs';

function fail(code, reason, details = {}) {
  console.log(JSON.stringify({ check: 'PR-06', ok: false, exit_code: code, reason, details }));
  process.exit(code);
}

function main() {
  const { iaRoutes } = loadSpecs();
  const manifestPath = path.join(ROOT_DIR, 'handoff', 'manifest.json');
  const checklistPath = path.join(ROOT_DIR, 'handoff', 'acceptance-checklist.json');
  if (!fs.existsSync(manifestPath) || !fs.existsSync(checklistPath)) {
    fail(3, 'Missing manifest.json or acceptance-checklist.json');
  }

  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  const checklist = JSON.parse(fs.readFileSync(checklistPath, 'utf8'));
  const buildId = computeBuildId();
  const specRev = computeSpecRev();
  const expectedDeclared = iaRoutes.pages.reduce((s, p) => s + p.interactions.length, 0);

  const errors = [];
  if (manifest.build_id !== buildId) errors.push(`manifest.build_id mismatch (${manifest.build_id} != ${buildId})`);
  if (checklist.build_id !== buildId) errors.push(`checklist.build_id mismatch (${checklist.build_id} != ${buildId})`);
  if (manifest.spec_rev !== specRev) errors.push(`manifest.spec_rev mismatch (${manifest.spec_rev} != ${specRev})`);
  if (checklist.spec_rev !== specRev) errors.push(`checklist.spec_rev mismatch (${checklist.spec_rev} != ${specRev})`);
  if (checklist.total_declared !== expectedDeclared) {
    errors.push(`declared denominator mismatch (${checklist.total_declared} != ${expectedDeclared})`);
  }
  if (checklist.overall_coverage < iaRoutes.coverage_threshold) {
    errors.push(`coverage ${checklist.overall_coverage} < threshold ${iaRoutes.coverage_threshold}`);
  }

  if (errors.length > 0) fail(2, 'PR-06 build/spec binding mismatch', { errors });
  console.log(JSON.stringify({
    check: 'PR-06',
    ok: true,
    exit_code: 0,
    build_id: buildId,
    spec_rev: specRev,
    verified: checklist.total_verified,
    declared: checklist.total_declared,
    coverage: checklist.overall_coverage,
  }));
}

main();
