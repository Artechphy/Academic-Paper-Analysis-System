"""Issue writes are serialized by the owning workspace lock."""
from collections import Counter
from hashlib import sha256
import unicodedata
from uuid import uuid4

from sqlalchemy import select

from app.db.models import Issue, IssueEvent
from app.modules.issues.anchor import enrich_auto_anchor, page_dimensions_pt

FUZZY_SIMILARITY_THRESHOLD = 0.65
_FUZZY_TIE_MARGIN = 0.02
_MAX_NORM_TEXT_LEN = 240


def _normalize_text(text: str | None) -> str:
    if not text:
        return ""
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).casefold() if not ch.isspace())


def _char_trigrams(norm_text: str) -> set[str]:
    if len(norm_text) < 3:
        return {norm_text} if norm_text else set()
    return {norm_text[i : i + 3] for i in range(len(norm_text) - 2)}


def trigram_jaccard(norm_a: str, norm_b: str) -> float:
    if not norm_a or not norm_b:
        return 0.0
    if norm_a == norm_b:
        return 1.0
    if len(norm_a) < 3 or len(norm_b) < 3:
        return 0.0
    set_a = _char_trigrams(norm_a)
    set_b = _char_trigrams(norm_b)
    union = len(set_a | set_b)
    return (len(set_a & set_b) / union) if union else 0.0


def record_event(db, issue, version, action, message="", actor=None):
    if issue.id is None:
        issue.id = uuid4()
    db.add(IssueEvent(issue_id=issue.id, version_id=version.id, run_id=version.check_run_id,
                      automatic_run_id=None if actor else version.check_run_id,
                      actor_id=actor.id if actor else None, action=action, status=issue.status,
                      message=message, remaining=issue.remaining, anchor=issue.anchor))


def _points(document):
    """Build L1 normalized text fingerprints and metadata for all paragraphs."""
    norm_by_idx = {p.index: _normalize_text(p.text) for p in document.paragraphs}
    counts = Counter(v for v in norm_by_idx.values() if v)
    fingerprints = {
        index: sha256(value.encode("utf-8")).hexdigest()
        for index, value in norm_by_idx.items()
        if value and counts[value] == 1
    }
    meta = {
        p.index: {
            "norm_text": norm_by_idx[p.index][:_MAX_NORM_TEXT_LEN],
            "section": p.section_key,
            "page": p.page_no,
        }
        for p in document.paragraphs
    }
    return fingerprints, meta


def _groups(version, points, para_meta, digest, page_dims, paragraph_bboxes):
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
            meta = para_meta.get(position) or {}
            if meta.get("section") and not anchor.get("section"):
                anchor["section"] = meta["section"]
            if meta.get("norm_text"):
                anchor["norm_text"] = meta["norm_text"]
            fingerprint = points.get(position)
            if fingerprint:
                anchor["fingerprint"] = fingerprint
                key += f":{fingerprint}"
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


def _find_unique_fuzzy_paragraph(
    old_anchor: dict,
    para_meta: dict[int, dict],
) -> tuple[int, float] | None:
    """L2: find unique best same-section paragraph with char 3-gram Jaccard >= 0.65."""
    old_norm = old_anchor.get("norm_text") or _normalize_text(old_anchor.get("excerpt"))
    if len(old_norm) < 6:
        return None
    old_section = old_anchor.get("section")
    old_pos = old_anchor.get("paragraph_index")

    scored: list[tuple[float, int, int]] = []
    for idx, meta in para_meta.items():
        if old_section and meta.get("section") and meta["section"] != old_section:
            continue
        cand_norm = meta.get("norm_text") or ""
        if len(cand_norm) < 6:
            continue
        sim = trigram_jaccard(old_norm, cand_norm)
        if sim >= FUZZY_SIMILARITY_THRESHOLD:
            dist = abs(idx - old_pos) if isinstance(old_pos, int) else 0
            scored.append((sim, -dist, idx))

    if not scored:
        return None
    scored.sort(reverse=True)
    best_sim, _, best_idx = scored[0]
    if len(scored) > 1 and (best_sim - scored[1][0]) < _FUZZY_TIE_MARGIN:
        return None
    return best_idx, best_sim


def sync_issues(db, version, result, digest):
    if result.parse_status != "success" or result.verdict == "error":
        return
    points, para_meta = _points(result.parsed_ir)
    fp_to_para_idx = {fp: idx for idx, fp in points.items()}
    page_dims = page_dimensions_pt(result.parsed_ir.page_setups) if result.parsed_ir.file_ext == "pdf" else {}
    paragraph_bboxes = (
        {p.index: (p.page_no, p.bbox) for p in result.parsed_ir.paragraphs if p.bbox is not None}
        if page_dims else {}
    )
    existing_rows = list(
        db.scalars(select(Issue).where(Issue.workspace_id == version.workspace_id, Issue.source == "auto"))
    )
    existing_by_key = {i.automatic_key: i for i in existing_rows}
    new_groups = _groups(version, points, para_meta, digest, page_dims, paragraph_bboxes)

    # Index unmatched new groups by (rule_code, paragraph_index) for L1-shifted / L2 in-place update
    unmatched_new_groups: dict[str, dict] = {}
    for key, fields in new_groups.items():
        issue = existing_by_key.pop(key, None)
        if issue is not None:
            action = "reopen" if issue.status == "closed" else "update"
            for field, value in fields.items():
                setattr(issue, field, value)
            issue.status = "open"
            record_event(db, issue, version, action)
        else:
            unmatched_new_groups[key] = fields

    # Index remaining unmatched new point groups by (rule_code, paragraph_index)
    new_by_rule_para: dict[tuple[str, int], str] = {}
    for key, fields in unmatched_new_groups.items():
        anchor = fields["anchor"]
        if anchor.get("scope") == "point" and isinstance(anchor.get("paragraph_index"), int):
            new_by_rule_para[(fields["rule_code"], anchor["paragraph_index"])] = key

    # Reconcile remaining existing issues via L1 (shifted paragraph index) -> L2 (char 3-gram >= 0.65)
    for issue in list(existing_by_key.values()):
        if issue.status == "closed" or issue.rule_code not in result.evaluated_codes:
            continue
        anchor = issue.anchor or {}
        if anchor.get("scope") != "point":
            issue.status = "closed"
            issue.remaining = 0
            record_event(db, issue, version, "close", "本次复检未再命中")
            continue

        old_fp = anchor.get("fingerprint")
        # L1: exact normalized text fingerprint exists in new version (even if paragraph_index shifted)
        if old_fp and old_fp in fp_to_para_idx:
            new_idx = fp_to_para_idx[old_fp]
            matched_new_key = new_by_rule_para.pop((issue.rule_code, new_idx), None)
            if matched_new_key is not None:
                fields = unmatched_new_groups.pop(matched_new_key)
                issue.automatic_key = matched_new_key
                for field, value in fields.items():
                    setattr(issue, field, value)
                issue.status = "open"
                record_event(db, issue, version, "update")
            else:
                issue.status = "closed"
                issue.remaining = 0
                record_event(db, issue, version, "close", "本次复检未再命中")
            continue

        # L2: unique best same-section char 3-gram similarity >= 0.65
        fuzzy = _find_unique_fuzzy_paragraph(anchor, para_meta)
        if fuzzy is not None:
            new_idx, sim = fuzzy
            matched_new_key = new_by_rule_para.pop((issue.rule_code, new_idx), None)
            if matched_new_key is not None:
                fields = unmatched_new_groups.pop(matched_new_key)
                issue.automatic_key = matched_new_key
                for field, value in fields.items():
                    setattr(issue, field, value)
                issue.anchor = dict(issue.anchor or {}) | {"match_mode": "fuzzy", "match_similarity": round(sim, 3)}
                issue.status = "open"
                record_event(
                    db, issue, version, "update",
                    f"局部修改后仍命中（match_mode=fuzzy, similarity={sim:.2f}）",
                )
            else:
                issue.status = "closed"
                issue.remaining = 0
                issue.anchor = dict(anchor) | {"match_mode": "fuzzy", "match_similarity": round(sim, 3)}
                record_event(
                    db, issue, version, "close",
                    f"局部修订后复检通过（match_mode=fuzzy, similarity={sim:.2f}）",
                )
            continue

        # Honest fallback (PR-03): low confidence or ambiguous -> pending_confirmation
        issue.status = "pending_confirmation"
        record_event(db, issue, version, "uncertain", "点位发生变化，无法确认是否修复")

    # Any truly new unmatched groups create fresh auto issues
    for key, fields in unmatched_new_groups.items():
        issue = Issue(workspace_id=version.workspace_id, automatic_key=key, source="auto")
        db.add(issue)
        for field, value in fields.items():
            setattr(issue, field, value)
        issue.status = "open"
        record_event(db, issue, version, "create")
