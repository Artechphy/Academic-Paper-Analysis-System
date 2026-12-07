import fs from 'node:fs';
import path from 'node:path';
import { ROOT_DIR, loadSpecs } from './meta.mjs';

function main() {
  const { designTokens } = loadSpecs();
  const c = designTokens.colors;
  const t = designTokens.typography;
  const l = designTokens.layout;
  const r = designTokens.radii;

  const lines = [
    '/* Auto-generated from specs/design-tokens.json by scripts/sync-tokens.mjs — DO NOT EDIT DIRECTLY */',
    '@layer tokens {',
    '  :root {',
    '    color-scheme: light;',
    '',
    '    /* Three-Tier Tactile Workspace Surfaces (OKLCH with sRGB fallback) */',
  ];

  const emitColor = (cssVar, tokenObj) => {
    lines.push(`    --${cssVar}: ${tokenObj.hex};`);
    lines.push(`    --${cssVar}: ${tokenObj.oklch};`);
  };

  emitColor('surface-sidebar', c.surface_sidebar);
  emitColor('surface-inspector', c.surface_inspector);
  emitColor('surface-canvas', c.surface_canvas);
  emitColor('surface-subtle', c.surface_subtle);
  lines.push('    --surface-hover: rgba(28, 27, 24, 0.045);');
  lines.push('    --surface-active: rgba(28, 27, 24, 0.075);');
  lines.push('    --surface-backdrop: rgba(28, 27, 24, 0.32);');
  lines.push('');

  emitColor('border-hairline', c.border_hairline);
  emitColor('border-subtle', c.border_subtle);
  emitColor('border-strong', c.border_strong);
  lines.push('');

  emitColor('text-primary', c.text_primary);
  emitColor('text-secondary', c.text_secondary);
  emitColor('text-muted', c.text_muted);
  emitColor('text-inverse', c.text_inverse);
  lines.push('');

  emitColor('cta-bg', c.cta_bg);
  emitColor('cta-hover', c.cta_hover);
  lines.push('');

  emitColor('accent-primary', c.accent_primary);
  emitColor('accent-soft', c.accent_soft);
  emitColor('accent-text', c.accent_text);
  lines.push('');

  emitColor('status-ok', c.status_ok);
  lines.push('    --status-ok-soft: rgba(30, 107, 69, 0.09);');
  emitColor('status-warn', c.status_warn);
  lines.push('    --status-warn-soft: rgba(158, 79, 8, 0.10);');
  emitColor('status-danger', c.status_danger);
  lines.push('    --status-danger-soft: rgba(180, 35, 44, 0.09);');
  lines.push('');

  emitColor('track-auto', c.track_auto);
  lines.push('    --track-auto-hl: rgba(61, 76, 184, 0.09);');
  lines.push('    --track-auto-hl-active: rgba(61, 76, 184, 0.18);');
  lines.push('    --track-auto-soft: rgba(61, 76, 184, 0.075);');
  emitColor('track-manual', c.track_manual);
  lines.push('    --track-manual-hl: rgba(19, 111, 99, 0.10);');
  lines.push('    --track-manual-hl-active: rgba(19, 111, 99, 0.20);');
  lines.push('    --track-manual-soft: rgba(19, 111, 99, 0.085);');
  lines.push('');

  lines.push('    --scrollbar-thumb: #9A968C;');
  lines.push('    --scrollbar-track: transparent;');
  lines.push('');

  lines.push(`    --font-sans: ${t.sans};`);
  lines.push(`    --font-serif-doc: ${t.serif_doc};`);
  lines.push(`    --font-mono: ${t.mono};`);
  lines.push('');

  lines.push(`    --radius-xs: ${r.xs};`);
  lines.push(`    --radius-sm: ${r.sm};`);
  lines.push(`    --radius-md: ${r.md};`);
  lines.push(`    --radius-lg: ${r.lg};`);
  lines.push('');

  lines.push(`    --sidebar-w: ${l.sidebar_w};`);
  lines.push(`    --inspector-w: ${l.inspector_w};`);
  lines.push(`    --topbar-h: ${l.topbar_h};`);
  lines.push('');

  lines.push('    --shadow-card: 0 1px 2px rgba(28, 27, 24, 0.05), 0 0 0 1px var(--border-hairline);');
  lines.push('    --shadow-card-active: 0 4px 14px rgba(28, 27, 24, 0.07), 0 1px 3px rgba(28, 27, 24, 0.05);');
  lines.push('    --shadow-popover: 0 10px 28px rgba(28, 27, 24, 0.12), 0 2px 6px rgba(28, 27, 24, 0.06);');
  lines.push('    --shadow-dialog: 0 22px 48px rgba(28, 27, 24, 0.18), 0 4px 12px rgba(28, 27, 24, 0.08);');
  lines.push('');

  lines.push('    --ease-out: cubic-bezier(0.2, 0, 0, 1);');
  lines.push('    --t-fast: 140ms;');
  lines.push('    --t-med: 200ms;');
  lines.push('  }');
  lines.push('}');
  lines.push('');

  const outPath = path.join(ROOT_DIR, 'prototype', 'styles', 'tokens.css');
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  fs.writeFileSync(outPath, lines.join('\n'), 'utf8');
  console.log(JSON.stringify({ ok: true, output: 'prototype/styles/tokens.css' }));
}

main();
