"""The 13 format checks (ADR-010): what must be reported, what must not, and what must be left as not checked."""
import json
import os
from pathlib import Path
import re
import socket

from docx.oxml import parse_xml
import pytest

from app.format_check import Status, check_docx
from app.format_check import checks as checks_module
from app.format_check.numbering import chinese_number, format_number
from app.parsers.base import ParseError
from app.parsers.docx_parser import paragraph_elements
from tests.format_check_samples import CLEAN, W, changed, make, qn, reopen, save

ALL = [f"C-{number}" for number in range(1, 14)]


def results(content):
    return {result.check: result for result in check_docx(content)}


def found(content):
    """Every reported problem as (check, message)."""
    return [(issue.check, issue.message) for result in check_docx(content) for issue in result.issues]


def refs(*texts):
    """Edits that replace the four entries with these."""
    old = [text for kind, text in CLEAN if kind == "ref"]
    return [(old[0], *texts), *[(text,) for text in old[1:]]]


CITED = "已有研究整理过这类数据^[1]^，后来又有补充^[2,3]^。"
STEPS = "整理步骤如图1.1所示，各步的耗时见表1.1。"
SCOPE = "数量按式（1.1）计算，误差见公式（1.2）。"
RESULT = "结果见图2.1，补充说明见文献[4]。"
SUMMARY = "本章给出了结果^[1-4]^。"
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
     [("C-1", "引用了 [9]，参考文献里没有这一条，全文共 2 处")]),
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
    ("figure number repeated", [("图1.2 检查点", "图1.1 检查点"), ("流程中的检查点见图1.2。", "略。")], [("C-5", "图 1.1 重复")]),
    ("text still naming the right number is the same problem", [("图1.2 检查点", "图1.1 检查点")], [("C-5", "图 1.1 重复")]),
    ("figure number skipped", [("图1.2 检查点", "图1.3 检查点"), ("流程中的检查点见图1.2。", "略。")], [("C-5", "图 1.1 之后是 图 1.3")]),
    ("table from another chapter", [("表1.1 各步耗时", "表2.1 各步耗时")], [("C-5", "表 2.1 在第 1 章，章号不符")]),
    ("formula number skipped", [("{math}\t(1.2)", "{math}\t(1.4)"), (SCOPE, "略。")], [("C-5", "式(1.1) 之后是 式(1.4)")]),
    ("formula number repeated", [("{math}\t(1.2)", "{math}\t(1.1)")], [("C-5", "式(1.1) 重复")]),
    ("English caption has another number", [("图1.1 整理步骤", "图1.1 整理步骤", ("figure", "Figure 1.2 Steps"))], [("C-5", "中英文题注的编号不同")]),
    ("appendix figure skipped", [("图A.1 补充图", "图A.1 补充图", ("picture", ""), ("figure", "图A.3 另一幅"))], [("C-5", "图 A.1 之后是 图 A.3")]),
    ("numbered straight through and skipped",
     [("图1.1 整理步骤", "图1 整理步骤"), ("图1.2 检查点", "图2 检查点"), ("图2.1 数据分布", "图4 数据分布"), (STEPS, "见图1和表1.1。"),
      ("流程中的检查点见图1.2。", "见图2。"), (RESULT, "见图4和文献[4]。")], [("C-5", "图 2 之后是 图 4")]),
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
    ("appendix without a letter", [("附录B 问卷", "附录二 问卷"), ("附录B 问卷\t6", "附录二 问卷\t6")], [("C-7", "附录没有按 A、B、C 编号")]),
    ("appendix letter skipped", [("附录B 问卷", "附录C 问卷"), ("附录B 问卷\t6", "附录C 问卷\t6")], [("C-7", "附录 A 之后是 附录 C")]),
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
    ("one English keyword short", [("KEY WORDS: Sample, Sorting, Method", "KEY WORDS: Sample, Sorting")], [("C-10", "中文关键词 3 个，英文 2 个")]),
    ("counts differ with other separators", [("关键词：示例，整理，方法", "关键词：示例；整理；方法；数据")], [("C-10", "中文关键词 4 个，英文 3 个")]),
    # C-11
    ("author and year among numbers", [(RESULT, RESULT, "也有不同看法（测试甲，2020）。")],
     [("C-11", "顺序编号（4 处）和著者-出版年（1 处）两种引用方式混用")]),
    ("English author and year among numbers", [(RESULT, RESULT, "也有不同看法 (Tester et al., 2022)。")],
     [("C-11", "顺序编号（4 处）和著者-出版年（1 处）两种引用方式混用")]),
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
    ("caption written with a dash", [("图1.1 整理步骤", "图1-1 整理步骤"), ("图1.2 检查点", "图1-2 检查点"), ("图2.1 数据分布", "图2-1 数据分布")]),
    ("caption inside a text box", [("图1.1 整理步骤", ("text", "{box:图1.1 整理步骤}"))]),
    ("two figures side by side in text boxes", [("图1.1 整理步骤", ("text", "{box:图1.2 检查点}{box:图1.1 整理步骤}")), ("图1.2 检查点",)]),
    ("numbered straight through", [
        ("图1.1 整理步骤", "图1 整理步骤"), ("图1.2 检查点", "图2 检查点"), ("图2.1 数据分布", "图3 数据分布"), (STEPS, "见图1和表1.1。"),
        ("流程中的检查点见图1.2。", "见图2。"), (RESULT, "见图3和文献[4]。")]),
    ("figure of another work", [(RESULT, "结果见图2.1，与文献[4]中的图5.6一致，也见原书图3.9。")]),
    ("words that contain 图 or 表", [(RESULT, RESULT, "占比代表3.5%，地图2.9版，发表2.6篇，方式2.7和形式2.8。")]),
    ("section number in the text", [(RESULT, RESULT, "图3.1.2版本号与表5.6.7无关。")]),
    ("sentence that opens with a figure", [(RESULT, RESULT, "图2.1展示了数据在各组之间的分布情况。")]),
    ("numbers of 图 written as a range", [(RESULT, RESULT, "见图3-5。")]),
    ("points that start again", [(SUMMARY, ("h3", "（一）来源"), SUMMARY, ("h3", "（二）去向"), ("h2", "2.3 展望"), ("h3", "（一）近期"))]),
    ("points that run on", [(SUMMARY, ("h3", "（一）来源"), SUMMARY, ("h2", "2.3 展望"), ("h3", "（二）近期"))]),
    ("chapters described in the introduction", [(CITED, CITED, "第二章 介绍结果。", "第3章讨论其他问题，并与第1章对照。", "2.1 节给出数据。")]),
    ("heading typed as plain text", [("2.2 小结", ("text", "2.2 小结"))]),
    ("contents without the lowest level", [("1.2.1 步骤\t2",), ("1.2.2 范围\t2",)]),
    ("contents with dots and odd spacing", [("1.1 背景\t1", "1.1　背 景 ........ 1")]),
    ("chapter number written in digits in the contents", [("第二章 结果\t3", "第2章 结果\t3")]),
    ("one appendix split by a cover page", [("附录A 补充材料", "附录", "附录A 补充材料")]),
    ("text that discusses leftovers", [(SUMMARY, SUMMARY, "未填写的单元格用XXX表示，日志中的“待补充”由程序写入。", "这一方法有待完善，仍待补充数据。", "如图所示，正如所示。")]),
    ("addresses and versions with xxx", [(SUMMARY, SUMMARY, "地址形式为10.0.xxx.xxx，文件名为 data_xxx.csv。")]),
    ("keywords with mixed separators", [("关键词：示例，整理，方法", "关键词：示例、整理，方法")]),
    ("keywords on the next line", [("关键词：示例，整理，方法", "关键词：", "示例，整理，方法")]),
    ("keyword with a comma inside brackets", [("KEY WORDS: Sample, Sorting, Method", "Keywords: Sample (one, two); Sorting; Method")]),
    ("author, year and number together", [(RESULT, RESULT, "测试甲等（2020）指出这一点^[1]^。", "测试甲（2020）的结果[1]可作对照。")]),
    ("year in brackets that is not a citation", [(RESULT, RESULT, "示例大会（北京，2020）之后有所变化（2019年，2021年）。")]),
    ("a list after the references", [(LAST, LAST, ("text", "1. 您从哪里来？"), ("text", "2. 您去哪里？"))]),
    ("an entry broken before its DOI", [(LAST, LAST, ("text", "10.16504/j.sample.2020"))]),
    ("section title without a style or a line in the contents", [
        ("1.2 方法", ("text", "1.2 方法")), ("1.2 方法\t2",), ("1.2.1 步骤\t2",), ("1.2.2 范围\t2",)]),
    ("section title run into its first paragraph", [("1.2 方法", ("text", "1.2 方法 本节说明整理方法。先看步骤，再看范围。"))]),
    ("contents line without a page number", [("2.2 小结\t4", "2.2 小结 ............")]),
    ("cover items in two cells", [("姓名：测试作者", ("grid", "姓 名|测试作者|学 号|0000000000")), ("学号：0000000000",)]),
    ("cover labels written another way", [
        ("院系：测试学院", "所在院（系）：测试学院"), ("导师姓名：测试导师 教授", "指 导 教 师　测试导师 教授"), ("学号：0000000000", "研究生学号 0000000000")]),
    ("cover items in a text box", [("研究方向：示例方向", "{box:研究方向：示例方向}")]),
    ("English cover after the copyright page", [*NO_ENGLISH_COVER, ("本页为占位文字。", "本页为占位文字。", "Peking University\nMaster's Thesis")]),
    ("English cover in a text box", [*NO_ENGLISH_COVER, ("二〇二六年十二月", "二〇二六年十二月", "{box:Sorting Methods|Test Author}")]),
    ("English cover behind the English abstract", [*NO_ENGLISH_COVER, ("This is a sample.", "This is a sample.", "Submitted to Peking University")]),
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
    ("no references yet", [(("title", "参考文献"), ("text", "略。")), (("section", "参考文献"),), ("参考文献\t7",), *refs()],
     {"C-1": Status.UNREADABLE, "C-2": Status.UNREADABLE, "C-3": Status.UNREADABLE, "C-4": Status.UNREADABLE}),
    ("most entries cited some other way", [(CITED, "已有研究^[1]^。"), (RESULT, "结果见图2.1。"), (SUMMARY, "略。")], {"C-2": Status.UNREADABLE}),
    ("chapter in Chinese inside a caption", [("图2.1 数据分布", "图二-1 数据分布")], {"C-5": Status.UNREADABLE, "C-6": Status.UNREADABLE}),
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
    assert not [issue for result in checked.values() for issue in result.issues if issue.check != "C-13"]


def test_certain_figure_problems_stand_next_to_a_caption_that_cannot_be_read():
    unread = ("图1.2 检查点", "图一-2 检查点"), ("流程中的检查点见图1.2。", "略。")
    figures = results(make(changed(*unread, (RESULT, RESULT, ("picture", ""), ("figure", "图2.1 另一组数据")))))["C-5"]
    assert (figures.status, [issue.message for issue in figures.issues]) == (Status.ISSUES, ["图 2.1 重复"])
    assert "没有核对" in figures.reason
    # The unread caption may be the number that seems to be skipped.
    gap = results(make(changed(*unread, (RESULT, RESULT, ("picture", ""), ("figure", "图2.3 另一组数据")))))["C-5"]
    assert (gap.status, gap.issues) == (Status.UNREADABLE, [])
    wrong = results(make(changed(*unread, ("图2.1 数据分布", "图1.3 数据分布"), (RESULT, "略。"))))["C-5"]
    assert [issue.message for issue in wrong.issues] == ["图 1.3 在第 2 章，章号不符"]


def test_draft_without_figures_or_contents():
    lines = [line for line in CLEAN if line[0] not in ("figure", "table", "picture", "grid", "toc1", "toc2", "toc3") and "math" not in line[1]]
    lines = changed((STEPS,), (SCOPE,), ("流程中的检查点见图1.2。",), (RESULT, "见文献[4]。"), ("补充图见图A.1。", "略。"), base=lines)
    checked = results(make(lines))
    assert [check for check, result in checked.items() if result.status is Status.NOT_APPLICABLE] == ["C-5", "C-6", "C-8"]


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


def test_headings_typed_by_hand_without_styles():
    assert found(make(styled=False)) == []
    assert found(make(changed(("2.2 小结", "2.3 小结"), ("2.2 小结\t4", "2.3 小结\t4")), styled=False)) == [("C-7", "2.1 之后是 2.3")]


def _run(text, wrapper=None):
    body = f'<w:r><w:{"delText" if wrapper == "del" else "t"} xml:space="preserve">{text}</w:{"delText" if wrapper == "del" else "t"}></w:r>'
    if wrapper is None:
        return parse_xml(body.replace("<w:r>", f"<w:r {W}>", 1))
    return parse_xml(f'<w:{wrapper} {W} w:id="1" w:author="t" w:date="2026-01-01T00:00:00Z">{body}</w:{wrapper}>')


def _paragraph(document, text):
    return next(paragraph for paragraph in document.paragraphs if paragraph.text == text)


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
    lines = changed(("第二章 结果", ("section", "第二章"), "第二章", (kind, "结果")), ("附录A 补充材料", ("section", "附录"), "附录A 补充材料"))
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
    lines = changed(("第二章 结果", ("section", "第二章"), "第二章 结果"), ("附录A 补充材料", ("section", "附录"), "附录A 补充材料"))
    assert found(make(lines, headers={"*": "第一章 绪论", "第二章": "第二章 结果"})) == []
    assert found(make(lines, headers={"*": "第一章 绪论", "第二章": "第一章 绪论"})) == [("C-12", "页眉与章名不同")]
    longer = changed(("第二章 结果", "第二章 各组数据的比较结果"), base=lines)
    longer = changed(("第二章 结果\t3", "第二章 各组数据的比较结果\t3"), base=longer)
    assert found(make(longer, headers={"*": "第一章 绪论", "第二章": "第二章 比较结果"})) == []


def test_even_page_header_counts_only_when_word_uses_it():
    document = reopen(make())
    document.sections[-1].even_page_header.is_linked_to_previous = False
    document.sections[-1].even_page_header.paragraphs[0].text = "北京大学博士学位论文"
    assert found(save(document)) == []
    document.settings.odd_and_even_pages_header_footer = True
    assert found(save(document)) == [("C-12", "页眉写“博士”，封面写“硕士”")]


def test_no_page_header():
    document = reopen(make())
    for section in document.sections:
        section.header.paragraphs[0].clear()
    assert results(save(document))["C-12"].status is Status.NOT_APPLICABLE


# Results

def test_issue_points_to_the_paragraph_the_page_shows():
    content = make(changed((SUMMARY, "本章给出了结果^[1-4]^，另见^[9]^。")))
    issue = results(content)["C-1"].issues[0]
    shown = {index: "".join(node.text or "" for node in element.iter(qn("w:t"))) for index, element in paragraph_elements(reopen(content))}
    assert shown[issue.paragraph_index] == "本章给出了结果[1-4]，另见[9]。"
    assert issue.section == "2.2 小结"
    assert issue.evidence == ("本章给出了结果[1-4]，另见[9]。", "参考文献共 4 条")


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
        "app.format_check.checks", "app.format_check.numbering", "app.format_check.paper", "app.format_check.word",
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


# The two synthetic theses. They hold text from real papers, so they stay outside the repository.

SAMPLES = os.environ.get("FORMAT_SAMPLES_DIR") or next(
    (str(folder / "input/format-samples") for folder in Path(__file__).resolve().parents if (folder / "input/format-samples/答案.json").is_file()), None)
BELONGS_TO = {"S02-01": "C-1", "S02-02": "C-6", "S02-03": "C-9", "S02-04": "C-9", "S02-08": "C-10", "S02-10": "C-2",
              "S05-01": "C-7", "S05-02": "C-5", "S05-06": "C-12", "S05-09": "C-8", "S05-10": "C-3"}
needs_samples = pytest.mark.skipif(SAMPLES is None, reason="没有合成稿 input/format-samples")


def _sample(name, version):
    """The samples have no copyright page, no English cover and no 研究方向. All are added here, in memory only."""
    document = reopen((Path(SAMPLES) / name / f"{name}-{version}版.docx").read_bytes())
    originals = [paragraph._p for paragraph in document.paragraphs]
    teacher = next(paragraph for paragraph in document.paragraphs if paragraph.text.startswith("导师姓名"))
    teacher.insert_paragraph_before("研究方向：测试方向", teacher.style)
    abstract = next(paragraph for paragraph in document.paragraphs if paragraph.text.strip() == "摘要")
    abstract.insert_paragraph_before("Sorting Methods for a Sample Topic", teacher.style)
    abstract.insert_paragraph_before("版权声明", abstract.style)
    abstract.insert_paragraph_before("本页为占位文字。")
    index = {element: number for number, element in paragraph_elements(document)}
    return save(document), {number: index[element] for number, element in enumerate(originals, 1)}


@needs_samples
@pytest.mark.parametrize("name", ["S02", "S05"])
def test_clean_sample_has_no_problem(name):
    checked = check_docx(_sample(name, "干净")[0])
    assert {result.check: result.status for result in checked} == dict.fromkeys(ALL, Status.PASSED)


@needs_samples
@pytest.mark.parametrize("name", ["S02", "S05"])
def test_every_planted_error_is_reported_once_in_the_right_place(name):
    content, index = _sample(name, "带错")
    answers = [item for item in json.loads((Path(SAMPLES) / "答案.json").read_text())[name] if item["id"] in BELONGS_TO]
    expected = sorted((BELONGS_TO[item["id"]], index[item["paragraphs"][0]] if item["paragraphs"] else -1) for item in answers)
    reported = sorted((issue.check, -1 if issue.paragraph_index is None else issue.paragraph_index)
                      for result in check_docx(content) for issue in result.issues)
    assert reported == expected
    assert len(expected) == {"S02": 6, "S05": 5}[name]


