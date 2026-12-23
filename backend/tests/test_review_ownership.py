"""ADR-007@v1: once reviewers are assigned, they alone decide a submission, and every page shows the same conclusion."""
from concurrent.futures import ThreadPoolExecutor
import time
from uuid import UUID, uuid4

from app.db.models import FormalSubmission, PaperWorkspace, ReviewAssignment, ReviewRound, User
from tests.fixtures_generator import make_pku_pdf
from tests.test_blind_reviews import _make_mentor, _submit_version
from tests.test_s0_platform_core import API, _analysis, _claim, _class, _join, _json, _publish, _task, _upload, login
from tests.test_s4_polyglot_mongo_render import real_mongo, s4_pg, s4_runtime

DIMENSIONS = ("topic", "method", "experiment", "writing")


def _review(verdict, score, comment="评语。"):
    return {"verdict": verdict, "scores": dict.fromkeys(DIMENSIONS, score), "comment": comment, "excerpts": [],
            "ai_assisted": False}


class World:
    def __init__(self, client, db_sessions, tmp_path, students=1):
        self.c, self.db = client, db_sessions
        self.sec, self.mentor = login(client, "sec_lin")[0], login(client, "mentor_chen")[0]
        self.students = [login(client, name)[0] for name in ("stu_zhang", "stu_li")[:students]]
        self.reviewers = dict([_make_mentor(db_sessions, f"rv_{i}", f"实名评委{i}")[::-1] for i in range(3)])
        cls = _class(client, self.mentor, "定稿规则班")
        for student in self.students:
            _json(_join(client, student, cls))
        self.task = _task(client, self.sec, targets=[cls["id"]])
        _publish(client, self.sec, self.task)
        self.raw = make_pku_pdf(tmp_path / "own").read_bytes()
        self.ws, self.subs = [], []
        for student in self.students:
            ws = _json(_claim(client, student, self.task), 201)
            self.ws.append(ws["id"])
            self.subs.append(self.deliver(student, ws))

    def deliver(self, student, ws):
        version = _upload(self.c, student, ws, "论文.pdf", self.raw)
        _analysis(self.c, student, ws, version)
        return _submit_version(self.c, student, ws["id"], version["version_id"])[1]["id"]

    def lock(self, count=2, reviewers=None, mode="double_blind"):
        rounds = f"{API}/tasks/{self.task['id']}/review-rounds"
        pool = [str(uid) for uid in (reviewers or list(self.reviewers)[:2])]
        body = {"mode": mode, "reviewers_per_paper": count, "reviewer_pool_ids": pool, "draw_seed": "own"}
        if mode != "arbitration":
            body["consensus_policy"] = {"mode": "unanimous", "max_score_spread": 15}
        created = _json(self.c.post(rounds, headers=self.sec, json=body), 201)
        return _json(self.c.post(f"{rounds}/{created['id']}/lock", headers=self.sec))

    def assignment(self, reviewer, submission):
        items = _json(self.c.get(f"{API}/blind-reviews/queue", headers=self.reviewers[reviewer]))["items"]
        return next(i["assignment_id"] for i in items if i["submission_id"] == submission)

    def blind(self, index, submission, verdict, score, comment="盲审意见。"):
        uid = list(self.reviewers)[index]
        return _json(self.c.post(f"{API}/blind-reviews/{self.assignment(uid, submission)}/submit",
                                 headers=self.reviewers[uid], json=_review(verdict, score, comment)))

    def queue(self):
        return {i["submission"]["id"]: i["review_state"]
                for i in _json(self.c.get(f"{API}/review-queue", headers=self.mentor))["items"]}

    def conclusion(self, n=0):
        return _json(self.c.get(f"{API}/workspaces/{self.ws[n]}/submissions", headers=self.students[n]))[0]["conclusion"]

    def todos(self, n=0):
        return {i["kind"]: i for i in _json(self.c.get(f"{API}/todos", headers=self.students[n]))["items"]}

    def state(self, n=0):
        """Everything a mentor's final review could have changed."""
        rows = _json(self.c.get(f"{API}/tasks/{self.task['id']}/dashboard", headers=self.sec))["rows"]
        return (
            _json(self.c.get(f"{API}/workspaces/{self.ws[n]}", headers=self.students[n]))["status"],
            next(r for r in rows if r["workspace_id"] == self.ws[n]),
            self.todos(n), self.conclusion(n),
            _json(self.c.get(f"{API}/workspaces/{self.ws[n]}/reviews", headers=self.mentor)),
        )

    def assert_mentor_cannot_decide(self, n=0):
        before, submission = self.state(n), self.subs[n]
        assert submission not in self.queue()
        body = _review("approved", 99)
        refused = [
            self.c.get(f"{API}/review-queue/{submission}", headers=self.mentor),
            self.c.put(f"{API}/submissions/{submission}/review/draft", headers=self.mentor,
                       json={k: v for k, v in body.items() if k != "ai_assisted"}),
            self.c.post(f"{API}/submissions/{submission}/review/submit", headers=self.mentor, json=body),
            self.c.post(f"{API}/submissions/{submission}/review/submit", headers=self.mentor,
                        json=_review("revision_requested", 10) | {"create_issue": True}),
        ]
        assert [r.status_code for r in refused] == [409] * 4 and all("评委" in r.json()["detail"] for r in refused)
        assert self.state(n) == before


REVIEWING = {"state": "reviewing", "by": "round", "verdict": None, "weighted_score": None}


def test_round_owns_final_review(s4_runtime, tmp_path):
    client, db_sessions, _ = s4_runtime
    w = World(client, db_sessions, tmp_path, students=2)
    first, second = w.subs
    draft = {"scores": {"topic": 60}, "comment": "锁定前写到一半"}
    _json(client.put(f"{API}/submissions/{first}/review/draft", headers=w.mentor, json=draft))
    assert w.queue() == {first: "draft", second: "unstarted"}
    assert w.conclusion() == {"state": "waiting", "by": "mentor", "verdict": None, "weighted_score": None}
    w.lock()

    # Being reviewed: nobody has submitted, then one of two has.
    assert "review_queue" not in {i["kind"] for i in _json(client.get(f"{API}/todos", headers=w.mentor))["items"]}
    w.assert_mentor_cannot_decide(0)
    w.blind(0, first, "approved", 90)
    w.assert_mentor_cannot_decide(0)
    assert w.conclusion() == REVIEWING and "view_result" not in w.todos()

    # Agreed: the student sees the average that the dashboard shows, not one reviewer's score.
    w.blind(1, first, "approved", 84)
    w.assert_mentor_cannot_decide(0)
    assert w.conclusion() == {"state": "final", "by": "round", "verdict": "approved", "weighted_score": 87.0}
    status, row, todos, _, _ = w.state()
    assert (status, row["review_verdict"], row["weighted_score"]) == ("reviewed", "approved", 87.0)
    assert "终评通过" in todos["view_result"]["title"] and "87" in todos["view_result"]["why"]
    assert todos["view_result"]["meta"] == {"verdict": "approved", "weighted_score": 87.0}

    # Disputed: still no result for the student, and still nothing for the mentor to decide.
    w.blind(0, second, "approved", 92)
    w.blind(1, second, "revision_requested", 70)
    w.assert_mentor_cannot_decide(1)
    assert w.conclusion(1) == REVIEWING and not {"view_result", "resubmit_revision"} & set(w.todos(1))

    # Arbitrated: the arbitrator's result, although another reviewer had approved it.
    w.lock(count=1, reviewers=list(w.reviewers), mode="arbitration")
    w.assert_mentor_cannot_decide(1)
    w.blind(2, second, "revision_requested", 72, "仲裁：退回修改。")
    w.assert_mentor_cannot_decide(1)
    assert w.conclusion(1) == {"state": "final", "by": "round", "verdict": "revision_requested", "weighted_score": 72.0}
    assert "仲裁：退回修改。" in w.todos(1)["resubmit_revision"]["why"]
    listed = _json(client.get(f"{API}/workspaces/{w.ws[1]}/reviews", headers=w.students[1]))
    assert [r["reviewer_name"] for r in listed] == ["匿名评审专家 A", "匿名评审专家 B", "匿名仲裁专家"]

    # The next submission has no reviewers yet, so the mentor decides it as usual.
    again = w.deliver(w.students[1], {"id": w.ws[1]})
    assert w.queue() == {again: "unstarted"} and w.conclusion(1)["state"] == "waiting"
    _json(client.post(f"{API}/submissions/{again}/review/submit", headers=w.mentor, json=_review("approved", 80)))
    assert w.conclusion(1) == {"state": "final", "by": "mentor", "verdict": "approved", "weighted_score": 80.0}
    assert "80" in w.todos(1)["view_result"]["why"] and w.queue() == {again: "submitted"}


def test_round_locked_after_the_mentor_decided(s4_runtime, tmp_path):
    client, db_sessions, _ = s4_runtime
    w = World(client, db_sessions, tmp_path)
    submission = w.subs[0]
    _json(client.post(f"{API}/submissions/{submission}/review/submit", headers=w.mentor, json=_review("approved", 95)))
    w.lock()
    assert w.queue() == {submission: "submitted"}
    assert _json(client.get(f"{API}/review-queue/{submission}", headers=w.mentor))["review"]["weighted_score"] == 95.0
    assert w.conclusion() == REVIEWING and "view_result" not in w.todos()
    w.blind(0, submission, "rejected", 40)
    assert w.conclusion() == REVIEWING and "view_result" not in w.todos()
    w.blind(1, submission, "rejected", 44)
    assert w.conclusion() == {"state": "final", "by": "round", "verdict": "rejected", "weighted_score": 42.0}
    assert "42" in w.todos()["view_result"]["why"]


def test_recused_reviewers_still_own_the_submission(s4_runtime, tmp_path):
    client, db_sessions, _ = s4_runtime
    w = World(client, db_sessions, tmp_path)
    w.lock(count=1, reviewers=list(w.reviewers)[:1])
    uid = next(iter(w.reviewers))
    assignment = w.assignment(uid, w.subs[0])
    _json(client.post(f"{API}/review-assignments/{assignment}/recuse", headers=w.reviewers[uid], json={"reason": "合作关系"}))
    w.assert_mentor_cannot_decide()
    assert w.conclusion() == REVIEWING


def test_mentor_waits_for_a_round_being_locked(s4_runtime, tmp_path):
    client, db_sessions, _ = s4_runtime
    w = World(client, db_sessions, tmp_path)
    reviewer = next(iter(w.reviewers))
    with ThreadPoolExecutor(1) as pool, db_sessions() as db:
        submission = db.get(FormalSubmission, UUID(w.subs[0]))
        secretary = db.query(User).filter_by(username="sec_lin").one()
        review_round = ReviewRound(id=uuid4(), task_id=submission.task_id, round_no=1, mode="double_blind", status="locked",
                                   reviewers_per_paper=1, draw_seed="race", created_by=secretary.id)
        db.add(review_round)
        db.flush()
        db.add(ReviewAssignment(round_id=review_round.id, task_id=submission.task_id, submission_id=submission.id,
                                workspace_id=submission.workspace_id, reviewer_id=reviewer, blind_code="R1-0001",
                                assigned_by=secretary.id))
        db.flush()
        pending = pool.submit(client.post, f"{API}/submissions/{w.subs[0]}/review/submit", headers=w.mentor,
                              json=_review("approved", 99))
        time.sleep(1)
        assert not pending.done()
        db.commit()
        assert pending.result(timeout=10).status_code == 409
    with db_sessions() as db:
        assert db.get(PaperWorkspace, UUID(w.ws[0])).status == "submitted"


def test_a_reviewers_draft_is_never_carried_to_the_mentor(s4_runtime, tmp_path):
    client, db_sessions, _ = s4_runtime
    w = World(client, db_sessions, tmp_path)
    w.lock()
    uid = next(iter(w.reviewers))
    _json(client.put(f"{API}/blind-reviews/{w.assignment(uid, w.subs[0])}/draft", headers=w.reviewers[uid],
                     json={"scores": {"topic": 50}, "comment": "评委没写完的话"}))
    again = w.deliver(w.students[0], {"id": w.ws[0]})
    detail = client.get(f"{API}/review-queue/{again}", headers=w.mentor)
    assert _json(detail)["carried_draft"] is None and "评委没写完的话" not in detail.text
    assert "评委没写完的话" not in client.get(f"{API}/review-queue", headers=w.mentor).text
