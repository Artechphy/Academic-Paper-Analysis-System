"""Install the built-in rule templates with `python -m app.db.seed`."""

from dataclasses import dataclass, replace
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models import RuleItem, RuleSet, User


@dataclass(frozen=True)
class RuleSeed:
    code: str
    category: str
    name: str
    description: str
    params: dict[str, Any]
    applies_to: str = "both"
    severity: Literal["error", "warning"] = "error"


@dataclass(frozen=True)
class TemplateSeed:
    code: str
    name: str
    description: str
    degree_level: str
    rules: tuple[RuleSeed, ...]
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

PKU_SECTION_ORDER = (
    "cover", "abstract_cn", "abstract_en", "toc",
    "introduction", "body", "conclusion", "references", "appendix", "achievements",
    "acknowledgements", "resume", "declaration",
)

PKU_MASTER_RULES = (
    RuleSeed(
        "FILE_NAME_PATTERN", "file", "论文文件命名", "文件名采用学号_姓名格式。",
        {"pattern": r"^\d+_.+\.(docx|pdf)$"},
    ),
    RuleSeed(
        "PDF_NOT_IMAGE_ONLY", "file", "PDF 正文文本层", "PDF 正文须含可选中的文本层。",
        {"allow_image_only": False}, applies_to="pdf",
    ),
    RuleSeed(
        "PAGE_SIZE_A4", "page", "A4 纸张", "排版页面采用标准 A4（210 × 297 mm）；装订裁切后 285 × 205 mm 见人工复核清单。",
        {"width_mm": 210, "height_mm": 297, "tolerance_mm": 2.5},
    ),
    RuleSeed(
        "PAGE_MARGINS", "page", "页边距", "上 30mm、下 25mm、左 26mm、右 26mm（PKU-guide §1.11），PDF 使用估算容差。",
        {
            "top_mm": 30, "bottom_mm": 25, "left_mm": 26, "right_mm": 26,
            "docx_tolerance_mm": 1.5, "pdf_tolerance_mm": 5,
        },
        severity="warning",
    ),
    RuleSeed(
        "LINE_SPACING_MIN", "page", "最小行距", "正文采用固定值 20pt（PKU-guide §1.7.2），PDF 按基线间距估算。",
        {"min_pt": 20, "docx_tolerance_pt": 0.5, "pdf_measurement": "baseline"},
        severity="warning",
    ),
    RuleSeed(
        "HEADER_FORMAT", "header_footer", "奇偶页页眉", "奇数页显示对应章/内容标题，偶数页显示“北京大学硕士学位论文”（五号宋体居中，距边界 20mm，PKU-guide §1.11）。",
        {
            "odd_even_headers": True,
            "odd_text_source": "chapter_heading",
            "even_pattern": r"北京大学(?:.+)?硕士学位论文",
            "font_name": "simsun", "font_size_pt": 10.5, "font_size_tolerance_pt": 0.5,
            "alignment": "center", "header_distance_mm": 20,
            "pdf_fields": ["odd_text", "even_text", "font_size_pt"],
        },
    ),
    RuleSeed(
        "HEADER_DOUBLE_BORDER", "header_footer", "页眉下横线", "页眉文字下方使用一条 0.75pt 粗单横线（PKU-guide §1.11）。",
        {"style": "single", "width_pt": 0.75, "tolerance_pt": 0.25}, applies_to="docx",
    ),
    RuleSeed(
        "PAGE_NUMBER_STYLE", "header_footer", "页码格式", "页脚居中；摘要至目录用罗马数字，引言至文末用阿拉伯数字（PKU-guide §1.11）。",
        {
            "position": "footer", "alignment": "center",
            "roman_sections": ["abstract_cn", "abstract_en", "toc"],
            "decimal_sections": ["introduction", "body", "conclusion", "appendix", "references"],
        },
    ),
    RuleSeed(
        "REQUIRED_SECTIONS", "structure", "必备文档模块", "须包含 PKU-2026 规定的核心模块（附录、科研成果与个人简历可选）。",
        {"required_sections": [key for key in PKU_SECTION_ORDER if key not in {"appendix", "achievements", "resume"}]},
    ),
    RuleSeed(
        "SECTION_ORDER", "structure", "文档模块顺序", "已出现的模块须遵守 PKU-2026 p.49–50 规定顺序，原创性声明位于文末。",
        {"section_order": list(PKU_SECTION_ORDER)},
    ),
    RuleSeed(
        "COVER_ELEMENTS", "cover", "封面要素与中文题目", "封面须含题目、作者、专业、导师、学号；题目一般不宜超过 20 字，一号黑体（PKU-2026 p.49，PKU-guide §1.1）。",
        {
            "required_elements": [
                "title_cn", "author_name", "major", "supervisor", "student_id",
            ],
            "title_cn_max_chinese_chars": 20,
            "title_cn_style": {"font_name": "simhei", "font_size_pt": 26},
            "font_size_tolerance_pt": 0.5,
        },
    ),
    RuleSeed(
        "DECLARATION_TYPOGRAPHY", "typography", "原创性声明排版", "声明标题与章平级（三号黑体居中），正文小四号宋体（PKU-guide §1.10）。",
        {
            "section_key": "declaration", "font_size_tolerance_pt": 0.5,
            "heading": {"font_name": "simhei", "font_size_pt": 16, "alignment": "center"},
            "body": {"font_name": "simsun", "font_size_pt": 12},
        },
    ),
    RuleSeed(
        "ABSTRACT_CN_TYPOGRAPHY", "typography", "中文摘要排版", "摘要标题三号黑体居中，正文及关键词小四号宋体（PKU-guide §1.3）。",
        {
            "section_key": "abstract_cn", "font_size_tolerance_pt": 0.5,
            "heading": {"font_name": "simhei", "font_size_pt": 16, "alignment": "center"},
            "body": {"font_name": "simsun", "font_size_pt": 12},
            "keywords": {"font_name": "simsun", "font_size_pt": 12},
        },
    ),
    RuleSeed(
        "ABSTRACT_EN_TYPOGRAPHY", "typography", "英文摘要排版", "ABSTRACT 标题小四号 Arial 居中，正文及 KEY WORDS 小四号 Times New Roman（PKU-guide §1.4）。",
        {
            "section_key": "abstract_en", "font_size_tolerance_pt": 0.5,
            "heading": {
                "text": "ABSTRACT", "font_name": "arial", "font_size_pt": 12,
                "alignment": "center",
            },
            "body": {"font_name": "times_new_roman", "font_size_pt": 12},
            "keywords": {"font_name": "times_new_roman", "font_size_pt": 12},
        },
    ),
    RuleSeed(
        "TOC_TYPOGRAPHY", "typography", "目录排版", "目录标题三号黑体居中，条目与页码小四号宋体/Times New Roman（PKU-guide §1.5）。",
        {
            "section_key": "toc", "font_size_tolerance_pt": 0.5,
            "heading": {"font_name": "simhei", "font_size_pt": 16, "alignment": "center"},
            "entry": {"font_name": "simsun", "font_size_pt": 12},
            "page_number": {"font_name": "times_new_roman", "font_size_pt": 12},
        }, applies_to="docx",
    ),
    RuleSeed(
        "HEADING_TYPOGRAPHY", "typography", "各级标题排版", "章标题三号黑体居中；一级节四号、二级节 13pt、三级节小四号黑体居左（PKU-guide §1.7.1）。",
        {
            "section_keys": [
                "introduction", "body", "conclusion", "appendix", "references", "achievements",
                "acknowledgements", "resume",
            ],
            "font_name": "simhei", "font_size_tolerance_pt": 0.5,
            "roles": {
                "section_heading": {"font_size_pt": 16, "alignment": "center"},
                "chapter_heading": {"font_size_pt": 16, "alignment": "center"},
                "section_l2_heading": {"font_size_pt": 14, "alignment": "left"},
                "section_l3_heading": {"font_size_pt": 13, "alignment": "left"},
                "section_l4_heading": {"font_size_pt": 12, "alignment": "left"},
            },
        },
    ),
    RuleSeed(
        "BODY_TYPOGRAPHY", "typography", "正文排版", "正文、绪论、结论及附后各部分正文采用小四号宋体（PKU-guide §1.7.2）。",
        {
            "section_keys": [
                "introduction", "body", "conclusion", "appendix", "references", "achievements",
                "acknowledgements", "resume",
            ],
            "font_name": "simsun", "font_size_pt": 12, "font_size_tolerance_pt": 0.5,
        },
    ),
    RuleSeed(
        "ABSTRACT_CONTENT_RULES", "abstract", "中文摘要与关键词", "中文摘要不超过 3000 字（PKU-2026 p.49），不得含参考文献序号；关键词 3–5 个以逗号分隔（PKU-guide §1.3）。",
        {
            "min_chinese_chars": None, "max_chinese_chars": 3000,
            "forbidden_citation_pattern": r"\[\d+\]",
            "keyword_min_count": 3, "keyword_max_count": 5, "keyword_separator": "，",
            "keyword_max_total_chinese_chars": None,
        },
    ),
    RuleSeed(
        "WORD_COUNT_REQUIREMENTS", "abstract", "正文与绪论字数", "PKU-2026 与 PKU-guide 未设统一全校字数硬下限，默认不拦截（可按院系要求自定义）。",
        {"body_min_chinese_chars": None, "intro_min_chinese_chars": None, "intro_max_chinese_chars": None},
    ),
    RuleSeed(
        "FIGURE_TABLE_CAPTION", "figure_table", "图表编号与题注", "图和表采用阿拉伯数字连续或分章编号，图题下方居中，表题上方居中（PKU-2026 p.50，PKU-guide §1.7.4）。",
        {
            "number_format": "decimal", "numbering_modes": ["continuous", "by_chapter"],
            "figure": {"position": "below", "alignment": "center"},
            "table": {"position": "above", "alignment": "center"},
        },
    ),
    RuleSeed(
        "REFERENCE_GBT7714", "reference", "参考文献编号与类型", "参考文献集中列于正文后，默认按顺序编码制检查；学科另有体例（如著者-出版年制）时请人工确认（PKU-2026 p.50，PKU-guide §1.8）。",
        {
            "number_pattern": r"^\[(\d+)\]", "numbering_start": 1, "require_consecutive_numbers": True,
            "type_codes": ["M", "C", "G", "N", "J", "D", "R", "S", "P", "DB", "CP", "EB", "A", "CM", "DS", "Z"],
            "carrier_codes": ["OL", "CD", "MT", "DK"],
            "electronic_require_url": True, "electronic_require_access_date": True,
        },
    ),
)

DOCTOR_PARAM_OVERRIDES = {
    "HEADER_FORMAT": {"even_pattern": r"北京大学(?:.+)?博士学位论文"},
}
PKU_DOCTOR_RULES = tuple(
    replace(rule, params=rule.params | DOCTOR_PARAM_OVERRIDES[rule.code])
    if rule.code in DOCTOR_PARAM_OVERRIDES else rule
    for rule in PKU_MASTER_RULES
)

PKU_RULES_BY_CODE = {rule.code: rule for rule in PKU_MASTER_RULES}
GENERAL_ACADEMIC_RULES = (
    PKU_RULES_BY_CODE["PDF_NOT_IMAGE_ONLY"],
    PKU_RULES_BY_CODE["PAGE_SIZE_A4"],
    replace(
        PKU_RULES_BY_CODE["PAGE_MARGINS"],
        description="检查上、下、左、右基础页边距，默认各为 25.4mm。",
        params=PKU_RULES_BY_CODE["PAGE_MARGINS"].params | {
            "top_mm": 25.4, "bottom_mm": 25.4, "left_mm": 25.4, "right_mm": 25.4,
        },
    ),
    RuleSeed(
        "REQUIRED_SECTIONS", "structure", "基础文档结构", "论文须包含题目、摘要、关键词、正文及参考文献。",
        {"required_sections": ["abstract_cn", "body", "references"], "required_elements": ["title", "keywords"]},
    ),
    RuleSeed(
        "BODY_TYPOGRAPHY", "typography", "正文字号一致性", "正文段落字号须一致。",
        {"section_keys": ["body"], "require_consistent_size": True, "font_size_tolerance_pt": 0.5},
    ),
    replace(
        PKU_RULES_BY_CODE["REFERENCE_GBT7714"],
        description="参考文献须按顺序连续编号，并标明文献类型。",
        params=PKU_RULES_BY_CODE["REFERENCE_GBT7714"].params | {
            "electronic_require_url": False, "electronic_require_access_date": False,
        },
    ),
)

BUILTIN_TEMPLATES = (
    TemplateSeed(
        "pku_master_2026", "北京大学硕士学位论文规范 2026",
        "依据《北京大学研究生手册（2026）》PDF 49–51 页及《北京大学研究生学位论文写作指南（2014）》整理，硕士版；细则以研究生院官网最新版为准。",
        "master", PKU_MASTER_RULES, PKU_MANUAL_CHECKLIST, is_default=True,
    ),
    TemplateSeed(
        "pku_doctor_2026", "北京大学博士学位论文规范 2026",
        "依据《北京大学研究生手册（2026）》PDF 49–51 页及《北京大学研究生学位论文写作指南（2014）》整理，博士版；细则以研究生院官网最新版为准。",
        "doctor", PKU_DOCTOR_RULES, PKU_MANUAL_CHECKLIST,
    ),
    TemplateSeed(
        "general_academic_v1", "通用中文学术论文基础规范",
        "检查通用中文学术论文的基本排版、结构与参考文献格式。",
        "general", GENERAL_ACADEMIC_RULES,
    ),
)
BUILTIN_VERSION = "1.0.0"


def _ensure_rule_set(session: Session, template: TemplateSeed, insert) -> UUID:
    statement = insert(RuleSet).values(
        code=template.code,
        version=BUILTIN_VERSION,
        name=template.name,
        description=template.description,
        degree_level=template.degree_level,
        is_default=template.is_default,
        manual_checklist=list(template.manual_checklist),
    )
    rule_set_id = session.scalar(
        statement.on_conflict_do_nothing().returning(RuleSet.id)
    )
    if rule_set_id is None and template.is_default:
        # A database may already have a different default template.
        rule_set_id = session.scalar(
            statement.values(is_default=False)
            .on_conflict_do_nothing(index_elements=[RuleSet.code, RuleSet.version])
            .returning(RuleSet.id)
        )
    if rule_set_id is not None:
        return rule_set_id

    return session.execute(
        select(RuleSet.id).where(RuleSet.code == template.code, RuleSet.version == BUILTIN_VERSION)
    ).scalar_one()


def seed_builtin_templates(session: Session) -> None:
    insert = sqlite_insert if session.get_bind().dialect.name == "sqlite" else postgresql_insert
    for template in BUILTIN_TEMPLATES:
        rule_set_id = _ensure_rule_set(session, template, insert)
        rule_items = [
            {
                "rule_set_id": rule_set_id,
                "rule_code": rule.code,
                "category": rule.category,
                "name": rule.name,
                "description": rule.description,
                "severity": rule.severity,
                "applies_to": rule.applies_to,
                "params": rule.params,
                "sort_order": position,
            }
            for position, rule in enumerate(template.rules, start=1)
        ]
        session.execute(
            insert(RuleItem).values(rule_items).on_conflict_do_nothing(
                index_elements=[RuleItem.rule_set_id, RuleItem.rule_code]
            )
        )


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
