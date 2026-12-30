"""Current guidance assignment. Callers hold the student's row lock until commit."""
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import ClassGroup, ClassMembership, GuidanceHistory, PaperTask, PaperWorkspace, User


def lock_user(db: Session, user_id: UUID):
    # Serialize claims, changes of membership and secretary decisions per student, and new classes per mentor.
    db.execute(select(User.id).where(User.id == user_id).with_for_update(key_share=True)).one_or_none()


def active_student_classes(student_id: UUID):
    return select(ClassGroup).join(ClassMembership).where(
        ClassMembership.student_id == student_id, ClassMembership.status == "active", ClassGroup.status == "active",
    ).order_by(ClassMembership.joined_at, ClassGroup.id)


def applicable(groups, task):
    return [g for g in groups if not task.target_class_ids or str(g.id) in task.target_class_ids]


# Closing or completing a task only stops submissions. Students may still change class and need a mentor.
OPEN_TASKS = ("published", "closed", "completed")


def pending_guidance():
    return select(PaperWorkspace, PaperTask).join(PaperTask, PaperTask.id == PaperWorkspace.task_id).where(
        PaperWorkspace.class_id.is_(None), PaperWorkspace.mentor_id.is_(None),
        PaperWorkspace.status.in_(("in_progress", "submitted", "revision_requested")),
        PaperTask.status.in_(OPEN_TASKS),
    )


def assign_group(workspace, group):
    workspace.class_id = group.id
    workspace.mentor_id = group.mentor_id
    if workspace.reviewer_id is None:
        workspace.reviewer_id = group.mentor_id


def reconcile_guidance(db: Session, student_id: UUID):
    db.flush()
    rows = db.execute(pending_guidance().where(PaperWorkspace.student_id == student_id)
                      .with_for_update(of=PaperWorkspace)).all()
    if not rows:
        return
    groups = db.scalars(active_student_classes(student_id)).all()
    for workspace, task in rows:
        choices = applicable(groups, task)
        if len(choices) == 1 and workspace.reviewer_id is None:
            assign_group(workspace, choices[0])


def detach_group(db: Session, student_id: UUID, class_id: UUID, actor_id: UUID):
    # Remove current access without deleting a workspace or touching its versions.
    for workspace in db.scalars(select(PaperWorkspace).where(
        PaperWorkspace.student_id == student_id, PaperWorkspace.class_id == class_id,
    ).with_for_update()):
        db.add(GuidanceHistory(workspace_id=workspace.id, class_id=class_id, mentor_id=workspace.mentor_id,
                               reviewer_id=workspace.reviewer_id, removed_by=actor_id))
        if workspace.reviewer_id == workspace.mentor_id:
            workspace.reviewer_id = None
        workspace.class_id = workspace.mentor_id = None
    reconcile_guidance(db, student_id)
