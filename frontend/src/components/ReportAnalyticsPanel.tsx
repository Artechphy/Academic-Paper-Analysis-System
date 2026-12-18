import { useEffect, useMemo, useState } from 'react';
import {
  ArrowUpRight,
  BarChart3,
  CheckCircle2,
  ClipboardCheck,
  MessageSquareText,
  PieChart,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import type {
  SpecSnapshot,
  VersionDetail,
  WorkspaceIssue,
  WorkspaceSummary,
} from '../types/v2';

const CATEGORY_LABEL: Record<string, string> = {
  file: '文件与格式',
  page: '页面与版式',
  header_footer: '页眉与页脚',
  structure: '文档结构',
  cover: '封面要素',
  abstract: '中英文摘要',
  toc: '目录规范',
  typography: '字体与排版',
  heading: '标题层级',
  figure_table: '图表题注',
  reference: '参考文献',
  word_count: '字数规范',
  declaration: '独创性声明',
};

const SECTION_LABEL: Record<string, string> = {
  cover: '封面',
  declaration: '独创性声明',
  defense_signature: '答辩签名表',
  abstract_cn: '中文摘要',
  abstract_en: '英文摘要',
  toc: '目录',
  introduction: '绪论',
  body: '正文',
  conclusion: '结论',
  appendix: '附录',
  references: '参考文献',
  achievements: '攻读成果',
  acknowledgements: '致谢',
  resume: '个人简历',
  unknown: '全局 / 未归类',
};

const PALETTE = [
  'var(--status-danger)',
  'var(--status-warn)',
  'var(--accent-primary)',
  'var(--track-auto)',
  'var(--track-manual)',
  'var(--status-ok)',
  'var(--accent-text)',
  'var(--text-secondary)',
  'var(--text-muted)',
  'var(--border-strong)',
];

interface SliceDatum {
  key: string;
  label: string;
  value: number;
  color: string;
}

function DonutChart({
  slices,
  centerValue,
  centerLabel,
  selectedKey,
  onSelect,
  emptyLabel = '暂无违规',
}: {
  slices: SliceDatum[];
  centerValue: string;
  centerLabel: string;
  selectedKey?: string | null;
  onSelect?: (key: string | null) => void;
  emptyLabel?: string;
}) {
  const total = slices.reduce((sum, s) => sum + s.value, 0);
  const radius = 56;
  const strokeWidth = 22;
  const circumference = 2 * Math.PI * radius;

  let offset = 0;
  const arcs = slices
    .filter((s) => s.value > 0)
    .map((slice) => {
      const fraction = total > 0 ? slice.value / total : 0;
      const dash = fraction * circumference;
      const currentOffset = offset;
      offset += dash;
      return { ...slice, fraction, dash, offset: currentOffset };
    });

  return (
    <div className="donut-layout">
      <div className="donut-svg-wrap">
        <svg viewBox="0 0 160 160" className="donut-svg" role="img" aria-label={`${centerLabel} ${centerValue}`}>
          <circle
            cx="80"
            cy="80"
            r={radius}
            fill="none"
            stroke={total === 0 ? 'var(--status-ok)' : 'var(--border-hairline)'}
            strokeWidth={strokeWidth}
            opacity={total === 0 ? 0.2 : 1}
          />
          {arcs.map((arc) => {
            const isSelected = selectedKey === arc.key;
            const dimmed = Boolean(selectedKey && !isSelected);
            return (
              <circle
                key={arc.key}
                cx="80"
                cy="80"
                r={radius}
                fill="none"
                stroke={arc.color}
                strokeWidth={isSelected ? strokeWidth + 3 : strokeWidth}
                strokeDasharray={`${Math.max(arc.dash - 1.2, 0.8)} ${circumference}`}
                strokeDashoffset={-arc.offset}
                transform="rotate(-90 80 80)"
                opacity={dimmed ? 0.35 : 1}
                className={onSelect ? 'donut-arc-interactive' : undefined}
                onClick={onSelect ? () => onSelect(isSelected ? null : arc.key) : undefined}
              >
                <title>
                  {arc.label}: {arc.value} ({Math.round(arc.fraction * 100)}%)
                </title>
              </circle>
            );
          })}
          <text x="80" y="76" textAnchor="middle" className="donut-center-val mono">
            {total === 0 ? '0' : centerValue}
          </text>
          <text x="80" y="95" textAnchor="middle" className="donut-center-sub">
            {total === 0 ? emptyLabel : centerLabel}
          </text>
        </svg>
      </div>

      <ul className="donut-legend">
        {arcs.length === 0 ? (
          <li className="donut-legend-empty">{emptyLabel}</li>
        ) : (
          arcs.map((arc) => {
            const isSelected = selectedKey === arc.key;
            const pct = Math.round(arc.fraction * 100);
            const content = (
              <>
                <span className="donut-swatch" style={{ background: arc.color }} aria-hidden="true" />
                <span className="donut-legend-name">{arc.label}</span>
                <span className="donut-legend-stat mono">
                  {arc.value} <small>({pct}%)</small>
                </span>
              </>
            );
            return (
              <li key={arc.key}>
                {onSelect ? (
                  <button
                    type="button"
                    className="donut-legend-btn"
                    aria-pressed={isSelected}
                    onClick={() => onSelect(isSelected ? null : arc.key)}
                  >
                    {content}
                  </button>
                ) : (
                  <div className="donut-legend-row">{content}</div>
                )}
              </li>
            );
          })
        )}
      </ul>
    </div>
  );
}

interface ReportAnalyticsPanelProps {
  workspace: WorkspaceSummary;
  snapshot: SpecSnapshot | null;
  versionDetail: VersionDetail;
  issues: WorkspaceIssue[];
  onOpenAnnotatedPreview: () => void;
  onSelectViolation: (violationId: string) => void;
  onSelectVersion: (versionId: string) => void;
}

export function ReportAnalyticsPanel({
  workspace,
  snapshot,
  versionDetail,
  issues,
  onOpenAnnotatedPreview,
  onSelectViolation,
  onSelectVersion,
}: ReportAnalyticsPanelProps) {
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null);
  const [distView, setDistView] = useState<'pages' | 'sections' | 'rules'>('pages');

  const checklistStorageKey = `paper_manual_checklist:${workspace.id}:${versionDetail.id}`;
  const [checkedItems, setCheckedItems] = useState<Record<number, boolean>>({});

  useEffect(() => {
    setSelectedCategory(null);
    try {
      const saved = localStorage.getItem(checklistStorageKey);
      setCheckedItems(saved ? (JSON.parse(saved) as Record<number, boolean>) : {});
    } catch {
      setCheckedItems({});
    }
  }, [checklistStorageKey]);

  function toggleChecklistItem(idx: number) {
    setCheckedItems((prev) => {
      const next = { ...prev, [idx]: !prev[idx] };
      try {
        localStorage.setItem(checklistStorageKey, JSON.stringify(next));
      } catch {
        // ignore storage quota errors
      }
      return next;
    });
  }

  const violations = versionDetail.violations ?? [];
  const totalPages = versionDetail.render_summary?.page_count ?? versionDetail.ir_summary?.page_count ?? 0;

  // 1. Category distribution (Pie/Donut 1)
  const categorySlices = useMemo<SliceDatum[]>(() => {
    const counts = new Map<string, number>();
    for (const v of violations) {
      const key = v.category || 'other';
      counts.set(key, (counts.get(key) ?? 0) + 1);
    }
    return [...counts.entries()]
      .sort((a, b) => b[1] - a[1])
      .map(([key, value], idx) => ({
        key,
        label: CATEGORY_LABEL[key] ?? key,
        value,
        color: PALETTE[idx % PALETTE.length],
      }));
  }, [violations]);

  // 2. Rule health breakdown (Pie/Donut 2)
  const ruleHealth = useMemo(() => {
    const ext = versionDetail.file_ext;
    const allRules = snapshot?.rules_payload ?? [];
    const applicable = allRules.filter(
      (r) => r.enabled && (r.applies_to === 'both' || r.applies_to === ext),
    );
    const skippedCount = Math.max(0, allRules.length - applicable.length);

    const worstByCode = new Map<string, 'error' | 'warning'>();
    for (const v of violations) {
      const cur = worstByCode.get(v.rule_code);
      if (v.severity === 'error' || !cur) {
        worstByCode.set(v.rule_code, v.severity);
      }
    }

    let errorRules = 0;
    let warnRules = 0;
    let passedRules = 0;
    if (applicable.length > 0) {
      for (const r of applicable) {
        const st = worstByCode.get(r.rule_code);
        if (st === 'error') errorRules += 1;
        else if (st === 'warning') warnRules += 1;
        else passedRules += 1;
      }
    } else {
      for (const st of worstByCode.values()) {
        if (st === 'error') errorRules += 1;
        else warnRules += 1;
      }
    }

    const totalApplicable = applicable.length || errorRules + warnRules;
    const passRate = totalApplicable > 0 ? Math.round((passedRules / totalApplicable) * 100) : 100;

    const slices: SliceDatum[] = [
      { key: 'passed', label: '规则通过', value: passedRules, color: 'var(--status-ok)' },
      { key: 'warn', label: '仅存在警告', value: warnRules, color: 'var(--status-warn)' },
      { key: 'error', label: '存在格式错误', value: errorRules, color: 'var(--status-danger)' },
      { key: 'skipped', label: '未适用 / 停用', value: skippedCount, color: 'var(--text-muted)' },
    ];
    return { slices, passedRules, totalApplicable, passRate };
  }, [snapshot?.rules_payload, versionDetail.file_ext, violations]);

  // 3. Affected pages & Page-bucket histogram
  const { affectedPageCount, pageBuckets } = useMemo(() => {
    const pagesSet = new Set<number>();
    const perPage = new Map<number, { error: number; warning: number }>();
    let maxSeenPage = totalPages;

    for (const v of violations) {
      const p = v.location?.page;
      if (typeof p === 'number' && p >= 1) {
        pagesSet.add(p);
        if (p > maxSeenPage) maxSeenPage = p;
        const cur = perPage.get(p) ?? { error: 0, warning: 0 };
        if (v.severity === 'error') cur.error += 1;
        else cur.warning += 1;
        perPage.set(p, cur);
      }
    }

    if (maxSeenPage <= 0 || pagesSet.size === 0) {
      return { affectedPageCount: 0, pageBuckets: [] as { label: string; error: number; warning: number; total: number }[] };
    }

    const bucketCount = maxSeenPage <= 10 ? maxSeenPage : 10;
    const step = Math.ceil(maxSeenPage / bucketCount);
    const buckets: { label: string; error: number; warning: number; total: number }[] = [];
    for (let start = 1; start <= maxSeenPage; start += step) {
      const end = Math.min(maxSeenPage, start + step - 1);
      let error = 0;
      let warning = 0;
      for (let p = start; p <= end; p += 1) {
        const hit = perPage.get(p);
        if (hit) {
          error += hit.error;
          warning += hit.warning;
        }
      }
      buckets.push({
        label: start === end ? `P${start}` : `P${start}-${end}`,
        error,
        warning,
        total: error + warning,
      });
    }
    return { affectedPageCount: pagesSet.size, pageBuckets: buckets };
  }, [violations, totalPages]);

  // 4. Section breakdown
  const sectionBars = useMemo(() => {
    const map = new Map<string, { label: string; error: number; warning: number; total: number }>();
    for (const v of violations) {
      const key = v.location?.section || 'unknown';
      const cur = map.get(key) ?? {
        label: SECTION_LABEL[key] ?? key,
        error: 0,
        warning: 0,
        total: 0,
      };
      if (v.severity === 'error') cur.error += 1;
      else cur.warning += 1;
      cur.total += 1;
      map.set(key, cur);
    }
    return [...map.values()].sort((a, b) => b.total - a.total).slice(0, 10);
  }, [violations]);

  // 5. Top rules breakdown + diagnostic rows
  const ruleGroups = useMemo(() => {
    const map = new Map<
      string,
      {
        rule_code: string;
        rule_name: string;
        category: string;
        error: number;
        warning: number;
        total: number;
        pages: Set<number>;
        firstViolationId: string;
        sampleMessage: string;
        sampleExpected: string;
      }
    >();
    for (const v of violations) {
      const cur = map.get(v.rule_code) ?? {
        rule_code: v.rule_code,
        rule_name: v.rule_name || v.rule_code,
        category: v.category || 'other',
        error: 0,
        warning: 0,
        total: 0,
        pages: new Set<number>(),
        firstViolationId: v.id,
        sampleMessage: v.message,
        sampleExpected: v.expected,
      };
      if (v.severity === 'error') cur.error += 1;
      else cur.warning += 1;
      cur.total += 1;
      if (typeof v.location?.page === 'number') cur.pages.add(v.location.page);
      map.set(v.rule_code, cur);
    }
    return [...map.values()]
      .map((item) => ({
        ...item,
        pagesList: [...item.pages].sort((a, b) => a - b),
      }))
      .sort((a, b) => (b.error > 0 ? 1 : 0) - (a.error > 0 ? 1 : 0) || b.total - a.total);
  }, [violations]);

  const filteredRuleGroups = useMemo(
    () => (selectedCategory ? ruleGroups.filter((r) => r.category === selectedCategory) : ruleGroups),
    [ruleGroups, selectedCategory],
  );

  // 6. Collaboration annotation counts (for this version)
  const collabStats = useMemo(() => {
    let mentorNotes = 0;
    let studentQuestions = 0;
    let comments = 0;
    for (const item of issues) {
      const anchoredHere = item.anchor?.version_id === versionDetail.id;
      const eventsHere = item.events.filter((e) => e.version_id === versionDetail.id);
      if (item.source === 'manual') {
        if (!anchoredHere && eventsHere.length === 0) continue;
        const isStudent = item.anchor?.authored_by_role === 'student' || item.events[0]?.role === 'student';
        if (isStudent) studentQuestions += 1;
        else mentorNotes += 1;
      }
      comments += item.events.filter(
        (e) =>
          (e.action === 'comment' || e.action === 'request_review') &&
          e.message.trim().length > 0 &&
          (anchoredHere || e.version_id === versionDetail.id),
      ).length;
    }
    return { mentorNotes, studentQuestions, comments };
  }, [issues, versionDetail.id]);

  // 7. Multi-version trend
  const completedVersions = useMemo(
    () => workspace.versions.filter((v) => v.analysis_status === 'completed'),
    [workspace.versions],
  );
  const currentTrendIdx = completedVersions.findIndex((v) => v.id === versionDetail.id);
  const previousCompleted = currentTrendIdx > 0 ? completedVersions[currentTrendIdx - 1] : null;
  const errorDelta = previousCompleted ? versionDetail.error_count - previousCompleted.error_count : null;
  const scoreDelta =
    previousCompleted && versionDetail.score !== null && previousCompleted.score !== null
      ? Math.round((versionDetail.score - previousCompleted.score) * 10) / 10
      : null;

  const manualChecklist = snapshot?.manual_checklist ?? [];
  const checkedCount = manualChecklist.filter((_, idx) => checkedItems[idx]).length;

  const maxBucketTotal = Math.max(1, ...pageBuckets.map((b) => b.total));
  const maxSectionTotal = Math.max(1, ...sectionBars.map((b) => b.total));
  const topRules = ruleGroups.slice(0, 8);
  const maxRuleTotal = Math.max(1, ...topRules.map((r) => r.total));

  return (
    <section className="report-analytics" aria-label="论文格式检测数据分析报告">
      {/* Row 0: Core KPI Strip */}
      <div className="report-kpi-grid">
        <div className="report-kpi-card">
          <span className="report-kpi-label">合规综合评分</span>
          <div className="report-kpi-val-row">
            <strong className="report-kpi-value mono">
              {versionDetail.score !== null ? versionDetail.score.toFixed(1) : '—'}
            </strong>
            <span className="report-kpi-unit">/ 100</span>
          </div>
          <span
            className="report-kpi-foot"
            data-tone={versionDetail.verdict === 'pass' ? 'ok' : 'warn'}
          >
            {versionDetail.verdict === 'pass' ? '自动检测已通过' : '存在待修订格式项'}
            {scoreDelta !== null && scoreDelta !== 0
              ? ` · 较 v${previousCompleted?.version_no} ${scoreDelta > 0 ? `+${scoreDelta}` : scoreDelta}`
              : ''}
          </span>
        </div>

        <div className="report-kpi-card">
          <span className="report-kpi-label">规范规则通过率</span>
          <div className="report-kpi-val-row">
            <strong className="report-kpi-value mono">{ruleHealth.passRate}%</strong>
          </div>
          <span className="report-kpi-foot mono">
            {ruleHealth.passedRules} / {ruleHealth.totalApplicable} 条适用规则通过
          </span>
        </div>

        <div className="report-kpi-card">
          <span className="report-kpi-label">检出格式问题</span>
          <div className="report-kpi-val-row">
            <strong className="report-kpi-value mono" data-tone={versionDetail.error_count > 0 ? 'danger' : 'ok'}>
              {versionDetail.error_count}
            </strong>
            <span className="report-kpi-unit">错误</span>
            <strong className="report-kpi-subval mono">{versionDetail.warning_count}</strong>
            <span className="report-kpi-unit">警告</span>
          </div>
          <span className="report-kpi-foot mono">
            {totalPages > 0
              ? `涉及 ${affectedPageCount} / ${totalPages} 页`
              : `覆盖 ${ruleGroups.length} 类规范规则`}
            {errorDelta !== null && errorDelta !== 0
              ? ` · 较 v${previousCompleted?.version_no} ${errorDelta > 0 ? `+${errorDelta}` : errorDelta}`
              : ''}
          </span>
        </div>

        <div className="report-kpi-card">
          <span className="report-kpi-label">批注与师生问答</span>
          <div className="report-kpi-val-row">
            <strong className="report-kpi-value mono">
              {collabStats.mentorNotes + collabStats.studentQuestions}
            </strong>
            <span className="report-kpi-unit">条人工批注</span>
          </div>
          <div className="report-kpi-foot-row">
            <span className="report-kpi-foot">
              导师 {collabStats.mentorNotes} · 提问 {collabStats.studentQuestions} · 讨论 {collabStats.comments}
            </span>
            <button type="button" className="report-inline-link" onClick={onOpenAnnotatedPreview}>
              <span>看批注版</span>
              <ArrowUpRight size={12} aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>

      {/* Row 1: Two Donut Charts */}
      <div className="report-chart-grid">
        <article className="report-card">
          <div className="report-card-head">
            <h2 className="report-card-title">
              <PieChart size={15} strokeWidth={1.7} aria-hidden="true" />
              <span>违规类别占比</span>
            </h2>
            {selectedCategory ? (
              <button
                type="button"
                className="report-inline-link"
                onClick={() => setSelectedCategory(null)}
              >
                清除筛选
              </button>
            ) : (
              <span className="report-card-hint">点击分类筛选下方诊断</span>
            )}
          </div>
          <DonutChart
            slices={categorySlices}
            centerValue={String(
              selectedCategory
                ? categorySlices.find((s) => s.key === selectedCategory)?.value ?? 0
                : violations.length,
            )}
            centerLabel={
              selectedCategory
                ? CATEGORY_LABEL[selectedCategory] ?? selectedCategory
                : '总问题条数'
            }
            selectedKey={selectedCategory}
            onSelect={setSelectedCategory}
            emptyLabel="格式全通过"
          />
        </article>

        <article className="report-card">
          <div className="report-card-head">
            <h2 className="report-card-title">
              <CheckCircle2 size={15} strokeWidth={1.7} aria-hidden="true" />
              <span>规范规则健康度</span>
            </h2>
            <span className="report-card-hint mono">共 {snapshot?.rule_count ?? ruleHealth.totalApplicable} 条规则</span>
          </div>
          <DonutChart
            slices={ruleHealth.slices}
            centerValue={`${ruleHealth.passRate}%`}
            centerLabel="规则通过率"
            emptyLabel="暂无规则"
          />
        </article>
      </div>

      {/* Row 2: Distribution Histogram (Pages / Sections / Top Rules) */}
      <article className="report-card">
        <div className="report-card-head">
          <h2 className="report-card-title">
            <BarChart3 size={15} strokeWidth={1.7} aria-hidden="true" />
            <span>问题分布与高频热点</span>
          </h2>
          <div className="annotated-mode-group" role="group" aria-label="问题分布维度切换">
            <button
              type="button"
              className="annotated-mode-btn"
              aria-pressed={distView === 'pages'}
              onClick={() => setDistView('pages')}
            >
              按页码热点
            </button>
            <button
              type="button"
              className="annotated-mode-btn"
              aria-pressed={distView === 'sections'}
              onClick={() => setDistView('sections')}
            >
              按论文章节
            </button>
            <button
              type="button"
              className="annotated-mode-btn"
              aria-pressed={distView === 'rules'}
              onClick={() => setDistView('rules')}
            >
              高频规则 Top 8
            </button>
          </div>
        </div>

        {violations.length === 0 ? (
          <div className="report-empty-inline">
            <CheckCircle2 size={16} aria-hidden="true" />
            <span>当前版本自动检测未发现格式违规，可前往「批注版预览」查看或导出批注版。</span>
          </div>
        ) : distView === 'pages' ? (
          pageBuckets.length === 0 ? (
            <div className="report-empty-inline">
              当前文档未包含逐页坐标（如流式 DOCX），请切换「按论文章节」或「高频规则」查看分布。
            </div>
          ) : (
            <div className="histogram-wrap">
              <div className="histogram-bars" role="img" aria-label="按页码区间统计的格式问题柱状图">
                {pageBuckets.map((bucket) => {
                  const errPct = (bucket.error / maxBucketTotal) * 100;
                  const warnPct = (bucket.warning / maxBucketTotal) * 100;
                  return (
                    <div key={bucket.label} className="histogram-col">
                      <span className="histogram-val mono">{bucket.total > 0 ? bucket.total : ''}</span>
                      <div className="histogram-track" title={`${bucket.label}：错误 ${bucket.error}，警告 ${bucket.warning}`}>
                        {bucket.warning > 0 && (
                          <div className="histogram-seg-warn" style={{ height: `${Math.max(warnPct, 4)}%` }} />
                        )}
                        {bucket.error > 0 && (
                          <div className="histogram-seg-err" style={{ height: `${Math.max(errPct, 4)}%` }} />
                        )}
                      </div>
                      <span className="histogram-label mono">{bucket.label}</span>
                    </div>
                  );
                })}
              </div>
              <div className="histogram-legend">
                <span><i className="hist-dot-err" /> 格式错误</span>
                <span><i className="hist-dot-warn" /> 格式警告</span>
              </div>
            </div>
          )
        ) : distView === 'sections' ? (
          <div className="hbar-list">
            {sectionBars.map((row) => (
              <div key={row.label} className="hbar-row">
                <span className="hbar-name">{row.label}</span>
                <div className="hbar-track" title={`${row.label}：错误 ${row.error}，警告 ${row.warning}`}>
                  {row.error > 0 && (
                    <div className="hbar-err" style={{ width: `${(row.error / maxSectionTotal) * 100}%` }} />
                  )}
                  {row.warning > 0 && (
                    <div className="hbar-warn" style={{ width: `${(row.warning / maxSectionTotal) * 100}%` }} />
                  )}
                </div>
                <span className="hbar-stat mono">
                  {row.error > 0 ? `${row.error} 错` : ''}
                  {row.error > 0 && row.warning > 0 ? ' · ' : ''}
                  {row.warning > 0 ? `${row.warning} 警` : ''}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <div className="hbar-list">
            {topRules.map((row) => (
              <button
                key={row.rule_code}
                type="button"
                className="hbar-row hbar-row-btn"
                onClick={() => onSelectViolation(row.firstViolationId)}
              >
                <span className="hbar-name">{row.rule_name}</span>
                <div className="hbar-track">
                  {row.error > 0 && (
                    <div className="hbar-err" style={{ width: `${(row.error / maxRuleTotal) * 100}%` }} />
                  )}
                  {row.warning > 0 && (
                    <div className="hbar-warn" style={{ width: `${(row.warning / maxRuleTotal) * 100}%` }} />
                  )}
                </div>
                <span className="hbar-stat mono">{row.total} 处</span>
              </button>
            ))}
          </div>
        )}
      </article>

      {/* Row 3: Multi-version Trend (shown when >= 2 completed versions) */}
      {completedVersions.length >= 2 && (
        <article className="report-card">
          <div className="report-card-head">
            <h2 className="report-card-title">
              {errorDelta !== null && errorDelta <= 0 ? (
                <TrendingDown size={15} strokeWidth={1.7} aria-hidden="true" />
              ) : (
                <TrendingUp size={15} strokeWidth={1.7} aria-hidden="true" />
              )}
              <span>多版本修改收敛趋势（共 {completedVersions.length} 版）</span>
            </h2>
            <span className="report-card-hint">点击版本列可快速切换查看</span>
          </div>
          <div className="trend-grid">
            {(() => {
              const maxIssues = Math.max(
                1,
                ...completedVersions.map((v) => v.error_count + v.warning_count),
              );
              return completedVersions.map((v) => {
                const active = v.id === versionDetail.id;
                const errH = (v.error_count / maxIssues) * 100;
                const warnH = (v.warning_count / maxIssues) * 100;
                return (
                  <button
                    key={v.id}
                    type="button"
                    className="trend-col"
                    data-active={active ? 'true' : undefined}
                    onClick={() => onSelectVersion(v.id)}
                  >
                    <span className="trend-score mono">
                      {v.score !== null ? `${v.score.toFixed(0)}分` : '—'}
                    </span>
                    <div className="trend-track">
                      {v.warning_count > 0 && (
                        <div className="histogram-seg-warn" style={{ height: `${Math.max(warnH, 5)}%` }} />
                      )}
                      {v.error_count > 0 && (
                        <div className="histogram-seg-err" style={{ height: `${Math.max(errH, 5)}%` }} />
                      )}
                    </div>
                    <span className="trend-ver mono">v{v.version_no}</span>
                    <span className="trend-counts mono">
                      {v.error_count}错 / {v.warning_count}警
                    </span>
                  </button>
                );
              });
            })()}
          </div>
        </article>
      )}

      {/* Row 4: Actionable Rule Diagnostics */}
      {ruleGroups.length > 0 && (
        <article className="report-card">
          <div className="report-card-head">
            <h2 className="report-card-title">
              <MessageSquareText size={15} strokeWidth={1.7} aria-hidden="true" />
              <span>
                问题诊断清单
                {selectedCategory ? ` · ${CATEGORY_LABEL[selectedCategory] ?? selectedCategory}` : ''}（
                {filteredRuleGroups.length} 项规则）
              </span>
            </h2>
            <button type="button" className="btn-subtle" onClick={onOpenAnnotatedPreview}>
              <span>在批注版 PDF 中对照修改</span>
              <ArrowUpRight size={13} aria-hidden="true" />
            </button>
          </div>
          <div className="diag-list">
            {filteredRuleGroups.map((item) => (
              <div key={item.rule_code} className="diag-row">
                <div className="diag-main">
                  <div className="diag-head">
                    <span
                      className="status-dot"
                      data-tone={item.error > 0 ? 'danger' : 'warn'}
                    />
                    <strong className="diag-title">{item.rule_name}</strong>
                    <span className="diag-cat">{CATEGORY_LABEL[item.category] ?? item.category}</span>
                    <span className="diag-count mono">
                      {item.error > 0 ? `${item.error} 错误` : ''}
                      {item.error > 0 && item.warning > 0 ? ' · ' : ''}
                      {item.warning > 0 ? `${item.warning} 警告` : ''}
                    </span>
                  </div>
                  <p className="diag-msg">{item.sampleMessage}</p>
                  <div className="diag-meta mono">
                    <span>期望：{item.sampleExpected}</span>
                    {item.pagesList.length > 0 && (
                      <span>
                        · 涉及页码：P{item.pagesList.slice(0, 8).join(', P')}
                        {item.pagesList.length > 8 ? ` 等 ${item.pagesList.length} 页` : ''}
                      </span>
                    )}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn-subtle"
                  onClick={() => onSelectViolation(item.firstViolationId)}
                >
                  定位明细
                </button>
              </div>
            ))}
          </div>
        </article>
      )}

      {/* Row 5: Manual Self-Check Checklist */}
      {manualChecklist.length > 0 && (
        <article className="report-card">
          <div className="report-card-head">
            <h2 className="report-card-title">
              <ClipboardCheck size={15} strokeWidth={1.7} aria-hidden="true" />
              <span>人工自查核对清单（机器无法自动判定的印制/签字项）</span>
            </h2>
            <span className="report-card-hint mono">
              已核对 {checkedCount} / {manualChecklist.length}
            </span>
          </div>
          <ul className="manual-check-list">
            {manualChecklist.map((text, idx) => (
              <li key={idx}>
                <label className="manual-check-item">
                  <input
                    type="checkbox"
                    checked={Boolean(checkedItems[idx])}
                    onChange={() => toggleChecklistItem(idx)}
                  />
                  <span data-checked={checkedItems[idx] ? 'true' : undefined}>{text}</span>
                </label>
              </li>
            ))}
          </ul>
        </article>
      )}
    </section>
  );
}
