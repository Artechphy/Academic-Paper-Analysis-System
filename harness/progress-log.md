---
doc_id: PROGRESS
layer: harness
title: 校园论文分析与协作平台 推进日志与实建架构
updated_at: "2026-12-10"
---

# progress-log — 校园论文分析与协作平台 推进日志与实建架构

> 面向人类的 10 秒全局视图：先看进度与实建架构，机器单行证据折叠在每个切片文末。

## 总体完成进度

| 切片 | 可见能力 | 已通过 | 固定分母 | 状态 |
| --- | --- | --- | --- | --- |
| S0 | 教秘发任务冻结快照、导师建班、学生认领并上传版本执行自动分析 | 8 | 8 | DONE |
| S4 | 上传论文后 WORM 写入 MongoDB Split（IR/产物/多态块）与本地渲染资产并提交 PG 指针，前端按页渲染正文/表格/插图并联动高亮 | 4 | 4 | DONE |
| S1 | 统一任务资料获取与自动纠错/导师人工 Issue 双轨并行闭环 | 2 | 2 | DONE |
| S5 | S1 关联验收：学生在任务内集中查阅与下载资料 | 1 | 1 | DONE |
| S2 | 学生正式交付固化快照、导师连续队列终评与教秘看板自动汇总导出 | 2 | 2 | DONE |
| S3 | 规范升版免重传重判、逾期宽限与三角色统一办事首页收敛 | 1 | 1 | DONE |
| S6 | S3 关联验收：规范升版发布新快照、展示差异并对未交稿免重传重判 | 1 | 1 | DONE |
| S7 | V2.1-S1 原生 PDF 分片阅读、归一化 pdf_bbox 双轨批注与虚拟化画布双向联动 | 4 | 4 | DONE |
| S8 | V2.1-S2 工作空间 SSE 实时事件流、PostgreSQL LISTEN/NOTIFY 跨进程事务广播、Last-Event-ID 断线重连与双浏览器会话无刷新协作同步 | 4 | 4 | DONE |
| S9 | V2.1-S3 0015多轮盲审数据模型、冲突回避确定性抽签、双盲脱敏原件流与连续终评队列 | 4 | 4 | DONE |
| S10 | V2.1-S4 多评委分歧仲裁、教秘多轮汇总看板导出、自定义评分权重与 PDF 边角解析增强 | 4 | 4 | DONE |

## 当前实建 UML

> 闭片时就地刷新；实线=已跑通并绑定真实路径，虚线=占位/待建。纯内部重构不改图。

决策问题：记录 S3/S6 完整 v2.0 实建架构（PG 18 不可变规范升版/正式交付/终评/宽限审计表 + MongoDB 7.0 Split IR/产物/多态块 + 本地内容寻址资产 + 导师连续终评队列 + 教秘单一事实源看板导出 + 三角色统一待办首页与学生端隔离 DOCX 辅助入口）
绑定模块路径：MOD-AUTH@v1=backend/app/modules/auth,MOD-TASK@v1=backend/app/modules/tasks,MOD-SPACE@v1=backend/app/modules/workspaces,MOD-ANALYZER@v1=backend/app/engine,MOD-ISSUE@v1=backend/app/modules/issues,MOD-REVIEW@v1=backend/app/modules/reviews
关联边界规则：PR-01@v1,PR-02@v1,PR-03@v1,PR-04@v1,PR-05@v1,PR-06@v1,PR-UI-01@v1
```mermaid
flowchart LR
    AUTH["MOD-AUTH@v1 (backend/app/modules/auth)"] --> TASK["MOD-TASK@v1 (backend/app/modules/tasks)"]
    TASK --> SPACE["MOD-SPACE@v1 (backend/app/modules/workspaces)"]
    SPACE --> ANALYZER["MOD-ANALYZER@v1 (backend/app/engine/subsystem.py + render_blocks.py)"]
    ANALYZER --> MONGO["MongoDB 7.0 Split (backend/app/db/mongo_store.py)"]
    ANALYZER --> ASSETS["本地内容寻址资产 (backend/storage/render_assets)"]
    SPACE --> ISSUE["MOD-ISSUE@v1 (backend/app/modules/issues)"]
    ISSUE --> REVIEW["MOD-REVIEW@v1 (backend/app/modules/reviews)"]
```

## 分切片完成日志

<!-- 每个已闭片切片追加一条主记录：用户可见能力 → 本轮踩坑与修复 → 精炼验收证据 → 下一步；机器行放 <details> 折叠区 -->

### 基线同步（v1 旧套件 → 新套件 `agent-engineering v1.0` + `project-harness v3.0 Lite`）

- 现状基线：原 v1 个人论文分析工作台已完成解析器、21 条规则引擎、规则书聚合与修订工作台（2026-12-06 实测 `backend/.venv/bin/pytest -q` 204 passed, 0 failed），对应历史规格保存在根目录 `SPEC.md`、`PHASE5_SPEC.md` 与 `HANDOFF.md`。
- 本轮动作：完成新版平台级 `PRD.md`（v2.0），初始化 `docs/` 五份标准真源（全量 `draft`）与 `harness/` Lite 档治理骨架，注册 `GAP-01`~`GAP-04`（`S0`~`S3`）。
- 下一步：等待用户确认 `PRD.md` 第 17 节 6 项核心决策（`D-01`~`D-06`）与 **S0 冻结确认卡**，随后补齐 `S0` 设计契约并执行 `standard freeze --apply` 与 `harness bind`。

<!-- HARNESS:COMPLETE S0 -->
### S0

- 用户可见能力：教秘发任务冻结快照、导师建班、学生认领并上传版本执行自动分析
- 本轮问题与处理：按固定分母核对闭片条件。
- 证据：run-bb1a45d548364856a9cad4a1d46daceb
- 下一步：在候选树提交并复核证据。

<details>
<summary>闭片记录</summary>

`{"build_id":"build-643550c53c5af84e3ea2053b85e09987b99ab7731ca7f8c1369296de4f64c6d9","evidence":["run-bb1a45d548364856a9cad4a1d46daceb"],"slice":"S0","spec_rev":"1e6620720022ae1d168047481609762be8c4042aa2519a995774a5f3ff4c37a4","untested":[]}`

</details>

<!-- HARNESS:COMPLETE S4 -->
### S4

- 用户可见能力：上传论文后 WORM 写入 MongoDB Split（IR/产物/多态块）与本地渲染资产并提交 PG 指针，前端按页渲染正文/表格/插图并联动高亮
- 本轮问题与处理：按固定分母核对闭片条件。
- 证据：run-73d30494e84842da9a90d69f507003db, run-90c170e3dc3646739725e4b3cc1d1624, run-a2010c5c84d74b398d1e7748cf0de4d8, run-ff6bd986372348818af7e19de357c228
- 下一步：在候选树提交并复核证据。

<details>
<summary>闭片记录</summary>

`{"build_id":"build-95b42e787723cc46e9e824f8b2af0ab980338b274897aa24f48e8d6ab0e2d651","evidence":["run-73d30494e84842da9a90d69f507003db","run-90c170e3dc3646739725e4b3cc1d1624","run-a2010c5c84d74b398d1e7748cf0de4d8","run-ff6bd986372348818af7e19de357c228"],"slice":"S4","spec_rev":"c3bba1ca7eaf4a424da0c109bc58e659af83014d02a917d2d6a330c10327fb4c","untested":[]}`

</details>

<!-- HARNESS:COMPLETE S1 -->
### S1

- 用户可见能力：统一任务资料获取与自动纠错/导师人工 Issue 双轨并行闭环
- 本轮问题与处理：按固定分母核对闭片条件。
- 证据：run-b9295096de964dfea2d6ba2798f5307a, run-bdc8806549164e51b0c15d8b581bd7a9
- 下一步：在候选树提交并复核证据。

<details>
<summary>闭片记录</summary>

`{"build_id":"build-7a016d6872148cf3eaeaf300a463bc8135222dd23466559685b8fd474a6918b6","evidence":["run-b9295096de964dfea2d6ba2798f5307a","run-bdc8806549164e51b0c15d8b581bd7a9"],"slice":"S1","spec_rev":"03610b1c75cd394265809a315a9fb2f374e39c646e2dd6de45b348857828f1f4","untested":[]}`

</details>

<!-- HARNESS:COMPLETE S5 -->
### S5

- 用户可见能力：S1 关联验收：学生在任务内集中查阅与下载资料
- 本轮问题与处理：按固定分母核对闭片条件。
- 证据：run-6d6086a881cb49758a6a4b9a3eef783d
- 下一步：在候选树提交并复核证据。

<details>
<summary>闭片记录</summary>

`{"build_id":"build-7a016d6872148cf3eaeaf300a463bc8135222dd23466559685b8fd474a6918b6","evidence":["run-6d6086a881cb49758a6a4b9a3eef783d"],"slice":"S5","spec_rev":"030b484d6f5fe0f17c53abd25c52b65be30f850cf4e56d4f7ce71d64ac721db7","untested":[]}`

</details>

<!-- HARNESS:COMPLETE S2 -->
### S2

- 用户可见能力：学生正式交付固化快照、导师连续队列终评与教秘看板自动汇总导出
- 本轮问题与处理：按固定分母核对闭片条件。
- 证据：run-1a976b2d1d314a7b8f969165068cd7da, run-fb9bfbf81f4e4899a104e3cb5e864bae
- 下一步：在候选树提交并复核证据。

<details>
<summary>闭片记录</summary>

`{"build_id":"build-9b129184ca32eae2d36a7d82ca1ba2de2d12370a6b39c33218396d67e9586520","evidence":["run-1a976b2d1d314a7b8f969165068cd7da","run-fb9bfbf81f4e4899a104e3cb5e864bae"],"slice":"S2","spec_rev":"d39e39cdeba183aa74910778748ccace7ba3c64c915f1117c3613e596837c4b7","untested":[]}`

</details>

<!-- HARNESS:COMPLETE S3 -->
### S3

- 用户可见能力：规范升版免重传重判、逾期宽限与三角色统一办事首页收敛
- 本轮问题与处理：按固定分母核对闭片条件。
- 证据：run-9a742ef3cab44cee897de4e5bfc51dca
- 下一步：在候选树提交并复核证据。

<details>
<summary>闭片记录</summary>

`{"build_id":"build-db3449ff3be3a1e29c93af0619708fcb9b294e7f3f2dffbffe14318d61600203","evidence":["run-9a742ef3cab44cee897de4e5bfc51dca"],"slice":"S3","spec_rev":"e2bf201aeacc8d67406c11dd7078df8a242c1747dff4b4025cdee9ea371fb2a6","untested":[]}`

</details>

<!-- HARNESS:COMPLETE S6 -->
### S6

- 用户可见能力：S3 关联验收：规范升版发布新快照、展示差异并对未交稿免重传重判
- 本轮问题与处理：按固定分母核对闭片条件。
- 证据：run-be8e81e56ac14d4b9e05e1dbd2a7a6a9
- 下一步：在候选树提交并复核证据。

<details>
<summary>闭片记录</summary>

`{"build_id":"build-db3449ff3be3a1e29c93af0619708fcb9b294e7f3f2dffbffe14318d61600203","evidence":["run-be8e81e56ac14d4b9e05e1dbd2a7a6a9"],"slice":"S6","spec_rev":"eb68576cf74b52749a17440b816504979d0ad3f0d979c7ae90dd51b0c12dcc4d","untested":[]}`

</details>

<!-- HARNESS:COMPLETE S7 -->
### S7

- 用户可见能力：V2.1-S1 原生 PDF 分片阅读、归一化 pdf_bbox 双轨批注与虚拟化画布双向联动
- 本轮问题与处理：按固定分母核对闭片条件。
- 证据：run-752ac41ce3b14c6dba46e04f1a5357c2, run-9a3b0b144049446b97a33484e32efad9, run-a6cf2660ee074aad91a734f756003858, run-b359d7f204fb4af99d334d5e768659ee
- 下一步：在候选树提交并复核证据。

<details>
<summary>闭片记录</summary>

`{"build_id":"build-25ee02a67fc8b44b3fb9e31fe269bb22b973cc805e52471bbc5ff067cafdcff6","evidence":["run-752ac41ce3b14c6dba46e04f1a5357c2","run-9a3b0b144049446b97a33484e32efad9","run-a6cf2660ee074aad91a734f756003858","run-b359d7f204fb4af99d334d5e768659ee"],"slice":"S7","spec_rev":"636678a68ded4ae6e721e861f7cafb058059ed71df61145a69d9640e45d8528b","untested":[]}`

</details>

<!-- HARNESS:COMPLETE S8 -->
### S8

- 用户可见能力：V2.1-S2 工作空间 SSE 实时事件流、PostgreSQL LISTEN/NOTIFY 跨进程事务广播、Last-Event-ID 断线重连与双浏览器会话无刷新协作同步
- 本轮问题与处理：按固定分母核对闭片条件。
- 证据：run-0c85a7ea11f640a9afc2e74cfb4ed6ae, run-2dd366f53e214d428bae4770210219bd, run-a763b98a6bde49f7b3e857ddf554090c, run-ccc2841c38864b26b69a35d1a82c85fc
- 下一步：在候选树提交并复核证据。

<details>
<summary>闭片记录</summary>

`{"build_id":"build-e55be3669a1db0a815c414f8539e9aaa3c67cd3b1f7eb48a6bb84638da87a6b3","evidence":["run-0c85a7ea11f640a9afc2e74cfb4ed6ae","run-2dd366f53e214d428bae4770210219bd","run-a763b98a6bde49f7b3e857ddf554090c","run-ccc2841c38864b26b69a35d1a82c85fc"],"slice":"S8","spec_rev":"3dd7050209e7f4252016be4e0ba023fddbed2a0accb94bdd1d101114aea80136","untested":[]}`

</details>

<!-- HARNESS:COMPLETE S9 -->
### S9

- 用户可见能力：V2.1-S3 0015多轮盲审数据模型、冲突回避确定性抽签、双盲脱敏原件流与连续终评队列
- 本轮问题与处理：按固定分母核对闭片条件。
- 证据：run-526d3bc684344df199698bbe6ec5d6ee, run-5a01831d78d34baca3174b9b177b9cd8, run-67eb9690a93745a88b90cc5caaa75455, run-bdafe57e4db04069a123c1a08e7b9512
- 下一步：在候选树提交并复核证据。

<details>
<summary>闭片记录</summary>

`{"build_id":"build-91e24253dd91e7719db77846cb92dfd5466cf216a282c3fd3cc2ffaa3fd3bddd","evidence":["run-526d3bc684344df199698bbe6ec5d6ee","run-5a01831d78d34baca3174b9b177b9cd8","run-67eb9690a93745a88b90cc5caaa75455","run-bdafe57e4db04069a123c1a08e7b9512"],"slice":"S9","spec_rev":"5adcdeb97972f664d9ef640ce010d7e2c346be6194702e989d9180a8473bdf0d","untested":[]}`

</details>

<!-- HARNESS:COMPLETE S10 -->
### S10

- 用户可见能力：V2.1-S4 多评委分歧仲裁、教秘多轮汇总看板导出、自定义评分权重与 PDF 边角解析增强
- 本轮问题与处理：按固定分母核对闭片条件。
- 证据：run-5cce742e6dab4495b07c9b6ace9f26d9, run-8c5cca9cd6ad481f92a828fd8d1dae0c, run-8f70b567b82145bbab1f84ad403e6562, run-fd21cb3594d3466c9ec57fa23c7b7844
- 下一步：在候选树提交并复核证据。

<details>
<summary>闭片记录</summary>

`{"build_id":"build-bde8370f61af80695a01d1e3d29c6ae4155680889b98d6278e704218e624de66","evidence":["run-5cce742e6dab4495b07c9b6ace9f26d9","run-8c5cca9cd6ad481f92a828fd8d1dae0c","run-8f70b567b82145bbab1f84ad403e6562","run-fd21cb3594d3466c9ec57fa23c7b7844"],"slice":"S10","spec_rev":"40dfcbd7f3ae3dff5b3ecc7fe1e2e2f94d421d0c56376f77c0b34ee90d95fcec","untested":[]}`

</details>
