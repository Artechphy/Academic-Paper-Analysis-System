"""Install the built-in specification templates with `python -m app.db.seed`."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models import RuleSet, User


@dataclass(frozen=True)
class TemplateSeed:
    code: str
    name: str
    description: str
    degree_level: str
    manual_checklist: tuple[str, ...] = ()
    is_default: bool = False


PKU_MANUAL_CHECKLIST = (
    "印刷装订裁切后尺寸为 285mm × 205mm（版心 240mm × 150mm），左侧装订（PKU-2026 p.50）",
    "封面样式符合学校规定（博士青绿、硕士黄），校徽与“北京大学”字样为核准版本（PKU-guide §1.1）",
    "版权声明、原创性声明和授权使用说明采用统一模板，装订版须作者与导师签名（PKU-2026 p.50）",
    "中文摘要建议篇幅（硕士约 600 字、博士 800–1000 字）仅作参考提示，不覆盖手册 3000 字上限",
    "中英文摘要实质一致、论据可靠、引用出处规范且明确区分本人与他人成果（PKU-2026 p.49–50）",
    "现行细则与格式模板以北大研究生院官网最新版为准（grs.pku.edu.cn）",
)

BUILTIN_TEMPLATES = (
    TemplateSeed(
        "pku_master_2026", "北京大学硕士学位论文规范 2026",
        "依据《北京大学研究生手册（2026）》PDF 49–51 页及《北京大学研究生学位论文写作指南（2014）》整理，硕士版；细则以研究生院官网最新版为准。",
        "master", PKU_MANUAL_CHECKLIST, is_default=True,
    ),
    TemplateSeed(
        "pku_doctor_2026", "北京大学博士学位论文规范 2026",
        "依据《北京大学研究生手册（2026）》PDF 49–51 页及《北京大学研究生学位论文写作指南（2014）》整理，博士版；细则以研究生院官网最新版为准。",
        "doctor", PKU_MANUAL_CHECKLIST,
    ),
    TemplateSeed(
        "general_academic_v1", "通用中文学术论文基础规范",
        "通用中文学术论文的基本排版、结构与参考文献要求。",
        "general",
    ),
)
BUILTIN_VERSION = "1.0.0"


def seed_builtin_templates(session: Session) -> None:
    insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else postgresql_insert
    for template in BUILTIN_TEMPLATES:
        statement = insert(RuleSet).values(
            code=template.code,
            version=BUILTIN_VERSION,
            name=template.name,
            description=template.description,
            degree_level=template.degree_level,
            is_default=template.is_default,
            manual_checklist=list(template.manual_checklist),
        )
        inserted = session.scalar(statement.on_conflict_do_nothing().returning(RuleSet.id))
        if inserted is None and template.is_default:
            # A database may already have a different default template.
            session.execute(statement.values(is_default=False)
                            .on_conflict_do_nothing(index_elements=[RuleSet.code, RuleSet.version]))


def seed_s0_demo_users(session: Session) -> None:
    from app.config import settings
    from app.modules.auth.security import hash_password

    accounts = (
        ("sec_lin", "林教秘", "secretary", None),
        ("mentor_chen", "陈教授", "mentor", None),
        ("stu_zhang", "张明", "student", "20220101"),
        ("stu_li", "李华", "student", "20220102"),
    )
    names = [item[0] for item in accounts]
    existing = set(session.scalars(select(User.username).where(User.username.in_(names))))
    insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else postgresql_insert
    for username, display_name, role, student_no in accounts:
        if username not in existing:
            session.execute(insert(User).values(
                username=username, display_name=display_name, role=role, student_no=student_no,
                password_hash=hash_password(settings.s0_demo_password),
            ).on_conflict_do_nothing())


def main() -> None:
    from app.config import settings
    from app.db.session import SessionLocal

    with SessionLocal.begin() as session:
        seed_builtin_templates(session)
        if settings.demo_accounts_enabled:
            seed_s0_demo_users(session)


if __name__ == "__main__":
    main()
