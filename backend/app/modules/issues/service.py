"""Issue writes are serialized by the owning workspace lock. Only people create or change opinions."""
from uuid import uuid4

from app.db.models import IssueEvent


def record_event(db, issue, version, action, message="", *, actor):
    if issue.id is None:
        issue.id = uuid4()
    db.add(IssueEvent(issue_id=issue.id, version_id=version.id, actor_id=actor.id, action=action,
                      status=issue.status, message=message, anchor=issue.anchor))


def public_anchor(anchor):
    """Opinions written while detection existed carry a run_id in their anchor. It no longer means anything."""
    return {key: value for key, value in (anchor or {}).items() if key != "run_id"}
