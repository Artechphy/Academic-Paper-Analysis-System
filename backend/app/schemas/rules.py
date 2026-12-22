"""Request and response models for rule templates and rule items."""

import re
from datetime import datetime
from re import _parser
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue, TypeAdapter, model_validator

from app.engine.rules_catalog import RULES_CATALOG

DegreeLevel = Literal["bachelor", "master", "doctor", "course", "general"]
Severity = Literal["error", "warning"]
AppliesTo = Literal["docx", "pdf", "both"]
_Positive = Annotated[float, Field(gt=0, allow_inf_nan=False)]
_NonNegative = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Category = Literal[
    "file", "page", "header_footer", "structure", "cover",
    "typography", "abstract", "figure_table", "reference",
]


class _Style(BaseModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)

    font_name: str | None = None
    font_size_pt: _Positive | None = None
    bold: bool | None = None
    alignment: Literal["left", "right", "center", "justify"] | None = None
    text: str | None = None

    @model_validator(mode="after")
    def only_concrete_properties(self) -> Self:
        if any(getattr(self, key) is None for key in self.model_fields_set if key in type(self).model_fields):
            raise ValueError("排版属性不能为 null")
        return self


class _CaptionPlacement(BaseModel):
    position: Literal["above", "below", "unknown", "header", "footer"]
    alignment: Literal["left", "right", "center", "justify"]


_SECTION_STYLE = {"section_key": str, "font_size_tolerance_pt": _NonNegative, "heading": _Style}
_RULE_PARAMS = {
    "FILE_NAME_PATTERN": ({"pattern": str}, {}),
    "PDF_NOT_IMAGE_ONLY": ({"allow_image_only": bool}, {}),
    "PAGE_SIZE_A4": ({"width_mm": _Positive, "height_mm": _Positive, "tolerance_mm": _NonNegative}, {}),
    "PAGE_MARGINS": (dict.fromkeys(("top_mm", "bottom_mm", "left_mm", "right_mm",
                                    "docx_tolerance_mm", "pdf_tolerance_mm"), _NonNegative), {}),
    "LINE_SPACING_MIN": ({"min_pt": _Positive, "docx_tolerance_pt": _NonNegative, "pdf_measurement": str},
                         {"pdf_tolerance_pt": _NonNegative}),
    "HEADER_FORMAT": ({"odd_even_headers": bool, "font_name": str, "font_size_pt": _Positive,
                       "font_size_tolerance_pt": _NonNegative, "alignment": str, "header_distance_mm": _NonNegative,
                       "pdf_fields": list[str]}, {"odd_text_source": str, "even_pattern": str, "even_template": str}),
    "HEADER_DOUBLE_BORDER": ({"style": str, "width_pt": _Positive, "tolerance_pt": _NonNegative}, {}),
    "PAGE_NUMBER_STYLE": ({"position": str, "alignment": str, "roman_sections": list[str],
                           "decimal_sections": list[str]}, {}),
    "REQUIRED_SECTIONS": ({"required_sections": list[str]}, {"required_elements": list[str]}),
    "SECTION_ORDER": ({"section_order": list[str]}, {}),
    "COVER_ELEMENTS": ({"required_elements": list[str], "title_cn_max_chinese_chars": _Positive,
                        "title_cn_style": _Style, "font_size_tolerance_pt": _NonNegative},
                       {"school_code": str | int}),
    "DECLARATION_TYPOGRAPHY": (_SECTION_STYLE, {"body": _Style}),
    "ABSTRACT_CN_TYPOGRAPHY": (_SECTION_STYLE, {"body": _Style, "keywords": _Style}),
    "ABSTRACT_EN_TYPOGRAPHY": (_SECTION_STYLE, {"body": _Style, "keywords": _Style}),
    "TOC_TYPOGRAPHY": (_SECTION_STYLE, {"entry": _Style, "page_number": _Style}),
    "HEADING_TYPOGRAPHY": ({"section_keys": list[str], "font_size_tolerance_pt": _NonNegative,
                            "roles": dict[str, _Style]}, {"font_name": str, "bold": bool}),
    "BODY_TYPOGRAPHY": ({"section_keys": list[str], "font_size_tolerance_pt": _NonNegative},
                        {"font_name": str, "font_size_pt": _Positive, "bold": bool, "alignment": str,
                         "require_consistent_size": bool}),
    "ABSTRACT_CONTENT_RULES": ({"min_chinese_chars": _Positive | None, "forbidden_citation_pattern": str,
                                "keyword_min_count": _Positive, "keyword_max_count": _Positive,
                                "keyword_separator": str, "keyword_max_total_chinese_chars": _Positive | None},
                               {"max_chinese_chars": _Positive | None}),
    "WORD_COUNT_REQUIREMENTS": ({}, dict.fromkeys(
        ("body_min_chinese_chars", "intro_min_chinese_chars", "intro_max_chinese_chars"), _Positive | None)),
    "FIGURE_TABLE_CAPTION": ({"number_format": Literal["decimal", "roman"],
                              "numbering_modes": list[Literal["continuous", "by_chapter"]],
                              "figure": _CaptionPlacement, "table": _CaptionPlacement}, {}),
    "REFERENCE_GBT7714": ({"number_pattern": str, "numbering_start": _NonNegative,
                           "require_consecutive_numbers": bool, "type_codes": list[str], "carrier_codes": list[str],
                           "electronic_require_url": bool, "electronic_require_access_date": bool}, {}),
}


def _has_nested_repeats(tokens, *, repeated=False):
    for opcode, argument in tokens:
        if opcode in {_parser.MAX_REPEAT, _parser.MIN_REPEAT}:
            minimum, maximum, children = argument
            if repeated and minimum != maximum:
                return True
            if _has_nested_repeats(children, repeated=repeated or maximum > 1):
                return True
        elif opcode in {_parser.SUBPATTERN, _parser.ASSERT, _parser.ASSERT_NOT}:
            if _has_nested_repeats(argument[-1], repeated=repeated):
                return True
        elif opcode == _parser.BRANCH:
            if any(_has_nested_repeats(branch, repeated=repeated) for branch in argument[1]):
                return True
        elif opcode == _parser.GROUPREF_EXISTS:
            if any(_has_nested_repeats(branch, repeated=repeated) for branch in argument[1:] if branch):
                return True
        elif opcode == _parser.ATOMIC_GROUP:
            if _has_nested_repeats(argument):
                return True
        elif opcode == _parser.POSSESSIVE_REPEAT:
            if _has_nested_repeats(argument[-1]):
                return True
    return False


def _validate_regex(key: str, pattern: JsonValue) -> None:
    if not isinstance(pattern, str) or len(pattern) > 256:
        raise ValueError(f"{key} 必须是长度不超过 256 字符的正则表达式")
    try:
        re.compile(pattern)
        tokens = _parser.parse(pattern, 0)
    except (re.error, OverflowError, RecursionError) as exc:
        raise ValueError(f"{key} 必须是有效的正则表达式") from exc
    if _has_nested_repeats(tokens):
        raise ValueError(f"{key} 不允许嵌套重复量词")


def validate_rule_params(rule_code: str, params: dict[str, JsonValue], *, applies_to: AppliesTo = "both") -> None:
    if rule_code not in _RULE_PARAMS:
        raise ValueError(f"未注册的规则代码：{rule_code}")
    required, optional = _RULE_PARAMS[rule_code]
    keys = set(required)
    if rule_code == "HEADER_FORMAT" and applies_to == "docx":
        keys.discard("pdf_fields")
    if rule_code == "TOC_TYPOGRAPHY" and "entry" in params:
        keys.add("page_number")
    if missing := keys - params.keys():
        raise ValueError(f"缺少规则参数：{', '.join(sorted(missing))}")

    for key, type_ in (required | optional).items():
        if key in params:
            try:
                TypeAdapter(type_).validate_python(params[key], strict=True)
            except ValueError as exc:
                raise ValueError(f"{key} 的类型或值无效") from exc
    for key in ("pattern", "even_pattern", "forbidden_citation_pattern", "number_pattern"):
        if key in params:
            _validate_regex(key, params[key])
    if rule_code == "ABSTRACT_CONTENT_RULES" and not params["keyword_separator"]:
        raise ValueError("keyword_separator 不能为空")


class _RuleItemFields(BaseModel):
    rule_code: str = Field(min_length=1, max_length=64)
    category: Category
    name: str = Field(min_length=1, max_length=128)
    description: str = ""
    severity: Severity = "error"
    applies_to: AppliesTo = "both"
    params: dict[str, JsonValue] = Field(default_factory=dict)
    enabled: bool = True
    sort_order: int = Field(default=0, ge=-(2**31), lt=2**31)


class RuleItemInput(_RuleItemFields):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    @model_validator(mode="after")
    def valid_configuration(self) -> Self:
        if self.rule_code not in RULES_CATALOG:
            raise ValueError(f"未注册的规则代码：{self.rule_code}")
        validate_rule_params(self.rule_code, self.params, applies_to=self.applies_to)
        return self


class RuleItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    enabled: bool = Field(default_factory=lambda: True)
    severity: Severity = Field(default_factory=lambda: "error")
    params: dict[str, JsonValue] = Field(default_factory=dict)


class RuleSetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=64)
    version: str = Field(default="1.0.0", min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=128)
    description: str | None = None
    degree_level: DegreeLevel = "master"
    is_active: bool = True
    manual_checklist: list[str] = Field(default_factory=list)
    source_rule_set_id: UUID | None = None
    rule_items: list[RuleItemInput] | None = None

    @model_validator(mode="after")
    def validate_source(self) -> Self:
        if (self.source_rule_set_id is None) == (self.rule_items is None):
            raise ValueError("须指定 source_rule_set_id 或提供 rule_items")
        if self.rule_items is not None:
            codes = {item.rule_code for item in self.rule_items}
            if len(codes) != len(self.rule_items):
                raise ValueError("同一模板的规则代码不能重复")
        return self


class RuleItemResponse(_RuleItemFields):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    rule_set_id: UUID


class RuleSetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    version: str
    name: str
    description: str | None
    degree_level: DegreeLevel
    is_default: bool
    is_active: bool
    rule_count: int
    created_at: datetime
    updated_at: datetime


class RuleSetDetail(RuleSetResponse):
    manual_checklist: list[str]
    rule_items: list[RuleItemResponse]
