"""The format checks (ADR-010): what must be reported, what must not, and what must be left as not checked."""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import socket

from docx.enum.section import WD_SECTION
from docx.oxml import parse_xml
from docx.shared import Cm
from lxml.etree import tostring
import pytest

from app.format_check import Status, check_docx
from app.format_check import checks as checks_module
from app.format_check.numbering import chinese_number, format_number
from app.parsers.base import ParseError
from app.parsers.docx_parser import paragraph_elements
from tests.format_check_samples import CLEAN, FORMULA, W, changed, field, make, qn, reopen, save

ALL = [*(f"C-{number}" for number in range(1, 14)), "F-1", "F-2", "F-3", "F-4", "F-5", "F-6", "F-7", "F-8", "F-9", "F-10", "F-11", "F-12", "F-13", "F-14", "F-15", "F-16"]


def results(content):
    return {result.check: result for result in check_docx(content)}


def found(content):
    """Every reported place as (check, message)."""
    return [(result.check, spot.message) for result in check_docx(content) for issue in result.issues for spot in issue.spots]


def groups(content):
    """Every reported problem as (check, kind, number of places)."""
    return [(result.check, issue.kind, len(issue.spots)) for result in check_docx(content) for issue in result.issues]


def refs(*texts):
    """Edits that replace the four entries with these."""
    old = [text for kind, text in CLEAN if kind == "ref"]
    return [(old[0], *texts), *[(text,) for text in old[1:]]]


CITED = "已有研究整理过这类数据^[1]^，后来又有补充^[2,3]^。"
STEPS = "整理步骤如图1.1所示，各步的耗时见表1.1。"
SCOPE = "数量按式（1.1）计算，误差见公式（1.2）。"
RESULT = "结果见图2.1，补充说明见文献[4]。"
SUMMARY = "本章给出了结果^[1-4]^。"
POINT = "流程中的检查点见图1.2{note:检查点由作者选定。}。"
LAST = "[4] 测试丁. 示例方法导论[M]. 北京: 示例出版社, 2019."
FIRST = "[1] 测试甲. 示例数据的整理[J]. 示例学报, 2020, 1(1): 1-9."


@pytest.mark.parametrize("generated", [False, True])
def test_clean_thesis_passes_every_check(generated):
    checked = check_docx(make(generated=generated))
    assert [result.check for result in checked] == ALL
    assert {result.check: (result.status, result.reason) for result in checked} == {check: (Status.PASSED, None) for check in ALL}

NO_ENGLISH_COVER = [("Sorting Methods for a Sample Topic",), ("Test Author",), ("Supervised by Prof. Test Mentor",)]


REPORTED = [
    # C-1
    ("cited number has no entry", [(SUMMARY, "本章给出了结果^[1-4]^，另见^[9]^。")], [("C-1", "引用了 [9]，参考文献里没有这一条")]),
    ("same missing entry cited twice", [(SUMMARY, "结果^[1-4]^另见^[9]^。", "再见文献[9]。")],
     [("C-1", "引用了 [9]，参考文献里没有这一条")] * 2),
    ("two missing entries in one bracket", [(SUMMARY, "本章给出了结果^[1-4]^，另见^[8,9]^。")],
     [("C-1", "引用了 [8]、[9]，参考文献里没有这几条")]),
    ("range runs past the last entry", [(SUMMARY, "本章给出了结果^[2-5]^。")], [("C-1", "引用了 [5]，参考文献里没有这一条")]),
    # C-2
    ("entry is never cited", [(LAST, LAST, "[5] 测试戊. 另一种示例方法[J]. 示例学报, 2018, 3(1): 5-9.")],
     [("C-2", "第 5 条文献在正文里没有引用")]),
    # C-3
    ("entry listed twice", [(LAST, LAST, FIRST.replace("[1]", "[5]")), (SUMMARY, "本章给出了结果^[1-5]^。")],
     [("C-3", "第 5 条与第 1 条是同一篇文献")]),
    ("duplicate that is never cited is one problem", [(LAST, LAST, FIRST.replace("[1]", "[5]"))], [("C-3", "第 5 条与第 1 条是同一篇文献")]),
    ("duplicate with other spacing and access date",
     [(LAST, LAST, "[5]  测试甲．示例数据的整理 [J]．示例学报，2020，1（1）：1-9．[2024-05-16]"), (SUMMARY, "本章给出了结果^[1-5]^。")],
     [("C-3", "第 5 条与第 1 条是同一篇文献")]),
    # C-4
    ("entry number skipped", [(LAST, LAST.replace("[4]", "[5]")), (RESULT, "结果见图2.1。"), (SUMMARY, "结果^[5]^。")],
     [("C-4", "第 3 条之后是第 5 条")]),
    ("citing the skipped number is the same problem", [(LAST, LAST.replace("[4]", "[5]")), (SUMMARY, "结果^[4,5]^。")],
     [("C-4", "第 3 条之后是第 5 条")]),
    ("entry number repeated", [(LAST, LAST.replace("[4]", "[3]")), (RESULT, "结果见图2.1。"), (SUMMARY, "结果^[1-3]^。")],
     [("C-4", "第 3 条之后是第 3 条")]),
    ("not in order of first citation", [(CITED, "已有研究^[2]^，后来又有补充^[1,3]^。")],
     [("C-4", "[2] 比 [1] 先引用，文献没有按首次引用的顺序编号")]),
    # C-5
    ("figure number repeated", [("图1.2 检查点", "图1.1 检查点"), (POINT, "略。")], [("C-5", "图 1.1 重复")]),
    ("text still naming the right number is the same problem", [("图1.2 检查点", "图1.1 检查点")], [("C-5", "图 1.1 重复")]),
    ("figure number skipped", [("图1.2 检查点", "图1.3 检查点"), (POINT, "略。")], [("C-5", "图 1.1 之后是 图 1.3")]),
    ("table from another chapter", [("表1.1 各步耗时", "表2.1 各步耗时")], [("C-5", "表 2.1 在第 1 章，章号不符")]),
    ("formula number skipped", [("{math}\t(1.2)", "{math}\t(1.4)"), (SCOPE, "略。")], [("C-5", "式(1.1) 之后是 式(1.4)")]),
    ("formula number repeated", [("{math}\t(1.2)", "{math}\t(1.1)")], [("C-5", "式(1.1) 重复")]),
    ("English caption has another number", [("图1.1 整理步骤", "图1.1 整理步骤", ("figure", "Figure 1.2 Steps"))], [("C-5", "中英文题注的编号不同")]),
    ("appendix figure skipped", [("图A.1 补充图", "图A.1 补充图", ("picture", ""), ("figure", "图A.3 另一幅"))], [("C-5", "图 A.1 之后是 图 A.3")]),
    ("numbered straight through and skipped",
     [("图1.1 整理步骤", "图1 整理步骤"), ("图1.2 检查点", "图2 检查点"), ("图2.1 数据分布", "图4 数据分布"), (STEPS, "见图1和表1.1。"),
      (POINT, "见图2。"), (RESULT, "见图4和文献[4]。")],
     [("C-5", "图 2 之后是 图 4"), *[("F-15", f"图 {number} 没有写章号，应该像“图 {example}”") for number, example in ((1, "1.1"), (2, "1.1"), (4, "2.1"))]]),
    # C-6
    ("figure that does not exist", [(RESULT, "结果见图2.1和图2.7，补充说明见文献[4]。")], [("C-6", "提到了图 2.7，论文里没有这个编号")]),
    ("sentence opening with a missing figure", [(RESULT, RESULT, "图2.7展示了各组数据之间的差别和变化。")], [("C-6", "提到了图 2.7，论文里没有这个编号")]),
    ("table that does not exist", [(RESULT, "结果见图2.1和表1.6，补充说明见文献[4]。")], [("C-6", "提到了表 1.6，论文里没有这个编号")]),
    ("formula that does not exist", [(SCOPE, SCOPE, "代入式（1.8）即可。")], [("C-6", "提到了式(1.8)，论文里没有这个编号")]),
    ("appendix figure that does not exist", [("问卷内容略。", "见图A.5。")], [("C-6", "提到了图 A.5，论文里没有这个编号")]),
    # C-7
    ("section number repeated", [("1.2 方法", "1.1 方法"), ("1.2 方法\t2", "1.1 方法\t2")], [("C-7", "1.1 重复")]),
    ("subsection keeps the old parent, contents copied from it", [("1.2.1 步骤", "1.1.1 步骤"), ("1.2.1 步骤\t2", "1.1.1 步骤\t2")],
     [("C-7", "1.1.1 与上级标题不符")]),
    ("contents still right is the same problem", [("1.2.1 步骤", "1.1.1 步骤")], [("C-7", "1.1.1 与上级标题不符")]),
    ("section number skipped", [("2.2 小结", "2.3 小结"), ("2.2 小结\t4", "2.3 小结\t4")], [("C-7", "2.1 之后是 2.3")]),
    ("chapter number skipped",
     [("第二章 结果", "第三章 结果"), ("第二章 结果\t3", "第三章 结果\t3"), ("2.1 数据", "3.1 数据"), ("2.1 数据\t3", "3.1 数据\t3"), ("2.2 小结", "3.2 小结"),
      ("2.2 小结\t4", "3.2 小结\t4"), ("图2.1 数据分布", "图3.1 数据分布"), (RESULT, "见图3.1和文献[4]。")], [("C-7", "第一章 之后是 第三章")]),
    ("appendix without a letter", [("附录B 问卷", "附录二 问卷"), ("附录B 问卷\t7", "附录二 问卷\t7")], [("C-7", "附录没有按 A、B、C 编号")]),
    ("appendix letter skipped", [("附录B 问卷", "附录C 问卷"), ("附录B 问卷\t7", "附录C 问卷\t7")], [("C-7", "附录 A 之后是 附录 C")]),
    ("numbered points skipped", [("问卷内容略。", "略。"), ("本章给出了结果^[1-4]^。", ("h3", "（一）来源"), SUMMARY, ("h3", "（三）去向"))],
     [("C-7", "(一) 之后是 (三)")]),
    # C-8
    ("contents has other words", [("2.1 数据\t3", "2.1 资料\t3")], [("C-8", "目录和正文标题不同")]),
    ("contents has another number", [("2.2 小结\t4", "2.3 小结\t4")], [("C-8", "目录和正文标题不同")]),
    ("contents lists a removed section", [("2.2 小结\t4", "2.2 小结\t4", "2.3 展望\t4")], [("C-8", "目录里的标题在正文里找不到")]),
    # C-9
    ("broken cross-reference", [(SUMMARY, "结果^[1-4]^见错误！未找到引用源。")], [("C-9", "残留 Word 的报错文字")]),
    ("broken cross-reference in English", [(SUMMARY, "结果^[1-4]^见 Error! Reference source not found.")], [("C-9", "残留 Word 的报错文字")]),
    ("note to self", [(SUMMARY, "本章给出了结果^[1-4]^（此处待补充）。")], [("C-9", "残留没有写完的提示")]),
    ("placeholder", [(SUMMARY, "本章给出了 XXX 的结果^[1-4]^。")], [("C-9", "残留占位符")]),
    ("number missing from a reference", [(SUMMARY, "如所示，本章给出了结果^[1-4]^。")], [("C-9", "引用处缺少编号")]),
    # C-10
    ("one English keyword short", [("KEY WORDS: Sample, Sorting, Method", "KEY WORDS: Sample, Sorting")],
     [("C-10", "中文关键词 3 个，英文 2 个"), ("F-6", "英文关键词有 2 个，应为 3 至 5 个")]),
    ("counts differ with other separators", [("关键词：示例，整理，方法", "关键词：示例；整理；方法；数据")],
     [("C-10", "中文关键词 4 个，英文 3 个"), ("F-6", "中文关键词之间用了“；”，应该用逗号")]),
    # C-11
    ("author and year among numbers", [(RESULT, RESULT, "也有不同看法（测试甲，2020）。")],
     [("C-11", "用了著者-出版年")]),
    ("English author and year among numbers", [(RESULT, RESULT, "也有不同看法 (Tester et al., 2022)。")],
     [("C-11", "用了著者-出版年")]),
    ("author with initials", [(RESULT, RESULT, "也有不同看法（Tester A，2022）。")], [("C-11", "用了著者-出版年")]),
    ("two authors, and words in front of the name", [(RESULT, RESULT, "也有不同看法（参见测试乙和测试丙，2021）。")],
     [("C-11", "用了著者-出版年")]),
    ("author and year in a footnote, two works in one bracket", [(RESULT, RESULT + "{note:见（测试甲，2020；测试丁，2019）。}")],
     [("C-11", "用了著者-出版年")]),
    ("an organisation with a long name", [
        (LAST, LAST, "[5] 示例标准委员会. 示例格式[S]. 北京: 示例出版社, 2017."), (SUMMARY, "结果^[1-5]^。", "格式见标准（示例标准委员会，2017）。")],
     [("C-11", "用了著者-出版年")]),
    # C-13
    ("no copyright page", [(("title", "版权声明"), ("text", "占位"))], [("C-13", "缺少版权声明")]),
    ("no English cover", NO_ENGLISH_COVER, [("C-13", "缺少英文封面")]),
    ("no English cover, emblem on the Chinese one", [("北京大学硕士学位论文", ("picture", ""), "北京大学硕士学位论文"), *NO_ENGLISH_COVER],
     [("C-13", "缺少英文封面")]),
    ("no English cover, but lines above the English abstract", [
        *NO_ENGLISH_COVER, ("关键词：示例，整理，方法", "关键词：示例，整理，方法", "Sorting Methods for a Sample Topic", "Test Author (Test Major)",
                            "Directed by Prof. Test Mentor")], [("C-13", "缺少英文封面")]),
    ("item missing from the cover", [("研究方向：示例方向",)], [("C-13", "封面没有“研究方向”")]),
    ("item left empty", [("专业：测试专业", "专业：")], [("C-13", "封面的“专业”空着")]),
    ("item left as underscores", [("专业：测试专业", "专业：________")], [("C-13", "封面的“专业”空着")]),
    ("item still has the template's words", [("专业：测试专业", "专业：XXX")], [("C-13", "封面的“专业”还是模板文字")]),
]


@pytest.mark.parametrize("edits, expected", [item[1:] for item in REPORTED], ids=[item[0] for item in REPORTED])
def test_reports_each_problem_once(edits, expected):
    reported = found(make(changed(*edits)))
    assert reported == expected


UNREPORTED = [
    ("array index and interval", [(SUMMARY, "取 a[7] 和 B[12]，区间为 [0, 9]，范围 [10, 20]^[1-4]^。")]),
    ("entry cited only in a footnote", [(RESULT, "结果见图2.1{note:另见[4]。}。"), (SUMMARY, "略。")]),
    ("entry cited only in an endnote", [(RESULT, "结果见图2.1{end:另见[4]。}。"), (SUMMARY, "略。")]),
    ("entry cited only in a table", [(RESULT, "结果见图2.1。", ("grid", "来源|文献[4]")), (SUMMARY, "略。")]),
    ("entry cited only in a caption", [(RESULT, "结果见图2.1。"), ("图2.1 数据分布", "图2.1 数据分布（引自[4]）"), (SUMMARY, "略。")]),
    ("entry cited only in a text box", [(RESULT, "结果见图2.1。{box:说明|见[4]}"), (SUMMARY, "略。")]),
    ("range written as two brackets", [(CITED, "已有研究^[1]-[3]^。")]),
    ("raised number without brackets", [(RESULT, "结果见图2.1^4^。"), (SUMMARY, "略。")]),
    ("same title, another source", [(LAST, LAST, "[5] 测试甲. 示例数据的整理[C]. 示例会议, 2019: 1-9."), (SUMMARY, "结果^[1-5]^。")]),
    ("later citation of an earlier entry", [(SUMMARY, "结果^[4]^和^[2]^、^[1]^。")]),
    ("first cited in a footnote, then in the text", [(CITED, "已有研究{note:见[1]。}整理过^[2,3]^。")]),
    ("numbers out of order inside one bracket", [(CITED, "已有研究^[2,1,3]^。")]),
    ("continued table", [("表1.1 各步耗时", "表1.1 各步耗时", ("grid", ""), "续表1.1 各步耗时")]),
    ("continued table with the mark after the number", [("表1.1 各步耗时", "表1.1 各步耗时", ("grid", ""), "表1.1（续）")]),
    ("parts of one figure", [("图1.1 整理步骤", "图1.1(a) 前半", ("picture", ""), ("figure", "图1.1(b) 后半"))]),
    ("two languages, same number", [("图1.1 整理步骤", "图1.1 整理步骤", ("figure", "Figure 1.1 Steps"))]),
    ("caption inside a text box", [("图1.1 整理步骤", ("text", "{box:图1.1 整理步骤}"))]),
    ("two figures side by side in text boxes", [("图1.1 整理步骤", ("text", "{box:图1.2 检查点}{box:图1.1 整理步骤}")), ("图1.2 检查点",)]),
    ("figure of another work", [(RESULT, "结果见图2.1，与文献[4]中的图5.6一致，也见原书图3.9。")]),
    ("words that contain 图 or 表", [(RESULT, RESULT, "占比代表3.5%，地图2.9版，发表2.6篇，方式2.7和形式2.8。")]),
    ("section number in the text", [(RESULT, RESULT, "图3.1.2版本号与表5.6.7无关。")]),
    ("sentence that opens with a figure", [(RESULT, RESULT, "图2.1展示了数据在各组之间的分布情况。")]),
    ("numbers of 图 written as a range", [(RESULT, RESULT, "见图3-5。")]),
    ("points that start again", [(SUMMARY, ("h3", "（一）来源"), SUMMARY, ("h3", "（二）去向"), ("h2", "2.3 展望"), ("h3", "（一）近期"))]),
    ("points that run on", [(SUMMARY, ("h3", "（一）来源"), SUMMARY, ("h2", "2.3 展望"), ("h3", "（二）近期"))]),
    ("chapters described in the introduction", [(CITED, CITED, "第二章 介绍结果。", "第3章讨论其他问题，并与第1章对照。", "2.1 节给出数据。")]),
    ("contents without the lowest level", [("1.2.1 步骤\t2",), ("1.2.2 范围\t2",)]),
    ("contents with dots and odd spacing", [("1.1 背景\t1", "1.1　背 景 ........ 1")]),
    ("chapter number written in digits in the contents", [("第二章 结果\t3", "第2章 结果\t3")]),
    ("one appendix split by a cover page", [("附录A 补充材料", "附录", "附录A 补充材料")]),
    ("text that discusses leftovers", [(SUMMARY, SUMMARY, "未填写的单元格用XXX表示，日志中的“待补充”由程序写入。", "这一方法有待完善，仍待补充数据。", "如图所示，正如所示。")]),
    ("addresses and versions with xxx", [(SUMMARY, SUMMARY, "地址形式为10.0.xxx.xxx，文件名为 data_xxx.csv。")]),
    ("keywords with mixed separators", [("关键词：示例，整理，方法", "关键词：示例、整理，方法")]),
    ("keywords on the next line", [("关键词：示例，整理，方法", "关键词：", "示例，整理，方法")]),
    ("keyword with a comma inside brackets", [("KEY WORDS: Sample, Sorting, Method", "Keywords: Sample (one, two), Sorting, Method")]),
    ("author, year and number together", [(RESULT, RESULT, "测试甲等（2020）指出这一点^[1]^。", "测试甲（2020）的结果可与文献[1]对照。")]),
    ("listed author with a year or a name that is not in the entry",
     [(RESULT, RESULT, "调查分两次（测试甲，2018），后一次在外地（测试甲、测试己，2020）。")]),
    ("year in brackets that is not a citation", [(RESULT, RESULT, "示例大会（北京，2020）之后有所变化（2019年，2021年）。")]),
    ("a list after the references", [(LAST, LAST, ("text", "1. 您从哪里来？"), ("text", "2. 您去哪里？"))]),
    ("an entry broken before its DOI", [(LAST, LAST, ("text", "10.16504/j.sample.2020"))]),
    ("section title without a style or a line in the contents", [
        ("1.2 方法", ("text", "1.2 方法")), ("1.2 方法\t2",), ("1.2.1 步骤\t2",), ("1.2.2 范围\t2",)]),
    ("section title run into its first paragraph", [("1.2 方法", ("text", "1.2 方法 本节说明整理方法。先看步骤，再看范围。"))]),
    ("contents line without a page number", [("2.2 小结\t4", "2.2 小结 ............")]),
    ("cover labels written another way", [
        ("院系：测试学院", "所在院（系）：测试学院"), ("导师姓名：测试导师 教授", "指 导 教 师　测试导师 教授"), ("学号：0000000000", "研究生学号 0000000000")]),
    ("cover items in a text box", [("研究方向：示例方向", "{box:研究方向：示例方向}")]),
    ("English cover after the copyright page", [*NO_ENGLISH_COVER, ("本页为占位文字。", "本页为占位文字。", "Peking University\nMaster's Thesis")]),
    ("English cover in a text box", [*NO_ENGLISH_COVER, ("二〇二六年十二月", "二〇二六年十二月", "{box:Sorting Methods|Test Author}")]),
    ("English cover behind the English abstract", [*NO_ENGLISH_COVER, ("We sort sample data and count the time that every step takes.", "This is a sample.", "Submitted to Peking University")]),
    ("English cover between the abstracts", [
        *NO_ENGLISH_COVER, ("关键词：示例，整理，方法", "关键词：示例，整理，方法", "Sorting Methods for a Sample Topic", "Test Author",
                            "Dissertation Submitted to Peking University")]),
    ("cover items on two lines", [("专业：测试专业", "专业：", "测试专业")]),
]


@pytest.mark.parametrize("edits", [item[1] for item in UNREPORTED], ids=[item[0] for item in UNREPORTED])
def test_does_not_report(edits):
    assert found(make(changed(*edits))) == []


NOT_CHECKED = [
    ("author and year throughout", [
        *refs("测试甲. 示例数据的整理[J]. 示例学报, 2020.", "Tester A. Sorting sample data[C]. Sample Conference, 2022."),
        (CITED, "已有研究整理过这类数据（测试甲，2020）。"), (RESULT, "结果见图2.1 (Tester, 2022)。"), (SUMMARY, "略。")],
     {"C-1": Status.NOT_APPLICABLE, "C-2": Status.NOT_APPLICABLE, "C-4": Status.NOT_APPLICABLE}),
    ("author and year throughout, entries numbered all the same", [
        (CITED, "已有研究整理过这类数据（测试甲，2020；测试乙，2021）。"), (RESULT, "结果见图2.1（测试丁，2019），范围是 [10, 20]。"),
        (SUMMARY, "本章给出了结果（Tester A，2022）。")],
     {"C-1": Status.NOT_APPLICABLE, "C-2": Status.NOT_APPLICABLE, "C-4": Status.NOT_APPLICABLE}),
    ("no references yet", [(("title", "参考文献"), ("text", "略。")), (("section", "参考文献"),), ("参考文献\t5",), *refs()],
     dict.fromkeys(("C-1", "C-2", "C-3", "C-4", "F-4", "F-16"), Status.UNREADABLE)),
    ("most entries cited some other way", [(CITED, "已有研究^[1]^。"), (RESULT, "结果见图2.1。"), (SUMMARY, "略。")], {"C-2": Status.UNREADABLE}),
    ("chapter in Chinese inside a caption", [("图2.1 数据分布", "图二-1 数据分布")], {"C-5": Status.UNREADABLE, "C-6": Status.UNREADABLE, "F-15": Status.UNREADABLE}),
    ("English cover that may be a picture", [*NO_ENGLISH_COVER, ("二〇二六年十二月", "二〇二六年十二月", ("picture", ""))],
     {"C-13": Status.UNREADABLE}),
    ("no English keywords", [("KEY WORDS: Sample, Sorting, Method",)], {"C-10": Status.UNREADABLE}),
    ("keywords divided by single spaces", [("关键词：示例，整理，方法", "关键词：示例 整理 方法")], {"C-10": Status.UNREADABLE}),
    ("section number runs into the title", [("2.1 数据", "2.13D数据")],
     {"C-5": Status.UNREADABLE, "C-6": Status.UNREADABLE, "C-7": Status.UNREADABLE, "C-8": Status.UNREADABLE}),
]


@pytest.mark.parametrize("edits, expected", [item[1:] for item in NOT_CHECKED], ids=[item[0] for item in NOT_CHECKED])
def test_says_what_was_not_checked(edits, expected):
    checked = results(make(changed(*edits)))
    skipped = {check: result.status for check, result in checked.items() if result.status in (Status.UNREADABLE, Status.NOT_APPLICABLE)}
    assert skipped == expected
    assert all(checked[check].reason for check in expected)
    assert not [issue for check, result in checked.items() for issue in result.issues if check not in ("C-13", "F-9")]


def test_certain_figure_problems_stand_next_to_a_caption_that_cannot_be_read():
    unread = ("图1.2 检查点", "图一-2 检查点"), (POINT, "略。")
    figures = results(make(changed(*unread, (RESULT, RESULT, ("picture", ""), ("figure", "图2.1 另一组数据")))))["C-5"]
    assert (figures.status, [issue.spots[0].message for issue in figures.issues]) == (Status.ISSUES, ["图 2.1 重复"])
    assert "没有核对" in figures.reason
    # The unread caption may be the number that seems to be skipped.
    gap = results(make(changed(*unread, (RESULT, RESULT, ("picture", ""), ("figure", "图2.3 另一组数据")))))["C-5"]
    assert (gap.status, gap.issues) == (Status.UNREADABLE, [])
    wrong = results(make(changed(*unread, ("图2.1 数据分布", "图1.3 数据分布"), (RESULT, "略。"))))["C-5"]
    assert [spot.message for issue in wrong.issues for spot in issue.spots] == ["图 1.3 在第 2 章，章号不符"]


def test_draft_without_figures_or_contents():
    lines = [line for line in CLEAN if line[0] not in ("figure", "table", "picture", "grid", "toc1", "toc2", "toc3") and "math" not in line[1]]
    lines = changed((STEPS,), (SCOPE,), (POINT,), (RESULT, "见文献[4]。"), ("补充图见图A.1。", "略。"), base=lines)
    checked = results(make(lines))
    assert [check for check, result in checked.items() if result.status is Status.NOT_APPLICABLE] == [
        "C-5", "C-6", "C-8", "F-3", "F-7", "F-11", "F-13", "F-15"]


# Word structures

PAIRS = [
    [], [(SUMMARY, "本章给出了结果^[1-4]^，另见^[9]^。")], [(LAST, LAST, "[5] 测试戊. 另一种示例方法[J]. 示例学报, 2018, 3(1): 5-9.")],
    [("图1.2 检查点", "图1.3 检查点")], [(RESULT, "结果见图2.1和图2.7，补充说明见文献[4]。")], [("2.1 数据\t3", "2.1 资料\t3")],
    [(CITED, "已有研究^[2]^，后来又有补充^[1,3]^。")], [("表1.1 各步耗时", "表2.1 各步耗时")],
]


@pytest.mark.parametrize("edits", PAIRS)
def test_typed_and_generated_numbers_give_the_same_result(edits):
    typed, generated = (check_docx(make(changed(*edits), generated=flag)) for flag in (False, True))
    assert typed == generated


def test_unsupported_number_format_is_not_guessed():
    checked = results(make(generated=True, chapter_format="hebrew1"))
    assert {check for check, result in checked.items() if result.status is Status.UNREADABLE} == {"C-5", "C-6", "C-7", "C-8"}
    assert not any(result.issues for result in checked.values())


def test_generated_reference_numbers_that_cannot_be_worked_out():
    document = reopen(make(generated=True))
    for element in document.part.numbering_part.element.iter(qn("w:lvlText")):
        if element.get(qn("w:val")) == "[%1]":
            element.getparent().find(qn("w:numFmt")).set(qn("w:val"), "hebrew1")
    checked = results(save(document))
    assert {check for check, result in checked.items() if result.status is Status.UNREADABLE} == {"C-1", "C-2", "C-4"}


def test_heading_typed_as_plain_text():
    """It is still a heading, so only its look is wrong."""
    assert {check for check, _ in found(make(changed(("2.2 小结", ("text", "2.2 小结")))))} == {"F-2"}


def test_headings_typed_by_hand_without_styles():
    assert found(make(styled=False)) == []
    assert found(make(changed(("2.2 小结", "2.3 小结"), ("2.2 小结\t4", "2.3 小结\t4")), styled=False)) == [("C-7", "2.1 之后是 2.3")]


def _run(text, wrapper=None):
    body = f'<w:r><w:{"delText" if wrapper == "del" else "t"} xml:space="preserve">{text}</w:{"delText" if wrapper == "del" else "t"}></w:r>'
    if wrapper is None:
        return parse_xml(body.replace("<w:r>", f"<w:r {W}>", 1))
    return parse_xml(f'<w:{wrapper} {W} w:id="1" w:author="t" w:date="2026-01-01T00:00:00Z">{body}</w:{wrapper}>')


def _paragraph(document, text):
    return next(paragraph for paragraph in document.paragraphs if paragraph.text.replace("\u3000", " ") == text)


def test_revisions_are_read_as_accepted():
    document = reopen(make(changed((SUMMARY, "结果^[1-4]^"))))
    paragraph = next(item for item in document.paragraphs if item.text.startswith("结果[1-4]"))
    paragraph._p.append(_run("（待补充）[9]", "del"))
    paragraph._p.append(_run("，见图2.1。", "ins"))
    assert found(save(document)) == []
    paragraph._p.append(_run("（待补充）", "ins"))
    assert found(save(document)) == [("C-9", "残留没有写完的提示")]


def test_chapter_title_that_was_not_recognised():
    """The chapter's figures are not called misplaced only because its title has no style."""
    lines = changed(("第二章 结果", ("text", "第二章 结果")), ("第二章 结果\t3",), ("2.1 数据", ("text", "2.1 数据")), ("2.1 数据\t3",),
                    ("2.2 小结", ("text", "2.2 小结")), ("2.2 小结\t4",))
    assert found(make(lines)) == []


@pytest.mark.parametrize("kind", ["h1", "text"])
def test_chapter_title_on_its_own_line(kind):
    lines = changed(("第二章 结果", ("section", "第二章"), "第二章", (kind, "结果")))
    assert found(make(lines, headers={"*": "第一章 绪论", "第二章": "第二章 结果"})) == []
    assert found(make(lines, headers={"*": "第一章 绪论", "第二章": "第二章 数据"})) == [("C-12", "页眉与章名不同")]


def test_deleted_paragraph_does_not_take_a_number():
    lines = changed(("2.1 数据", ("h2", "2.1 旧标题"), "2.1 数据"))
    document = reopen(make(lines, generated=True))
    old = _paragraph(document, "旧标题")._p
    for run in old.findall(qn("w:r")):
        old.replace(run, _run("旧标题", "del"))
    old.get_or_add_pPr().append(parse_xml(f'<w:rPr {W}><w:del w:id="2" w:author="t" w:date="2026-01-01T00:00:00Z"/></w:rPr>'))
    assert found(save(document)) == []


def test_contents_field_and_heading_after_it():
    """Word's own table of contents, whose field closes at the start of the first heading."""
    document = reopen(make())
    first, after = _paragraph(document, "第一章 绪论\t1")._p, _paragraph(document, "第一章 绪论")._p
    for paragraph, kinds in ((first, ("begin", "separate")), (after, ("end",))):
        for place, kind in enumerate(kinds):
            code = ' TOC \\o "1-3" \\h ' if kind == "begin" else ""
            paragraph.insert(1 + place, parse_xml(
                f'<w:r {W}><w:fldChar w:fldCharType="{kind}"/>{f"<w:instrText>{code}</w:instrText>" if code else ""}</w:r>'))
    assert found(save(document)) == []


# Page headers

def test_page_headers():
    assert found(make(headers={"*": "第一章 绪论"})) == [("C-12", "页眉与章名不同")]  # The section also holds chapter 2.
    assert found(make(headers={"致谢": "参考文献"})) == [("C-12", "页眉与所在部分不同")]
    assert found(make(headers={"致谢": "北京大学博士学位论文"})) == [("C-12", "页眉写“博士”，封面写“硕士”")]
    assert found(make(headers={"致谢": "北京大学硕士学位论文", "摘要": "示例课题的整理方法"})) == []
    lines = changed(("第二章 结果", ("section", "第二章"), "第二章 结果"))
    assert found(make(lines, headers={"*": "第一章 绪论", "第二章": "第二章 结果"})) == []
    assert found(make(lines, headers={"*": "第一章 绪论", "第二章": "第一章 绪论"})) == [("C-12", "页眉与章名不同")]
    longer = changed(("第二章 结果", "第二章 各组数据的比较结果"), base=lines)
    longer = changed(("第二章 结果\t3", "第二章 各组数据的比较结果\t3"), base=longer)
    assert found(make(longer, headers={"*": "第一章 绪论", "第二章": "第二章 比较结果"})) == []


def test_even_page_header_counts_only_when_word_uses_it():
    document = reopen(make(headers={"*": "北京大学硕士学位论文"}, even=None))
    for section in document.sections[1:]:
        section.header.paragraphs[0].text = "北京大学硕士学位论文"
    document.sections[-1].even_page_header.is_linked_to_previous = False
    document.sections[-1].even_page_header.paragraphs[0].text = "北京大学博士学位论文"
    assert found(save(document)) == []
    document.settings.odd_and_even_pages_header_footer = True
    assert [item for item in found(save(document)) if item[0] == "C-12"] == [("C-12", "页眉写“博士”，封面写“硕士”")]


def test_even_pages_that_show_the_chapter():
    parts = changed(("第二章 结果", ("section", "第二章"), "第二章 结果"))
    headers = {"*": "第一章 绪论", "第二章": "第二章 结果"}
    wrong = "偶数页页眉写成章名，应为“北京大学硕士学位论文”"
    document = reopen(make(parts, headers=headers))
    chapter = next(number for number, section in enumerate(document.sections) if section.header.paragraphs[0].text == "第一章 绪论")
    for number, shown in ((chapter, "第一章 绪论"), (chapter + 1, "北京大学硕士学位论文")):
        document.sections[number].even_page_header.is_linked_to_previous = False
        document.sections[number].even_page_header.paragraphs[0].text = shown
    assert found(save(document)) == [("C-12", wrong)]
    document.sections[chapter + 1].even_page_header.is_linked_to_previous = True  # Now chapter 2 and all that follows show it too.
    after = len(document.sections) - chapter
    assert groups(save(document)) == [("C-12", "偶数页页眉写成章名", after)]
    spots = results(save(document))["C-12"].issues[0].spots
    assert [spot.word_section for spot in spots] == list(range(chapter, chapter + after)) and spots[1].section == "第二章 结果"


def test_even_pages_without_a_header_of_their_own():
    """One setting for the whole paper, so it is one place however many chapters there are."""
    assert groups(make(even=None)) == [("C-12", "没有启用奇偶页不同", 1)]
    names = ("版权声明", "摘要", "ABSTRACT", "目录", "*", "参考文献", "*附录", "致谢")
    both = dict.fromkeys(names, "北京大学硕士学位论文")
    assert found(make(even=None, headers=both)) == []
    assert found(make(even=None, headers=both | {"致谢": "北京大学硕士学位论文\n致谢"})) == []  # Holds what even pages should say.


def test_no_page_header():
    document = reopen(make(even=""))
    for section in document.sections:
        section.header.paragraphs[0].clear()
    assert results(save(document))["C-12"].status is Status.NOT_APPLICABLE


# Results

def test_issue_points_to_the_paragraph_the_page_shows():
    content = make(changed((SUMMARY, "本章给出了结果^[1-4]^，另见^[9]^。")))
    issue = results(content)["C-1"].issues[0].spots[0]
    shown = {index: "".join(node.text or "" for node in element.iter(qn("w:t"))) for index, element in paragraph_elements(reopen(content))}
    assert shown[issue.paragraph_index] == "本章给出了结果[1-4]，另见[9]。"
    assert issue.section == "2.2 小结"
    assert issue.evidence == ("本章给出了结果[1-4]，另见[9]。", "参考文献共 4 条")


def test_one_kind_of_error_is_one_problem_with_all_its_places():
    """In the order of the paper, whichever number is wrong (D-202, D-215)."""
    content = make(changed((RESULT, "结果见图2.1和图2.7，补充说明见文献[4]，另见^[9]^。"), (SUMMARY, "结果^[1-4]^见表1.6，另见^[8]^，代入式（1.8）（此处待补充）。"),
                           ("问卷内容略。", "本页给出了 XXX 的结果。")))
    assert groups(content) == [("C-1", "引用的文献序号不存在", 2), ("C-6", "提到的图、表、公式不存在", 3),
                               ("C-9", "残留没有写完的提示", 1), ("C-9", "残留占位符", 1)]
    assert [spot.message for spot in results(content)["C-1"].issues[0].spots] == [
        "引用了 [9]，参考文献里没有这一条", "引用了 [8]，参考文献里没有这一条"]
    mixed = results(make(changed((RESULT, RESULT, "也有不同看法（测试甲，2020）。", "另有补充（测试丁，2019）。"))))["C-11"].issues[0].spots
    assert [spot.evidence for spot in mixed] == [
        ("也有不同看法（测试甲，2020）。", "另有 4 处用顺序编号，如：已有研究整理过这类数据[1]，后来又有补充[2,3]。"),
        ("另有补充（测试丁，2019）。",)]
    missing = make(changed((("title", "版权声明"), ("text", "占位")), *NO_ENGLISH_COVER, ("专业：测试专业", "专业："),
                           ("研究方向：示例方向", "研究方向：XXX")))
    assert groups(missing) == [("C-13", "封面项目没有填", 2), ("C-13", "缺少必备部分", 2)]


def test_paused_check_is_listed_as_not_checked(monkeypatch):
    content = make(changed(("图1.2 检查点", "图1.1 检查点")))
    monkeypatch.setattr(checks_module, "PAUSED", frozenset({"C-5"}))
    checked = results(content)
    assert (checked["C-5"].status, checked["C-5"].reason, checked["C-5"].issues) == (Status.NOT_APPLICABLE, "暂停检查", [])
    assert not any(result.issues for result in checked.values())


@pytest.mark.parametrize("content", [b"", b"%PDF-1.7", b"PK\x03\x04broken", make()[:2000]], ids=["empty", "pdf", "zip", "cut"])
def test_unreadable_file(content):
    with pytest.raises(ParseError):
        check_docx(content)


def test_embedded_document_is_refused():
    document = reopen(make())
    document.element.body.insert(3, parse_xml(f"<w:altChunk {W}/>"))
    with pytest.raises(ParseError, match="嵌入"):
        check_docx(save(document))


def test_same_bytes_same_result_without_network(monkeypatch):
    def refuse(*_, **__):
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", refuse)
    content = make(changed((SUMMARY, "如所示^[1-4]^。")))
    before = bytes(content)
    assert check_docx(content) == check_docx(content)
    assert content == before


def test_module_does_not_touch_storage_or_old_detection():
    package = Path(checks_module.__file__).parent
    imported = {line for path in package.glob("*.py") for line in re.findall(r"^\s*(?:from|import) (\S+)", path.read_text(), re.M)}
    assert {name for name in imported if name.startswith("app.")} <= {
        "app.format_check.checks", "app.format_check.layout", "app.format_check.numbering", "app.format_check.objects", "app.format_check.pages",
        "app.format_check.paper",
        "app.format_check.result", "app.format_check.sources", "app.format_check.front", "app.format_check.typesetting", "app.format_check.word",
        "app.parsers.base", "app.parsers.docx_parser", "app.parsers.utils"}


@pytest.mark.parametrize("value, style, shown", [
    (1, "chineseCounting", "一"), (10, "chineseCountingThousand", "十"), (12, "japaneseCounting", "十二"), (20, "chineseCounting", "二十"),
    (105, "chineseCounting", "一百零五"), (4, "upperRoman", "IV"), (27, "upperLetter", "AA"), (3, "decimalEnclosedCircle", "③"),
    (3, "decimalZero", "03"), (3, "hebrew1", None),
])
def test_number_formats(value, style, shown):
    assert format_number(value, style) == shown


def test_chinese_numbers_read_back():
    from app.parsers.utils import chapter_number
    assert [chapter_number(f"第{chinese_number(value)}章 x") for value in range(1, 200)] == list(range(1, 200))


# F-1 and F-2: how the text looks

PROSE = "这一段说明数据怎样整理，用来核对排版。"
EIGHT = PROSE[:8]


def _looks(paragraph, *, p="", r="", words=None):
    """Settings made by hand on a paragraph (`p`), and on its runs or only on some words of it (`r`)."""
    if words:
        run = paragraph.runs[0]
        left, right = run.text.split(words)
        run.text = left
        for piece in (words, right):
            paragraph.add_run(piece)
    if p:
        properties = paragraph._p.get_or_add_pPr()
        for item in parse_xml(f"<w:pPr {W}>{p}</w:pPr>"):
            if (old := properties.find(item.tag)) is not None:
                properties.remove(old)
            properties.append(item)
    for run in [run for run in paragraph.runs if r and words in (None, run.text)]:
        for item in parse_xml(f"<w:rPr {W}>{r}</w:rPr>"):
            run._r.get_or_add_rPr().append(item)


def _format(where, before=(), lines=(), edit=None, **look):
    """The problems and the unread places of F-1 and F-2 after one paragraph is changed. `lines` stand before it."""
    extra = [line if isinstance(line, tuple) else ("text", line) for line in lines]
    document = reopen(make(changed((SUMMARY, *extra, PROSE, SUMMARY))))
    if look:
        _looks(_paragraph(document, where), **look)
    if edit:
        edit(document, _paragraph(document, where))
    checked = results(save(document))
    said = [(check, issue.kind, spot.message, spot.evidence[0]) for check in ("F-1", "F-2") for issue in checked[check].issues for spot in issue.spots]
    return said, checked["F-1"].reason or checked["F-2"].reason


SPACING = '<w:spacing w:before="0" w:after="0" w:line="{}" w:lineRule="{}"/>'
WRONG_LOOKS = [
    ("Chinese font", PROSE, {"r": '<w:rFonts w:eastAsia="楷体"/>'}, ("F-1", "正文字体不对", "汉字是楷体，应为宋体", PROSE)),
    ("not a kind of Songti", PROSE, {"r": '<w:rFonts w:eastAsia="仿宋"/>'}, ("F-1", "正文字体不对", "汉字是仿宋，应为宋体", PROSE)),
    ("some words in another size", PROSE, {"r": '<w:sz w:val="21"/>', "words": "数据怎样整理"},
     ("F-1", "正文字号不对", "有 6 个字符是五号（10.5 磅），应为小四号（12 磅）", "数据怎样整理")),
    ("words too short to find", PROSE, {"r": '<w:sz w:val="28"/>', "words": "数据"},
     ("F-1", "正文字号不对", "有 2 个字符是四号（14 磅），应为小四号（12 磅）", "这一段说明数据怎样整理，用来核…")),
    ("half a point is too much", PROSE, {"p": SPACING.format(390, "exact")}, ("F-1", "正文行距不对", "行距是固定值 19.5 磅，应为固定值 20 磅", PROSE)),
    ("multiple", PROSE, {"p": SPACING.format(360, "auto")}, ("F-1", "正文行距不对", "行距是 1.5 倍，应为固定值 20 磅", PROSE)),
    ("at least is not exactly", PROSE, {"p": SPACING.format(400, "atLeast")}, ("F-1", "正文行距不对", "行距是最小值 20 磅，应为固定值 20 磅", PROSE)),
    ("space before and after", PROSE, {"p": '<w:spacing w:before="120" w:after="60"/>'},
     ("F-1", "正文段距不对", "段前是 6 磅，应为 0 磅；段后是 3 磅，应为 0 磅", PROSE)),
    ("left", PROSE, {"p": '<w:jc w:val="left"/>'}, ("F-1", "正文对齐不对", "左对齐，应为两端对齐", PROSE)),
    ("no first line", PROSE, {"p": '<w:ind w:firstLine="0"/>'}, ("F-1", "正文缩进不对", "首行没有缩进，应为 2 字", PROSE)),
    ("first line a quarter short", PROSE, {"p": '<w:ind w:firstLine="420"/>'}, ("F-1", "正文缩进不对", "首行缩进 1.75 字，应为 2 字", PROSE)),
    ("first line in characters", PROSE, {"p": '<w:ind w:firstLineChars="100" w:firstLine="480"/>'},
     ("F-1", "正文缩进不对", "首行缩进 1 字，应为 2 字", PROSE)),
    ("section font", "2.1 数据", {"r": '<w:rFonts w:eastAsia="宋体"/>'}, ("F-2", "标题字体不对", "一级节标题的汉字是宋体，应为黑体", "2.1 数据")),
    ("section numbers in another font", "2.1 数据", {"r": '<w:rFonts w:ascii="Arial"/>'},
     ("F-2", "标题字体不对", "一级节标题的英文和数字是 Arial，应为黑体或 Times New Roman", "2.1 数据")),
    ("subsection size", "1.2.1 步骤", {"r": '<w:sz w:val="28"/>'},
     ("F-2", "标题字号不对", "二级节标题的字号是四号（14 磅），应为 13 磅", "1.2.1 步骤")),
    ("chapter to the left", "第二章 结果", {"p": '<w:jc w:val="left"/>'}, ("F-2", "标题对齐不对", "左对齐，应为居中", "第二章 结果")),
    ("references to the left", "参考文献", {"p": '<w:jc w:val="both"/>'}, ("F-2", "标题对齐不对", "两端对齐，应为居中", "参考文献")),
    ("section in the middle", "2.1 数据", {"p": '<w:jc w:val="center"/>'}, ("F-2", "标题对齐不对", "居中，应为左对齐", "2.1 数据")),
    ("chapter spacing", "第二章 结果", {"p": '<w:spacing w:before="0"/>'}, ("F-2", "标题段距不对", "段前是 0 磅，应为 24 磅", "第二章 结果")),
]


@pytest.mark.parametrize("where, look, expected", [item[1:] for item in WRONG_LOOKS], ids=[item[0] for item in WRONG_LOOKS])
def test_wrong_look_is_reported(where, look, expected):
    said, unread = _format(where, **look)
    assert said == [expected]
    assert unread is None


RIGHT_LOOKS = [
    ("within the margin", PROSE, {"p": SPACING.format(392, "exact")}),
    ("two characters", PROSE, {"p": '<w:ind w:firstLineChars="200" w:firstLine="999"/>'}),
    ("template's two characters", PROSE, {"p": '<w:ind w:firstLineChars="202" w:firstLine="485"/>'}),
    ("another name for the same font", PROSE, {"r": '<w:rFonts w:eastAsia="SimSun"/>'}),
    ("Songti of another maker", PROSE, {"r": '<w:rFonts w:eastAsia="华文宋体"/>'}),
    ("bold, colour and right indent", PROSE, {"p": '<w:ind w:right="480"/>', "r": '<w:b/><w:color w:val="FF0000"/>'}),
    ("raised words are smaller", PROSE, {"r": '<w:sz w:val="15"/><w:vertAlign w:val="subscript"/>', "words": "数据"}),
    ("section justified like the template", "1.2.1 步骤", {"p": '<w:jc w:val="both"/>'}),
    ("numbers in the title font", "2.1 数据", {"r": '<w:rFonts w:ascii="黑体"/>'}),
    ("old settings kept by a revision", PROSE, {"p": f'<w:pPrChange {W} w:id="1" w:author="t"><w:pPr><w:jc w:val="left"/></w:pPr></w:pPrChange>'}),
]


@pytest.mark.parametrize("where, look", [item[1:] for item in RIGHT_LOOKS], ids=[item[0] for item in RIGHT_LOOKS])
def test_right_look_is_not_reported(where, look):
    assert _format(where, **look) == ([], None)


LIKE_NOTHING = {"p": '<w:ind w:firstLine="0"/><w:jc w:val="left"/>' + SPACING.format(360, "auto"),
                "r": '<w:rFonts w:eastAsia="楷体" w:ascii="Arial"/><w:sz w:val="21"/>'}


@pytest.mark.parametrize("text, lines, extra", [
    ("（1）先统一列名，再统一单位。", (), {}), ("2. 先统一列名，再统一单位。", (), {}), ("①先统一列名，再统一单位。", (), {}),
    ("“整理以前先统一列名，再统一单位。”", (), {}), ("整理以前先统一列名，再统一单位。", ("有研究这样写：",), {}),
    ("整理以前先统一列名，再统一单位。", (), {"p": '<w:ind w:left="960"/>'}), ("定理2.1 整理以前先统一列名。", (), {}),
    ("注：整理以前先统一列名。", (), {}), ("整理以前先统一列名。", (("picture", ""), ("figure", "图2.2 列名")), {}), ("整理的次序", (), {}),
    ("All names are made the same first.", (), {}),
], ids=["list", "list with a dot", "circled", "quotation marks", "quotation after a colon", "indented block", "theorem", "note",
        "under a figure", "no sentence", "English"])
def test_what_may_not_be_body_text_is_left_alone(text, lines, extra):
    before = [line if isinstance(line, tuple) else ("text", line) for line in lines]
    document = reopen(make(changed((SUMMARY, *before, text, SUMMARY))))
    _looks(_paragraph(document, text), **LIKE_NOTHING | extra)
    checked = results(save(document))
    assert checked["F-1"].issues == [] and checked["F-1"].reason is None


def test_paragraph_with_a_formula_may_have_its_own_spacing():
    def formula(document, paragraph):
        paragraph._p.append(parse_xml(FORMULA))
    look = {"p": '<w:spacing w:before="60" w:after="60" w:line="240" w:lineRule="auto"/><w:jc w:val="left"/>'}
    said, _ = _format(PROSE, edit=formula, **look)
    assert [item[1] for item in said] == ["正文对齐不对"]
    assert [item[1] for item in _format(PROSE, **look)[0]] == ["正文对齐不对", "正文行距不对", "正文段距不对"]


def test_same_look_from_styles_and_by_hand_reads_the_same():
    from app.format_check.word import read_word
    def looks(content):
        para = next(para for para in read_word(content).paras if para.text == PROSE)
        return para.layout, para.faces
    lines = changed((SUMMARY, PROSE, SUMMARY))
    by_style, by_hand = looks(make(lines)), looks(make(lines, styled=False))
    inherited = reopen(make(lines))
    style = inherited.styles.add_style("论文段落", 1)
    style.base_style = inherited.styles["Normal"]
    _paragraph(inherited, PROSE).style = style
    assert by_style == by_hand == looks(save(inherited))


def test_theme_font_is_followed_to_its_name():
    look = {"r": '<w:rFonts w:asciiTheme="minorHAnsi"/>'}
    said, _ = _format("数据来自 CSV 文件，已经核对。", lines=("数据来自 CSV 文件，已经核对。",), **look)
    assert [item[2] for item in said] == ["英文和数字是 Cambria，应为 Times New Roman"]


def _grid(document, _):
    for grid in document.element.body.iter(qn("w:docGrid")):
        grid.set(qn("w:type"), "lines")
        grid.set(qn("w:linePitch"), "312")


def test_space_in_lines_needs_the_page_grid():
    look = {"p": '<w:spacing w:beforeLines="50" w:before="0" w:after="0" w:line="400" w:lineRule="exact"/>'}
    said, unread = _format(PROSE, **look)
    assert said == [] and unread == "1 段的段距没有核对，按行或自动设置，算不出磅值，在“2.2 小结”"
    said, unread = _format(PROSE, edit=_grid, **look)
    assert [item[2] for item in said] == ["段前是 7.8 磅，应为 0 磅"] and unread is None


def test_unread_places_do_not_hide_the_others():
    """A first line pushed in by spaces is not judged. Everything else about it is (D-205)."""
    text = "\u3000\u3000" + PROSE
    document = reopen(make(changed((SUMMARY, text, SUMMARY))))
    paragraph = next(paragraph for paragraph in document.paragraphs if paragraph.text == text)
    _looks(paragraph, p='<w:ind w:firstLine="0"/>')
    body = results(save(document))["F-1"]
    assert (body.status, body.issues) == (Status.PASSED, [])
    assert body.reason == "1 段的缩进没有核对，首行用空格或制表符顶出，在“2.2 小结”"
    _looks(paragraph, p='<w:jc w:val="left"/>')
    body = results(save(document))["F-1"]
    assert body.status is Status.ISSUES and [issue.kind for issue in body.issues] == ["正文对齐不对"] and "没有核对" in body.reason


def test_rest_of_a_sentence_after_a_formula_may_start_at_the_margin():
    said, unread = _format(PROSE, lines=("数量按下式计算：", "{math}\t(2.1)"), p='<w:ind w:firstLine="0"/>')
    assert said == [] and "可能接着上一段的话" in unread


@pytest.mark.parametrize("gap, message", [
    ("", "编号后没有空格，应空一个汉字，或两个半角空格"), (" ", "编号后只有一个半角空格，应空一个汉字，或两个半角空格"),
    ("  ", None), ("\u3000", None), ("\t", None)])
def test_space_after_a_typed_number(gap, message):
    def edit(_, paragraph):
        paragraph.runs[0].text = f"2.1{gap}数据"
    said, _ = _format("2.1 数据", edit=edit)
    assert [item[:3] for item in said] == ([("F-2", "标题编号后空格不对", message)] if message else [])


@pytest.mark.parametrize("chapter_format, places", [("decimal", 2), ("chineseCountingThousand", 0)])
def test_chapter_number_in_digits(chapter_format, places):
    checked = results(make(generated=True, chapter_format=chapter_format))
    assert [(issue.kind, len(issue.spots)) for issue in checked["F-2"].issues] == ([("章号写法不对", 2)] if places else [])


def test_full_width_dot_in_a_section_number():
    def edit(_, paragraph):
        paragraph.runs[0].text = "2．1\u3000数据"
    assert [item[1] for item in _format("2.1 数据", edit=edit)[0]] == ["节号写法不对"]


def test_many_places_of_one_kind_are_one_problem():
    lines = [f"第{chinese_number(number)}段用来核对归组，内容虚构。" for number in range(1, 33)]
    document = reopen(make(changed((SUMMARY, *lines, SUMMARY))))
    for number, line in enumerate(lines):
        wrong = {"p": SPACING.format(360, "auto")} if number < 30 else {"r": '<w:rFonts w:eastAsia="楷体"/>'}
        _looks(_paragraph(document, line), **wrong)
    assert groups(save(document)) == [("F-1", "正文行距不对", 30), ("F-1", "正文字体不对", 2)]


# The synthetic theses. S02 and S05 hold text from real papers, so none of them is in the repository.

# F-3, F-7, F-13 and F-15: captions, tables, empty lines and formulas

KAITI, SMALL = '<w:rFonts w:eastAsia="楷体"/>', '<w:sz w:val="21"/>'
F3, F7, F13, F15 = "F-3", "F-7", "F-13", "F-15"


def _objects(edits=(), looks=(), change=None):
    """What F-3 to F-15 say after `edits` to the lines and `looks` by hand on some of the paragraphs."""
    document = reopen(make(changed(*edits)))
    for where, look in looks:
        for paragraph in [*document.paragraphs, *(cell for table in document.tables for row in table.rows for box in row.cells for cell in box.paragraphs)]:
            if paragraph.text.strip() == where:
                _looks(paragraph, **look)
    if change:
        change(document)
    checked = results(save(document))
    said = [(check, issue.kind, spot.message, spot.evidence[0]) for check in (F3, F7, F13, F15) for issue in checked[check].issues for spot in issue.spots]
    return said, {check: checked[check].reason for check in (F3, F7, F13, F15) if checked[check].reason}


WRONG_OBJECTS = [
    ("size of a caption", [], [("图1.1 整理步骤", {"r": SMALL})], [(F3, "图题字号不对", "字号是五号（10.5 磅），应为 11 磅")]),
    ("font of a table title", [], [("表1.1 各步耗时", {"r": KAITI})], [(F3, "表题字体不对", "汉字是楷体，应为宋体")]),
    ("caption to the left", [], [("图2.1 数据分布", {"p": '<w:jc w:val="left"/>'})], [(F3, "图题对齐不对", "左对齐，应为居中")]),
    ("space around a table title", [], [("表1.1 各步耗时", {"p": '<w:spacing w:before="0" w:after="0"/>'})],
     [(F3, "表题段距不对", "段前是 0 磅，应为 12 磅；段后是 0 磅，应为 6 磅")]),
    ("space around a caption", [], [("图1.1 整理步骤", {"p": '<w:spacing w:before="0" w:after="60"/>'})],
     [(F3, "图题段距不对", "段前是 0 磅，应为 6 磅；段后是 3 磅，应为 12 磅")]),
    ("figure under its caption", [(SUMMARY, SUMMARY, ("figure", "图2.2 来源"), ("picture", ""), SUMMARY)], [], [(F3, "图题位置不对", "图题在图的上方，应在下方")]),
    ("title under its table", [(SUMMARY, SUMMARY, ("grid", ""), ("table", "表2.1 来源"), SUMMARY)], [],
     [(F3, "表题位置不对", "表题在表的下方，应在上方")]),
    ("one full stop", [("图1.2 检查点", "图1.2 检查点。")], [], [(F3, "题注句号不统一", "结尾有句号，其余 4 条没有")]),
    ("one without", [("图1.1 整理步骤", "图1.1 整理步骤。"), ("表1.1 各步耗时", "表1.1 各步耗时。"), ("图2.1 数据分布", "图2.1 数据分布。"),
                     ("图A.1 补充图", "图A.1 补充图。")], [], [(F3, "题注句号不统一", "结尾没有句号，其余 4 条有")]),
    ("empty line after a formula", [("{math}\t(1.2)", "{math}\t(1.2)", ("text", ""), ("text", ""))], [], [(F7, "公式后空行", "公式后面有空行，不应该有")]),
    ("empty line between two figures", [("图2.1 数据分布", "图2.1 数据分布", ("text", ""), ("picture", ""), ("figure", "图2.2 来源"))], [],
     [(F7, "相邻两图间空行", "这幅图和下一幅图之间有空行，不应该有")]),
    ("formula without a number", [(SUMMARY, "合计按下式计算：", "{math}", SUMMARY)], [], [(F13, "公式缺编号", "独立成行的公式没有编号")]),
    ("numbers with a dash", [("图1.1 整理步骤", "图1-1 整理步骤"), ("图1.2 检查点", "图1-2 检查点"), ("图2.1 数据分布", "图2-1 数据分布")], [],
     [(F15, "编号分隔符不对", f"图 {number} 中间是“-”，应该用半角小数点") for number in ("1-1", "1-2", "2-1")]),
    ("full-width dot", [("图2.1 数据分布", "图2．1 数据分布")], [], [(F15, "编号分隔符不对", "图 2.1 中间是“．”，应该用半角小数点")]),
    ("numbered straight through", [
        ("图1.1 整理步骤", "图1 整理步骤"), ("图1.2 检查点", "图2 检查点"), ("图2.1 数据分布", "图3 数据分布"), (STEPS, "见图1和表1.1。"),
        (POINT, "见图2。"), (RESULT, "见图3和文献[4]。")], [],
     [(F15, "没有按章编号", f"图 {number} 没有写章号，应该像“图 {example}”") for number, example in ((1, "1.1"), (2, "1.1"), (3, "2.1"))]),
]


@pytest.mark.parametrize("edits, looks, expected", [item[1:] for item in WRONG_OBJECTS], ids=[item[0] for item in WRONG_OBJECTS])
def test_wrong_object_is_reported(edits, looks, expected):
    assert [item[:3] for item in _objects(edits, looks)[0]] == expected


def _formulas(document):
    return [paragraph for paragraph in document.paragraphs if paragraph.style.name == "公式"]


def _tabbed(paragraph, kind="center", place=4153):
    """Put the formula in the middle with a tab stop, as many do to have the number at the right."""
    _looks(paragraph, p=f'<w:tabs><w:tab w:val="{kind}" w:pos="{place}"/><w:tab w:val="right" w:pos="8306"/></w:tabs><w:ind w:firstLine="0"/>')
    tab = parse_xml(f"<w:r {W}><w:tab/></w:r>")
    paragraph._p.insert(1, tab)


@pytest.mark.parametrize("change, expected, unread", [
    (lambda first, second: None, [], None),
    (lambda first, second: (_looks(first, p='<w:spacing w:line="600" w:lineRule="atLeast"/>'),), [("公式行距不对", "行距是最小值 30 磅，应为单倍")], None),
    (lambda first, second: _looks(first, p='<w:spacing w:before="0" w:after="0"/>'), [("公式段距不对", "段前是 0 磅，应为 6 磅；段后是 0 磅，应为 6 磅")], None),
    (lambda first, second: _looks(first, p='<w:ind w:firstLine="0"/>'), [("公式没有居中或缩进", "既没有居中，也没有缩进 2 字")], None),
    (lambda first, second: _looks(first, p='<w:ind w:left="480" w:firstLine="0"/>'), [], None),
    (lambda first, second: (_middle(first), _middle(second)), [], None),
    (lambda first, second: _middle(second), [("公式排列不统一", "这个公式居中，其余 1 个缩进 2 字")], None),
    (lambda first, second: _middle(first), [("公式排列不统一", "这个公式缩进 2 字，其余 1 个居中")], None),
    (lambda first, second: _tabbed(first, "left", 480), [], "排列没有核对"),
    (lambda first, second: first._p.insert(1, parse_xml(f'<w:r {W}><w:t xml:space="preserve">    </w:t></w:r>')), [], "排列没有核对"),
], ids=["indented", "line spacing", "space around", "at the margin", "left indent", "both in the middle", "later one differs",
        "of two the later one is listed", "tab that is not in the middle", "spaces"])
def test_place_and_spacing_of_formulas(change, expected, unread):
    said, reasons = _objects(change=lambda document: change(*_formulas(document)))
    assert [item[1:3] for item in said] == expected and {item[0] for item in said} <= {F13}
    assert unread in reasons[F13] if unread else F13 not in reasons


def _middle(paragraph):
    width = 432 * 20  # python-docx's own page: 8.5 inches with 1.25 inches at each side
    _tabbed(paragraph, place=width // 2)


def test_number_inside_the_formula_is_read():
    """Word's own way to number a formula. The brackets are a setting there, and 4-2 is not the number."""
    def change(document):
        for number, paragraph in enumerate(_formulas(document), 1):
            for item in list(paragraph._p)[1:]:
                paragraph._p.remove(item)
            paragraph._p.append(parse_xml(
                '<m:oMathPara xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:oMath><m:eqArr><m:e><m:r><m:t>a=4-2#</m:t></m:r>'
                f'<m:d><m:e><m:r><m:t>1.{number}</m:t></m:r></m:e></m:d></m:e></m:eqArr></m:oMath></m:oMathPara>'))
        everything.append(save(document))
    everything = []
    assert _objects(change=change) == ([], {})
    assert groups(everything[0]) == []


RIGHT_OBJECTS = [
    ("English caption and continued table", [
        ("图1.1 整理步骤", "图1.1 整理步骤", ("figure", "Figure 1.1 Steps")), ("表1.1 各步耗时", "表1.1 各步耗时", ("grid", ""), "续表1.1 各步耗时")],
     [("Figure 1.1 Steps", {"r": '<w:rFonts w:ascii="Arial"/>' + SMALL}), ("续表1.1 各步耗时", {"p": '<w:jc w:val="right"/>', "r": KAITI + SMALL})]),
    ("every caption ends with a full stop", [(text, f"{text}。") for kind, text in CLEAN if kind in ("figure", "table")], []),
    ("figures one after another", [(SUMMARY, ("picture", ""), ("figure", "图2.2 来源"), ("picture", ""), ("figure", "图2.3 去向"), SUMMARY)], []),
    ("space given to the picture, as in the template", [], [("图1.1 整理步骤", {"p": '<w:spacing w:before="0" w:after="0"/>'})]),
    ("empty lines between words", [(SUMMARY, SUMMARY, ("text", ""), ("text", ""), SCOPE)], []),
    ("last line of a derivation has the number", [("{math}\t(1.1)", "{math}", "{math}", "{math}\t(1.1)")], []),
    ("appendix", [("图A.1 补充图", "图A-1 补充图"), ("补充图见图A.1。", "补充图见图A-1。")], [("图A-1 补充图", {"r": KAITI})]),
    ("note under a table", [("表1.1 各步耗时", "表1.1 各步耗时", ("grid", "注：以分钟计|甲"), "续表1.1 各步耗时")], [("注：以分钟计", {"r": SMALL})]),
    ("Latin letters in a table", [], [("0", {"r": '<w:rFonts w:ascii="Arial"/>'})]),
]


@pytest.mark.parametrize("edits, looks", [item[1:] for item in RIGHT_OBJECTS], ids=[item[0] for item in RIGHT_OBJECTS])
def test_right_object_is_not_reported(edits, looks):
    assert _objects(edits, looks) == ([], {})


def test_text_of_one_table_is_one_place():
    look = {"p": '<w:spacing w:before="0" w:after="0"/>'}
    titled = [("表1.1 各步耗时", "表1.1 各步耗时", ("grid", "甲列|乙列|丙列|丁列"), "续表1.1 各步耗时")]
    every, some = ([(word, look) for word in words] for words in (("甲列", "乙列", "丙列", "丁列"), ("甲列", "乙列")))
    message = "段前是 0 磅，应为 3 磅；段后是 0 磅，应为 3 磅"
    assert _objects(titled, every)[0] == [(F3, "表内段距不对", message, "甲列")]
    assert _objects(titled, some)[0] == [(F3, "表内段距不对", f"有 2 段文字：{message}", "甲列")]


def test_table_without_lines_or_without_a_title_is_left_alone():
    look = [("甲列", {"r": KAITI})]
    assert _objects([(SUMMARY, SUMMARY, ("grid", "甲列|乙列"), SCOPE)], look) == ([], {})  # A listing in a frame, for one
    titled = [("表1.1 各步耗时", "表1.1 各步耗时", ("grid", "甲列|乙列"), "续表1.1 各步耗时")]
    def without_lines(document):
        for table in document.tables:
            table._tbl.tblPr.find(qn("w:tblStyle")).set(qn("w:val"), "TableNormal")
    assert [item[1] for item in _objects(titled, look)[0]] == ["表内字体不对"]
    assert _objects(titled, look, without_lines)[0] == []


@pytest.mark.parametrize("lines", [
    [("picture", ""), ("figure", "图2.2 来源"), ("picture", ""), SUMMARY],  # A figure on both sides
    [("figure", "图2.2 来源"), ("picture", ""), "左：甲组", SUMMARY],  # What follows may be the real caption
], ids=["figures on both sides", "short words beside it"])
def test_side_of_a_caption_that_is_not_certain(lines):
    said, reasons = _objects([(SUMMARY, SUMMARY, *lines)])
    assert said == [] and "位置没有核对，分不清它属于哪个图" in reasons[F3]


def test_empty_line_between_a_figure_and_the_caption_above_it_is_not_between_two_figures():
    said, _ = _objects([(SUMMARY, SUMMARY, ("figure", "图2.2 来源"), ("text", ""), ("picture", ""), SUMMARY)])
    assert [item[1] for item in said] == ["图题位置不对"]


def _as_picture(number):
    """The formula with this number becomes a picture."""
    def change(document):
        drawing = next(document.element.body.iter(qn("w:drawing")))
        paragraph = next(paragraph for paragraph in _formulas(document) if paragraph.text.endswith(number))
        math = next(item for item in paragraph._p if item.tag.endswith("}oMath"))
        run = parse_xml(f"<w:r {W}/>")
        run.append(deepcopy(drawing))
        paragraph._p.replace(math, run)
    return change


def test_formula_that_is_a_picture_is_listed_as_unread():
    said, reasons = _objects(change=_as_picture("(1.2)"))
    assert said == [] and reasons == {F13: "1 个公式是图片，没有读到：(1.2)"}


@pytest.mark.parametrize("number, listed", [("1-2", ["(1-1)", "(1-2)"]), ("1-7", ["(1-1)"])], ids=["next to a formula", "on its own"])
def test_number_of_a_picture_counts_only_next_to_that_of_a_formula(number, listed):
    """A number that follows no formula may be that of a part of a figure."""
    edits = [("{math}\t(1.1)", "{math}\t(1-1)"), ("{math}\t(1.2)", f"{{math}}\t({number})")]
    said, _ = _objects(edits, change=_as_picture(f"({number})"))
    assert [item[:3] for item in said] == [(F15, "编号分隔符不对", f"式{shown} 中间是“-”，应该用半角小数点") for shown in listed]


def test_caption_number_that_cannot_be_read_is_mentioned():
    _, reasons = _objects([("图2.1 数据分布", "图二-1 数据分布")])
    assert reasons[F3] == reasons[F15] == "有图题或表题的编号读不出，没有核对"


def test_heading_styles_that_the_template_uses_for_captions():
    """Level 5 and 7 are for the captions there, and level 8 for references."""
    def change(document):
        for paragraph in document.paragraphs:
            level = {"图题": 4, "表题": 6, "文献条目": 7}.get(paragraph.style.name)
            if level:
                _looks(paragraph, p=f'<w:outlineLvl w:val="{level}"/>')
    document = reopen(make())
    change(document)
    assert {check: result.status for check, result in results(save(document)).items()} == dict.fromkeys(ALL, Status.PASSED)


# F-5, F-10 and F-12: page setup, headers and page numbers, abstracts, contents, and the order of the parts

F5, F10, F12 = "F-5", "F-10", "F-12"
ENGLISH = "We sort sample data and count the time that every step takes."
SAME_PAGE = {"p": '<w:pageBreakBefore w:val="0"/>'}
PLACES = "cover", "版权声明", "摘要", "ABSTRACT", "目录", "正文", "参考文献", "附录", "致谢"  # The sections of the clean thesis


def _page(document, name):
    return document.sections[PLACES.index(name)]


def _pages(edits=(), looks=(), change=None):
    """What F-5, F-10 and F-12 say after `edits` to the lines, `looks` by hand on some paragraphs, and a change to the file."""
    document = reopen(make(changed(*edits)))
    for where, look in looks:
        shown = [paragraph for paragraph in document.paragraphs if paragraph.text.replace("\u3000", " ").strip() == where]
        assert shown, where
        for paragraph in shown:
            _looks(paragraph, **look)
    if change:
        change(document)
    checked = results(save(document))
    said = [(check, issue.kind, spot.message, spot.section) for check in (F5, F10, F12) for issue in checked[check].issues for spot in issue.spots]
    return said, {check: checked[check].reason for check in (F5, F10, F12) if checked[check].reason}


def _own(document, name, side="header", even=False):
    """The header or footer of one section only, with the text it had."""
    number = PLACES.index(name)
    sides = [getattr(document.sections[place], f"even_page_{side}" if even else side) for place in (number, number + 1) if place < len(PLACES)]
    parts = [deepcopy(part._element) for part in sides]
    for part, old in zip(sides, parts, strict=True):  # The next section goes on as before.
        part.is_linked_to_previous = False
        for item in list(part._element):
            part._element.remove(item)
        part._element.extend(old)
    return sides[0]


def _in_header(name, **look):
    return lambda document: _looks(_own(document, name).paragraphs[0], **look)


def _in_footer(name, **look):
    def change(document):
        for even in (False, True):
            _looks(_own(document, name, "footer", even).paragraphs[0], **look)
    return change


def _numbers(name, **values):
    """Sets how the pages of one section are numbered. None takes a setting away."""
    def change(document):
        item = _page(document, name)._sectPr.find(qn("w:pgNumType"))
        if item is None:
            item = parse_xml(f"<w:pgNumType {W}/>")
            _page(document, name)._sectPr.append(item)
        for key, value in values.items():
            if value is None:
                item.attrib.pop(qn(f"w:{key}"), None)
            else:
                item.set(qn(f"w:{key}"), value)
    return change


def _measure(name, **values):
    def change(document):
        for key, value in values.items():
            setattr(_page(document, name), key, Cm(value))
    return change


def _clear(*sides):
    def change(document):
        for section in document.sections:
            for side in sides:
                for paragraph in getattr(section, side).paragraphs:
                    paragraph.clear()
    return change


def _field(code, shown="1", side="footer"):
    """Every page number becomes this field."""
    def change(document):
        for section in document.sections[2:3]:
            for name in (side, f"even_page_{side}"):
                paragraph = getattr(section, name).paragraphs[0]
                paragraph.clear()
                field(paragraph, code, shown)
    return change


def _around_number(before, after):
    def change(document):
        for name in ("footer", "even_page_footer"):
            paragraph = getattr(_page(document, "摘要"), name).paragraphs[0]
            paragraph._p.insert(1, parse_xml(f"<w:r {W}><w:t>{before}</w:t></w:r>"))
            paragraph.add_run(after)
    return change


def _all(*changes):
    return lambda document: [change(document) for change in changes]


FROM_ABSTRACT = ["摘要", "ABSTRACT", "目录", "第一章 绪论", "参考文献", "附录A 补充材料", "致谢"]

ABSTRACT_FROM_1 = _numbers("摘要", start="1")  # Then its first page is surely an odd one.

WRONG_PAGES = [
    ("paper of another size", {"change": _measure("附录", page_width=21.59, page_height=27.94)},
     [(F5, "纸张不对", "纸张是 21.6×27.9 厘米，应为 A4（21.0×29.7 厘米）", "附录A 补充材料")]),
    ("margins of one section", {"change": _measure("正文", left_margin=3.17, top_margin=2.54)},
     [(F5, "页边距不对", "上边距是 2.54 厘米，应为 3.0 厘米；左边距是 3.17 厘米，应为 2.6 厘米", "第一章 绪论")]),
    ("distance of the header", {"change": _measure("致谢", header_distance=1.5)},
     [(F5, "页眉页脚位置不对", "页眉距边界 1.50 厘米，应为 2 厘米", "致谢")]),
    ("font of a header", {"change": _in_header("正文", r=KAITI)}, [(F5, "页眉字体不对", "奇数页汉字是楷体，应为宋体", "第一章 绪论")]),
    ("size of a header", {"change": _all(ABSTRACT_FROM_1, _in_header("摘要", r='<w:sz w:val="24"/>'))},
     [(F5, "页眉字号不对", "奇数页字号是小四号（12 磅），应为五号（10.5 磅）", "摘要")]),
    ("header to the left", {"change": _all(ABSTRACT_FROM_1, _in_header("摘要", p='<w:jc w:val="left"/>'))}, [(F5, "页眉对齐不对", "奇数页左对齐，应为居中", "摘要")]),
    ("header without a line", {"change": _in_header("附录", p='<w:pBdr><w:bottom w:val="nil"/></w:pBdr>')},
     [(F5, "页眉横线不对", "奇数页页眉下面没有横线", "附录A 补充材料")]),
    ("no header anywhere", {"change": _clear("header", "even_page_header")}, [(F5, "没有页眉", "没有页眉，从摘要起每页都应该有", name) for name in FROM_ABSTRACT]),
    ("first page without a header", {"change": lambda document: setattr(_page(document, "致谢"), "different_first_page_header_footer", True)},
     [(F5, "没有页眉", "首页没有页眉，从摘要起每页都应该有", "致谢"), (F5, "没有页码", "首页没有页码，从摘要起每页都应该有", "致谢")]),
    ("no page numbers", {"change": _clear("footer", "even_page_footer")}, [(F5, "没有页码", "没有页码，从摘要起每页都应该有", name) for name in FROM_ABSTRACT]),
    ("lines beside the number", {"change": _around_number("- ", " -")},
     [(F5, "页码有修饰线", "页码两侧有修饰线，应该只写数字", name) for name in FROM_ABSTRACT]),
    ("numbers in dashes by Word", {"change": _numbers("参考文献", fmt="numberInDash")},
     [(F5, "页码有修饰线", "页码两侧有修饰线，应该只写数字", "参考文献")]),
    ("number to the right", {"change": _in_footer("致谢", p='<w:jc w:val="right"/>')}, [(F5, "页码对齐不对", "右对齐，应为居中", "致谢")]),
    ("font and size of the number", {"change": _in_footer("致谢", r='<w:rFonts w:ascii="Arial"/><w:sz w:val="28"/>')},
     [(F5, "页码字体不对", "英文和数字是 Arial，应为 Times New Roman", "致谢"), (F5, "页码字号不对", "字号是四号（14 磅），应为五号（10.5 磅）", "致谢")]),
    ("Arabic numbers in front", {"change": _numbers("目录", fmt=None)}, [(F5, "页码样式不对", "页码用阿拉伯数字，摘要到目录应为大写罗马数字", "目录")]),
    ("small Roman numbers", {"change": _numbers("摘要", fmt="lowerRoman")}, [(F5, "页码样式不对", "页码用小写罗马数字，摘要到目录应为大写罗马数字", "摘要")]),
    ("Roman numbers in a chapter", {"change": _numbers("正文", fmt="upperRoman")},
     [(F5, "页码样式不对", "页码用大写罗马数字，从第一章起应为阿拉伯数字", "第一章 绪论")]),
    ("Roman numbers by the field itself", {"change": _field("PAGE \\* ROMAN", "I")},
     [(F5, "页码样式不对", "页码用大写罗马数字，从第一章起应为阿拉伯数字", name) for name in FROM_ABSTRACT[3:]]),
    ("first chapter goes on counting", {"change": _numbers("正文", start=None)},
     [(F5, "页码起点不对", "第一章的页码接着前面的往下排，应该从 1 开始", "第一章 绪论")]),
    ("first chapter starts later", {"change": _numbers("正文", start="5")}, [(F5, "页码起点不对", "第一章的页码从 5 开始，应该从 1 开始", "第一章 绪论")]),
    ("counting starts again", {"change": _numbers("参考文献", start="1")},
     [(F5, "页码起点不对", "页码又从 1 开始，应该接着前面的往下排", "参考文献")]),
    ("contents and chapters in one section", {"edits": [(("section", "*"),)]},
     [(F5, "页码样式不对", "摘要到目录和第一章在同一节，页码都用大写罗马数字，应该前面用大写罗马数字，从第一章起用阿拉伯数字", "目录")]),
    # F-10
    ("font of the word ABSTRACT", {"looks": [("ABSTRACT", {"r": '<w:rFonts w:ascii="Times New Roman"/>'})]},
     [(F10, "ABSTRACT 字体不对", "英文和数字是 Times New Roman，应为 Arial", "ABSTRACT")]),
    ("space around the word ABSTRACT", {"looks": [("ABSTRACT", {"p": '<w:spacing w:before="120" w:after="160" w:line="400" w:lineRule="exact"/>', "r": '<w:sz w:val="24"/>'})]},
     [(F10, "ABSTRACT 字号不对", "字号是小四号（12 磅），应为三号（16 磅）", "ABSTRACT"), (F10, "ABSTRACT 行距不对", "行距是固定值 20 磅，应为单倍", "ABSTRACT"),
      (F10, "ABSTRACT 段距不对", "段前是 6 磅，应为 24 磅；段后是 8 磅，应为 18 磅", "ABSTRACT")]),
    ("Chinese abstract", {"looks": [("本文整理示例数据。", {"p": '<w:ind w:firstLine="0"/><w:spacing w:line="360" w:lineRule="auto"/>'})]},
     [(F10, "中文摘要行距不对", "行距是 1.5 倍，应为固定值 20 磅", "摘要"), (F10, "中文摘要缩进不对", "首行没有缩进，应为 2 字", "摘要")]),
    ("English abstract", {"looks": [(ENGLISH, {"p": '<w:jc w:val="left"/>', "r": '<w:rFonts w:ascii="Arial"/>'})]},
     [(F10, "英文摘要字体不对", "英文和数字是 Arial，应为 Times New Roman", "ABSTRACT"), (F10, "英文摘要对齐不对", "左对齐，应为两端对齐", "ABSTRACT")]),
    ("chapters in the contents", {"looks": [(line, {"r": '<w:rFonts w:eastAsia="宋体"/>'}) for line in ("第一章 绪论\t1", "第二章 结果\t3")]},
     [(F10, "目录章标题字体不对", "汉字是宋体，应为黑体", "目录")] * 2),
    ("sections in the contents", {"looks": [("1.2.1 步骤\t2", {"p": '<w:spacing w:before="120"/>', "r": KAITI})]},
     [(F10, "目录节标题字体不对", "汉字是楷体，应为宋体", "目录"), (F10, "目录节标题段距不对", "段前是 6 磅，应为 0 磅", "目录")]),
    ("size of the last parts in the contents", {"looks": [("致谢\t8", {"r": '<w:sz w:val="28"/>'})]},
     [(F10, "目录章标题字号不对", "字号是四号（14 磅），应为小四号（12 磅）", "目录")]),
    ("abstracts in the contents", {"edits": [("第一章 绪论\t1", "摘要\tI", "ABSTRACT\tII", "第一章 绪论\t1")]},
     [(F10, "目录列了摘要等前面的部分", f"目录里有“{name}”，应该从第一章开始", "目录") for name in ("摘要", "ABSTRACT")]),
    ("chapter missing from the contents", {"edits": [("第二章 结果\t3",)]}, [(F10, "目录漏列章标题", "目录里没有这一章", "第二章 结果")]),
    # F-12
    ("chapter right after another", {"looks": [("第二章 结果", SAME_PAGE)]},
     [(F12, "没有另起页", "标题前没有分节、分页符，也没有设“段前分页”", "第二章 结果")]),
    ("part right after another", {"edits": [(("section", "致谢"),)]}, [(F12, "没有另起页", "标题前没有分节、分页符，也没有设“段前分页”", "致谢")]),
    ("thanks before the references", {"edits": [(("section", "致谢"),), (("title", "致谢"),), ("感谢各位。",),
                                                (("section", "参考文献"), ("section", "致谢"), ("title", "致谢"), ("text", "感谢各位。"), ("section", "参考文献"))]},
     [(F12, "顺序不对", "“致谢”放在“参考文献”前面，应该在它后面", "致谢")]),
    ("symbols after the chapters", {"edits": [(("section", "参考文献"), ("section", "主要符号对照表"), ("title", "主要符号对照表"), ("text", "略。"), ("section", "参考文献"))]},
     [(F12, "顺序不对", "“主要符号对照表”放在“第二章 结果”后面，应该在它前面", "主要符号对照表")]),
]


@pytest.mark.parametrize("case, expected", [item[1:] for item in WRONG_PAGES], ids=[item[0] for item in WRONG_PAGES])
def test_reports_pages_contents_and_order(case, expected):
    said, reasons = _pages(**case)
    assert sorted(said) == sorted(expected)
    assert reasons == {}


def _turned(document):
    """A wide table on a page of its own, turned, with the margins turned too."""
    page = _page(document, "附录")
    page.page_width, page.page_height, page.top_margin, page.bottom_margin = Cm(29.7), Cm(21), Cm(2.6), Cm(2.6)
    page.left_margin, page.right_margin = Cm(2.5), Cm(3)


def _line_by(xml):
    """The header has this instead of a border under its text."""
    def change(document):
        header = _own(document, "致谢")
        _looks(header.paragraphs[0], p='<w:pBdr><w:bottom w:val="nil"/></w:pBdr>')
        header.paragraphs[0]._p.append(parse_xml(xml))
    return change


def _middle_tab(document):
    """Centered by the tab in the middle of the page."""
    header = _own(document, "致谢").paragraphs[0]
    _looks(header, p='<w:tabs><w:tab w:val="center" w:pos="4479"/></w:tabs><w:jc w:val="left"/>')
    header.runs[0].text = "\t致谢"


BREAK = '<w:br w:type="page"/>'
STATEMENT = [("section", "原创性声明"), ("title", "原创性声明和使用授权说明"), ("text", "本人声明所呈交的论文是本人的成果。")]


def _bare_statement(document):
    """The statement has neither a header nor a page number."""
    section = document.sections[-1]
    for name in ("header", "footer", "even_page_header", "even_page_footer"):
        part = getattr(section, name)
        part.is_linked_to_previous = False
        part.paragraphs[0].clear()


def _broken(where, last=False):
    """A page break by hand instead of the setting of the style."""
    def change(document):
        paragraph = _paragraph(document, where)
        _looks(paragraph, **SAME_PAGE)
        run = parse_xml(f"<w:r {W}>{BREAK}</w:r>")
        if last:
            paragraph._p.getprevious().append(run)
        else:
            paragraph._p.insert(1, run)
    return change


RIGHT_PAGES = [
    ("page turned for a wide table", {"change": _turned}),
    ("margins that differ by rounding", {"change": _measure("正文", left_margin=2.59, top_margin=3.05)}),
    ("header with an underline", {"change": _line_by(f'<w:r {W}><w:rPr><w:u w:val="single"/></w:rPr><w:t> </w:t></w:r>')}),
    ("header with a drawn line", {"change": _line_by(f'<w:r {W}><w:pict/></w:r>')}),
    ("thin line", {"change": _in_header("致谢", p='<w:pBdr><w:bottom w:val="single" w:sz="4"/></w:pBdr>')}),
    ("header centered by a tab", {"change": _middle_tab}),
    ("page number as small as in the template", {"change": _in_footer("致谢", r='<w:sz w:val="18"/>')}),
    ("new part on the next odd page", {"change": lambda document: setattr(_page(document, "参考文献"), "start_type", WD_SECTION.ODD_PAGE)}),
    ("statement without header and number", {"edits": [("感谢各位。", "感谢各位。", *STATEMENT)], "change": _bare_statement}),
    ("English abstract that does not begin further in", {"looks": [(ENGLISH, {"p": '<w:ind w:firstLine="0"/>'})]}),
    ("one word KEYWORDS", {"edits": [("KEY WORDS: Sample, Sorting, Method", "KEYWORDS: Sample, Sorting, Method")]}),
    ("numbers of the Chinese abstract in its own font", {
        "edits": [("本文整理示例数据。", "本文整理 12 组示例数据。")], "looks": [("本文整理 12 组示例数据。", {"r": '<w:rFonts w:ascii="宋体"/>'})]}),
    ("contents with other indents", {"looks": [("1.1 背景\t1", {"p": '<w:ind w:left="480"/>'}), ("1.2.1 步骤\t2", {"p": '<w:ind w:left="960"/>'})]}),
    ("contents with one level of sections", {"edits": [("1.2.1 步骤\t2",), ("1.2.2 范围\t2",)]}),
    ("contents with three levels of sections", {"edits": [("1.2.1 步骤\t2", "1.2.1 步骤\t2", "1.2.1.1 来源\t2"), ("1.2.1 步骤", "1.2.1 步骤", ("h4", "1.2.1.1 来源"))]}),
    ("last parts of the contents like its sections", {
        "looks": [("参考文献\t5", {"p": '<w:spacing w:before="0"/>', "r": '<w:rFonts w:eastAsia="宋体"/>'})]}),
    ("title and author above the abstract", {"edits": [(("english", "ABSTRACT"), "Sorting Methods for One Sample", ("english", "ABSTRACT"))]}),
    ("page break in front of the title", {"change": _broken("第二章 结果")}),
    ("page break behind the last words", {"change": _broken("第二章 结果", last=True)}),
    ("no appendix", {"edits": [(text,) for text in ("附录A 补充材料\t6", "附录B 问卷\t7", "附录A 补充材料", "补充图见图A.1。", "图A.1 补充图", "附录B 问卷", "问卷内容略。")]
                     + [(("section", "*附录"),)]}),
    ("resume and papers on one page", {"edits": [(("section", "致谢"), ("section", "个人简历"), ("title", "个人简历"), ("text", "略。"),
                                                  ("title", "在学期间发表的学术论文"), ("text", "略。"), ("section", "致谢"))]}),
]


@pytest.mark.parametrize("case", [item[1] for item in RIGHT_PAGES], ids=[item[0] for item in RIGHT_PAGES])
def test_pages_contents_and_order_that_are_right(case):
    assert _pages(**case) == ([], {})


def _continuous(document):
    page = _page(document, "参考文献")
    page.start_type, page.left_margin = WD_SECTION.CONTINUOUS, Cm(4)


def _empty_lines(document):
    title = _paragraph(document, "第二章 结果")
    _looks(title, **SAME_PAGE)
    for _ in range(3):
        title.insert_paragraph_before()


UNREAD_PAGES = [
    ("odd pages of a part that may be one even page", {"change": _in_header("致谢", r=KAITI)},
     {F5: "奇数页的页眉可能有问题，但看不出这一节有没有这种页，没有核对，在“致谢”"}),
    ("even pages of a short part", {"change": _all(lambda document: _own(document, "致谢", even=True).paragraphs[0].clear(),
                                                   lambda document: setattr(_page(document, "致谢"), "start_type", WD_SECTION.ODD_PAGE))},
     {F5: "偶数页的页眉可能有问题，但看不出这一节有没有这种页，没有核对，在“致谢”"}),
    ("section that goes on in the same page", {"change": _continuous}, {F5: "和前一节排在同一页上", F12: "1 个标题前只有空行"}),
    ("number that is calculated", {"change": _field("= 1 + 2", "3")}, {F5: "页脚里有数字、图片或别的域，看不出是不是页码"}),
    ("number set to go on", {"change": _numbers("致谢", start="9")}, {F5: "另外设了起始页码，看不出能不能接上，没有核对，在“致谢”"}),
    ("introduction without a number", {"edits": [("第一章 绪论", ("title", "前言"), ("text", "略。"), ("section", "正文"), "第一章 绪论")]},
     {F5: "第一章前面有认不出的内容"}),
    ("number in a frame", {"change": _in_footer("致谢", p='<w:framePr w:wrap="around" w:hAnchor="margin" w:xAlign="center"/>')},
     {F5: "页码的对齐读不出，没有核对，在“致谢”"}),
    ("no sentence in the English abstract", {"edits": [(ENGLISH, "To be written")]}, {F10: "没有读到英文摘要的正文"}),
    ("only empty lines before a chapter", {"change": _empty_lines}, {F12: "1 个标题前只有空行或图片，看不出有没有另起一页，没有核对，是“第二章 结果”"}),
    ("title that may be no title", {"looks": [("致谢", {"p": '<w:jc w:val="left"/>'})]}, {F12: "不能确认是标题，顺序和另起页没有核对，是“致谢”"}),
]


@pytest.mark.parametrize("case, expected", [item[1:] for item in UNREAD_PAGES], ids=[item[0] for item in UNREAD_PAGES])
def test_pages_that_cannot_be_judged_are_listed(case, expected):
    said, reasons = _pages(**case)
    assert said == []
    assert reasons.keys() == expected.keys()
    assert all(reasons[check].startswith(text) for check, text in expected.items())


def test_cover_has_no_page_number():
    def change(document):
        for section in document.sections[:1]:
            section.footer.is_linked_to_previous = False
            field(section.footer.paragraphs[0], "PAGE", "1")
    assert (F5, "封面有页码", "奇数页封面有页码，应该没有", "封面") in _pages(change=change)[0]


# F-4, F-9, F-11 and F-16: the list of references, citations and footnotes

SOURCES = "F-4", "F-9", "F-11", "F-16"
NOTE = "检查点由作者选定。"
SECOND = "{note:另一条脚注写在这里。}"
FLAT = "引用序号没用上标"
BY_NAME = [(CITED, "已有研究整理过这类数据（测试甲，2020；测试乙，2021）。"), (RESULT, "结果见图2.1（测试丁，2019）。"), (SUMMARY, "本章给出了结果（Tester A，2022）。")]
UNNUMBERED = "测试甲. 示例数据的整理. 示例学报, 2020, 1(1): 1-9.", "Tester A. Sorting sample data. Sample Conference, 2022: 20-29."


def _sources(edits=(), looks=(), change=None, note=None, generated=False):
    """What the four checks say. `note` is the look of the footnote in chapter 1."""
    document = reopen(make(changed(*edits), generated=generated))
    for where, look in looks:
        _looks(_paragraph(document, where), **look)
    if change:
        change(document)
    if note:
        _in_notes(document, lambda text: text == NOTE, **note)
    checked = results(save(document))
    said = [(check, issue.kind, spot.message, spot.evidence[0]) for check in SOURCES for issue in checked[check].issues for spot in issue.spots]
    return said, {check: checked[check].reason for check in SOURCES if checked[check].reason}


def _in_notes(document, which, p="", r=""):
    part = next(rel.target_part for rel in document.part.rels.values() if rel.reltype.endswith("/footnotes"))
    root = parse_xml(part.blob)
    for paragraph in root.iter(qn("w:p")):
        if which("".join(item.text for item in paragraph.iter(qn("w:t")))):
            for holder, settings in ((paragraph.pPr, p), (paragraph.r_lst[0].rPr, r)):
                for item in parse_xml(f"<w:pPr {W}>{settings}</w:pPr>"):
                    if (old := holder.find(item.tag)) is not None:
                        holder.remove(old)
                    holder.append(item)
    part._blob = tostring(root)


def _note_setting(**values):
    """Settings of the footnotes of the whole paper. None takes one away."""
    def change(document):
        for key, value in values.items():
            item = document.settings.element.find(f"{qn('w:footnotePr')}/{qn(f'w:{key}')}")
            if value is None:
                item.getparent().remove(item)
            else:
                item.set(qn("w:val"), value)
    return change


def _typed_mark(mark):
    def change(document):
        item = next(document.element.body.iter(qn("w:footnoteReference")))
        item.set(qn("w:customMarkFollows"), "1")
        item.addnext(parse_xml(f"<w:t {W}>{mark}</w:t>"))
    return change


def _list_indent(inside):
    """The entries take their indent from the list that numbers them, not from their style."""
    def change(document):
        style = document.styles["文献条目"].element.pPr
        style.remove(style.find(qn("w:ind")))
        number = style.find(f"{qn('w:numPr')}/{qn('w:numId')}").get(qn("w:val"))
        level = next(item for item in document.part.numbering_part.element.findall(qn("w:abstractNum"))
                     if item.get(qn("w:abstractNumId")) == number).find(qn("w:lvl"))
        level.append(parse_xml(f"<w:pPr {W}>{inside}</w:pPr>"))
    return change


WRONG_SOURCES = [
    ("size of an entry", {"looks": [(LAST, {"r": '<w:sz w:val="24"/>'})]}, [("F-4", "文献字号不对", "字号是小四号（12 磅），应为五号（10.5 磅）")]),
    ("fonts of an entry", {"looks": [(LAST, {"r": '<w:rFonts w:ascii="宋体" w:eastAsia="楷体"/>'})]},
     [("F-4", "文献字体不对", "汉字是楷体，应为宋体；英文和数字是宋体，应为 Times New Roman")]),
    ("lines of an entry", {"looks": [(LAST, {"p": '<w:spacing w:before="0" w:after="0" w:line="400" w:lineRule="exact"/>'})]},
     [("F-4", "文献行距不对", "行距是固定值 20 磅，应为固定值 16 磅"), ("F-4", "文献段距不对", "段前是 0 磅，应为 3 磅")]),
    ("entry that does not hang", {"looks": [(LAST, {"p": '<w:ind w:left="480" w:firstLine="0"/>'})]}, [("F-4", "文献缩进不对", "没有悬挂缩进")]),
    ("list that does not hang", {"generated": True, "change": _list_indent('<w:ind w:left="480" w:firstLine="0"/>')}, [("F-4", "文献缩进不对", "没有悬挂缩进")] * 4),
    ("numbers with a point", {"edits": refs("1. 测试甲. 示例数据的整理[J]. 示例学报, 2020.", "2. 测试乙. 另一种整理[J]. 示例学报, 2021.", "3. 测试丙. 第三种整理[J]. 示例学报, 2021.",
                                            "4. 测试丁. 第四种整理[J]. 示例学报, 2021.")},
     [("F-4", "文献序号写法不对", f"序号写成“{number}.”，应放在方括号里，如“[{number}]”") for number in range(1, 5)]),
    ("no kind of source", {"edits": [(LAST, "[4] 测试丁. 示例方法导论. 北京: 示例出版社, 2019.")]}, [("F-16", "文献缺类型标志", "没有方括号标出的类型标志，如 [J]、[M]")]),
    ("words in brackets that are not a kind", {"edits": [(LAST, "[4] 测试丁. 示例方法导论[Online]. 北京: [出版者不详], 2019[2020-01-02].")]},
     [("F-16", "文献缺类型标志", "没有方括号标出的类型标志，如 [J]、[M]")]),
    ("no kind in a list without numbers", {"edits": [*refs(*UNNUMBERED), (CITED, "略。"), (RESULT, "结果见图2.1。"), (SUMMARY, "本章给出了结果（测试甲，2020）。")]},
     [("F-9", "引用方式不对", "用了著者-出版年，应该用方括号里的上标序号"), *[("F-16", "文献缺类型标志", "没有方括号标出的类型标志，如 [J]、[M]")] * 2]),
    ("number on the line", {"edits": [(SUMMARY, "本章给出了结果[1-4]。")]}, [("F-9", FLAT, "“[1-4]”没有用上标")]),
    ("number after a closing quotation mark and after the sentence", {"edits": [(SUMMARY, "这叫作“整理”[2]，见过不少例子。", "本章给出了结果。[1-4]")]},
     [("F-9", FLAT, "“[2]”没有用上标"), ("F-9", FLAT, "“[1-4]”没有用上标")]),
    ("two numbers side by side", {"edits": [(SUMMARY, "本章给出了结果[3][4]。")]}, [("F-9", FLAT, "“[3]”没有用上标"), ("F-9", FLAT, "“[4]”没有用上标")]),
    ("no number raised anywhere", {"edits": [(CITED, "已有研究整理过这类数据[1]，后来又有补充[2-3]。"), (SUMMARY, "本章给出了结果[4]。")]},
     [("F-9", FLAT, f"“{shown}”没有用上标") for shown in ("[1]", "[2-3]", "[4]")]),
    ("words that only end like a preposition", {"edits": [(SUMMARY, "这类应用[1]和相关文章[2]，还有人的行为[3]，都有讨论。")]},
     [("F-9", FLAT, f"“[{number}]”没有用上标") for number in (1, 2, 3)]),
    ("author and year throughout", {"edits": BY_NAME}, [("F-9", "引用方式不对", "用了著者-出版年，应该用方括号里的上标序号")] * 3),
    ("size of a footnote", {"note": {"r": '<w:sz w:val="21"/>'}}, [("F-11", "脚注字号不对", "字号是五号（10.5 磅），应为小五号（9 磅）")]),
    ("fonts, alignment and lines of a footnote", {
        "note": {"r": '<w:rFonts w:eastAsia="楷体"/>', "p": '<w:jc w:val="left"/><w:spacing w:before="60" w:after="0" w:line="360" w:lineRule="auto"/>'}},
     [("F-11", "脚注字体不对", "汉字是楷体，应为宋体"), ("F-11", "脚注对齐不对", "左对齐，应为两端对齐"),
      ("F-11", "脚注行距不对", "行距是 1.5 倍，应为单倍"), ("F-11", "脚注段距不对", "段前是 3 磅，应为 0 磅")]),
    ("form of the footnote numbers", {"change": _note_setting(numFmt="decimal")}, [("F-11", "脚注编号样式不对", "脚注用 1、2、3 编号，应该用①②③")]),
    ("Word's own form of footnote numbers", {"change": _note_setting(numFmt=None)}, [("F-11", "脚注编号样式不对", "脚注用 1、2、3 编号，应该用①②③")]),
    ("footnotes that go on in the next chapter", {"edits": [(RESULT, RESULT + SECOND)], "change": _note_setting(numRestart="continuous")},
     [("F-11", "脚注没有每页重编号", "脚注的编号接着前面一页往下排，应该每页重新编号")]),
    ("footnotes that begin again only in the next section", {"edits": [(RESULT, RESULT + SECOND)], "change": _note_setting(numRestart="eachSect")},
     [("F-11", "脚注没有每页重编号", "脚注的编号接着前面一页往下排，应该每页重新编号")]),
]


@pytest.mark.parametrize("case, expected", [item[1:] for item in WRONG_SOURCES], ids=[item[0] for item in WRONG_SOURCES])
def test_reports_sources_and_notes(case, expected):
    said, reasons = _sources(**case)
    assert sorted(item[:3] for item in said) == sorted(expected)
    assert set(reasons) <= {"F-4"} and all("序号" in reason for reason in reasons.values())


RIGHT_SOURCES = [
    ("entry to the left, with full-width marks", {"edits": [(LAST, "[4] 测试丁．示例方法导论［Ｍ］．北京：示例出版社，2019")], "looks": [
        ("[4] 测试丁．示例方法导论［Ｍ］．北京：示例出版社，2019", {"p": '<w:jc w:val="left"/>'})]}),
    ("list that hangs", {"generated": True, "change": _list_indent('<w:ind w:left="480" w:hanging="480"/>')}),
    ("other ways to write the kind", {"edits": refs(
        "[1] 测试甲. 示例数据的整理 [ EB/ OL]. (2020-01-02)[2021-01-02].", "[2] 测试乙. 示例数据的补充[j]. 示例学报, 2021.",
        "[3] Tester A. Sorting sample data. Sample Conference, 2022: 20-29[C].", "[4] 测试丁. 示例方法导论【M】. 北京: 示例出版社, 2019.")}),
    ("kind on the next line of an entry", {"edits": [(LAST, "[4] 测试丁. 示例方法导论，一个很长的题名", ("ref", "和它的后半[M]. 北京: 示例出版社, 2019."))]}),
    ("subtitle inside the list", {"edits": [(FIRST, ("text", "中文文献"), FIRST)]}),
    ("results of the author without a kind", {"edits": [("致谢\t8", "个人简历、在学期间发表的学术论文与研究成果\t8", "致谢\t8"), (("section", "致谢"), ("section", "个人简历"), (
        "title", "个人简历、在学期间发表的学术论文与研究成果"), ("text", "[1] 测试作者. 示例记录的整理. 示例学报, 2025."), ("section", "致谢"))]}),
    ("number as a word of the sentence", {"edits": [(SUMMARY, "文献 [3] 提出了步骤，参见[1]、[2]，参考文献[4]也这样做。")]}),
    ("brackets that point to nothing in the list", {"edits": [(SUMMARY, "本章给出了结果^[1-4]^，用 x[0] 表示第一条，落在[20, 30]以内，取 a[15]。")]}),
    ("footnote in the other font, with the lines of the template's example", {
        "note": {"r": '<w:rFonts w:ascii="宋体"/>', "p": '<w:spacing w:before="0" w:after="0" w:line="400" w:lineRule="exact"/>'}}),
    ("fund on the page of the abstract", {"edits": [("本文整理示例数据。", "本文整理示例数据。{note:示例基金资助。}")],
                                          "change": lambda document: _in_notes(document, lambda text: "基金" in text, r='<w:sz w:val="21"/>', p='<w:jc w:val="left"/>')}),
    ("only one footnote", {"change": _note_setting(numRestart="continuous")}),
    ("footnotes that begin again in each section", {"edits": [("本文整理示例数据。", "本文整理示例数据。{note:示例基金资助。}")], "change": _note_setting(numRestart="eachSect")}),
    ("circled number typed by hand", {"change": _typed_mark("①")}),
]


@pytest.mark.parametrize("case", [item[1] for item in RIGHT_SOURCES], ids=[item[0] for item in RIGHT_SOURCES])
def test_does_not_report_sources_and_notes(case):
    assert _sources(**case) == ([], {})


UNSURE = "1 个方括号的上标没有核对，说不准是不是引用标注，在“2.2 小结”"
UNREAD_SOURCES = [
    ("bracket after a letter", [(SUMMARY, "本章给出了结果^[1-4]^，取 a[2]。")], None, {"F-9": UNSURE}),
    ("bracket like an interval", [(SUMMARY, "本章给出了结果^[1-4]^，评分落在两端[1, 4]。")], None, {"F-9": UNSURE}),
    ("bracket like a label", [(SUMMARY, "本章给出了结果^[1-4]^，先做步骤[2]。")], None, {"F-9": UNSURE}),
    ("citation in a caption", [("图2.1 数据分布", "图2.1 数据分布，引自示例汇编[4]")], None, {"F-9": "1 个方括号的上标没有核对，说不准是不是引用标注，在“2.1 数据”"}),
    ("no citation", [(CITED, "略。"), (RESULT, "结果见图2.1。"), (SUMMARY, "略。")], None, {"F-9": "正文里没有认出引用"}),
    ("list without numbers in which some entries have a kind", [*refs("测试甲. 示例数据的整理[J]. 示例学报, 2020.", "示例会议, 2022: 20-29. 一行不全的文字")], None, {
        "F-4": "没有读到文献的序号，序号写法没有核对", "F-16": "1 条文献的类型标志没有核对，文献没有序号，分不清是不是另一条的续行，在“参考文献”"}),
    ("no footnotes", [(POINT, "流程中的检查点见图1.2。")], None, {"F-11": "正文里没有脚注"}),
    ("mark typed by hand", [], _typed_mark("*"), {"F-11": "1 条脚注的编号是手工打的，没有核对"}),
    ("form that is not known", [], _note_setting(numFmt="hebrew1"), {"F-11": "算不出脚注的编号样式"}),
    ("two footnotes that can share a page", [(POINT, POINT + SECOND)], _note_setting(numRestart="continuous"),
     {"F-11": "脚注没有设成每页重新编号，看不出这些脚注是不是在同一页，没有核对"}),
]


@pytest.mark.parametrize("edits, change, expected", [item[1:] for item in UNREAD_SOURCES], ids=[item[0] for item in UNREAD_SOURCES])
def test_says_which_sources_and_notes_were_not_checked(edits, change, expected):
    said, reasons = _sources(edits, change=change)
    assert said == [] and reasons == expected


def test_entries_in_a_table_are_checked_only_for_number_and_kind():
    said, reasons = _sources(refs(("grid", "[1]|测试甲. 示例数据的整理[J]. 示例学报, 2020.|[2]|测试乙. 示例数据的补充. 示例学报, 2021.")) + [
        (CITED, "已有研究^[1]^。"), (RESULT, "结果见图2.1^[2]^。"), (SUMMARY, "略。")])
    assert [item[:2] for item in said] == [("F-16", "文献缺类型标志")]
    assert reasons == {"F-4": "2 条文献的排版没有核对，放在表格或文本框里，在“参考文献”"}


def test_order_with_references_after_each_chapter():
    edits = [("第二章 结果", ("title", "参考文献"), LAST, "第二章 结果")]
    assert not [item for item in _pages(edits)[0] if item[0] == F12]


# F-6, F-8 and F-14: keywords, what the abstracts and the acknowledgements hold, and the cover

FRONT = "F-6", "F-8", "F-14"
WORDS, KEYS = "关键词：示例，整理，方法", "KEY WORDS: Sample, Sorting, Method"
TITLE, AUTHOR, COLLEGE, MENTOR, DAY = "示例课题的整理方法", "姓名：测试作者", "院系：测试学院", "导师姓名：测试导师 教授", "二〇二六年十二月"
ABSTRACT = "本文整理示例数据。"
SMALL, SONG = '<w:sz w:val="24"/>', '<w:rFonts w:eastAsia="宋体"/>'
LONG = "谢" * 999 + "。"


def _front(edits=(), looks=(), change=None):
    document = reopen(make(changed(*edits)))
    for where, look in looks:
        _looks(_paragraph(document, where), **look)
    if change:
        change(document)
    checked = results(save(document))
    said = [(check, issue.kind, spot.message) for check in FRONT for issue in checked[check].issues for spot in issue.spots]
    return said, {check: checked[check].reason for check in FRONT if checked[check].reason}


def _cells(font="仿宋"):
    """The look of what is filled in on a cover made of cells."""
    def change(document):
        for cell in document.tables[0]._cells:
            _looks(cell.paragraphs[0], r=f'<w:rFonts w:eastAsia="{font}"/><w:sz w:val="32"/>')
    return change


def _count(name, count):
    return "F-6", "关键词个数不对", f"{name}关键词有 {count} 个，应为 3 至 5 个"


def _capital(word):
    return "F-6", "关键词首字母不对", f"“{word}”的首字母是小写，应该大写"


WRONG_FRONT = [
    ("too many keywords", {"edits": [(WORDS, "关键词：甲项，乙项，丙项，丁项，戊项，己项"), (KEYS, "KEYWORDS: One, Two, Three, Four, Five, Six")]},
     [_count("中文", 6), _count("英文", 6)]),
    ("too few keywords", {"edits": [(WORDS, "关键词：示例，整理")]}, [_count("中文", 2)]),
    ("keywords divided by 、", {"edits": [(WORDS, "关键词：示例、整理、方法")]}, [("F-6", "关键词分隔符不对", "中文关键词之间用了“、”，应该用逗号")]),
    ("semicolons in English", {"edits": [(KEYS, "KEY WORDS: Sample; Sorting; Method")]}, [("F-6", "关键词分隔符不对", "英文关键词之间用了“;”，应该用半角逗号")]),
    ("full-width comma in English", {"edits": [(KEYS, "KEY WORDS: Sample，Sorting, Method")]},
     [("F-6", "关键词分隔符不对", "英文关键词之间用了全角逗号，应该用半角逗号")]),
    ("word with an ordinary ending", {"edits": [(KEYS, "KEY WORDS: Sample, sorting, Method")]}, [_capital("sorting")]),
    ("word the cover writes with a capital", {"edits": [(KEYS, "KEY WORDS: sample, Sorting, Method"), ("Sorting Methods for a Sample Topic", "Methods for a Sample Topic")]},
     [_capital("sample")]),
    ("phrases without capitals", {"edits": [(KEYS, "KEY WORDS: route lookup, hash table, Method")]}, [_capital("route lookup"), _capital("hash table")]),
    ("picture in the abstract", {"edits": [(ABSTRACT, ABSTRACT, ("picture", ""), ("figure", "图1 示意"))]}, [("F-8", "摘要里有图", "摘要里放了图片，摘要不能有图")]),
    ("table in the English abstract", {"edits": [(KEYS, ("grid", ""), KEYS)]}, [("F-8", "摘要里有表", "英文摘要里放了表格，摘要不能有表")]),
    ("acknowledgements too long", {"edits": [("感谢各位。", LONG, "感谢。")]}, [("F-8", "致谢超长", "致谢有 1001 个汉字，应不超过 1000 个")]),
    ("title", {"looks": [(TITLE, {"r": SONG + '<w:sz w:val="44"/>', "p": '<w:jc w:val="left"/>'})]},
     [("F-14", "题目字体不对", "汉字是宋体，应为黑体"), ("F-14", "题目字号不对", "字号是二号（22 磅），应为一号（26 磅）"),
      ("F-14", "题目对齐不对", "左对齐，应为居中")]),
    ("title on two lines is one place", {"edits": [(TITLE, "示例课题的整理方法", "以及核对流程研究")],
                                         "looks": [("示例课题的整理方法", {"r": '<w:sz w:val="44"/>'}), ("以及核对流程研究", {"r": '<w:sz w:val="44"/>'})]},
     [("F-14", "题目字号不对", "字号是二号（22 磅），应为一号（26 磅）")]),
    ("author", {"looks": [(AUTHOR, {"r": SONG, "words": "测试作者"})]}, [("F-14", "作者信息字体不对", "汉字是宋体，应为仿宋")]),
    ("author in a cell", {"edits": [(AUTHOR, ("grid", "姓 名|测试作者|学 号|0000000000")), ("学号：0000000000",)], "change": _cells("宋体")},
     [("F-14", "作者信息字体不对", "汉字是宋体，应为仿宋")]),
    ("university before the college", {"edits": [(COLLEGE, "院系：北京大学测试学院")]}, [("F-14", "院系写法不对", "院系写成“北京大学测试学院”，前面不写“北京大学”")]),
    ("no position", {"edits": [(MENTOR, "导师姓名：测试导师")]}, [("F-14", "缺导师职称", "导师写成“测试导师”，姓名后应有职称，如“教授”")]),
    ("date in digits", {"edits": [(DAY, "2026年12月")]}, [("F-14", "日期写法不对", "日期写成“2026年12月”，应该用汉字，如“二〇二六年六月”")]),
    ("date half in digits, after a label", {"edits": [(DAY, "完成日期：2026年 十二月")]},
     [("F-14", "日期写法不对", "日期写成“2026年十二月”，应该用汉字，如“二〇二六年六月”")]),
    ("look of the date", {"looks": [(DAY, {"r": '<w:rFonts w:eastAsia="黑体"/>' + SMALL})]},
     [("F-14", "日期字体不对", "汉字是黑体，应为宋体"), ("F-14", "日期字号不对", "字号是小四号（12 磅），应为三号（16 磅）")]),
]


@pytest.mark.parametrize("case, expected", [item[1:] for item in WRONG_FRONT], ids=[item[0] for item in WRONG_FRONT])
def test_reports_front_matter(case, expected):
    said, reasons = _front(**case)
    assert sorted(said) == sorted(expected) and reasons == {}


RIGHT_FRONT = [
    ("half-width commas in Chinese", {"edits": [(WORDS, "关 键 词: 示例, 整理, 方法和步骤(甲、乙)")]}),
    ("five keywords", {"edits": [(WORDS, "关键词：甲项，乙项，丙项，丁项，戊项"), (KEYS, "KEYWORDS: One, Two, Three, Four, Five")]}),
    ("proper names that begin small", {"edits": [(KEYS, "KEY WORDS: pH Value, k-means, mRNA, von Neumann Entropy")]}),
    ("keywords on the next line", {"edits": [(WORDS, "关键词：", "示例，整理，方法")]}),
    ("picture before the abstract and after the keywords", {"edits": [("KEY WORDS: Sample, Sorting, Method", KEYS, ("picture", ""))]}),
    ("acknowledgements of exactly 1000", {"edits": [("感谢各位。", LONG.replace("。", "谢 and 12 others, thanks!。"))]}),
    ("part after the acknowledgements", {"edits": [("感谢各位。", LONG, ("title", "原创性声明"), "本页为占位文字，这里的字不算在致谢里。")]}),
    ("long title, subtitle and a number for the library", {
        "edits": [("北京大学硕士学位论文", "分类号：TP000", "硕士研究生学位论文"), (TITLE, "面向多来源示例数据的整理方法与结果核对流程研究", "——以示例记录为例")],
        "looks": [("——以示例记录为例", {"r": '<w:sz w:val="32"/>'})]}),
    ("title after a label", {"edits": [(TITLE, "题目：示例课题的整理方法")], "looks": [("题目：示例课题的整理方法", {"r": '<w:rFonts w:eastAsia="宋体"/><w:sz w:val="44"/>', "words": "题目："})]}),
    ("labels in another font", {"looks": [(AUTHOR, {"r": '<w:rFonts w:eastAsia="黑体"/><w:sz w:val="30"/>', "words": "姓名："})]}),
    ("cover made of cells", {"edits": [(AUTHOR, ("grid", "姓 名|测试作者|学 号|0000000000")), ("学号：0000000000",)], "change": _cells()}),
    ("position on the next line", {"edits": [(MENTOR, "导师姓名：测试导师", "副教授")]}),
    ("two supervisors", {"edits": [(MENTOR, "导师姓名：测试导师 教授", "第二导师 研究员")]}),
    ("position in English", {"edits": [(MENTOR, "导师姓名：Tester Mentor, Professor")]}),
    ("unit that has the university in its name", {"edits": [(COLLEGE, "院系：北京大学第一医院")]}),
    ("other zero in the date", {"edits": [(DAY, "二○二六年六月")]}),
    ("day in the date", {"edits": [(DAY, "二〇二六年 十二月 一日")]}),
    ("年 and 月 in another font", {"looks": [(DAY, {"r": '<w:rFonts w:eastAsia="黑体"/>', "words": "年"})]}),
]


@pytest.mark.parametrize("case", [item[1] for item in RIGHT_FRONT], ids=[item[0] for item in RIGHT_FRONT])
def test_does_not_report_front_matter(case):
    assert _front(**case) == ([], {})


UNREAD_FRONT = [
    ("keywords divided by single spaces", [(WORDS, "关键词：示例 整理 方法")], None, {"F-6": "中文关键词的个数没有核对，分不清关键词之间的间隔或在哪里结束"}),
    ("comma and 、 together", [(WORDS, "关键词：示例、样例，整理，方法")], None, {"F-6": "中文关键词的分隔符没有核对，分不清顿号是不是分隔符"}),
    ("small word that may be a name", [(KEYS, "KEY WORDS: Sample, pandas, Method")], None, {"F-6": "英文关键词“pandas”的首字母没有核对，看不出是不是本来就小写的专名"}),
    ("no English keywords", [(KEYS,)], None, {"F-6": "没有找到英文关键词，没有核对"}),
    ("picture and no keywords", [(ABSTRACT, ABSTRACT, ("picture", "")), (WORDS,)], None, {
        "F-6": "没有找到中文关键词，没有核对", "F-8": "摘要里的图和表没有核对，没有找到关键词，看不出摘要到哪里为止"}),
    ("signature makes it too long", [("感谢各位。", LONG, "测试作者", "二〇二六年")], None, {"F-8": "致谢的字数没有核对，加上小标题、落款等才超过 1000 个汉字"}),
    ("other words after the supervisor", [(MENTOR, "导师姓名：测试导师（示例单位）")], None, {"F-14": "导师职称没有核对，看不出写的是不是职称"}),
    ("no date", [(DAY,)], None, {"F-14": "没有认出封面的日期，没有核对"}),
    ("title apart from another line", [(TITLE, "示例课题的整理方法", "学位论文", "另一行文字")], None, {"F-14": "没有认准封面的题目，没有核对"}),
    ("title smaller than the author", [], [(TITLE, {"r": SMALL})], {"F-14": "没有认准封面的题目，没有核对"}),
    ("two sizes above the author", [(TITLE, "示例课题的整理方法", "另一行文字")], [("另一行文字", {"r": SMALL})], {"F-14": "没有认准封面的题目，没有核对"}),
]


@pytest.mark.parametrize("edits, looks, expected", [item[1:] for item in UNREAD_FRONT], ids=[item[0] for item in UNREAD_FRONT])
def test_says_which_front_matter_was_not_checked(edits, looks, expected):
    assert _front(edits, looks or ()) == ([], expected)


SAMPLES = os.environ.get("FORMAT_SAMPLES_DIR") or next(
    (str(folder / "input/format-samples") for folder in Path(__file__).resolve().parents if (folder / "input/format-samples/答案.json").is_file()), None)
BELONGS_TO = {"S02-01": "C-1", "S02-02": "C-6", "S02-03": "C-9", "S02-04": "C-9", "S02-08": "C-10", "S02-10": "C-2",
              "S05-01": "C-7", "S05-02": "C-5", "S05-06": "C-12", "S05-09": "C-8", "S05-10": "C-3",
              "S02-05": "F-1", "S02-06": "F-1", "S05-05": "F-2", "S05-07": "F-1", "S02-09": "F-3", "S05-03": "F-3", "S05-04": "F-6"}
needs_samples = pytest.mark.skipif(SAMPLES is None, reason="没有合成稿 input/format-samples")


def _sample(name, version):
    """The file as it is, and where each paragraph of the answer sheet sits in the checker's numbering."""
    content = (Path(SAMPLES) / name / f"{name}-{version}版.docx").read_bytes()
    document = reopen(content)
    index = {element: number for number, element in paragraph_elements(document)}
    return content, {number: index[paragraph._p] for number, paragraph in enumerate(document.paragraphs, 1)}


@needs_samples
@pytest.mark.parametrize("name", ["S02", "S05"])
def test_clean_sample_has_no_problem(name):
    checked = check_docx(_sample(name, "干净")[0])
    without = {"S02": {"F-7", "F-11", "F-13"}, "S05": {"F-11", "F-13"}}[name]  # Neither has a footnote or a formula on a line of its own.
    assert {result.check: result.status for result in checked} == {
        check: Status.NOT_APPLICABLE if check in without else Status.PASSED for check in ALL}


@needs_samples
@pytest.mark.parametrize("name", ["S02", "S05"])
def test_every_planted_error_is_reported_once_in_the_right_place(name):
    content, index = _sample(name, "带错")
    answers = [item for item in json.loads((Path(SAMPLES) / "答案.json").read_text())[name] if item["id"] in BELONGS_TO]
    expected = sorted((BELONGS_TO[item["id"]], index[item["paragraphs"][0]] if item["paragraphs"] else -1) for item in answers)
    reported = sorted({(result.check, -1 if spot.paragraph_index is None else spot.paragraph_index)
                       for result in check_docx(content) for issue in result.issues for spot in issue.spots})
    assert reported == expected
    assert sum(len(result.issues) for result in check_docx(content)) == sum(item["issues"] for item in answers)
    assert len(expected) == {"S02": 9, "S05": 9}[name]


PLANTED = Path(SAMPLES or "") / "E"


@needs_samples
def test_unusual_but_correct_sample_has_no_problem():
    assert groups((Path(SAMPLES) / "N01/N01-特殊写法.docx").read_bytes()) == []


@needs_samples
@pytest.mark.parametrize("name", [f"E{number:02}" for number in range(9)])
def test_planted_errors_are_grouped_and_counted_as_expected(name):
    """Only the checks that exist. What the answer sheet says about the others waits for them."""
    path = next(PLANTED.glob(f"{name}-*.docx"))
    answers = json.loads((PLANTED / "E-答案.json").read_text(encoding="utf-8"))[path.name]
    expected = sorted((item["check"], group["places"]) for item in answers if item["check"] in ALL for group in item["groups"])
    checked = results(path.read_bytes())
    reported = groups(path.read_bytes())
    assert sorted((check, places) for check, _, places in reported) == expected
    # For the format, which aspect is wrong is part of the answer.
    assert sorted((check, places) for check, kind, places in reported if check[0] == "F" for item in answers
                  if item["check"] == check for group in item["groups"] if group["places"] == places and group["kind"] in kind) == [
                      pair for pair in expected if pair[0][0] == "F"]
    unlike = {check for check, result in checked.items() if result.status is Status.NOT_APPLICABLE}
    assert unlike == ({"C-1", "C-2", "C-4"} if name == "E07" else set())
