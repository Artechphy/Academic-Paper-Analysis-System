import { ICONS } from "./icons.js";
import { createInitialState } from "./data/seed.js";

const params = new URLSearchParams(window.location.search);
const isCaptureMode = params.get("capture") === "1";

const VALID_PAGES = {
  student: ["todo", "workspace", "materials"],
  mentor: ["todo", "review"],
  secretary: ["board", "specs"],
};

const DEFAULT_PAGE = {
  student: "workspace",
  mentor: "review",
  secretary: "board",
};

const route = {
  role: ["student", "mentor", "secretary"].includes(params.get("role")) ? params.get("role") : "student",
  page: params.get("page") || "",
};
if (!VALID_PAGES[route.role].includes(route.page)) {
  route.page = DEFAULT_PAGE[route.role];
}

const state = createInitialState();
const ui = {
  sidebarCollapsed: false,
  inspectorCollapsed: window.matchMedia("(max-width: 759px)").matches,
};

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function syncUrl() {
  const next = new URLSearchParams();
  next.set("role", route.role);
  next.set("page", route.page);
  if (isCaptureMode) next.set("capture", "1");
  window.history.replaceState({}, "", `${window.location.pathname}?${next.toString()}`);
}

function navigate(role, page) {
  route.role = role;
  route.page = VALID_PAGES[role].includes(page) ? page : DEFAULT_PAGE[role];
  if (route.role === "mentor" && route.page === "review") {
    ui.sidebarCollapsed = false;
  }
  syncUrl();
  render();
}

function showToast(message) {
  const region = document.getElementById("toast-region");
  if (!region) return;
  const el = document.createElement("div");
  el.className = "toast";
  el.innerHTML = `${ICONS.check}<span>${escapeHtml(message)}</span>`;
  region.appendChild(el);
  window.setTimeout(() => el.remove(), 2100);
}

function getStudentStats() {
  const autoOpen = state.student.issues.filter((i) => i.track === "auto" && i.status !== "resolved").length;
  const manualOpen = state.student.issues.filter((i) => i.track === "manual" && i.status !== "resolved").length;
  return { autoOpen, manualOpen, totalOpen: autoOpen + manualOpen };
}

function getMentorStats() {
  const pending = state.mentor.queue.filter((q) => q.status !== "done").length;
  const done = state.mentor.queue.filter((q) => q.status === "done").length;
  return { pending, done, total: state.mentor.queue.length };
}

function hasRightInspector() {
  return (route.role === "student" && route.page === "workspace") || (route.role === "mentor" && route.page === "review");
}

/* ===========================
   SIDEBAR RENDERERS
   =========================== */

function renderStudentSidebar() {
  const stats = getStudentStats();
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
        <button type="button" class="nav-item" data-nav-role="student" data-nav-page="todo" ${route.page === "todo" ? 'aria-current="page"' : ""}>
          ${ICONS.home}
          <span class="nav-item-text">待办事项</span>
          <span class="nav-item-meta tabular">${stats.totalOpen}</span>
        </button>
        <button type="button" class="nav-item" data-nav-role="student" data-nav-page="workspace" ${route.page === "workspace" ? 'aria-current="page"' : ""}>
          ${ICONS.fileText}
          <span class="nav-item-text">原文与批注对照</span>
          <span class="nav-item-meta mono">${state.student.activeVersion}</span>
        </button>
        <button type="button" class="nav-item" data-nav-role="student" data-nav-page="materials" ${route.page === "materials" ? 'aria-current="page"' : ""}>
          ${ICONS.bookOpen}
          <span class="nav-item-text">任务规范与模板</span>
          <span class="nav-item-meta mono">${state.task.specVersion}</span>
        </button>
        <button type="button" class="nav-item" data-open-dialog="submit">
          ${ICONS.checkCircle}
          <span class="nav-item-text">正式交付与终评</span>
          <span class="nav-item-meta">${state.student.formalSubmitted ? "已交" : "未交"}</span>
        </button>
      </div>
    </div>

    <div>
      <div class="nav-group-label"><span>论文版本</span></div>
      <div class="nav-list">
        ${state.student.versions
          .map(
            (v) => `
          <button type="button" class="nav-item" data-select-version="${v.id}" ${state.student.activeVersion === v.id && route.page === "workspace" ? 'data-active="true"' : ""}>
            ${state.student.activeVersion === v.id ? ICONS.fileText : ICONS.history}
            <span class="nav-item-text"><span class="mono">${v.id}</span> · ${v.id === state.student.versions[0].id ? "当前草稿" : v.at.split(" ")[0]}</span>
            <span class="nav-item-meta tabular">${v.pages}p</span>
          </button>
        `
          )
          .join("")}
      </div>
    </div>

    ${
      route.page === "workspace"
        ? `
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
    `
        : ""
    }
  `;
}

function renderMentorSidebar() {
  const mStats = getMentorStats();
  if (route.page === "review") {
    return `
      <div>
        <div class="nav-list" style="margin-bottom: 10px;">
          <button type="button" class="nav-item" data-nav-role="mentor" data-nav-page="todo">
            ${ICONS.arrowLeft}
            <span class="nav-item-text">返回导师待办</span>
          </button>
        </div>
        <div class="nav-group-label">
          <span>终评队列</span>
          <span class="mono">${mStats.done}/${mStats.total}</span>
        </div>
        <div class="nav-list" style="gap: 4px;">
          ${state.mentor.queue
            .map((item) => {
              const tone = item.status === "done" ? "ok" : item.status === "draft" ? "accent" : "warn";
              return `
                <button type="button" class="queue-item" data-select-queue="${item.id}" data-active="${state.mentor.activeQueueId === item.id}">
                  <div class="queue-item-top">
                    <span class="queue-student">${escapeHtml(item.student)}</span>
                    <span class="thread-status"><span class="status-dot" data-tone="${tone}"></span><span>${escapeHtml(item.statusLabel)}</span></span>
                  </div>
                  <div class="queue-title">${escapeHtml(item.title)}</div>
                  <div class="queue-meta">
                    <span class="mono">${item.version}</span>
                    <span>·</span>
                    <span>${escapeHtml(item.className)}</span>
                  </div>
                </button>
              `;
            })
            .join("")}
        </div>
      </div>
    `;
  }

  return `
    <div>
      <div class="nav-group-label"><span>导师工作台</span></div>
      <div class="nav-list">
        <button type="button" class="nav-item" data-nav-role="mentor" data-nav-page="todo" ${route.page === "todo" ? 'aria-current="page"' : ""}>
          ${ICONS.home}
          <span class="nav-item-text">待办与指导进度</span>
          <span class="nav-item-meta tabular">${mStats.pending + 1}</span>
        </button>
        <button type="button" class="nav-item" data-nav-role="mentor" data-nav-page="review">
          ${ICONS.graduationCap}
          <span class="nav-item-text">连续终评专注台</span>
          <span class="nav-item-meta tabular">${mStats.pending} 待评</span>
        </button>
      </div>
    </div>

    <div>
      <div class="nav-group-label"><span>所带班级</span></div>
      <div class="nav-list">
        <div class="nav-item">
          ${ICONS.users}
          <span class="nav-item-text">软件工程一班</span>
          <span class="nav-item-meta tabular">3 人</span>
        </div>
        <div class="nav-item">
          ${ICONS.users}
          <span class="nav-item-text">医学影像研讨班</span>
          <span class="nav-item-meta tabular">2 人</span>
        </div>
        <div class="nav-item">
          ${ICONS.users}
          <span class="nav-item-text">软件工程二班</span>
          <span class="nav-item-meta tabular">2 人</span>
        </div>
      </div>
    </div>
  `;
}

function renderSecretarySidebar() {
  return `
    <div>
      <div class="nav-group-label"><span>教务管理</span></div>
      <div class="nav-list">
        <button type="button" class="nav-item" data-nav-role="secretary" data-nav-page="board" ${route.page === "board" ? 'aria-current="page"' : ""}>
          ${ICONS.table}
          <span class="nav-item-text">任务实时看板</span>
          <span class="nav-item-meta tabular">${state.secretary.roster.length} 人</span>
        </button>
        <button type="button" class="nav-item" data-nav-role="secretary" data-nav-page="specs" ${route.page === "specs" ? 'aria-current="page"' : ""}>
          ${ICONS.sliders}
          <span class="nav-item-text">规范配置与快照</span>
          <span class="nav-item-meta tabular">${state.secretary.specRecords.length}</span>
        </button>
      </div>
    </div>

    <div>
      <div class="nav-group-label"><span>进行中任务</span></div>
      <div class="nav-list">
        <button type="button" class="nav-item" data-active="true" data-nav-role="secretary" data-nav-page="board">
          ${ICONS.shieldCheck}
          <span class="nav-item-text">2026 软工硕士论文</span>
          <span class="nav-item-meta mono">v1.1</span>
        </button>
      </div>
    </div>
  `;
}

function renderSidebarContent() {
  if (route.role === "student") return renderStudentSidebar();
  if (route.role === "mentor") return renderMentorSidebar();
  return renderSecretarySidebar();
}

/* ===========================
   STUDENT PAGES
   =========================== */

function renderStudentTodoPage() {
  const stats = getStudentStats();
  return `
    <div class="doc-page">
      <header class="doc-header">
        <div class="doc-eyebrow">
          ${ICONS.home}
          <span>学生工作台</span>
          <span>·</span>
          <span>${escapeHtml(state.task.title)}</span>
        </div>
        <h1 class="doc-title">待办事项</h1>
        <div class="prop-sheet">
          <div class="prop-row">
            <span class="prop-key">${ICONS.fileText}<span>当前论文</span></span>
            <span class="prop-val">${escapeHtml(state.student.paperTitle)}</span>
          </div>
          <div class="prop-row">
            <span class="prop-key">${ICONS.calendar}<span>正式截止</span></span>
            <span class="prop-val mono">${state.task.submitDeadline}</span>
          </div>
        </div>
      </header>

      <div class="action-list">
        <div class="action-row">
          <div class="action-row-main">
            <div class="action-row-title">
              <span class="status-dot" data-tone="auto"></span>
              <span>处理 ${stats.autoOpen} 项格式纠错与 ${stats.manualOpen} 项导师指导</span>
            </div>
            <p class="action-row-desc">在论文原文与批注对照工作台定位图 3-2 题注、第 4.2 节行距与导师复核意见，改稿后上传新版本自动验证。</p>
          </div>
          <button type="button" class="cta-primary" data-interaction-id="stu-todo-open-workspace" data-nav-role="student" data-nav-page="workspace">
            ${ICONS.fileText}
            <span>进入对照工作台</span>
          </button>
        </div>

        <div class="action-row">
          <div class="action-row-main">
            <div class="action-row-title">
              <span class="status-dot" data-tone="accent"></span>
              <span>核对任务冻结规范快照（${state.task.specVersion}）与官方模板</span>
            </div>
            <p class="action-row-desc">一站式查阅格式细则、导师选题建议、四维度终评权重与双截止节点，无需跨群查找。</p>
          </div>
          <button type="button" class="btn-subtle" data-interaction-id="stu-todo-open-materials" data-nav-role="student" data-nav-page="materials">
            ${ICONS.bookOpen}
            <span>查看任务资料</span>
          </button>
        </div>

        <div class="action-row">
          <div class="action-row-main">
            <div class="action-row-title">
              <span class="status-dot" data-tone="${state.student.formalSubmitted ? "ok" : "muted"}"></span>
              <span>${state.student.formalSubmitted ? `已正式提交快照 #${state.student.formalSubmitted.seq}（${state.student.formalSubmitted.version}）` : "选定定稿版本执行正式提交"}</span>
            </div>
            <p class="action-row-desc">${state.student.formalSubmitted ? "已进入导师连续终评队列；后续草稿上传不会修改已冻结交付快照。" : `当前版本 ${state.student.activeVersion}；正式提交将固化不可变交付快照并同步进入导师终评队列。`}</p>
          </div>
          <button type="button" class="btn-subtle" data-open-dialog="submit">
            ${ICONS.checkCircle}
            <span>${state.student.formalSubmitted ? "查看交付快照" : "前往正式提交"}</span>
          </button>
        </div>
      </div>
    </div>
  `;
}

function renderStudentAnchor(issueId, innerHtml) {
  const issue = state.student.issues.find((i) => i.id === issueId);
  if (!issue) return innerHtml;
  const resolved = issue.status === "resolved";
  const selected = state.student.selectedIssueId === issueId;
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

function renderStudentWorkspaceCanvas() {
  const stats = getStudentStats();
  const ver = state.student.versions.find((v) => v.id === state.student.activeVersion) || state.student.versions[0];
  const is101Resolved = state.student.issues.find((i) => i.id === "ISS-101")?.status === "resolved";
  const is102Resolved = state.student.issues.find((i) => i.id === "ISS-102")?.status === "resolved";
  const is103Resolved = state.student.issues.find((i) => i.id === "ISS-103")?.status === "resolved";

  return `
    <article class="doc-page" aria-label="论文正文与批注预览">
      ${
        state.student.parseErrorNotice
          ? `
        <div class="parse-error-strip" role="alert" data-parse-error-banner>
          <div>
            <div class="parse-error-title">${escapeHtml(state.student.parseErrorNotice.title)}</div>
            <div>${escapeHtml(state.student.parseErrorNotice.detail)}</div>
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
        <h1 class="doc-title">${escapeHtml(state.student.paperTitle)}</h1>

        <div class="prop-sheet" aria-label="文档属性">
          <div class="prop-row">
            <span class="prop-key">${ICONS.user}<span>指导教师</span></span>
            <span class="prop-val">陈明远 · 软件工程系</span>
          </div>
          <div class="prop-row">
            <span class="prop-key">${ICONS.calendar}<span>正式截止</span></span>
            <span class="prop-val mono">${state.task.submitDeadline}</span>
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
        ${renderStudentAnchor(
          "ISS-101",
          `<p class="doc-p">多模态脑肿瘤磁共振成像（MRI）的精准分割是临床术前规划与放疗靶区勾画的关键前置步骤。<span class="${is101Resolved ? "hl hl-resolved" : "hl hl-auto"}">由于胶质瘤边缘浸润高度不规则且不同模态间灰度分布差异显著，传统依赖手工特征的阈值与水平集方法难以在多中心数据上保持稳定泛化。</span>本文围绕三维多尺度边界保持与轻量化特征融合开展系统研究。</p>`
        )}
      </section>

      <section class="doc-section" id="sec-2">
        <div class="section-head">
          <h2 class="doc-h2">第 2 章 相关工作与文献综述</h2>
          <span class="page-tag mono">p.12–14</span>
        </div>
        ${renderStudentAnchor(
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
        ${renderStudentAnchor(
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
              <span class="${is102Resolved ? "hl hl-resolved" : "hl hl-auto"}">图 3-2 跨尺度跳跃连接结构示意图（当前字号：宋体小四 · 段前 14pt）</span>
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
        ${renderStudentAnchor(
          "ISS-103",
          `<p class="doc-p"><span class="${is103Resolved ? "hl hl-resolved" : "hl hl-auto"}">4.2 消融实验均在公开基准 BraTS2023 数据集（共 1,251 例多模态三维样本）上采用相同数据增强与余弦退火学习率策略训练 300 轮，初始学习率设为 1e-4，权重衰减系数为 3e-5，并在单卡 24GB 显存约束下统一采用 128×128×128 滑动窗口推理。</span></p>`
        )}

        <div class="academic-table-wrap">
          <div class="table-caption">表 4-3 在 BraTS2023 验证集上与主流分割模型的定量对比（5 折交叉验证）</div>
          <table class="academic-table">
            <thead>
              <tr><th>对比方法</th><th class="num">平均 Dice (%)</th><th class="num">HD95 (mm)</th><th class="num">参数量 (M)</th></tr>
            </thead>
            <tbody>
              <tr><td>3D U-Net</td><td class="num">88.2 ± 0.7</td><td class="num">6.42</td><td class="num">19.1</td></tr>
              <tr><td>TransUNet-3D</td><td class="num">89.6 ± 0.6</td><td class="num">5.38</td><td class="num">96.4</td></tr>
              <tr><td>Swin-UNETR</td><td class="num">90.6 ± 0.5</td><td class="num">4.71</td><td class="num">62.2</td></tr>
              <tr><td>nnU-Net</td><td class="num">90.9 ± 0.4</td><td class="num">4.46</td><td class="num">31.2</td></tr>
              <tr class="ours"><td>本文方法（BG-CSB）</td><td class="num">91.4 ± 0.3</td><td class="num">3.92</td><td class="num">28.6</td></tr>
            </tbody>
          </table>
        </div>

        ${renderStudentAnchor(
          "ISS-104",
          `<p class="doc-p">由表 4-3 可见，<span class="hl hl-manual">本方法在 BraTS2023 数据集上的平均 Dice 达到 91.4% ± 0.3%，高于对比基线 Swin-UNETR（90.6%）和 nnU-Net（90.9%，配对 Wilcoxon 检验 p = 0.018）</span>，同时在边界指标 HD95 上下降 0.54 mm，且参数规模保持在 28.6M。</p>`
        )}
      </section>

      <section class="doc-section" id="sec-5">
        <div class="section-head">
          <h2 class="doc-h2">参考文献</h2>
          <span class="page-tag mono">p.65–66</span>
        </div>
        ${renderStudentAnchor(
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

function renderStudentInspector() {
  const filtered = state.student.issues.filter((i) => {
    if (state.student.filterTrack !== "all" && i.track !== state.student.filterTrack) return false;
    if (state.student.hideResolved && i.status === "resolved") return false;
    return true;
  });

  const autoCount = state.student.issues.filter((i) => i.track === "auto" && (!state.student.hideResolved || i.status !== "resolved")).length;
  const manualCount = state.student.issues.filter((i) => i.track === "manual" && (!state.student.hideResolved || i.status !== "resolved")).length;
  const allCount = autoCount + manualCount;

  return `
    <div class="inspector-head">
      <div class="filter-pills" role="group" aria-label="按批注来源筛选">
        <button type="button" class="filter-pill" data-filter-track="all" aria-pressed="${state.student.filterTrack === "all"}">
          <span>全部</span><span class="tabular">${allCount}</span>
        </button>
        <button type="button" class="filter-pill" data-interaction-id="stu-ws-filter-track" data-filter-track="auto" aria-pressed="${state.student.filterTrack === "auto"}" title="自动格式纠错">
          ${ICONS.scan}<span class="tabular">${autoCount}</span>
        </button>
        <button type="button" class="filter-pill" data-filter-track="manual" aria-pressed="${state.student.filterTrack === "manual"}" title="导师人工评审">
          ${ICONS.messageSquare}<span class="tabular">${manualCount}</span>
        </button>
      </div>
      <div style="display:flex; align-items:center; gap:2px;">
        <button type="button" class="icon-btn" data-toggle-resolved aria-pressed="${state.student.hideResolved}" title="${state.student.hideResolved ? "显示已解决项" : "隐藏已解决项"}" aria-label="切换已解决项">
          ${state.student.hideResolved ? ICONS.eyeOff : ICONS.eye}
        </button>
        <button type="button" class="icon-btn" data-toggle-inspector title="收起批注栏" aria-label="收起批注栏">
          ${ICONS.close}
        </button>
      </div>
    </div>

    <div class="inspector-scroll scroller" aria-label="批注与问题列表">
      ${filtered
        .map((issue) => {
          const selected = state.student.selectedIssueId === issue.id;
          const resolved = issue.status === "resolved";
          const statusTone = resolved ? "ok" : issue.status === "needs_confirm" ? "warn" : issue.track === "auto" ? "auto" : "manual";
          const interAttr = issue.id === "ISS-102" ? 'data-interaction-id="stu-ws-select-auto-issue"' : "";
          return `
            <section class="thread-card"
                     id="thread-${issue.id}"
                     ${interAttr}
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
                      ${resolved ? `<span>自动验证已关闭</span>` : `<button type="button" class="icon-btn-pill" data-open-dialog="upload">${ICONS.upload}<span>改稿复检</span></button>`}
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

function renderStudentMaterialsPage() {
  return `
    <div class="doc-page">
      <header class="doc-header">
        <div class="doc-eyebrow">
          ${ICONS.bookOpen}
          <span>任务资料空间</span>
          <span>·</span>
          <span class="mono">规范快照 ${state.task.specVersion}</span>
        </div>
        <h1 class="doc-title">${escapeHtml(state.task.title)}</h1>
        <div class="prop-sheet">
          <div class="prop-row">
            <span class="prop-key">${ICONS.calendar}<span>初稿节点</span></span>
            <span class="prop-val mono">${state.task.draftDeadline}</span>
          </div>
          <div class="prop-row">
            <span class="prop-key">${ICONS.clock}<span>正式截止</span></span>
            <span class="prop-val mono">${state.task.submitDeadline}</span>
          </div>
          <div class="prop-row">
            <span class="prop-key">${ICONS.lock}<span>规范状态</span></span>
            <span class="prop-val">已冻结（21 条检测规则生效）</span>
          </div>
          <div class="prop-row">
            <span class="prop-key">${ICONS.user}<span>指导教师</span></span>
            <span class="prop-val">陈明远 · 软件工程系</span>
          </div>
        </div>
      </header>

      <section class="doc-section">
        <div class="section-head"><h2 class="doc-h2">官方模板与规范附件</h2></div>
        <div class="action-list">
          <div class="action-row">
            <div class="action-row-main">
              <div class="action-row-title">${ICONS.fileText}<span>2026_软件工程硕士学位论文标准模板_v1.1.docx</span></div>
              <p class="action-row-desc">内置样式集：正文宋体小四 1.5 倍行距、图下表上黑体五号、三线表样式与奇偶页眉。</p>
            </div>
            <button type="button" class="cta-primary" data-interaction-id="stu-mat-download-template" data-toast="已开始下载标准论文模板 v1.1.docx">
              ${ICONS.download}<span>下载模板</span>
            </button>
          </div>
          <div class="action-row">
            <div class="action-row-main">
              <div class="action-row-title">${ICONS.shieldCheck}<span>软件工程硕士格式检测细则（21 条规则目录）</span></div>
              <p class="action-row-desc">参考文献遵循 GB/T 7714-2015；图题段前距上限 6pt；公式编号右对齐。</p>
            </div>
            <button type="button" class="btn-subtle" popovertarget="spec-popover">${ICONS.eye}<span>展开摘要</span></button>
          </div>
        </div>
      </section>

      <section class="doc-section">
        <div class="section-head"><h2 class="doc-h2">导师选题与写作建议</h2></div>
        <p class="doc-p">实验章节务必给出多折交叉验证方差与统计显著性检验（p 值）；对比基线需覆盖近两年公开代表方法并在相同硬件预算下报告参数量与推理耗时。</p>
      </section>

      <section class="doc-section">
        <div class="section-head"><h2 class="doc-h2">最终评审四维度权重</h2></div>
        <div class="academic-table-wrap">
          <table class="academic-table">
            <thead><tr><th>评审维度</th><th class="num">权重</th><th>核心考察要点</th></tr></thead>
            <tbody>
              <tr><td>选题价值与综述</td><td class="num">25%</td><td>问题界定清晰，近三年文献脉络完整</td></tr>
              <tr><td>研究方法与深度</td><td class="num">30%</td><td>方法创新逻辑闭环，理论或工程推导严谨</td></tr>
              <tr><td>实验与数据分析</td><td class="num">30%</td><td>基线公平、消融充分、统计检验有效</td></tr>
              <tr><td>学术规范与写作</td><td class="num">15%</td><td>图表规范、论证通顺、引文完整准确</td></tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  `;
}

/* ===========================
   MENTOR PAGES
   =========================== */

function renderMentorTodoPage() {
  const mStats = getMentorStats();
  return `
    <div class="board-page">
      <header class="doc-header">
        <div class="doc-eyebrow">
          ${ICONS.home}
          <span>导师工作台</span>
          <span>·</span>
          <span>${escapeHtml(state.task.title)}</span>
        </div>
        <h1 class="doc-title">待办与指导进度</h1>
      </header>

      <div class="kpi-strip">
        <div class="kpi-tile">
          <div class="kpi-label">待最终评审</div>
          <div class="kpi-val tabular">${mStats.pending} 篇</div>
          <div class="kpi-bar"><div class="kpi-bar-fill" style="width:${Math.round((mStats.done / mStats.total) * 100)}%"></div></div>
          <div class="kpi-sub tabular">已完成 ${mStats.done} / ${mStats.total} 篇</div>
        </div>
        <div class="kpi-tile">
          <div class="kpi-label">待复核人工 Issue</div>
          <div class="kpi-val tabular">1 条</div>
          <div class="kpi-bar"><div class="kpi-bar-fill" data-tone="ok" style="width:82%"></div></div>
          <div class="kpi-sub">林嘉禾 · 第 4.3 节显著性检验</div>
        </div>
        <div class="kpi-tile">
          <div class="kpi-label">草稿暂存中</div>
          <div class="kpi-val tabular">1 篇</div>
          <div class="kpi-bar"><div class="kpi-bar-fill" style="width:20%"></div></div>
          <div class="kpi-sub">沈清晏 · 已保留 4 维评分</div>
        </div>
        <div class="kpi-tile">
          <div class="kpi-label">未正式提交</div>
          <div class="kpi-val tabular">2 人</div>
          <div class="kpi-bar"><div class="kpi-bar-fill" style="width:71%"></div></div>
          <div class="kpi-sub">林嘉禾（草稿 v3）、陆星辰</div>
        </div>
      </div>

      <section class="doc-section">
        <div class="toolbar-row">
          <h2 class="doc-h2">指导学生进度</h2>
          <div style="display:flex; gap:8px;">
            <button type="button" class="btn-subtle" data-interaction-id="mnt-todo-new-issue" data-open-dialog="new-issue">
              ${ICONS.plus}<span>发起人工 Issue</span>
            </button>
            <button type="button" class="cta-primary" data-interaction-id="mnt-todo-enter-review" data-nav-role="mentor" data-nav-page="review">
              ${ICONS.graduationCap}<span>进入连续终评（${mStats.pending} 待评）</span>
            </button>
          </div>
        </div>

        <div class="notion-table-wrap">
          <table class="notion-table">
            <thead>
              <tr><th>学生</th><th>论文题目</th><th>当前版本</th><th>格式辅助项</th><th>终评状态</th><th>操作</th></tr>
            </thead>
            <tbody>
              <tr>
                <td data-label="学生"><div class="cell-primary">林嘉禾</div><div class="cell-sub">软件工程一班</div></td>
                <td data-label="论文题目">基于多尺度特征融合的医学影像分割方法研究</td>
                <td data-label="当前版本" class="mono">v3 草稿</td>
                <td data-label="格式辅助项"><span class="status-inline"><span class="status-dot" data-tone="auto"></span><span class="tabular">3 待修</span></span></td>
                <td data-label="终评状态"><span class="status-inline"><span class="status-dot" data-tone="manual"></span><span>1 条待复核</span></span></td>
                <td data-label="操作"><button type="button" class="btn-subtle" data-open-dialog="new-issue">${ICONS.messageSquare}<span>批注</span></button></td>
              </tr>
              ${state.mentor.queue
                .map((q) => {
                  const tone = q.status === "done" ? "ok" : q.status === "draft" ? "accent" : "warn";
                  return `
                    <tr>
                      <td data-label="学生"><div class="cell-primary">${escapeHtml(q.student)}</div><div class="cell-sub">${escapeHtml(q.className)}</div></td>
                      <td data-label="论文题目">${escapeHtml(q.title)}</td>
                      <td data-label="当前版本" class="mono">${q.version} · 定稿 #1</td>
                      <td data-label="格式辅助项"><span class="status-inline"><span class="status-dot" data-tone="${q.autoOpen === 0 ? "ok" : "warn"}"></span><span class="tabular">${q.autoOpen === 0 ? "已清零" : `${q.autoOpen} 项`}</span></span></td>
                      <td data-label="终评状态"><span class="status-inline"><span class="status-dot" data-tone="${tone}"></span><span>${escapeHtml(q.statusLabel)}</span></span></td>
                      <td data-label="操作"><button type="button" class="btn-subtle" data-jump-review="${q.id}">${ICONS.arrowRight}<span>${q.status === "done" ? "复查" : "评阅"}</span></button></td>
                    </tr>
                  `;
                })
                .join("")}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  `;
}

function renderMentorReviewCanvas() {
  const item = state.mentor.queue.find((q) => q.id === state.mentor.activeQueueId) || state.mentor.queue[0];
  return `
    <article class="doc-page">
      <header class="doc-header">
        <div class="doc-eyebrow">
          ${ICONS.lock}
          <span>正式交付快照 #1</span>
          <span>·</span>
          <span class="mono">锁定 ${item.version}</span>
          <span>·</span>
          <span class="mono">规范 ${item.specVersion}</span>
          <span>·</span>
          <span class="mono">${item.submittedAt}</span>
        </div>
        <h1 class="doc-title">${escapeHtml(item.title)}</h1>
        <div class="prop-sheet">
          <div class="prop-row">
            <span class="prop-key">${ICONS.user}<span>论文作者</span></span>
            <span class="prop-val">${escapeHtml(item.student)}（<span class="mono">${item.studentNo}</span>）</span>
          </div>
          <div class="prop-row">
            <span class="prop-key">${ICONS.users}<span>所属班级</span></span>
            <span class="prop-val">${escapeHtml(item.className)} · ${item.pages} 页</span>
          </div>
          <div class="prop-row">
            <span class="prop-key">${ICONS.scan}<span>格式参考</span></span>
            <span class="prop-val"><span class="status-dot" data-tone="${item.autoOpen === 0 ? "ok" : "warn"}"></span><span>${item.autoOpen === 0 ? "自动检测 0 项待修（仅供参考）" : `自动检测余 ${item.autoOpen} 项（仅供参考）`}</span></span>
          </div>
          <div class="prop-row">
            <span class="prop-key">${ICONS.messageSquare}<span>过程协作</span></span>
            <span class="prop-val tabular">已闭环 ${item.manualClosed} 条导师人工 Issue</span>
          </div>
        </div>
      </header>

      <section class="doc-section">
        <div class="section-head"><h2 class="doc-h2">论文摘要</h2><span class="page-tag mono">p.1</span></div>
        <p class="doc-p">${escapeHtml(item.abstract)}</p>
      </section>

      <section class="doc-section">
        <div class="section-head"><h2 class="doc-h2">核心章节要点与核验摘录</h2></div>
        <div class="action-list">
          ${item.highlights
            .map(
              (h, idx) => `
            <div class="action-row">
              <div class="action-row-main">
                <div class="action-row-title">
                  <span class="mono" style="font-size:12px; color: var(--accent-text);">${escapeHtml(h.sec)} · ${escapeHtml(h.page)}</span>
                </div>
                <p class="action-row-desc">${escapeHtml(h.text)}</p>
              </div>
              <button type="button"
                      class="icon-btn-pill"
                      ${idx === 0 ? 'data-interaction-id="mnt-rev-quote-excerpt"' : ""}
                      data-quote-text="${escapeHtml(`${h.sec}（${h.page}）：${h.text}`)}"
                      title="引用至右侧终评评语">
                ${ICONS.quote}<span>引用</span>
              </button>
            </div>
          `
            )
            .join("")}
        </div>
      </section>

      <details class="ws-details" open>
        <summary><span>格式自动检测概况（辅助参考）</span>${ICONS.chevronDown}</summary>
        <div class="ws-details-body">${escapeHtml(item.autoSummary)}</div>
      </details>

      <details class="ws-details">
        <summary><span>历史版本与过程协作记录</span>${ICONS.chevronDown}</summary>
        <div class="ws-details-body">${escapeHtml(item.processSummary)}</div>
      </details>
    </article>
  `;
}

function renderMentorInspector() {
  const item = state.mentor.queue.find((q) => q.id === state.mentor.activeQueueId) || state.mentor.queue[0];
  const grades = ["优秀", "良好", "合格", "待改进"];
  const verdicts = [
    { val: "通过", tone: "ok" },
    { val: "退回修改", tone: "warn" },
    { val: "不通过", tone: "danger" },
  ];

  return `
    <div class="inspector-head">
      <span class="inspector-title">${ICONS.graduationCap}<span>最终评审意见表</span></span>
      <span class="thread-status"><span class="status-dot" data-tone="${item.status === "done" ? "ok" : "accent"}"></span><span>${item.status === "done" ? "已同步教秘" : "实时暂存"}</span></span>
    </div>

    <div class="inspector-scroll scroller">
      ${state.task.rubric
        .map(
          (dim, dIdx) => `
        <div class="rubric-group">
          <div class="rubric-label">
            <span>${escapeHtml(dim.label)}</span>
            <span class="rubric-weight mono">${dim.weight}%</span>
          </div>
          <div class="seg-group" role="group" aria-label="${escapeHtml(dim.label)}">
            ${grades
              .map(
                (g, gIdx) => `
              <button type="button"
                      class="seg-btn"
                      ${dIdx === 0 && gIdx === 0 ? 'data-interaction-id="mnt-rev-score-dimension"' : ""}
                      data-score-dim="${dim.id}"
                      data-score-val="${g}"
                      aria-pressed="${item.scores[dim.id] === g}">
                ${g}
              </button>
            `
              )
              .join("")}
          </div>
        </div>
      `
        )
        .join("")}

      <div class="rubric-group" style="margin-top: 4px;">
        <div class="rubric-label">
          <span>最终评审结论</span>
          <span class="rubric-weight">必选</span>
        </div>
        <div class="seg-group seg-3" role="group" aria-label="最终评审结论">
          ${verdicts
            .map(
              (v) => `
            <button type="button"
                    class="seg-btn"
                    ${v.val === "退回修改" ? 'data-interaction-id="mnt-rev-return-dialog"' : ""}
                    data-set-verdict="${v.val}"
                    data-tone="${v.tone}"
                    aria-pressed="${item.verdict === v.val}">
              ${v.val}
            </button>
          `
            )
            .join("")}
        </div>
      </div>

      <div class="rubric-group" style="margin-top: 4px;">
        <div class="rubric-label">
          <span>最终评语</span>
          <span class="rubric-weight">必填</span>
        </div>
        <textarea class="review-textarea"
                  id="mentor-review-comment"
                  data-review-comment
                  placeholder="填写学术评价、修改要点，或点击中栏「引用」一键插入章节摘录...">${escapeHtml(item.comment)}</textarea>
      </div>
    </div>

    <div class="inspector-foot">
      <button type="button" class="cta-primary cta-lg" data-interaction-id="mnt-rev-save-next" data-save-review-next>
        ${ICONS.checkCircle}<span>保存并进入下一篇</span>
      </button>
      <button type="button" class="btn-subtle btn-lg" data-save-review-draft>
        <span>仅暂存草稿</span>
      </button>
    </div>
  `;
}

/* ===========================
   SECRETARY PAGES
   =========================== */

function renderSecretaryBoardPage() {
  const roster = state.secretary.roster;
  const total = roster.length;
  const submitted = roster.filter((r) => r.submitStatus === "submitted").length;
  const reviewed = roster.filter((r) => r.reviewStatus === "done").length;
  const zeroFormat = roster.filter((r) => r.snapshotAuto === 0).length;

  const filtered = roster.filter((r) => {
    if (state.secretary.filterStatus === "pending_review") {
      return r.reviewStatus === "pending" || r.reviewStatus === "draft" || r.anomaly === "overdue";
    }
    if (state.secretary.filterStatus === "done") return r.reviewStatus === "done";
    if (state.secretary.filterStatus === "unsubmitted") return r.submitStatus !== "submitted";
    return true;
  });

  return `
    <div class="board-page">
      <header class="doc-header">
        <div class="doc-eyebrow">
          ${ICONS.table}
          <span>任务实时看板</span>
          <span>·</span>
          <span class="mono">规范 ${state.task.specVersion}</span>
          <span>·</span>
          <span class="mono">截止 ${state.task.submitDeadline}</span>
        </div>
        <h1 class="doc-title">${escapeHtml(state.task.title)}</h1>
      </header>

      <div class="kpi-strip">
        <div class="kpi-tile">
          <div class="kpi-label">已认领任务</div>
          <div class="kpi-val tabular">${total} / ${total}</div>
          <div class="kpi-bar"><div class="kpi-bar-fill" data-tone="ok" style="width:100%"></div></div>
          <div class="kpi-sub tabular">认领率 100%</div>
        </div>
        <div class="kpi-tile">
          <div class="kpi-label">已正式提交</div>
          <div class="kpi-val tabular">${submitted} / ${total}</div>
          <div class="kpi-bar"><div class="kpi-bar-fill" style="width:${Math.round((submitted / total) * 100)}%"></div></div>
          <div class="kpi-sub tabular">提交率 ${Math.round((submitted / total) * 100)}% · 1 人逾期</div>
        </div>
        <div class="kpi-tile">
          <div class="kpi-label">导师已完成终评</div>
          <div class="kpi-val tabular">${reviewed} / ${submitted}</div>
          <div class="kpi-bar"><div class="kpi-bar-fill" style="width:${submitted ? Math.round((reviewed / submitted) * 100) : 0}%"></div></div>
          <div class="kpi-sub tabular">待终评 ${submitted - reviewed} 篇</div>
        </div>
        <div class="kpi-tile">
          <div class="kpi-label">交付快照格式清零</div>
          <div class="kpi-val tabular">${zeroFormat} / ${submitted}</div>
          <div class="kpi-bar"><div class="kpi-bar-fill" data-tone="ok" style="width:${submitted ? Math.round((zeroFormat / submitted) * 100) : 0}%"></div></div>
          <div class="kpi-sub">仅统计正式交付（草稿隐私隔离）</div>
        </div>
      </div>

      <div class="toolbar-row">
        <div class="filter-pills" role="group" aria-label="按交付与终评状态筛选">
          <button type="button" class="filter-pill" data-sec-filter="all" aria-pressed="${state.secretary.filterStatus === "all"}">全部 <span class="tabular">${total}</span></button>
          <button type="button" class="filter-pill" data-interaction-id="sec-board-filter-pending" data-sec-filter="pending_review" aria-pressed="${state.secretary.filterStatus === "pending_review"}">${ICONS.filter}<span>待终评 / 异常</span></button>
          <button type="button" class="filter-pill" data-sec-filter="unsubmitted" aria-pressed="${state.secretary.filterStatus === "unsubmitted"}">未提交</button>
          <button type="button" class="filter-pill" data-sec-filter="done" aria-pressed="${state.secretary.filterStatus === "done"}">已终评</button>
        </div>
        <span class="nav-item-meta tabular">显示 ${filtered.length} / ${total} 条交付记录</span>
      </div>

      <div class="notion-table-wrap">
        <table class="notion-table">
          <thead>
            <tr>
              <th>学生</th>
              <th>班级 · 导师</th>
              <th>正式交付状态</th>
              <th>交付格式项</th>
              <th>终评进度</th>
              <th>终评结论</th>
              <th>异常处置</th>
            </tr>
          </thead>
          <tbody>
            ${filtered
              .map((r) => {
                const subTone = r.submitStatus === "overdue" ? "danger" : r.submitStatus === "submitted" ? "accent" : "muted";
                const revTone = r.reviewStatus === "done" ? "ok" : r.reviewStatus === "draft" ? "accent" : r.reviewStatus === "pending" ? "warn" : "muted";
                return `
                  <tr data-anomaly="${r.anomaly}">
                    <td data-label="学生">
                      <div class="cell-primary">${escapeHtml(r.student)}</div>
                      <div class="cell-sub mono">${r.studentNo}</div>
                    </td>
                    <td data-label="班级 · 导师">${escapeHtml(r.className)} · ${escapeHtml(r.mentor)}</td>
                    <td data-label="正式交付状态">
                      <span class="status-inline" data-tone="${subTone}">
                        <span class="status-dot" data-tone="${subTone}"></span>
                        <span>${escapeHtml(r.submitLabel)}${r.graceGranted ? "（已授宽限）" : ""}</span>
                      </span>
                    </td>
                    <td data-label="交付格式项">
                      ${
                        r.snapshotAuto === null
                          ? `<span class="cell-sub">${ICONS.lock} 草稿不可见</span>`
                          : `<span class="status-inline"><span class="status-dot" data-tone="${r.snapshotAuto === 0 ? "ok" : "warn"}"></span><span class="tabular">${r.snapshotAuto === 0 ? "0 项" : `${r.snapshotAuto} 项`}</span></span>`
                      }
                    </td>
                    <td data-label="终评进度">
                      <span class="status-inline">
                        <span class="status-dot" data-tone="${revTone}"></span>
                        <span>${escapeHtml(r.reviewLabel)}</span>
                      </span>
                    </td>
                    <td data-label="终评结论">
                      <span class="status-inline" data-tone="${r.verdict === "通过" ? "ok" : ""}">${escapeHtml(r.verdict)}</span>
                    </td>
                    <td data-label="异常处置">
                      ${
                        r.anomaly === "overdue" && !r.graceGranted
                          ? `<button type="button" class="btn-danger-ghost" data-interaction-id="sec-board-grant-grace" data-open-grace="${r.id}">${ICONS.clock}<span>授予宽限</span></button>`
                          : r.graceGranted
                            ? `<span class="status-inline" data-tone="ok">${ICONS.check}<span>宽限已生效</span></span>`
                            : `<span class="cell-sub">正常</span>`
                      }
                    </td>
                  </tr>
                `;
              })
              .join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

function renderSecretarySpecsPage() {
  return `
    <div class="board-page">
      <header class="doc-header">
        <div class="doc-eyebrow">${ICONS.sliders}<span>论文规范配置库</span></div>
        <h1 class="doc-title">规范模板与不可变快照</h1>
      </header>

      <div class="notion-table-wrap">
        <table class="notion-table">
          <thead>
            <tr><th>规范名称</th><th>版本</th><th>生效状态</th><th>启用规则</th><th>关联任务</th><th>变更摘要</th><th>操作</th></tr>
          </thead>
          <tbody>
            ${state.secretary.specRecords
              .map(
                (s, idx) => `
              <tr>
                <td data-label="规范名称"><div class="cell-primary">${escapeHtml(s.name)}</div><div class="cell-sub mono">${s.id}</div></td>
                <td data-label="版本" class="mono">${s.version}</td>
                <td data-label="生效状态">
                  <span class="status-inline">
                    <span class="status-dot" data-tone="${s.status === "frozen" ? "ok" : s.status === "active" ? "accent" : "muted"}"></span>
                    <span>${s.status === "frozen" ? "任务已冻结" : s.status === "active" ? "可用模板" : "草稿"}</span>
                  </span>
                </td>
                <td data-label="启用规则" class="tabular">${s.rulesEnabled} 条</td>
                <td data-label="关联任务" class="tabular">${s.activeTasks} 项</td>
                <td data-label="变更摘要">${escapeHtml(s.note)}</td>
                <td data-label="操作">
                  <button type="button"
                          class="btn-subtle"
                          ${idx === 0 ? 'data-interaction-id="sec-spec-upgrade-dialog"' : ""}
                          data-open-dialog="upgrade-spec">
                    ${ICONS.plus}<span>升版新快照</span>
                  </button>
                </td>
              </tr>
            `
              )
              .join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

/* ===========================
   TOPBAR & MAIN SHELL
   =========================== */

function renderTopbar() {
  const stats = getStudentStats();
  const activeVer = state.student.versions.find((v) => v.id === state.student.activeVersion) || state.student.versions[0];
  const mStats = getMentorStats();
  const activeReview = state.mentor.queue.find((q) => q.id === state.mentor.activeQueueId) || state.mentor.queue[0];

  let leftHtml = "";
  let rightHtml = "";

  if (route.role === "student" && route.page === "workspace") {
    leftHtml = `
      <div class="breadcrumb">
        <span class="breadcrumb-prefix">论文工作空间</span>
        <span class="breadcrumb-prefix">/</span>
        <span class="breadcrumb-doc">${escapeHtml(state.student.paperTitle)}</span>
      </div>
      <button type="button" class="version-trigger mono" id="version-trigger-btn" data-interaction-id="stu-ws-version-popover" popovertarget="version-popover" title="切换查看版本链">
        <span>${activeVer.id}</span>${ICONS.chevronDown}
      </button>
    `;
    rightHtml = `
      <div class="dual-spine" aria-label="自动检测与最终评审双轨状态">
        <button type="button" class="spine-segment" data-filter-track="auto" title="自动格式检测（辅助排错）">
          <span class="status-dot" data-tone="${stats.autoOpen > 0 ? "auto" : "ok"}"></span>
          <span class="tabular">检测 ${stats.autoOpen > 0 ? `${stats.autoOpen} 待修` : "已清零"}</span>
        </button>
        <span class="topbar-sep" aria-hidden="true"></span>
        <button type="button" class="spine-segment" data-interaction-id="stu-ws-submit-dialog" data-open-dialog="submit" title="导师最终评审状态">
          <span class="status-dot" data-tone="${state.student.formalSubmitted ? "ok" : "muted"}"></span>
          <span>终评 ${state.student.formalSubmitted ? "待导师评" : "未提交"}</span>
        </button>
      </div>
      <button type="button" class="icon-btn-pill" id="spec-trigger-btn" data-interaction-id="stu-ws-spec-popover" popovertarget="spec-popover" title="冻结规范快照 ${activeVer.spec}">
        ${ICONS.shieldCheck}<span class="spec-label-text mono">${activeVer.spec}</span>
      </button>
      <button type="button" class="icon-btn" data-toast="已开始下载 ${escapeHtml(activeVer.file)}" title="下载原件" aria-label="下载论文原件">${ICONS.download}</button>
      <button type="button" class="cta-primary" data-interaction-id="stu-ws-upload-dialog" data-open-dialog="upload" title="上传新版本并执行自动复检">
        ${ICONS.upload}<span class="cta-label-text">上传新版本</span>
      </button>
      <button type="button" class="icon-btn" data-interaction-id="stu-ws-toggle-inspector" data-toggle-inspector aria-pressed="${!ui.inspectorCollapsed}" title="切换批注栏" aria-label="切换批注栏">
        ${ICONS.panelRight}
      </button>
    `;
  } else if (route.role === "student") {
    const title = route.page === "todo" ? "待办事项" : "任务规范与模板";
    leftHtml = `<div class="breadcrumb"><span class="breadcrumb-prefix">学生工作台</span><span class="breadcrumb-prefix">/</span><span class="breadcrumb-doc">${title}</span></div>`;
    rightHtml = `
      <button type="button" class="icon-btn-pill" id="spec-trigger-btn" popovertarget="spec-popover">${ICONS.shieldCheck}<span class="spec-label-text mono">${state.task.specVersion}</span></button>
      <button type="button" class="cta-primary" data-nav-role="student" data-nav-page="workspace">${ICONS.fileText}<span class="cta-label-text">原文与批注</span></button>
    `;
  } else if (route.role === "mentor" && route.page === "review") {
    leftHtml = `
      <div class="breadcrumb">
        <span class="breadcrumb-prefix">连续终评</span>
        <span class="breadcrumb-prefix">/</span>
        <span class="breadcrumb-doc">${escapeHtml(activeReview.student)} · ${escapeHtml(activeReview.title)}</span>
      </div>
    `;
    rightHtml = `
      <span class="icon-btn-pill mono" style="cursor:default;">进度 ${mStats.done}/${mStats.total}</span>
      <button type="button" class="icon-btn" data-toast="已开始下载 ${escapeHtml(activeReview.student)} 定稿原件 ${activeReview.version}.docx" title="下载定稿原件" aria-label="下载定稿原件">${ICONS.download}</button>
      <button type="button" class="icon-btn" data-toggle-inspector aria-pressed="${!ui.inspectorCollapsed}" title="切换评审表" aria-label="切换评审表">${ICONS.panelRight}</button>
    `;
  } else if (route.role === "mentor") {
    leftHtml = `<div class="breadcrumb"><span class="breadcrumb-prefix">导师工作台</span><span class="breadcrumb-prefix">/</span><span class="breadcrumb-doc">待办与指导进度</span></div>`;
    rightHtml = `
      <button type="button" class="icon-btn-pill" id="spec-trigger-btn" popovertarget="spec-popover">${ICONS.shieldCheck}<span class="spec-label-text mono">${state.task.specVersion}</span></button>
      <button type="button" class="cta-primary" data-nav-role="mentor" data-nav-page="review">${ICONS.graduationCap}<span class="cta-label-text">连续终评</span></button>
    `;
  } else if (route.role === "secretary" && route.page === "board") {
    leftHtml = `<div class="breadcrumb"><span class="breadcrumb-prefix">教秘工作台</span><span class="breadcrumb-prefix">/</span><span class="breadcrumb-doc">任务实时看板</span></div>`;
    rightHtml = `
      <button type="button" class="icon-btn-pill" data-nav-role="secretary" data-nav-page="specs">${ICONS.sliders}<span class="spec-label-text">规范版本</span></button>
      <button type="button" class="cta-primary" data-interaction-id="sec-board-export-csv" data-toast="已导出与实时看板同口径的汇总 CSV（7 条交付记录）">${ICONS.download}<span class="cta-label-text">导出 CSV</span></button>
    `;
  } else {
    leftHtml = `<div class="breadcrumb"><span class="breadcrumb-prefix">教秘工作台</span><span class="breadcrumb-prefix">/</span><span class="breadcrumb-doc">规范配置与快照</span></div>`;
    rightHtml = `
      <button type="button" class="cta-primary" data-open-dialog="upgrade-spec">${ICONS.plus}<span class="cta-label-text">升版新快照</span></button>
    `;
  }

  return `
    <header class="ws-topbar">
      <div class="topbar-left">
        <button type="button" class="icon-btn mobile-menu-btn" data-open-mobile-sidebar title="打开导航" aria-label="打开导航">
          ${ICONS.menu}
        </button>
        ${
          ui.sidebarCollapsed
            ? `<button type="button" class="icon-btn desktop-sidebar-toggle" data-toggle-sidebar title="展开侧栏" aria-label="展开侧栏">${ICONS.panelLeft}</button>`
            : ""
        }
        ${leftHtml}
      </div>
      <div class="topbar-right">${rightHtml}</div>
    </header>
  `;
}

function renderMainContent() {
  if (route.role === "student") {
    if (route.page === "todo") return renderStudentTodoPage();
    if (route.page === "materials") return renderStudentMaterialsPage();
    return renderStudentWorkspaceCanvas();
  }
  if (route.role === "mentor") {
    if (route.page === "todo") return renderMentorTodoPage();
    return renderMentorReviewCanvas();
  }
  if (route.page === "specs") return renderSecretarySpecsPage();
  return renderSecretaryBoardPage();
}

function renderRightInspector() {
  if (route.role === "student" && route.page === "workspace") return renderStudentInspector();
  if (route.role === "mentor" && route.page === "review") return renderMentorInspector();
  return "";
}

function renderPopovers() {
  const versionPop = document.getElementById("version-popover");
  if (versionPop) {
    versionPop.innerHTML = `
      <div class="pop-title">不可变论文版本链</div>
      ${state.student.versions
        .map(
          (v) => `
        <button type="button" class="pop-row" data-select-version="${v.id}">
          <div>
            <div><strong class="mono">${v.id}</strong> · ${escapeHtml(v.file)}</div>
            <div class="pop-row-sub mono">${v.at} · 规范 ${v.spec} · ${v.pages}p</div>
          </div>
          ${state.student.activeVersion === v.id ? ICONS.check : ""}
        </button>
      `
        )
        .join("")}
    `;
  }

  const specPop = document.getElementById("spec-popover");
  if (specPop) {
    specPop.innerHTML = `
      <div class="pop-title">任务冻结规范快照 · ${state.task.specVersion}</div>
      <div class="pop-kv"><span>正文与行距</span><span class="mono">宋体 12pt · 1.5x</span></div>
      <div class="pop-kv"><span>图表题注</span><span>图下表上 · 黑体五号</span></div>
      <div class="pop-kv"><span>参考文献</span><span class="mono">GB/T 7714-2015</span></div>
      <div class="pop-kv"><span>规则引擎</span><span class="tabular">21 条启用 · 规则书聚合</span></div>
      <div class="pop-kv"><span>版本状态</span><span style="color: var(--status-ok); font-weight: 500;">发布已冻结</span></div>
    `;
  }
}

function renderDemoHarness() {
  const root = document.getElementById("demo-harness-root");
  if (!root) return;
  if (isCaptureMode) {
    root.innerHTML = "";
    return;
  }
  root.innerHTML = `
    <div class="demo-harness-pill" data-demo-harness role="group" aria-label="预览角色切换">
      <button type="button" class="demo-role-btn" data-switch-role="student" aria-pressed="${route.role === "student"}">学生</button>
      <button type="button" class="demo-role-btn" data-switch-role="mentor" aria-pressed="${route.role === "mentor"}">导师</button>
      <button type="button" class="demo-role-btn" data-switch-role="secretary" aria-pressed="${route.role === "secretary"}">教秘</button>
    </div>
  `;
}

function render() {
  const app = document.getElementById("app");
  const user = state.users[route.role];
  const withInspector = hasRightInspector();

  app.innerHTML = `
    <div class="ws-shell"
         data-has-inspector="${withInspector}"
         data-sidebar-collapsed="${ui.sidebarCollapsed}"
         data-inspector-collapsed="${withInspector ? ui.inspectorCollapsed : true}">

      <aside class="ws-sidebar" aria-label="工作台侧栏">
        <div class="sidebar-head">
          <span class="ws-brand">
            <span class="ws-brand-mark">${ICONS.brand}</span>
            <span class="ws-brand-name">${escapeHtml(state.task.shortTitle)}</span>
          </span>
          <button type="button" class="icon-btn desktop-sidebar-toggle" data-toggle-sidebar title="收起侧栏" aria-label="收起侧栏">
            ${ICONS.panelLeft}
          </button>
        </div>
        <div class="sidebar-scroll scroller">
          ${renderSidebarContent()}
        </div>
        <div class="sidebar-foot">
          <div class="user-chip">
            <span class="avatar ${route.role === "mentor" ? "avatar-mentor" : ""}">${escapeHtml(user.name[0])}</span>
            <div class="user-meta">
              <div class="user-name">${escapeHtml(user.name)}</div>
              <div class="user-sub">${escapeHtml(user.sub)}</div>
            </div>
          </div>
          <button type="button" class="icon-btn" popovertarget="spec-popover" title="查看冻结规范快照 ${state.task.specVersion}" aria-label="查看规范快照">
            ${ICONS.shieldCheck}
          </button>
        </div>
      </aside>

      <main class="ws-main">
        ${renderTopbar()}
        <div class="doc-scroller scroller" id="doc-scroller">
          ${renderMainContent()}
        </div>
      </main>

      ${withInspector ? `<aside class="ws-inspector" aria-label="右侧检查器">${renderRightInspector()}</aside>` : ""}
    </div>
  `;

  renderPopovers();
  renderDemoHarness();
  const mobileBody = document.getElementById("mobile-sidebar-body");
  if (mobileBody) mobileBody.innerHTML = renderSidebarContent();
}

/* ===========================
   NATIVE MODAL DIALOGS
   =========================== */

function openDialog(kind, payload = null) {
  const dialog = document.getElementById("ws-dialog");
  const title = document.getElementById("ws-dialog-title");
  const body = document.getElementById("ws-dialog-body");
  const stats = getStudentStats();

  if (kind === "upload") {
    title.textContent = "上传新版本并复检";
    body.innerHTML = `
      <div class="dropzone">
        ${ICONS.upload}
        <strong style="color: var(--text-primary);">拖入 .docx / .pdf 生成新版本</strong>
        <span style="font-size: 12px; color: var(--text-muted);">自动按规范快照 ${state.task.specVersion} 执行检测，已修复项自动关闭</span>
      </div>
      <div class="dialog-actions">
        <button type="button" class="btn-subtle" data-interaction-id="stu-ws-sim-parse-error" data-sim-parse-error>模拟损坏文件（解析失败）</button>
        <button type="button" class="cta-primary" data-sim-upload-v4>${ICONS.upload}<span>模拟上传 v4（修复 2 项）</span></button>
      </div>
    `;
  } else if (kind === "submit") {
    title.textContent = state.student.formalSubmitted ? "正式交付快照状态" : "确认正式提交论文";
    body.innerHTML = state.student.formalSubmitted
      ? `
        <div>已固化正式交付快照 <strong>#${state.student.formalSubmitted.seq}</strong>（锁定版本 <span class="mono">${state.student.formalSubmitted.version}</span>，提交时间 <span class="mono">${state.student.formalSubmitted.at}</span>）。</div>
        <div>当前状态：已进入陈明远导师连续终评队列。后续再上传草稿版本不会修改本次正式交付快照。</div>
        <div class="dialog-actions"><button type="button" class="cta-primary" data-close-dialog>知道了</button></div>
      `
      : `
        <div>即将锁定当前版本 <strong class="mono">${state.student.activeVersion}</strong>（规范快照 <span class="mono">${state.task.specVersion}</span>）为不可变正式交付快照。</div>
        <div>当前尚余 <strong class="tabular">${stats.autoOpen}</strong> 项自动格式问题与 <strong class="tabular">${stats.manualOpen}</strong> 项导师指导问题未关闭；按任务软约束允许提交，未关闭摘要将如实记入交付快照。</div>
        <div class="dialog-actions">
          <button type="button" class="btn-subtle" data-close-dialog>取消</button>
          <button type="button" class="cta-primary" data-confirm-submit>${ICONS.checkCircle}<span>确认正式提交</span></button>
        </div>
      `;
  } else if (kind === "new-issue") {
    title.textContent = "发起导师人工评审 Issue";
    body.innerHTML = `
      <div class="form-field">
        <label for="ni-student">关联学生与版本</label>
        <input id="ni-student" class="form-input" value="林嘉禾 · 当前草稿 v3" readonly />
      </div>
      <div class="form-field">
        <label for="ni-loc">章节 / 页码定位</label>
        <input id="ni-loc" class="form-input" value="第 4.3 节 · p.46" />
      </div>
      <div class="form-field">
        <label for="ni-desc">指导意见</label>
        <textarea id="ni-desc" class="review-textarea" style="min-height:76px;">请补充在 BraTS2023 验证集上的单样本推理显存与延迟对比。</textarea>
      </div>
      <div class="dialog-actions">
        <button type="button" class="btn-subtle" data-close-dialog>取消</button>
        <button type="button" class="cta-primary" data-confirm-new-issue>${ICONS.plus}<span>创建 Issue</span></button>
      </div>
    `;
  } else if (kind === "return-confirm") {
    const item = state.mentor.queue.find((q) => q.id === state.mentor.activeQueueId) || state.mentor.queue[0];
    title.textContent = "确认退回修改并解锁重交";
    body.innerHTML = `
      <div>即将把 <strong>${escapeHtml(item.student)}</strong> 的正式交付快照 #1（<span class="mono">${item.version}</span>）标记为<strong>退回修改</strong>。</div>
      <div>系统将保留本次终评记录作为历史依据，并向学生工作空间解锁单层重交入口；学生修改重交后将自动回到你的终评队列。</div>
      <div class="dialog-actions">
        <button type="button" class="btn-subtle" data-close-dialog>取消</button>
        <button type="button" class="cta-primary" data-confirm-return>${ICONS.rotateCcw}<span>确认退回并下一篇</span></button>
      </div>
    `;
  } else if (kind === "grace") {
    const r = state.secretary.roster.find((x) => x.id === payload) || state.secretary.roster[state.secretary.roster.length - 1];
    title.textContent = "授予逾期宽限提交权限";
    body.innerHTML = `
      <div>学生：<strong>${escapeHtml(r.student)}</strong>（<span class="mono">${r.studentNo}</span> · ${escapeHtml(r.className)}）</div>
      <div class="form-field">
        <label for="grace-deadline">宽限截止时间</label>
        <input id="grace-deadline" class="form-input mono" value="2026-12-23 23:59" />
      </div>
      <div class="form-field">
        <label for="grace-reason">授权事由（记入审计轨迹）</label>
        <input id="grace-reason" class="form-input" value="病假审批通过，允许延期 3 天补交并强制标记「逾期」" />
      </div>
      <div class="dialog-actions">
        <button type="button" class="btn-subtle" data-close-dialog>取消</button>
        <button type="button" class="cta-primary" data-confirm-grace="${r.id}">${ICONS.clock}<span>确认授予宽限</span></button>
      </div>
    `;
  } else if (kind === "upgrade-spec") {
    title.textContent = "规范升版生成新快照";
    body.innerHTML = `
      <div>基于 <strong>软件工程硕士学位论文标准（v1.1）</strong> 生成不可变新版本 <strong class="mono">v1.2</strong>。</div>
      <div>已完成的终评与历史正式交付快照永久保留 <span class="mono">v1.1</span> 判定依据；未提交工作空间可复用已有解析快照免重传重判。</div>
      <div class="form-field">
        <label for="spec-note">v1.2 修订说明</label>
        <input id="spec-note" class="form-input" value="补充致谢与附录页码连续性校验项" />
      </div>
      <div class="dialog-actions">
        <button type="button" class="btn-subtle" data-close-dialog>取消</button>
        <button type="button" class="cta-primary" data-confirm-upgrade-spec>${ICONS.shieldCheck}<span>发布 v1.2 快照</span></button>
      </div>
    `;
  }
  dialog.showModal();
}

function selectStudentIssue(issueId, source = "doc") {
  state.student.selectedIssueId = issueId;
  if (ui.inspectorCollapsed) ui.inspectorCollapsed = false;
  render();
  window.requestAnimationFrame(() => {
    if (source === "inspector") {
      document.getElementById(`anchor-${issueId}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    } else if (source === "doc") {
      document.getElementById(`thread-${issueId}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
    }
  });
}

/* ===========================
   EVENTS
   =========================== */

document.addEventListener("click", (e) => {
  const switchRole = e.target.closest("[data-switch-role]");
  if (switchRole) {
    navigate(switchRole.dataset.switchRole, DEFAULT_PAGE[switchRole.dataset.switchRole]);
    return;
  }

  const navBtn = e.target.closest("[data-nav-role]");
  if (navBtn) {
    document.getElementById("mobile-sidebar-dialog")?.close();
    navigate(navBtn.dataset.navRole, navBtn.dataset.navPage);
    return;
  }

  if (e.target.closest("[data-toggle-sidebar]")) {
    ui.sidebarCollapsed = !ui.sidebarCollapsed;
    render();
    return;
  }

  if (e.target.closest("[data-toggle-inspector]")) {
    ui.inspectorCollapsed = !ui.inspectorCollapsed;
    render();
    return;
  }

  if (e.target.closest("[data-open-mobile-sidebar]")) {
    document.getElementById("mobile-sidebar-dialog")?.showModal();
    return;
  }

  const jump = e.target.closest("[data-jump-section]");
  if (jump) {
    document.getElementById("mobile-sidebar-dialog")?.close();
    if (jump.dataset.jumpIssue) state.student.selectedIssueId = jump.dataset.jumpIssue;
    render();
    window.requestAnimationFrame(() => {
      document.getElementById(jump.dataset.jumpSection)?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    return;
  }

  const anchor = e.target.closest("[data-anchor-issue]");
  if (anchor) {
    selectStudentIssue(anchor.dataset.anchorIssue, "doc");
    return;
  }

  const filterBtn = e.target.closest("[data-filter-track]");
  if (filterBtn) {
    state.student.filterTrack = filterBtn.dataset.filterTrack;
    if (ui.inspectorCollapsed) ui.inspectorCollapsed = false;
    render();
    return;
  }

  if (e.target.closest("[data-toggle-resolved]")) {
    state.student.hideResolved = !state.student.hideResolved;
    render();
    return;
  }

  const recheckBtn = e.target.closest("[data-request-recheck]");
  if (recheckBtn) {
    const issue = state.student.issues.find((i) => i.id === recheckBtn.dataset.requestRecheck);
    if (issue) {
      issue.status = "pending_mentor";
      issue.statusLabel = "待导师复核";
      render();
      showToast("已标记为待导师复核");
    }
    return;
  }

  const verBtn = e.target.closest("[data-select-version]");
  if (verBtn) {
    state.student.activeVersion = verBtn.dataset.selectVersion;
    document.getElementById("version-popover")?.hidePopover?.();
    document.getElementById("mobile-sidebar-dialog")?.close();
    if (route.page !== "workspace") route.page = "workspace";
    render();
    showToast(`已切换预览 ${state.student.activeVersion}`);
    return;
  }

  const dialogBtn = e.target.closest("[data-open-dialog]");
  if (dialogBtn) {
    document.getElementById("mobile-sidebar-dialog")?.close();
    openDialog(dialogBtn.dataset.openDialog);
    return;
  }

  const graceBtn = e.target.closest("[data-open-grace]");
  if (graceBtn) {
    openDialog("grace", graceBtn.dataset.openGrace);
    return;
  }

  if (e.target.closest("[data-close-dialog]")) {
    document.getElementById("ws-dialog")?.close();
    return;
  }

  if (e.target.closest("[data-sim-upload-v4]")) {
    if (!state.student.versions.some((v) => v.id === "v4")) {
      state.student.versions.unshift({ id: "v4", file: "林嘉禾_医学影像分割_v4.docx", at: "12-06 07:15", pages: 68, parseStatus: "ok", autoOpen: 1, spec: "v1.1" });
    }
    state.student.activeVersion = "v4";
    state.student.parseErrorNotice = null;
    for (const id of ["ISS-102", "ISS-103"]) {
      const it = state.student.issues.find((i) => i.id === id);
      if (it) {
        it.status = "resolved";
        it.statusLabel = "v4 已自动关闭";
        it.clusterText = "已验证归零";
      }
    }
    document.getElementById("ws-dialog")?.close();
    render();
    showToast("v4 检测完成：2 项格式问题已自动关闭");
    return;
  }

  if (e.target.closest("[data-sim-parse-error]")) {
    state.student.parseErrorNotice = {
      title: "本次上传解析失败（文件已加密或损坏）",
      detail: "已保留上一有效版本 v3 与全部已有批注记录，请导出未加密 .docx 后重试。",
    };
    document.getElementById("ws-dialog")?.close();
    render();
    return;
  }

  if (e.target.closest("[data-dismiss-error]")) {
    state.student.parseErrorNotice = null;
    render();
    return;
  }

  if (e.target.closest("[data-confirm-submit]")) {
    const stats = getStudentStats();
    state.student.formalSubmitted = { seq: 1, version: state.student.activeVersion, at: "2026-12-06 07:16", openCount: stats.totalOpen };
    document.getElementById("ws-dialog")?.close();
    render();
    showToast(`已正式提交 ${state.student.activeVersion}`);
    return;
  }

  if (e.target.closest("[data-confirm-new-issue]")) {
    document.getElementById("ws-dialog")?.close();
    showToast("已为林嘉禾创建人工评审 Issue");
    return;
  }

  // Mentor review queue & scoring
  const queueBtn = e.target.closest("[data-select-queue]");
  if (queueBtn) {
    state.mentor.activeQueueId = queueBtn.dataset.selectQueue;
    document.getElementById("mobile-sidebar-dialog")?.close();
    render();
    return;
  }

  const jumpRev = e.target.closest("[data-jump-review]");
  if (jumpRev) {
    state.mentor.activeQueueId = jumpRev.dataset.jumpReview;
    navigate("mentor", "review");
    return;
  }

  const quoteBtn = e.target.closest("[data-quote-text]");
  if (quoteBtn) {
    const item = state.mentor.queue.find((q) => q.id === state.mentor.activeQueueId);
    if (item) {
      const addition = quoteBtn.dataset.quoteText;
      item.comment = item.comment ? `${item.comment}\n- ${addition}` : `- ${addition}`;
      if (item.status === "pending") {
        item.status = "draft";
        item.statusLabel = "评审草稿";
      }
      render();
      showToast("已引用至右侧终评评语");
    }
    return;
  }

  const scoreBtn = e.target.closest("[data-score-dim]");
  if (scoreBtn) {
    const item = state.mentor.queue.find((q) => q.id === state.mentor.activeQueueId);
    if (item) {
      item.scores[scoreBtn.dataset.scoreDim] = scoreBtn.dataset.scoreVal;
      if (item.status === "pending") {
        item.status = "draft";
        item.statusLabel = "评审草稿";
      }
      render();
    }
    return;
  }

  const verdictBtn = e.target.closest("[data-set-verdict]");
  if (verdictBtn) {
    const item = state.mentor.queue.find((q) => q.id === state.mentor.activeQueueId);
    if (item) {
      item.verdict = verdictBtn.dataset.setVerdict;
      if (item.status === "pending") {
        item.status = "draft";
        item.statusLabel = "评审草稿";
      }
      render();
      if (item.verdict === "退回修改") {
        openDialog("return-confirm");
      }
    }
    return;
  }

  if (e.target.closest("[data-confirm-return]")) {
    const item = state.mentor.queue.find((q) => q.id === state.mentor.activeQueueId);
    if (item) {
      item.status = "done";
      item.statusLabel = "已退回";
      const next = state.mentor.queue.find((q) => q.status !== "done");
      if (next) state.mentor.activeQueueId = next.id;
    }
    document.getElementById("ws-dialog")?.close();
    render();
    showToast("已退回修改并自动切换至下一篇");
    return;
  }

  if (e.target.closest("[data-save-review-next]")) {
    const item = state.mentor.queue.find((q) => q.id === state.mentor.activeQueueId);
    if (item) {
      if (!item.verdict) item.verdict = "通过";
      if (!item.comment.trim()) item.comment = "论文方法与实验验证完整，同意通过最终评审。";
      item.status = "done";
      item.statusLabel = "已终评";
      const rosterRow = state.secretary.roster.find((r) => r.student === item.student);
      if (rosterRow) {
        rosterRow.reviewStatus = "done";
        rosterRow.reviewLabel = "已终评";
        rosterRow.verdict = item.verdict;
      }
      const next = state.mentor.queue.find((q) => q.status !== "done");
      if (next) state.mentor.activeQueueId = next.id;
      render();
      showToast("已保存终评并切换至下一篇");
    }
    return;
  }

  if (e.target.closest("[data-save-review-draft]")) {
    const item = state.mentor.queue.find((q) => q.id === state.mentor.activeQueueId);
    if (item && item.status === "pending") {
      item.status = "draft";
      item.statusLabel = "评审草稿";
      render();
    }
    showToast("评语与评分草稿已暂存");
    return;
  }

  // Secretary filters & dialogs
  const secFilter = e.target.closest("[data-sec-filter]");
  if (secFilter) {
    state.secretary.filterStatus = secFilter.dataset.secFilter;
    render();
    return;
  }

  const confirmGrace = e.target.closest("[data-confirm-grace]");
  if (confirmGrace) {
    const r = state.secretary.roster.find((x) => x.id === confirmGrace.dataset.confirmGrace);
    if (r) r.graceGranted = true;
    document.getElementById("ws-dialog")?.close();
    render();
    showToast("已授予逾期宽限并记入审计轨迹");
    return;
  }

  if (e.target.closest("[data-confirm-upgrade-spec]")) {
    state.secretary.specRecords.unshift({
      id: "SPEC-SE-MS-12",
      name: "软件工程硕士学位论文标准",
      version: "v1.2",
      status: "active",
      activeTasks: 0,
      rulesEnabled: 21,
      updatedAt: "2026-12-06",
      note: "补充致谢与附录页码连续性校验项（历史快照 v1.1 保持不变）",
    });
    document.getElementById("ws-dialog")?.close();
    render();
    showToast("已发布不可变规范新版本 v1.2");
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
    if (state.student.selectedIssueId !== id) {
      selectStudentIssue(id, "inspector");
    } else {
      document.getElementById(`anchor-${id}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }
});

document.addEventListener("input", (e) => {
  if (e.target.matches("[data-review-comment]")) {
    const item = state.mentor.queue.find((q) => q.id === state.mentor.activeQueueId);
    if (item) {
      item.comment = e.target.value;
    }
  }
});

document.addEventListener("keydown", (e) => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches("[data-anchor-issue]")) {
    e.preventDefault();
    selectStudentIssue(e.target.dataset.anchorIssue, "doc");
  }
});

document.addEventListener("submit", (e) => {
  const form = e.target.closest("[data-reply-form]");
  if (!form) return;
  e.preventDefault();
  const textarea = form.querySelector("textarea");
  const text = textarea.value.trim();
  if (!text) return;
  const issue = state.student.issues.find((i) => i.id === form.dataset.replyForm);
  if (issue) {
    issue.comments.push({ author: "林嘉禾", role: "学生", at: "刚刚", text });
    render();
    showToast("回复已发送");
  }
});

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

syncUrl();
render();
