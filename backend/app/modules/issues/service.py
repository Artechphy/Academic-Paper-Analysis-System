"""Issue writes are serialized by the owning workspace lock."""
from collections import Counter
from hashlib import sha256
from uuid import uuid4

from sqlalchemy import select

from app.db.models import Issue, IssueEvent
from app.modules.issues.anchor import enrich_auto_anchor, page_dimensions_pt


def record_event(db, issue, version, action, message="", actor=None):
    if issue.id is None:
        issue.id = uuid4()
    db.add(IssueEvent(issue_id=issue.id, version_id=version.id, run_id=version.check_run_id,
                      automatic_run_id=None if actor else version.check_run_id,
                      actor_id=actor.id if actor else None, action=action, status=issue.status,
                      message=message, remaining=issue.remaining, anchor=issue.anchor))


def _points(document):
    paragraphs = {p.index: p.text.strip() for p in document.paragraphs}
    counts = Counter(paragraphs.values())
    return {index: sha256(value.encode()).hexdigest() for index, value in paragraphs.items()
            if value and counts[value] == 1}


def _groups(version, points, digest, page_dims, paragraph_bboxes):
    groups = {}
    occurrences = Counter()
    for entry in version.rulebook_summary:
        if not entry["total_count"]:
            continue
        anchor = next(iter(entry["representative_anchors"]), {}).copy()
        anchor.update(version_id=str(version.id), run_id=str(version.check_run_id), scope=entry["scope"])
        enrich_auto_anchor(anchor, page_dims, paragraph_bboxes)
        key = entry["rule_code"]
        if entry["scope"] == "point":
            position = anchor.get("paragraph_index")
            fingerprint = points.get(position)
            if fingerprint:
                anchor["fingerprint"] = fingerprint
                key += f":{position}:{fingerprint}"
            else:
                # Without unique text, only identical bytes justify matching by ordinal.
                key += f":{digest}:{position}:{anchor.get('page')}"
                occurrences[key] += 1
                key += f":{occurrences[key]}"
        if key in groups:
            groups[key]["remaining"] += entry["total_count"]
        else:
            groups[key] = dict(rule_code=entry["rule_code"], title=entry["rule_name"], body=entry["guidance"],
                               category=entry["category"], remaining=entry["total_count"], anchor=anchor)
    return groups


def sync_issues(db, version, result, digest):
    if result.parse_status != "success" or result.verdict == "error":
        return
    points = _points(result.parsed_ir)
    page_dims = page_dimensions_pt(result.parsed_ir.page_setups) if result.parsed_ir.file_ext == "pdf" else {}
    paragraph_bboxes = (
        {p.index: (p.page_no, p.bbox) for p in result.parsed_ir.paragraphs if p.bbox is not None}
        if page_dims else {}
    )
    existing = {i.automatic_key: i for i in db.scalars(select(Issue).where(
        Issue.workspace_id == version.workspace_id, Issue.source == "auto"))}
    for key, fields in _groups(version, points, digest, page_dims, paragraph_bboxes).items():
        issue = existing.pop(key, None)
        if issue is None:
            issue = Issue(workspace_id=version.workspace_id, automatic_key=key, source="auto")
            db.add(issue)
            action = "create"
        else:
            action = "reopen" if issue.status == "closed" else "update"
        for field, value in fields.items():
            setattr(issue, field, value)
        issue.status = "open"
        record_event(db, issue, version, action)
    for issue in existing.values():
        if issue.status == "closed" or issue.rule_code not in result.evaluated_codes:
            continue
        anchor = issue.anchor
        if anchor.get("scope") == "point" and (
            not anchor.get("fingerprint") or points.get(anchor.get("paragraph_index")) != anchor["fingerprint"]
        ):
            issue.status = "pending_confirmation"
            record_event(db, issue, version, "uncertain", "点位发生变化，无法确认是否修复")
        else:
            issue.status = "closed"
            issue.remaining = 0
            record_event(db, issue, version, "close", "本次复检未再命中")
