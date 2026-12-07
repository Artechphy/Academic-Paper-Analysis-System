import fs from 'node:fs';
import path from 'node:path';
import {
  ROOT_DIR,
  computeBuildId,
  computeSpecRev,
  isSafeRelativePosixPath,
  loadSpecs,
  readPngDimensions,
} from './meta.mjs';

function assertFailFast(condition, message) {
  if (!condition) throw new Error(`Export Fail-Fast: ${message}`);
}

function main() {
  const { iaRoutes } = loadSpecs();
  const buildId = computeBuildId();
  const specRev = computeSpecRev();

  const manifestPath = path.join(ROOT_DIR, 'handoff', 'manifest.json');
  const checklistPath = path.join(ROOT_DIR, 'handoff', 'acceptance-checklist.json');
  assertFailFast(fs.existsSync(manifestPath), `Missing ${manifestPath}`);
  assertFailFast(fs.existsSync(checklistPath), `Missing ${checklistPath}`);

  const manifest = JSON.parse(fs.readFileSync(manifestPath, 'utf8'));
  const checklist = JSON.parse(fs.readFileSync(checklistPath, 'utf8'));

  assertFailFast(manifest.build_id === buildId, 'manifest.build_id mismatch');
  assertFailFast(checklist.build_id === buildId, 'checklist.build_id mismatch');
  assertFailFast(manifest.spec_rev === specRev, 'manifest.spec_rev mismatch');
  assertFailFast(checklist.spec_rev === specRev, 'checklist.spec_rev mismatch');

  const manifestMap = new Map(
    (manifest.pages || []).map((entry) => [`${entry.page_id}::${entry.state}`, entry]),
  );
  const verifiedSet = new Set();
  for (const mod of checklist.modules || []) {
    for (const item of mod.items || []) {
      if (item.verified) verifiedSet.add(item.id);
    }
  }

  const verifiedScreenshots = [];
  for (const pageSpec of iaRoutes.pages) {
    const vp = iaRoutes.viewports[pageSpec.end];
    for (const state of pageSpec.capture_states) {
      const entry = manifestMap.get(`${pageSpec.page_id}::${state}`);
      assertFailFast(Boolean(entry), `Missing manifest entry ${pageSpec.page_id}__${state}`);
      assertFailFast(isSafeRelativePosixPath(entry.screenshot), `Unsafe path ${entry.screenshot}`);
      const absShot = path.join(ROOT_DIR, 'handoff', entry.screenshot);
      assertFailFast(fs.existsSync(absShot), `Missing screenshot ${absShot}`);
      const dims = readPngDimensions(absShot);
      assertFailFast(
        dims.width === vp.width && dims.height === vp.height,
        `Dimension mismatch on ${entry.screenshot}`,
      );
      verifiedScreenshots.push({ pageSpec, state, entry, dims });
    }
  }

  const totalPages = iaRoutes.pages.length;
  const totalStates = verifiedScreenshots.length;
  const totalDeclared = iaRoutes.pages.reduce((s, p) => s + p.interactions.length, 0);
  const totalVerified = iaRoutes.pages.reduce(
    (s, p) => s + p.interactions.filter((i) => verifiedSet.has(i.id)).length,
    0,
  );
  const pct = totalDeclared ? ((totalVerified / totalDeclared) * 100).toFixed(2) : '100.00';

  const ends = [...new Set(iaRoutes.pages.map((p) => p.end))];
  const mindmap = [
    `# ${iaRoutes.project}`,
    '',
    `> 同源导出元数据：\`build_id=${buildId}\` · \`spec_rev=${specRev}\` · 页面 ${totalPages} · 采集态 ${totalStates} · 动态交互 ${totalVerified}/${totalDeclared}（${pct}%）`,
    '',
  ];
  for (const end of ends) {
    const endPages = iaRoutes.pages.filter((p) => p.end === end);
    mindmap.push(`## ${end}（${endPages.length} 页）`, '');
    for (const mod of iaRoutes.modules.filter((m) => m.end === end)) {
      mindmap.push(`### ${mod.id} ${mod.name}（${mod.req_ref}）`, '');
      for (const page of endPages.filter((p) => p.module_id === mod.id)) {
        mindmap.push(`#### ${page.title}（${page.page_id}）`);
        mindmap.push(`- 路由：\`${page.route}\` · 切片：\`${page.slice}\``);
        mindmap.push(
          `- 采集状态（${page.capture_states.length} 态）：${page.capture_states.map((s) => `\`${s}\``).join(' / ')}`,
        );
        for (const inter of page.interactions) {
          mindmap.push(`- [${inter.id}] ${inter.label} · ${verifiedSet.has(inter.id) ? '已验证' : '待验证'}`);
        }
        mindmap.push('');
      }
    }
  }

  const moduleRows = iaRoutes.modules.map((mod) => {
    const modPages = iaRoutes.pages.filter((p) => p.module_id === mod.id);
    const modStates = modPages.reduce((s, p) => s + p.capture_states.length, 0);
    const modDecl = modPages.reduce((s, p) => s + p.interactions.length, 0);
    const modVer = modPages.reduce(
      (s, p) => s + p.interactions.filter((i) => verifiedSet.has(i.id)).length,
      0,
    );
    const modPct = modDecl ? ((modVer / modDecl) * 100).toFixed(0) : '100';
    return `| \`${mod.id}\` | ${mod.name} | \`${mod.end}\` | ${modPages.length} | ${modStates} | ${modVer}/${modDecl}（${modPct}%） |`;
  });

  const index = [
    `# ${iaRoutes.project} · 全量多状态截图索引`,
    '',
    `- **build_id**：\`${buildId}\` · **spec_rev**：\`${specRev}\``,
    `- **全量规模**：${totalPages} 页 · ${totalStates} 态 · ${totalVerified}/${totalDeclared} 交互（${pct}%）`,
    '',
    '## 分模块覆盖率汇总',
    '',
    '| 模块 ID | 模块名称 | 角色端 | 页面数 | 采集态 | 实测交互覆盖 |',
    '| --- | --- | --- | :---: | :---: | :---: |',
    ...moduleRows,
    '',
    '## 全量多状态截图明细',
    '',
    '| 序号 | 页面 ID | 页面标题 | 端属 | 状态 | 实测像素 | DOM 元素数 | 截图相对路径 |',
    '| :---: | --- | --- | --- | --- | :---: | :---: | --- |',
  ];
  verifiedScreenshots.forEach(({ pageSpec, state, entry, dims }, idx) => {
    index.push(
      `| ${idx + 1} | \`${pageSpec.page_id}\` | ${pageSpec.title} | \`${pageSpec.end}\` | \`${state}\` | \`${dims.width}×${dims.height}\` | ${entry.element_count} | [${entry.screenshot}](../handoff/${entry.screenshot}) |`,
    );
  });

  const reportDir = path.join(ROOT_DIR, 'report');
  fs.mkdirSync(reportDir, { recursive: true });
  fs.writeFileSync(path.join(reportDir, 'ia-mindmap.md'), mindmap.join('\n') + '\n', 'utf8');
  fs.writeFileSync(path.join(reportDir, 'screenshots-index.md'), index.join('\n') + '\n', 'utf8');

  console.log(JSON.stringify({
    ok: true,
    build_id: buildId,
    spec_rev: specRev,
    pages: totalPages,
    states: totalStates,
    verified: totalVerified,
    declared: totalDeclared,
  }));
}

main();
