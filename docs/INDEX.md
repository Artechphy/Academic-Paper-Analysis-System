---
doc_id: INDEX
layer: standard
title: 论文分析系统 标准层总索引
updated_at: "2026-12-06"
---

# docs/INDEX — 论文分析系统 标准层自动索引

> 本文件由 `standard index --apply` 自动维护，独立自洽（不含任何 `harness/` 链接）。请勿手工修改托管槽内容。

## 1. 两跳阅读路径

<!-- HARNESS:SLOT:READING_PATHS:START -->
- 业务与验收：[REQUIREMENT.md](REQUIREMENT.md) → [FLOW.md](FLOW.md) → [CRITERIA.md](CRITERIA.md)
- 架构与设计：[ARCHITECTURE.md](ARCHITECTURE.md) → [DESIGN.md](DESIGN.md)
<!-- HARNESS:SLOT:READING_PATHS:END -->

## 2. 标准文档树与派生契约

<!-- HARNESS:SLOT:DOC_TREE:START -->
- [ARCHITECTURE.md](ARCHITECTURE.md)
- [REQUIREMENT.md](REQUIREMENT.md)
- [FLOW.md](FLOW.md)
- [DESIGN.md](DESIGN.md)
- [CRITERIA.md](CRITERIA.md)
- [standard.lock.json](standard.lock.json)
- [contracts/api/account-guidance.json](contracts/api/account-guidance.json)
- [contracts/api/auth-classes-v1.json](contracts/api/auth-classes-v1.json)
- [contracts/api/blind-review-rounds-v1.json](contracts/api/blind-review-rounds-v1.json)
- [contracts/api/issues.json](contracts/api/issues.json)
- [contracts/api/review-consensus-dashboard-v1.json](contracts/api/review-consensus-dashboard-v1.json)
- [contracts/api/task-materials.json](contracts/api/task-materials.json)
- [contracts/api/tasks-specs-v1.json](contracts/api/tasks-specs-v1.json)
- [contracts/api/workspace-run-history.json](contracts/api/workspace-run-history.json)
- [contracts/api/workspaces-events-stream-v1.json](contracts/api/workspaces-events-stream-v1.json)
- [contracts/api/workspaces-pdf-annotations-v1.json](contracts/api/workspaces-pdf-annotations-v1.json)
- [contracts/api/workspaces-render-v1.json](contracts/api/workspaces-render-v1.json)
- [contracts/api/workspaces-versions-v1.json](contracts/api/workspaces-versions-v1.json)
- [contracts/db/account-guidance-expand.json](contracts/db/account-guidance-expand.json)
- [contracts/db/issues.json](contracts/db/issues.json)
- [contracts/db/s0-5-polyglot-expand.json](contracts/db/s0-5-polyglot-expand.json)
- [contracts/db/s0-core-expand.json](contracts/db/s0-core-expand.json)
- [contracts/db/task-materials.json](contracts/db/task-materials.json)
- [contracts/db/v21-s3-blind-review-rounds.json](contracts/db/v21-s3-blind-review-rounds.json)
- [contracts/db/workspace-run-history.json](contracts/db/workspace-run-history.json)
- [contracts/dto/analyzer-boundary-v1.json](contracts/dto/analyzer-boundary-v1.json)
- [contracts/dto/blind-review-redaction-v1.json](contracts/dto/blind-review-redaction-v1.json)
- [contracts/dto/pdf-bbox-anchor-v1.json](contracts/dto/pdf-bbox-anchor-v1.json)
- [contracts/dto/review-consensus-v1.json](contracts/dto/review-consensus-v1.json)
- [contracts/event/workspace-events-v1.json](contracts/event/workspace-events-v1.json)
- [contracts/ui/frontend-v1.json](contracts/ui/frontend-v1.json)
<!-- HARNESS:SLOT:DOC_TREE:END -->

## 3. 标准 ID 与版本速查

<!-- HARNESS:SLOT:ID_GLOSSARY:START -->
| REF | 状态 | 声明 |
| --- | --- | --- |
| ADR-001@v1 | frozen | [DESIGN.md#adr-001-v1](DESIGN.md#adr-001-v1) |
| ADR-002@v1 | draft | [DESIGN.md#adr-002-v1](DESIGN.md#adr-002-v1) |
| ADR-003@v1 | frozen | [DESIGN.md#adr-003-v1](DESIGN.md#adr-003-v1) |
| ADR-004@v1 | frozen | [DESIGN.md#adr-004-v1](DESIGN.md#adr-004-v1) |
| ADR-005@v1 | frozen | [DESIGN.md#adr-005-v1](DESIGN.md#adr-005-v1) |
| ADR-006@v1 | frozen | [DESIGN.md#adr-006-v1](DESIGN.md#adr-006-v1) |
| ADR-007@v1 | frozen | [DESIGN.md#adr-007-v1](DESIGN.md#adr-007-v1) |
| API-001@v1 | frozen | [DESIGN.md#api-001-v1](DESIGN.md#api-001-v1) |
| API-002@v1 | frozen | [DESIGN.md#api-002-v1](DESIGN.md#api-002-v1) |
| API-003@v1 | frozen | [DESIGN.md#api-003-v1](DESIGN.md#api-003-v1) |
| API-004@v1 | frozen | [DESIGN.md#api-004-v1](DESIGN.md#api-004-v1) |
| API-005@v1 | draft | [DESIGN.md#api-005-v1](DESIGN.md#api-005-v1) |
| API-006@v1 | draft | [DESIGN.md#api-006-v1](DESIGN.md#api-006-v1) |
| API-007@v1 | draft | [DESIGN.md#api-007-v1](DESIGN.md#api-007-v1) |
| API-008@v1 | draft | [DESIGN.md#api-008-v1](DESIGN.md#api-008-v1) |
| API-009@v1 | frozen | [DESIGN.md#api-009-v1](DESIGN.md#api-009-v1) |
| API-010@v1 | frozen | [DESIGN.md#api-010-v1](DESIGN.md#api-010-v1) |
| API-011@v1 | frozen | [DESIGN.md#api-011-v1](DESIGN.md#api-011-v1) |
| API-012@v1 | frozen | [DESIGN.md#api-012-v1](DESIGN.md#api-012-v1) |
| BR-001@v1 | frozen | [REQUIREMENT.md#br-001-v1](REQUIREMENT.md#br-001-v1) |
| CON-001@v1 | frozen | [REQUIREMENT.md#con-001-v1](REQUIREMENT.md#con-001-v1) |
| DB-001@v1 | frozen | [DESIGN.md#db-001-v1](DESIGN.md#db-001-v1) |
| DB-002@v1 | frozen | [DESIGN.md#db-002-v1](DESIGN.md#db-002-v1) |
| DB-003@v1 | draft | [DESIGN.md#db-003-v1](DESIGN.md#db-003-v1) |
| DB-004@v1 | draft | [DESIGN.md#db-004-v1](DESIGN.md#db-004-v1) |
| DB-005@v1 | draft | [DESIGN.md#db-005-v1](DESIGN.md#db-005-v1) |
| DB-006@v1 | draft | [DESIGN.md#db-006-v1](DESIGN.md#db-006-v1) |
| DB-007@v1 | frozen | [DESIGN.md#db-007-v1](DESIGN.md#db-007-v1) |
| FLOW-001@v1 | frozen | [FLOW.md#flow-001-v1](FLOW.md#flow-001-v1) |
| FLOW-002@v1 | draft | [FLOW.md#flow-002-v1](FLOW.md#flow-002-v1) |
| FLOW-003@v1 | draft | [FLOW.md#flow-003-v1](FLOW.md#flow-003-v1) |
| FLOW-004@v1 | draft | [FLOW.md#flow-004-v1](FLOW.md#flow-004-v1) |
| FLOW-005@v1 | draft | [FLOW.md#flow-005-v1](FLOW.md#flow-005-v1) |
| FLOW-006@v1 | frozen | [FLOW.md#flow-006-v1](FLOW.md#flow-006-v1) |
| FLOW-007@v1 | frozen | [FLOW.md#flow-007-v1](FLOW.md#flow-007-v1) |
| FLOW-008@v1 | frozen | [FLOW.md#flow-008-v1](FLOW.md#flow-008-v1) |
| FLOW-009@v1 | frozen | [FLOW.md#flow-009-v1](FLOW.md#flow-009-v1) |
| MOD-ANALYZER@v1 | frozen | [ARCHITECTURE.md#mod-analyzer-v1](ARCHITECTURE.md#mod-analyzer-v1) |
| MOD-AUTH@v1 | frozen | [ARCHITECTURE.md#mod-auth-v1](ARCHITECTURE.md#mod-auth-v1) |
| MOD-ISSUE@v1 | frozen | [ARCHITECTURE.md#mod-issue-v1](ARCHITECTURE.md#mod-issue-v1) |
| MOD-REVIEW@v1 | frozen | [ARCHITECTURE.md#mod-review-v1](ARCHITECTURE.md#mod-review-v1) |
| MOD-SPACE@v1 | frozen | [ARCHITECTURE.md#mod-space-v1](ARCHITECTURE.md#mod-space-v1) |
| MOD-TASK@v1 | frozen | [ARCHITECTURE.md#mod-task-v1](ARCHITECTURE.md#mod-task-v1) |
| NFR-001@v1 | frozen | [REQUIREMENT.md#nfr-001-v1](REQUIREMENT.md#nfr-001-v1) |
| PR-01@v1 | frozen | [DESIGN.md#pr-01-v1](DESIGN.md#pr-01-v1) |
| PR-02@v1 | frozen | [DESIGN.md#pr-02-v1](DESIGN.md#pr-02-v1) |
| PR-03@v1 | frozen | [DESIGN.md#pr-03-v1](DESIGN.md#pr-03-v1) |
| PR-04@v1 | frozen | [DESIGN.md#pr-04-v1](DESIGN.md#pr-04-v1) |
| PR-05@v1 | frozen | [DESIGN.md#pr-05-v1](DESIGN.md#pr-05-v1) |
| PR-06@v1 | frozen | [DESIGN.md#pr-06-v1](DESIGN.md#pr-06-v1) |
| PR-07@v1 | frozen | [DESIGN.md#pr-07-v1](DESIGN.md#pr-07-v1) |
| PR-08@v1 | frozen | [DESIGN.md#pr-08-v1](DESIGN.md#pr-08-v1) |
| PR-09@v1 | frozen | [DESIGN.md#pr-09-v1](DESIGN.md#pr-09-v1) |
| PR-10@v1 | frozen | [DESIGN.md#pr-10-v1](DESIGN.md#pr-10-v1) |
| PR-UI-01@v1 | frozen | [DESIGN.md#pr-ui-01-v1](DESIGN.md#pr-ui-01-v1) |
| REQ-001@v1 | frozen | [REQUIREMENT.md#req-001-v1](REQUIREMENT.md#req-001-v1) |
| REQ-002@v1 | frozen | [REQUIREMENT.md#req-002-v1](REQUIREMENT.md#req-002-v1) |
| REQ-003@v1 | frozen | [REQUIREMENT.md#req-003-v1](REQUIREMENT.md#req-003-v1) |
| REQ-004@v1 | frozen | [REQUIREMENT.md#req-004-v1](REQUIREMENT.md#req-004-v1) |
| REQ-005@v1 | frozen | [REQUIREMENT.md#req-005-v1](REQUIREMENT.md#req-005-v1) |
| REQ-006@v1 | frozen | [REQUIREMENT.md#req-006-v1](REQUIREMENT.md#req-006-v1) |
| REQ-007@v1 | frozen | [REQUIREMENT.md#req-007-v1](REQUIREMENT.md#req-007-v1) |
| REQ-008@v1 | frozen | [REQUIREMENT.md#req-008-v1](REQUIREMENT.md#req-008-v1) |
| REQ-009@v1 | frozen | [REQUIREMENT.md#req-009-v1](REQUIREMENT.md#req-009-v1) |
| REQ-010@v1 | frozen | [REQUIREMENT.md#req-010-v1](REQUIREMENT.md#req-010-v1) |
| REQ-011@v1 | frozen | [REQUIREMENT.md#req-011-v1](REQUIREMENT.md#req-011-v1) |
| REQ-012@v1 | frozen | [REQUIREMENT.md#req-012-v1](REQUIREMENT.md#req-012-v1) |
| REQ-013@v1 | frozen | [REQUIREMENT.md#req-013-v1](REQUIREMENT.md#req-013-v1) |
<!-- HARNESS:SLOT:ID_GLOSSARY:END -->
