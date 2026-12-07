const ICONS = {
  brand: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5v-15A2.5 2.5 0 0 1 6.5 2H20v20H6.5a2.5 2.5 0 0 1 0-5H20"/></svg>`,
  panelLeft: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="18" x="3" y="3" rx="2"/><path d="M9 3v18"/></svg>`,
  panelRight: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="18" x="3" y="3" rx="2"/><path d="M15 3v18"/></svg>`,
  home: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"/><path d="M3 10a2 2 0 0 1 .709-1.528l7-5.999a2 2 0 0 1 2.582 0l7 5.999A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>`,
  bookOpen: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7z"/></svg>`,
  checkCircle: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="m9 12 2 2 4-4"/></svg>`,
  fileText: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z"/><path d="M14 2v4a2 2 0 0 0 2 2h4"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/></svg>`,
  history: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/></svg>`,
  hash: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><line x1="4" x2="20" y1="9" y2="9"/><line x1="4" x2="20" y1="15" y2="15"/><line x1="10" x2="8" y1="3" y2="21"/><line x1="16" x2="14" y1="3" y2="21"/></svg>`,
  scan: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/><path d="M7 12h10"/></svg>`,
  messageSquare: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>`,
  graduationCap: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M21.42 10.922a1 1 0 0 0-.019-1.838L12.83 5.18a2 2 0 0 0-1.66 0L2.6 9.08a1 1 0 0 0 0 1.832l8.57 3.908a2 2 0 0 0 1.66 0z"/><path d="M22 10v6"/><path d="M6 12.5V16a6 3 0 0 0 12 0v-3.5"/></svg>`,
  shieldCheck: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/></svg>`,
  download: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="7 10 12 15 17 10"/><line x1="12" x2="12" y1="15" y2="3"/></svg>`,
  upload: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" x2="12" y1="3" y2="15"/></svg>`,
  chevronDown: `<svg viewBox="0 0 24 24" width="12" height="12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m6 9 6 6 6-6"/></svg>`,
  user: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M19 21v-2a4 4 0 0 0-4-4H9a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>`,
  calendar: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M8 2v4"/><path d="M16 2v4"/><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M3 10h18"/></svg>`,
  lock: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><rect width="18" height="11" x="3" y="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>`,
  layers: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83Z"/><path d="m22 17.65-9.17 4.16a2 2 0 0 1-1.66 0L2 17.65"/><path d="m22 12.65-9.17 4.16a2 2 0 0 1-1.66 0L2 12.65"/></svg>`,
  send: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/></svg>`,
  eyeOff: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M10.733 5.076a10.744 10.744 0 0 1 11.205 6.575 1 1 0 0 1 0 .696 10.747 10.747 0 0 1-1.444 2.49"/><path d="M14.084 14.158a3 3 0 0 1-4.242-4.242"/><path d="M17.479 17.499a10.75 10.75 0 0 1-15.417-5.151 1 1 0 0 1 0-.696 10.75 10.75 0 0 1 4.446-5.143"/><path d="m2 2 20 20"/></svg>`,
  eye: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M2.062 12.348a1 1 0 0 1 0-.696 10.75 10.75 0 0 1 19.876 0 1 1 0 0 1 0 .696 10.75 10.75 0 0 1-19.876 0"/><circle cx="12" cy="12" r="3"/></svg>`,
  alertTriangle: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z"/><path d="M12 9v4"/><path d="M12 17h.01"/></svg>`,
  check: `<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M20 6 9 17l-5-5"/></svg>`,
  close: `<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6 6 18"/><path d="m6 6 12 12"/></svg>`,
  menu: `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><line x1="4" x2="20" y1="7" y2="7"/><line x1="4" x2="20" y1="12" y2="12"/><line x1="4" x2="20" y1="17" y2="17"/></svg>`,
  sendCheck: `<svg viewBox="0 0 24 24" width="13" height="13" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"/><path d="m9 11 3 3L22 4"/></svg>`,
};

const state = {
  sidebarCollapsed: false,
  inspectorCollapsed: window.matchMedia("(max-width: 760px)").matches,
  activeVersion: "v3",
  formalSubmitted: null, // null or { seq: 1, version: "v3", at: "2026-12-06 07:12", openCount: 5 }
  parseErrorNotice: null, // simulated non-destructive parse failure banner
  filterTrack: "all", // "all" | "auto" | "manual"
  hideResolved: false,
  selectedIssueId: "ISS-104",
  versions: [
    { id: "v3", file: "林嘉禾_医学影像分割_v3.docx", at: "12-05 19:30", pages: 68, parseStatus: "ok", autoOpen: 3, spec: "v1.1" },
    { id: "v2", file: "林嘉禾_医学影像分割_v2.docx", at: "12-03 22:14", pages: 66, parseStatus: "ok", autoOpen: 5, spec: "v1.1" },
    { id: "v1", file: "林嘉禾_医学影像分割_v1.docx", at: "11-29 16:40", pages: 61, parseStatus: "ok", autoOpen: 9, spec: "v1.0" },
  ],
  issues: [
    {
      id: "ISS-104",
      track: "manual",
      status: "pending_mentor",
      statusLabel: "待导师复核",
      title: "第 4.3 节基线对比缺少统计显著性检验（p 值）",
      page: "p.46",
      sectionId: "sec-4",
      sectionLabel: "4.3 与主流模型对比",
      version: "v3",
      guidance: "补充 5 折交叉验证均值±标准差及配对 Wilcoxon 检验 p 值，支撑 0.5% 提升的统计学依据。",
      comments: [
        { author: "陈明远", role: "导师", at: "12-04 16:30", text: "目前仅给出单次均值，审稿人通常会追问方差与显著性检验，请补充 5 折交叉验证与 p 值。" },
        { author: "林嘉禾", role: "学生", at: "12-05 19:45", text: "已在 v3 第 46 页表 4-3 补充了 5 折均值±标准差及 p = 0.018，请老师复核。" },
      ],
    },
    {
      id: "ISS-102",
      track: "auto",
      status: "open",
      statusLabel: "待修",
      ruleCode: "FIG-CAPTION-02",
      clusterText: "2 处聚合",
      title: "图 3-2 与表 4-1 题注位置及字号不符合规范",
      page: "p.24, p.39",
      sectionId: "sec-3",
      sectionLabel: "3.2 跨尺度跳跃连接",
      version: "v3",
      guidance: "图题须位于图下方、采用黑体五号居中；当前检测到图 3-2 使用宋体小四且段前距超标（14pt > 6pt）。",
      comments: [],
    },
    {
      id: "ISS-103",
      track: "auto",
      status: "open",
      statusLabel: "待修",
      ruleCode: "PARA-LEADING-01",
      clusterText: "4 处聚合",
      title: "第 4.2 节连续 4 段正文行距偏离 1.5 倍基准",
      page: "p.41–44",
      sectionId: "sec-4",
      sectionLabel: "4.2 消融实验设置",
      version: "v3",
      guidance: "正文段落要求固定值 20pt 或 1.5 倍行距；检测到 4 段为单倍行距，建议直接应用模板「正文」样式批量刷齐。",
      comments: [],
    },
    {
      id: "ISS-106",
      track: "auto",
      status: "needs_confirm",
      statusLabel: "待确认",
      ruleCode: "REF-FORMAT-04",
      clusterText: "2 处聚合",
      title: "参考文献第 [14]、[21] 条缺失出版年份或页码起止",
      page: "p.65–66",
      sectionId: "sec-5",
      sectionLabel: "参考文献",
      version: "v3",
      guidance: "v3 段落编号发生偏移，规则引擎对单点条目的跨版本对齐存在不确定性，请核对是否已按 GB/T 7714 补全。",
      comments: [],
    },
    {
      id: "ISS-105",
      track: "manual",
      status: "open",
      statusLabel: "待处理",
      title: "第 2 章文献综述建议补充近两年 3D Mamba 分割架构对比",
      page: "p.12–14",
      sectionId: "sec-2",
      sectionLabel: "2.2 医学影像分割骨干演进",
      version: "v3",
      guidance: "当前综述截止于 2023 年 Swin-UNETR，建议增加 U-Mamba、SegMamba 等状态空间模型对比分析。",
      comments: [
        { author: "陈明远", role: "导师", at: "12-04 16:42", text: "2.2 节只对比了 CNN 与 Transformer，建议补 1 段近两年 3D 状态空间模型（Mamba）在长程建模上的进展。" },
      ],
    },
    {
      id: "ISS-101",
      track: "auto",
      status: "resolved",
      statusLabel: "v3 已自动关闭",
      ruleCode: "FONT-BODY-01",
      clusterText: "已验证归零",
      title: "第 1 章绪论正文字号不统一（混用 10.5pt 与 12pt）",
      page: "p.3–6",
      sectionId: "sec-1",
      sectionLabel: "1.1 研究背景与意义",
      version: "v3",
      guidance: "已在 v3 复检中确认全部绪论段落统一为宋体小四（12pt），系统自动关闭本项。",
      comments: [],
    },
  ],
};

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function showToast(message) {
  const region = document.getElementById("toast-region");
  const el = document.createElement("div");
  el.className = "toast";
  el.innerHTML = `${ICONS.check}<span>${escapeHtml(message)}</span>`;
  region.appendChild(el);
  window.setTimeout(() => el.remove(), 2600);
}

function getStats() {
  const autoOpen = state.issues.filter((i) => i.track === "auto" && i.status !== "resolved").length;
  const autoConfirm = state.issues.filter((i) => i.track === "auto" && i.status === "needs_confirm").length;
  const manualOpen = state.issues.filter((i) => i.track === "manual" && i.status !== "resolved").length;
  const totalOpen = autoOpen + manualOpen;
  return { autoOpen, autoConfirm, manualOpen, totalOpen };
}

function renderSidebarTree() {
  const stats = getStats();
  const outline = [
    { sec: "sec-1", title: "1. 绪论", page: "p.3–6", tone: "ok", issueId: "ISS-101" },
    { sec: "sec-2", title: "2. 文献综述", page: "p.12", tone: "manual", issueId: "ISS-105" },
    { sec: "sec-3", title: "3. 多尺度编码器", page: "p.24", tone: "auto", issueId: "ISS-102" },
    { sec: "sec-4", title: "4. 实验结果与对比", page: "p.41–46", tone: "manual", issueId: "ISS-104" },
    { sec: "sec-5", title: "参考文献", page: "p.65", tone: "warn", issueId: "ISS-106" },
  ];

  return `
    <div>
      <div class="nav-group-label"><span>工作空间</span></div>
      <div class="nav-list">
        <button type="button" class="nav-item" data-toast="样张聚焦论文对照视图；完整原型含待办首页">
          ${ICONS.home}
          <span class="nav-item-text">待办事项</span>
          <span class="nav-item-meta tabular">${stats.totalOpen}</span>
        </button>
        <button type="button" class="nav-item" data-open-popover="spec-popover">
          ${ICONS.bookOpen}
          <span class="nav-item-text">任务规范与模板</span>
          <span class="nav-item-meta mono">v1.1</span>
        </button>
        <button type="button" class="nav-item" data-open-dialog="submit">
          ${ICONS.checkCircle}
          <span class="nav-item-text">正式交付与终评</span>
          <span class="nav-item-meta">${state.formalSubmitted ? "已交" : "未交"}</span>
        </button>
      </div>
    </div>

    <div>
      <div class="nav-group-label"><span>论文版本</span></div>
      <div class="nav-list">
        ${state.versions
          .map(
            (v) => `
          <button type="button" class="nav-item" data-select-version="${v.id}" ${state.activeVersion === v.id ? 'aria-current="page"' : ""}>
            ${state.activeVersion === v.id ? ICONS.fileText : ICONS.history}
            <span class="nav-item-text"><span class="mono">${v.id}</span> · ${v.id === state.versions[0].id ? "当前草稿" : v.at.split(" ")[0]}</span>
            <span class="nav-item-meta tabular">${v.pages}p</span>
          </button>
        `
          )
          .join("")}
      </div>
    </div>

    <div>
      <div class="nav-group-label"><span>文档大纲</span></div>
      <div class="nav-list">
        ${outline
          .map(
            (o) => `
          <button type="button" class="nav-item outline-item" data-jump-section="${o.sec}" data-jump-issue="${o.issueId}">
            <span class="outline-dot" data-tone="${o.tone}" aria-hidden="true"></span>
            <span class="nav-item-text">${escapeHtml(o.title)}</span>
            <span class="nav-item-meta mono">${o.page}</span>
          </button>
        `
          )
          .join("")}
      </div>
    </div>
  `;
}

function renderAnchor(issueId, innerHtml) {
  const issue = state.issues.find((i) => i.id === issueId);
  if (!issue) return innerHtml;
  const resolved = issue.status === "resolved";
  const selected = state.selectedIssueId === issueId;
  const pinIcon = resolved ? ICONS.check : issue.track === "auto" ? ICONS.scan : ICONS.messageSquare;
  const pinTitle = `${issue.track === "auto" ? "自动纠错" : "导师批注"} · ${issue.title}`;
  return `
    <div class="doc-anchor"
         id="anchor-${issueId}"
         data-anchor-issue="${issueId}"
         data-track="${issue.track}"
         data-resolved="${resolved}"
         data-selected="${selected}"
         tabindex="0"
         role="button"
         aria-label="${escapeHtml(pinTitle)}">
      ${innerHtml}
      <span class="margin-pin" title="${escapeHtml(pinTitle)}" aria-hidden="true">${pinIcon}</span>
    </div>
  `;
}

function renderDocumentCanvas() {
  const stats = getStats();
  const ver = state.versions.find((v) => v.id === state.activeVersion) || state.versions[0];
  const isV101Resolved = state.issues.find((i) => i.id === "ISS-101")?.status === "resolved";
  const isV102Resolved = state.issues.find((i) => i.id === "ISS-102")?.status === "resolved";
  const isV103Resolved = state.issues.find((i) => i.id === "ISS-103")?.status === "resolved";

  return `
    <article class="doc-page" aria-label="论文正文与批注预览">
      ${
        state.parseErrorNotice
          ? `
        <div class="parse-error-strip" role="alert">
          <div>
            <div class="parse-error-title">${escapeHtml(state.parseErrorNotice.title)}</div>
            <div>${escapeHtml(state.parseErrorNotice.detail)}</div>
          </div>
          <button type="button" class="icon-btn" data-dismiss-error aria-label="关闭提示">${ICONS.close}</button>
        </div>
      `
          : ""
      }

      <header class="doc-header">
        <div class="doc-eyebrow">
          ${ICONS.fileText}
          <span>DOCX 结构化预览</span>
          <span>·</span>
          <span class="mono">${escapeHtml(ver.file)}</span>
          <span>·</span>
          <span class="tabular">${ver.pages} 页</span>
        </div>
        <h1 class="doc-title">基于多尺度特征融合的医学影像分割方法研究</h1>

        <div class="prop-sheet" aria-label="文档属性">
          <div class="prop-row">
            <span class="prop-key">${ICONS.user}<span>指导教师</span></span>
            <span class="prop-val">陈明远 · 软件工程系</span>
          </div>
          <div class="prop-row">
            <span class="prop-key">${ICONS.calendar}<span>正式截止</span></span>
            <span class="prop-val mono">2026-12-20 23:59</span>
          </div>
          <div class="prop-row">
            <span class="prop-key">${ICONS.lock}<span>规范快照</span></span>
            <span class="prop-val"><span class="mono">${ver.spec}</span> · 软工硕士标准（已冻结）</span>
          </div>
          <div class="prop-row">
            <span class="prop-key">${ICONS.layers}<span>批注概况</span></span>
            <span class="prop-val">
              <span class="prop-val-split">
                <span class="inline-kv"><span class="status-dot" data-tone="auto"></span><span class="tabular">自动 ${stats.autoOpen} 待修</span></span>
                <span class="inline-kv"><span class="status-dot" data-tone="manual"></span><span class="tabular">导师 ${stats.manualOpen} 待办</span></span>
              </span>
            </span>
          </div>
        </div>
      </header>

      <section class="doc-section" id="sec-1">
        <div class="section-head">
          <h2 class="doc-h2">第 1 章 绪论</h2>
          <span class="page-tag mono">p.3–6</span>
        </div>
        ${renderAnchor(
          "ISS-101",
          `<p class="doc-p">多模态脑肿瘤磁共振成像（MRI）的精准分割是临床术前规划与放疗靶区勾画的关键前置步骤。<span class="${isV101Resolved ? "hl hl-resolved" : "hl hl-auto"}">由于胶质瘤边缘浸润高度不规则且不同模态间灰度分布差异显著，传统依赖手工特征的阈值与水平集方法难以在多中心数据上保持稳定泛化。</span>本文围绕三维多尺度边界保持与轻量化特征融合开展系统研究。</p>`
        )}
      </section>

      <section class="doc-section" id="sec-2">
        <div class="section-head">
          <h2 class="doc-h2">第 2 章 相关工作与文献综述</h2>
          <span class="page-tag mono">p.12–14</span>
        </div>
        ${renderAnchor(
          "ISS-105",
          `<p class="doc-p">早期基于编码器-解码器的三维卷积架构（如 3D U-Net 与 nnU-Net）在局部纹理提取方面表现稳健，但受限于有限感受野，难以捕获跨切片长程上下文依赖。<span class="hl hl-manual">近年来，TransUNet 与 Swin-UNETR 将自注意力机制引入医学影像分割，通过移位窗口策略在全局建模与显存开销间取得较好折中，构成当前主流三维分割骨干范式。</span></p>`
        )}
      </section>

      <section class="doc-section" id="sec-3">
        <div class="section-head">
          <h2 class="doc-h2">第 3 章 跨尺度特征融合编码器设计</h2>
          <span class="page-tag mono">p.24, p.39</span>
        </div>
        <p class="doc-p">为缓解高层语义特征在下采样过程中导致的微小水肿边界退化，本文设计了双向门控跨尺度跳跃连接模块（BG-CSB），在解码阶段自适应聚合相邻三层分辨率的通道与空间响应。</p>
        ${renderAnchor(
          "ISS-102",
          `
          <figure class="doc-figure">
            <svg viewBox="0 0 620 112" width="100%" height="96" role="img" aria-label="跨尺度跳跃连接结构示意图">
              <rect x="12" y="30" width="108" height="48" rx="6" fill="var(--surface-canvas)" stroke="var(--border-strong)" stroke-width="1.2"/>
              <text x="66" y="51" text-anchor="middle" font-size="11.5" font-weight="600" fill="var(--text-primary)">多模态 MRI 输入</text>
              <text x="66" y="67" text-anchor="middle" font-size="10" fill="var(--text-muted)">4 × 128³ 体素</text>

              <path d="M120 54 H158" stroke="var(--text-muted)" stroke-width="1.2"/>
              <rect x="158" y="24" width="124" height="60" rx="6" fill="var(--surface-canvas)" stroke="var(--border-strong)" stroke-width="1.2"/>
              <text x="220" y="49" text-anchor="middle" font-size="11.5" font-weight="600" fill="var(--text-primary)">分层三维编码器</text>
              <text x="220" y="66" text-anchor="middle" font-size="10" fill="var(--text-muted)">Stage 1–4 下采样</text>

              <path d="M282 54 H322" stroke="var(--text-muted)" stroke-width="1.2"/>
              <rect x="322" y="20" width="136" height="68" rx="6" fill="var(--accent-soft)" stroke="var(--accent-primary)" stroke-width="1.3"/>
              <text x="390" y="48" text-anchor="middle" font-size="11.5" font-weight="600" fill="var(--accent-text)">BG-CSB 门控融合</text>
              <text x="390" y="66" text-anchor="middle" font-size="10" fill="var(--accent-text)">跨尺度边界注意力</text>

              <path d="M458 54 H498" stroke="var(--text-muted)" stroke-width="1.2"/>
              <rect x="498" y="30" width="110" height="48" rx="6" fill="var(--surface-canvas)" stroke="var(--border-strong)" stroke-width="1.2"/>
              <text x="553" y="51" text-anchor="middle" font-size="11.5" font-weight="600" fill="var(--text-primary)">多分支解码输出</text>
              <text x="553" y="67" text-anchor="middle" font-size="10" fill="var(--text-muted)">WT / TC / ET 掩码</text>
            </svg>
            <figcaption class="doc-figure-caption">
              <span class="${isV102Resolved ? "hl hl-resolved" : "hl hl-auto"}">图 3-2 跨尺度跳跃连接结构示意图（当前字号：宋体小四 · 段前 14pt）</span>
            </figcaption>
          </figure>
          `
        )}
      </section>

      <section class="doc-section" id="sec-4">
        <div class="section-head">
          <h2 class="doc-h2">第 4 章 实验结果与定量分析</h2>
          <span class="page-tag mono">p.41–46</span>
        </div>
        ${renderAnchor(
          "ISS-103",
          `<p class="doc-p"><span class="${isV103Resolved ? "hl hl-resolved" : "hl hl-auto"}">4.2 消融实验均在公开基准 BraTS2023 数据集（共 1,251 例多模态三维样本）上采用相同数据增强与余弦退火学习率策略训练 300 轮，初始学习率设为 1e-4，权重衰减系数为 3e-5，并在单卡 24GB 显存约束下统一采用 128×128×128 滑动窗口推理。</span></p>`
        )}

        <div class="academic-table-wrap">
          <div class="table-caption">表 4-3 在 BraTS2023 验证集上与主流分割模型的定量对比（5 折交叉验证）</div>
          <table class="academic-table">
            <thead>
              <tr>
                <th>对比方法</th>
                <th class="num">平均 Dice (%)</th>
                <th class="num">HD95 (mm)</th>
                <th class="num">参数量 (M)</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>3D U-Net</td>
                <td class="num">88.2 ± 0.7</td>
                <td class="num">6.42</td>
                <td class="num">19.1</td>
              </tr>
              <tr>
                <td>TransUNet-3D</td>
                <td class="num">89.6 ± 0.6</td>
                <td class="num">5.38</td>
                <td class="num">96.4</td>
              </tr>
              <tr>
                <td>Swin-UNETR</td>
                <td class="num">90.6 ± 0.5</td>
                <td class="num">4.71</td>
                <td class="num">62.2</td>
              </tr>
              <tr>
                <td>nnU-Net</td>
                <td class="num">90.9 ± 0.4</td>
                <td class="num">4.46</td>
                <td class="num">31.2</td>
              </tr>
              <tr class="ours">
                <td>本文方法（BG-CSB）</td>
                <td class="num">91.4 ± 0.3</td>
                <td class="num">3.92</td>
                <td class="num">28.6</td>
              </tr>
            </tbody>
          </table>
        </div>

        ${renderAnchor(
          "ISS-104",
          `<p class="doc-p">由表 4-3 可见，<span class="hl hl-manual">本方法在 BraTS2023 数据集上的平均 Dice 达到 91.4% ± 0.3%，高于对比基线 Swin-UNETR（90.6%）和 nnU-Net（90.9%，配对 Wilcoxon 检验 p = 0.018）</span>，同时在边界指标 HD95 上下降 0.54 mm，且参数规模保持在 28.6M。</p>`
        )}
      </section>

      <section class="doc-section" id="sec-5">
        <div class="section-head">
          <h2 class="doc-h2">参考文献</h2>
          <span class="page-tag mono">p.65–66</span>
        </div>
        ${renderAnchor(
          "ISS-106",
          `
          <ul class="ref-list">
            <li>[13] Isensee F, Jaeger P F, Kohl S A A, et al. nnU-Net: a self-configuring method for deep learning-based biomedical image segmentation[J]. Nature Methods, 2021, 18(2): 203-211.</li>
            <li><span class="hl hl-auto">[14] Hatamizadeh A, Nath V, Tang Y, et al. Swin UNETR: Swin Transformers for Semantic Segmentation of Brain Tumors in MRI Images[C]//International MICCAI Brainlesion Workshop.</span></li>
            <li><span class="hl hl-auto">[21] Chen J, Lu Y, Yu Q, et al. TransUNet: Transformers Make Strong Encoders for Medical Image Segmentation[J]. Medical Image Analysis.</span></li>
          </ul>
          `
        )}
      </section>
    </article>
  `;
}

function renderInspector() {
  const filtered = state.issues.filter((i) => {
    if (state.filterTrack !== "all" && i.track !== state.filterTrack) return false;
    if (state.hideResolved && i.status === "resolved") return false;
    return true;
  });

  const autoCount = state.issues.filter((i) => i.track === "auto" && (!state.hideResolved || i.status !== "resolved")).length;
  const manualCount = state.issues.filter((i) => i.track === "manual" && (!state.hideResolved || i.status !== "resolved")).length;
  const allCount = autoCount + manualCount;

  return `
    <div class="inspector-head">
      <div class="filter-pills" role="group" aria-label="按批注来源筛选">
        <button type="button" class="filter-pill" data-filter-track="all" aria-pressed="${state.filterTrack === "all"}">
          <span>全部</span><span class="tabular">${allCount}</span>
        </button>
        <button type="button" class="filter-pill" data-filter-track="auto" aria-pressed="${state.filterTrack === "auto"}" title="自动格式纠错">
          ${ICONS.scan}<span class="tabular">${autoCount}</span>
        </button>
        <button type="button" class="filter-pill" data-filter-track="manual" aria-pressed="${state.filterTrack === "manual"}" title="导师人工评审">
          ${ICONS.messageSquare}<span class="tabular">${manualCount}</span>
        </button>
      </div>
      <div style="display:flex; align-items:center; gap:2px;">
        <button type="button" class="icon-btn" data-toggle-resolved aria-pressed="${state.hideResolved}" title="${state.hideResolved ? "显示已解决项" : "隐藏已解决项"}" aria-label="${state.hideResolved ? "显示已解决项" : "隐藏已解决项"}">
          ${state.hideResolved ? ICONS.eyeOff : ICONS.eye}
        </button>
        <button type="button" class="icon-btn" data-toggle-inspector title="收起批注栏" aria-label="收起批注栏">
          ${ICONS.close}
        </button>
      </div>
    </div>

    <div class="inspector-scroll scroller" aria-label="批注与问题列表">
      ${filtered
        .map((issue) => {
          const selected = state.selectedIssueId === issue.id;
          const resolved = issue.status === "resolved";
          const statusTone = resolved
            ? "ok"
            : issue.status === "needs_confirm"
              ? "warn"
              : issue.track === "auto"
                ? "auto"
                : "manual";
          return `
            <section class="thread-card"
                     id="thread-${issue.id}"
                     data-thread-id="${issue.id}"
                     data-track="${issue.track}"
                     data-resolved="${resolved}"
                     data-selected="${selected}">
              <div class="thread-head">
                <span class="thread-source" data-track="${issue.track}" data-resolved="${resolved}">
                  ${issue.track === "auto" ? ICONS.scan : ICONS.messageSquare}
                  <span>${issue.track === "auto" ? "自动检测" : "导师批注"}</span>
                </span>
                <span class="thread-status">
                  <span class="status-dot" data-tone="${statusTone}"></span>
                  <span>${escapeHtml(issue.statusLabel)}</span>
                </span>
              </div>

              <h3 class="thread-title">${escapeHtml(issue.title)}</h3>
              <div class="thread-loc">
                <span class="mono">${escapeHtml(issue.page)}</span>
                <span>·</span>
                <span>${escapeHtml(issue.sectionLabel)}</span>
                ${issue.clusterText ? `<span>·</span><span>${escapeHtml(issue.clusterText)}</span>` : ""}
              </div>

              ${
                selected
                  ? `
                <div class="thread-body">
                  <p class="thread-guidance">${escapeHtml(issue.guidance)}</p>

                  ${
                    issue.track === "auto"
                      ? `
                    <div class="thread-rule-line">
                      <span class="mono">${escapeHtml(issue.ruleCode)} · ${escapeHtml(issue.version)}</span>
                      ${
                        resolved
                          ? `<span>自动验证已关闭</span>`
                          : `<button type="button" class="icon-btn-pill" data-open-dialog="upload">${ICONS.upload}<span>改稿复检</span></button>`
                      }
                    </div>
                  `
                      : `
                    ${
                      issue.comments.length
                        ? `
                      <div class="thread-comments">
                        ${issue.comments
                          .map(
                            (c) => `
                          <div class="comment-item">
                            <span class="avatar ${c.role === "导师" ? "avatar-mentor" : ""}">${escapeHtml(c.author[0])}</span>
                            <div class="comment-main">
                              <div class="comment-meta">
                                <span class="comment-author">${escapeHtml(c.author)}</span>
                                <span class="comment-time mono">${escapeHtml(c.at)}</span>
                              </div>
                              <p class="comment-text">${escapeHtml(c.text)}</p>
                            </div>
                          </div>
                        `
                          )
                          .join("")}
                      </div>
                    `
                        : ""
                    }

                    <form class="composer" data-reply-form="${issue.id}">
                      <textarea rows="1" name="reply" placeholder="回复导师或说明修改位置..." aria-label="回复批注"></textarea>
                      <button type="submit" class="icon-btn" title="发送回复" aria-label="发送回复">${ICONS.send}</button>
                    </form>

                    <div class="thread-foot-actions">
                      <span class="thread-hint">${ICONS.lock}<span>由导师确认关闭</span></span>
                      ${
                        issue.status === "pending_mentor"
                          ? `<span class="thread-hint" style="color: var(--track-manual);">${ICONS.sendCheck}<span>已请求复核</span></span>`
                          : `<button type="button" class="icon-btn-pill" data-request-recheck="${issue.id}">${ICONS.sendCheck}<span>标记已改请复核</span></button>`
                      }
                    </div>
                  `
                  }
                </div>
              `
                  : ""
              }
            </section>
          `;
        })
        .join("")}
    </div>
  `;
}

function renderPopovers() {
  const versionPop = document.getElementById("version-popover");
  versionPop.innerHTML = `
    <div class="pop-title">不可变论文版本链</div>
    ${state.versions
      .map(
        (v) => `
      <button type="button" class="pop-row" data-select-version="${v.id}">
        <div>
          <div><strong class="mono">${v.id}</strong> · ${escapeHtml(v.file)}</div>
          <div class="pop-row-sub mono">${v.at} · 规范 ${v.spec} · ${v.pages}p</div>
        </div>
        ${state.activeVersion === v.id ? ICONS.check : ""}
      </button>
    `
      )
      .join("")}
  `;

  const specPop = document.getElementById("spec-popover");
  specPop.innerHTML = `
    <div class="pop-title">任务冻结规范快照 · v1.1</div>
    <div class="pop-kv"><span>正文与行距</span><span class="mono">宋体 12pt · 1.5x</span></div>
    <div class="pop-kv"><span>图表题注</span><span>图下表上 · 黑体五号</span></div>
    <div class="pop-kv"><span>参考文献</span><span class="mono">GB/T 7714-2015</span></div>
    <div class="pop-kv"><span>规则引擎</span><span class="tabular">21 条启用 · 规则书聚合</span></div>
    <div class="pop-kv"><span>版本状态</span><span style="color: var(--status-ok); font-weight: 500;">发布已冻结</span></div>
  `;
}

function render() {
  const app = document.getElementById("app");
  const stats = getStats();
  const activeVer = state.versions.find((v) => v.id === state.activeVersion) || state.versions[0];

  app.innerHTML = `
    <div class="ws-shell"
         data-sidebar-collapsed="${state.sidebarCollapsed}"
         data-inspector-collapsed="${state.inspectorCollapsed}">

      <aside class="ws-sidebar" aria-label="论文工作台侧栏">
        <div class="sidebar-head">
          <span class="ws-brand">
            <span class="ws-brand-mark">${ICONS.brand}</span>
            <span class="ws-brand-name">2026 硕士论文</span>
          </span>
          <button type="button" class="icon-btn desktop-sidebar-toggle" data-toggle-sidebar title="收起侧栏" aria-label="收起侧栏">
            ${ICONS.panelLeft}
          </button>
        </div>
        <div class="sidebar-scroll scroller">
          ${renderSidebarTree()}
        </div>
        <div class="sidebar-foot">
          <div class="user-chip">
            <span class="avatar">林</span>
            <div class="user-meta">
              <div class="user-name">林嘉禾</div>
              <div class="user-sub">软件工程一班</div>
            </div>
          </div>
          <button type="button" class="icon-btn" popovertarget="spec-popover" title="查看冻结规范快照 v1.1" aria-label="查看规范快照">
            ${ICONS.shieldCheck}
          </button>
        </div>
      </aside>

      <main class="ws-main">
        <header class="ws-topbar">
          <div class="topbar-left">
            <button type="button" class="icon-btn mobile-menu-btn" data-open-mobile-sidebar title="打开导航" aria-label="打开导航">
              ${ICONS.menu}
            </button>
            ${
              state.sidebarCollapsed
                ? `<button type="button" class="icon-btn desktop-sidebar-toggle" data-toggle-sidebar title="展开侧栏" aria-label="展开侧栏">${ICONS.panelLeft}</button>`
                : ""
            }
            <div class="breadcrumb">
              <span class="breadcrumb-prefix">论文工作空间</span>
              <span class="breadcrumb-prefix">/</span>
              <span class="breadcrumb-doc">基于多尺度特征融合的医学影像分割方法研究</span>
            </div>
            <button type="button" class="version-trigger mono" id="version-trigger-btn" popovertarget="version-popover" title="切换查看版本链">
              <span>${activeVer.id}</span>
              ${ICONS.chevronDown}
            </button>
          </div>

          <div class="topbar-right">
            <!-- Hero Signature: Compact Dual-Track Status Spine -->
            <div class="dual-spine" aria-label="自动检测与最终评审双轨状态">
              <button type="button" class="spine-segment" data-filter-track="auto" title="自动格式检测（辅助排错，不替代最终评审）">
                <span class="status-dot" data-tone="${stats.autoOpen > 0 ? "auto" : "ok"}"></span>
                <span class="tabular">检测 ${stats.autoOpen > 0 ? `${stats.autoOpen} 待修` : "已清零"}</span>
              </button>
              <span class="topbar-sep" aria-hidden="true"></span>
              <button type="button" class="spine-segment" data-open-dialog="submit" title="导师最终评审（正式交付状态）">
                <span class="status-dot" data-tone="${state.formalSubmitted ? "ok" : "muted"}"></span>
                <span>终评 ${state.formalSubmitted ? "待导师评" : "未提交"}</span>
              </button>
            </div>

            <button type="button" class="icon-btn-pill" id="spec-trigger-btn" popovertarget="spec-popover" title="冻结规范快照 v1.1">
              ${ICONS.shieldCheck}
              <span class="spec-label-text mono">${activeVer.spec}</span>
            </button>

            <button type="button" class="icon-btn" data-toast="已开始下载 ${escapeHtml(activeVer.file)}" title="下载原件 ${escapeHtml(activeVer.file)}" aria-label="下载论文原件">
              ${ICONS.download}
            </button>

            <button type="button" class="cta-primary" data-open-dialog="upload" title="上传新版本并执行自动复检">
              ${ICONS.upload}
              <span class="cta-label-text">上传新版本</span>
            </button>

            <button type="button" class="icon-btn" data-toggle-inspector aria-pressed="${!state.inspectorCollapsed}" title="${state.inspectorCollapsed ? "展开批注栏" : "收起批注栏"}" aria-label="切换批注栏">
              ${ICONS.panelRight}
            </button>
          </div>
        </header>

        <div class="doc-scroller scroller" id="doc-scroller">
          ${renderDocumentCanvas()}
        </div>
      </main>

      <aside class="ws-inspector" aria-label="批注与问题检查器">
        ${renderInspector()}
      </aside>
    </div>
  `;

  renderPopovers();
  const mobileBody = document.getElementById("mobile-sidebar-body");
  if (mobileBody) mobileBody.innerHTML = renderSidebarTree();
}

function selectIssue(issueId, source = "doc") {
  state.selectedIssueId = issueId;
  if (state.inspectorCollapsed) state.inspectorCollapsed = false;
  render();

  window.requestAnimationFrame(() => {
    if (source === "inspector") {
      document.getElementById(`anchor-${issueId}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    } else if (source === "doc") {
      document.getElementById(`thread-${issueId}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  });
}

function openDialog(kind) {
  const dialog = document.getElementById("ws-dialog");
  const title = document.getElementById("ws-dialog-title");
  const body = document.getElementById("ws-dialog-body");
  const stats = getStats();

  if (kind === "upload") {
    title.textContent = "上传新版本并复检";
    body.innerHTML = `
      <div class="dropzone">
        ${ICONS.upload}
        <strong style="color: var(--text-primary);">拖入 .docx / .pdf 生成新版本</strong>
        <span style="font-size: 12px; color: var(--text-muted);">自动按规范快照 v1.1 执行检测，已修复项自动关闭</span>
      </div>
      <div class="dialog-actions">
        <button type="button" class="btn-subtle" data-sim-parse-error>模拟损坏文件（解析失败）</button>
        <button type="button" class="cta-primary" data-sim-upload-v4>${ICONS.upload}<span>模拟上传 v4（修复 2 项）</span></button>
      </div>
    `;
  } else if (kind === "submit") {
    title.textContent = state.formalSubmitted ? "正式交付快照状态" : "确认正式提交论文";
    body.innerHTML = state.formalSubmitted
      ? `
        <div>已固化正式交付快照 <strong>#${state.formalSubmitted.seq}</strong>（锁定版本 <span class="mono">${state.formalSubmitted.version}</span>，提交时间 <span class="mono">${state.formalSubmitted.at}</span>）。</div>
        <div>当前状态：已进入陈明远导师连续终评队列。后续再上传草稿版本不会修改本次正式交付快照。</div>
        <div class="dialog-actions">
          <button type="button" class="cta-primary" data-close-dialog>知道了</button>
        </div>
      `
      : `
        <div>即将锁定当前版本 <strong class="mono">${state.activeVersion}</strong>（规范快照 <span class="mono">v1.1</span>）为不可变正式交付快照。</div>
        <div>当前尚余 <strong class="tabular">${stats.autoOpen}</strong> 项自动格式问题与 <strong class="tabular">${stats.manualOpen}</strong> 项导师指导问题未关闭；按任务软约束允许提交，未关闭摘要将如实记入交付快照。</div>
        <div class="dialog-actions">
          <button type="button" class="btn-subtle" data-close-dialog>取消</button>
          <button type="button" class="cta-primary" data-confirm-submit>${ICONS.checkCircle}<span>确认正式提交</span></button>
        </div>
      `;
  }
  dialog.showModal();
}

// Event delegation
document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-toggle-sidebar]");
  if (btn) {
    state.sidebarCollapsed = !state.sidebarCollapsed;
    render();
    return;
  }

  if (e.target.closest("[data-toggle-inspector]")) {
    state.inspectorCollapsed = !state.inspectorCollapsed;
    render();
    return;
  }

  if (e.target.closest("[data-open-mobile-sidebar]")) {
    document.getElementById("mobile-sidebar-dialog")?.showModal();
    return;
  }

  const jump = e.target.closest("[data-jump-section]");
  if (jump) {
    const secId = jump.dataset.jumpSection;
    const issueId = jump.dataset.jumpIssue;
    document.getElementById("mobile-sidebar-dialog")?.close();
    if (issueId) state.selectedIssueId = issueId;
    render();
    window.requestAnimationFrame(() => {
      document.getElementById(secId)?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    return;
  }

  const anchor = e.target.closest("[data-anchor-issue]");
  if (anchor) {
    selectIssue(anchor.dataset.anchorIssue, "doc");
    return;
  }

  const filterBtn = e.target.closest("[data-filter-track]");
  if (filterBtn) {
    state.filterTrack = filterBtn.dataset.filterTrack;
    if (state.inspectorCollapsed) state.inspectorCollapsed = false;
    render();
    return;
  }

  if (e.target.closest("[data-toggle-resolved]")) {
    state.hideResolved = !state.hideResolved;
    render();
    return;
  }

  const recheckBtn = e.target.closest("[data-request-recheck]");
  if (recheckBtn) {
    const issue = state.issues.find((i) => i.id === recheckBtn.dataset.requestRecheck);
    if (issue) {
      issue.status = "pending_mentor";
      issue.statusLabel = "待导师复核";
      render();
      showToast("已标记为待导师复核");
    }
    return;
  }

  const openPop = e.target.closest("[data-open-popover]");
  if (openPop) {
    document.getElementById("mobile-sidebar-dialog")?.close();
    document.getElementById(openPop.dataset.openPopover)?.showPopover?.();
    return;
  }

  const dialogBtn = e.target.closest("[data-open-dialog]");
  if (dialogBtn) {
    document.getElementById("mobile-sidebar-dialog")?.close();
    openDialog(dialogBtn.dataset.openDialog);
    return;
  }

  if (e.target.closest("[data-close-dialog]")) {
    document.getElementById("ws-dialog")?.close();
    return;
  }

  const verBtn = e.target.closest("[data-select-version]");
  if (verBtn) {
    state.activeVersion = verBtn.dataset.selectVersion;
    document.getElementById("version-popover")?.hidePopover?.();
    document.getElementById("mobile-sidebar-dialog")?.close();
    render();
    showToast(`已切换预览 ${state.activeVersion}`);
    return;
  }

  if (e.target.closest("[data-sim-upload-v4]")) {
    if (!state.versions.some((v) => v.id === "v4")) {
      state.versions.unshift({
        id: "v4",
        file: "林嘉禾_医学影像分割_v4.docx",
        at: "12-06 07:15",
        pages: 68,
        parseStatus: "ok",
        autoOpen: 1,
        spec: "v1.1",
      });
    }
    state.activeVersion = "v4";
    state.parseErrorNotice = null;
    for (const id of ["ISS-102", "ISS-103"]) {
      const it = state.issues.find((i) => i.id === id);
      if (it) {
        it.status = "resolved";
        it.statusLabel = "v4 已自动关闭";
        it.clusterText = "已验证归零";
      }
    }
    document.getElementById("ws-dialog")?.close();
    render();
    showToast("v4 检测完成：2 项格式问题已自动验证关闭");
    return;
  }

  if (e.target.closest("[data-sim-parse-error]")) {
    state.parseErrorNotice = {
      title: "本次上传解析失败（文件已加密或损坏）",
      detail: "已保留上一有效版本 v3 与全部已有批注记录，请导出未加密 .docx 后重试。",
    };
    document.getElementById("ws-dialog")?.close();
    render();
    return;
  }

  if (e.target.closest("[data-dismiss-error]")) {
    state.parseErrorNotice = null;
    render();
    return;
  }

  if (e.target.closest("[data-confirm-submit]")) {
    const stats = getStats();
    state.formalSubmitted = {
      seq: 1,
      version: state.activeVersion,
      at: "2026-12-06 07:16",
      openCount: stats.totalOpen,
    };
    document.getElementById("ws-dialog")?.close();
    render();
    showToast(`已正式提交 ${state.activeVersion}，进入导师终评队列`);
    return;
  }

  const toastBtn = e.target.closest("[data-toast]");
  if (toastBtn) {
    showToast(toastBtn.dataset.toast);
    return;
  }

  const threadCard = e.target.closest("[data-thread-id]");
  if (threadCard && !e.target.closest("form, button, textarea")) {
    const id = threadCard.dataset.threadId;
    if (state.selectedIssueId !== id) {
      selectIssue(id, "inspector");
    } else {
      document.getElementById(`anchor-${id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }
});

// Keyboard activation on document anchors
document.addEventListener("keydown", (e) => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches("[data-anchor-issue]")) {
    e.preventDefault();
    selectIssue(e.target.dataset.anchorIssue, "doc");
  }
});

// Inline reply form submission
document.addEventListener("submit", (e) => {
  const form = e.target.closest("[data-reply-form]");
  if (!form) return;
  e.preventDefault();
  const textarea = form.querySelector("textarea");
  const text = textarea.value.trim();
  if (!text) return;
  const issue = state.issues.find((i) => i.id === form.dataset.replyForm);
  if (issue) {
    issue.comments.push({ author: "林嘉禾", role: "学生", at: "刚刚", text });
    render();
    showToast("回复已发送");
  }
});

// Dialog close buttons + Modern Web Guidance fallback for browsers without closedBy
const wsDialog = document.getElementById("ws-dialog");
const mobileDialog = document.getElementById("mobile-sidebar-dialog");
document.getElementById("ws-dialog-close")?.addEventListener("click", () => wsDialog?.close());
document.getElementById("mobile-sidebar-close")?.addEventListener("click", () => mobileDialog?.close());

if (!("closedBy" in HTMLDialogElement.prototype)) {
  for (const dlg of [wsDialog, mobileDialog]) {
    dlg?.addEventListener("click", (event) => {
      if (event.target !== dlg) return;
      const rect = dlg.getBoundingClientRect();
      const inside =
        rect.top <= event.clientY &&
        event.clientY <= rect.top + rect.height &&
        rect.left <= event.clientX &&
        event.clientX <= rect.left + rect.width;
      if (!inside) dlg.close();
    });
  }
}

// Fallback positioning for Popover when CSS Anchor Positioning (position-area) is unavailable
if (!CSS.supports("position-area", "bottom")) {
  for (const [popId, triggerId] of [
    ["version-popover", "version-trigger-btn"],
    ["spec-popover", "spec-trigger-btn"],
  ]) {
    const pop = document.getElementById(popId);
    pop?.addEventListener("beforetoggle", (event) => {
      if (event.newState !== "open") return;
      const trigger = document.getElementById(triggerId);
      if (!trigger) return;
      const rect = trigger.getBoundingClientRect();
      pop.style.position = "fixed";
      pop.style.top = `${Math.round(rect.bottom + 6)}px`;
      if (popId === "spec-popover") {
        pop.style.right = `${Math.max(12, Math.round(window.innerWidth - rect.right))}px`;
        pop.style.left = "auto";
      } else {
        pop.style.left = `${Math.max(12, Math.round(rect.left))}px`;
      }
    });
  }
}

render();
