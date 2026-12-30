"""F-6, F-8 and F-14: keywords, what the abstracts and the acknowledgements hold, and the cover (D-224)."""
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
import re

from app.format_check.pages import OFFICIAL_TITLE
from app.format_check.paper import around, part_key, plain
from app.format_check.result import unread
from app.format_check.sources import Sources
from app.format_check.typesetting import CLOSE, FANG, HAN, HEI, SENTENCE, SONG, Rule
from app.format_check.word import OBJECT, Para

KEYWORDS = {"中文": (r"\s*关\s*键\s*[词字]\s*[:：]?\s*", "abstract_cn"), "英文": (r"\s*key\s*-?\s*words?\s*[:：]?\s*", "abstract_en")}
BRACKETS = re.compile(r"[(（\[【][^()（）\[\]【】]*[)）\]】]")
ENDS = " \t\n.。;；,，、…"
PLAIN_WORD = re.compile(r"[a-z]{3,}(?:-[a-z]{2,})*")
NAME_PARTICLES = {"von", "van", "der", "den", "del", "della", "des", "dos", "las", "los", "vitro", "vivo", "situ", "silico", "novo"}
WORD_ENDING = re.compile(r"[a-z]{3,}(?:ing|tion|sion|ment|ness|ity|ance|ence|ical|ized|ised|ology|ysis|ive|ous|able|ible)")
MOST_THANKS = 1000

TITLE = Rule("题目", HEI, None, 26, ("center",), ("auto", 1), 0, 0)
PERSON = Rule("作者信息", FANG, None, 16, None, ("auto", 1), 0, 0)
DATE = Rule("日期", SONG, None, 16, None, ("auto", 1), 0, 0)
HAN_DATE = re.compile(r"[〇○零Oo0一二三四五六七八九]{4}年[一二三四五六七八九十]{1,3}月(?:[一二三四五六七八九十]{1,3}日)?")
ANY_DATE = re.compile(r"[\d〇○零一二三四五六七八九]{4}(?:年[\d一二三四五六七八九十]{1,3}月(?:[\d一二三四五六七八九十]{1,3}日)?|[./\-]\d{1,2}(?:[./\-]\d{1,2})?)")
DATE_LABEL = re.compile(r"(?:论文)?(?:完成|提交|答辩)?(?:日期|时间|年月)[:：]?")
TITLE_LABEL = re.compile(r"(?:论文)?(?:中文)?题[目名][:：]?")
# What a cover shows besides the title: the name of the university, the kind of thesis, and numbers for the library.
PRINTED = re.compile(
    r"北京大学(?:.{0,14}(?:学院|系|研究院|中心|所|部))?|.{0,20}(?:硕士|博士|研究生|学位|毕业).{0,14}论文.{0,8}|.{0,20}(?:硕士|博士|学位)[)）]?"
    r"|.*(?:密级|编号|分类号|学校代码|单位代码|udc).*|学位论文|论文|[\W\d_]*", re.I)
POSITION = re.compile(r"教授|研究员|讲师|工程师|高工|院士|博导|硕导|编审|编辑|馆员|医师|药师|技师|实验师|会计师|经济师|讲席|主任|professor|lecturer|researcher|engineer|dr\.?", re.I)
PERSON_NAME = re.compile(r"[\u4e00-\u9fff]{2,4}|[\u4e00-\u9fff]{2,8}·[\u4e00-\u9fff·]{2,12}")


@dataclass
class _Line:
    """One line of the cover, with where it stands in its paragraph."""
    para: Para
    start: int
    text: str
    name: str | None = None  # The item it opens, such as 姓名.
    value: int = 0  # Where in the line the words after the label begin.

    @property
    def filled(self):
        return self.text[self.value:].strip(" \t_＿:：" + OBJECT)

    def piece(self, value_only=True):
        """The paragraph cut down to these words, to look at nothing else."""
        words = self.filled if value_only else self.text.strip(" \t" + OBJECT)
        start = self.start + self.text.find(words, self.value if value_only else 0)
        end = start + len(words)
        return replace(self.para, text=self.para.text[start:end], faces=self.para.faces[start:end], raised=self.para.raised[start:end])


class Front(Sources):
    # Keywords

    def f6(self):
        """How many keywords there are, what stands between them, and capital letters."""
        found = {name: words for name, (pattern, part) in KEYWORDS.items() if (words := self._keywords(pattern, part))}
        if not found:
            unread("没有找到中英文关键词")
        others = [f"没有找到{name}关键词，没有核对" for name in KEYWORDS if name not in found]
        for name, (para, words) in found.items():
            yield from self._how_many(name, para, words, others)
            yield from self._separators(name, para, words, others)
            if name == "英文":
                yield from self._capitals(para, words, others)
        if others:
            self.partly["F-6"] = "；".join(others)

    def _how_many(self, name, para, words, others):
        counts = self._keyword_counts(words)
        if not counts or counts == {1} or re.search(r"[,，;；、]\s*$", words) or max(counts) < 3 and self._may_go_on(para):
            others.append(f"{name}关键词的个数没有核对，分不清关键词之间的间隔或在哪里结束")
        elif all(not 3 <= count <= 5 for count in counts):
            yield self.spot("关键词个数不对", f"{name}关键词有 {min(counts)} 个，应为 3 至 5 个", para, around(para.text, width=80))

    def _may_go_on(self, para):
        """Whether a short line follows that could hold more keywords."""
        paper = self.paper
        following = next((item for item in paper.paras[paper.position[id(para)] + 1:] if not item.blank), None)
        return (following is not None and following.outline is None and part_key(following.text) is None
                and paper.part_of(following) == paper.part_of(para) and len(following.text) < 80 and "。" not in following.text)

    def _separators(self, name, para, words, others):
        inside = BRACKETS.sub("", words).strip(ENDS)
        commas = re.search(r"[,，]", inside)
        if name == "英文":
            wrong = re.findall(r"[;；、，]", inside)
            wanted = "半角逗号"
        else:
            wrong = re.findall(r"[;；]", inside)
            wanted = "逗号"
            if not wrong and "、" in inside:
                if commas or inside.count("、") < 2:
                    others.append("中文关键词的分隔符没有核对，分不清顿号是不是分隔符")
                    return
                wrong = ["、"]
        if wrong:
            shown = "".join(f"“{mark}”" for mark in dict.fromkeys(wrong))
            yield self.spot("关键词分隔符不对", f"{name}关键词之间用了{'全角逗号' if set(wrong) == {'，'} else shown}，应该用{wanted}", para,
                            around(para.text, width=80))

    def _capitals(self, para, words, others):
        items = [item.strip(ENDS) for item in re.split(r"[,，;；、]", BRACKETS.sub("", words)) if item.strip(ENDS)]
        small = [item for item in items if re.match(r"[a-z]", item)]
        many = len(small) >= 2 and len(small) * 2 >= len(items)
        for item in small:
            first = re.match(r"\S+", item)[0]
            if not PLAIN_WORD.fullmatch(first) or first in NAME_PARTICLES:
                continue  # pH, k-means, word2vec, von Neumann
            phrase = many and re.fullmatch(r"[a-z\-]+(?:\s+[a-z\-]+)+", item)
            if phrase or WORD_ENDING.fullmatch(first.split("-")[-1]) or self._capital_elsewhere(first):
                yield self.spot("关键词首字母不对", f"“{item}”的首字母是小写，应该大写", para, around(para.text, width=80))
            else:
                others.append(f"英文关键词“{item}”的首字母没有核对，看不出是不是本来就小写的专名")

    def _capital_elsewhere(self, word):
        """Whether the cover or the abstract writes this word with a capital letter in the middle of a line."""
        pattern = re.compile(rf"[A-Za-z,] {re.escape(word.capitalize())}\b")
        return any(pattern.search(para.text) for para in self.paper.paras if self.paper.part_of(para) in ("cover", "abstract_en"))

    # Abstracts and acknowledgements

    def f8(self):
        """No pictures or tables in the abstracts, and acknowledgements that are not too long."""
        paper, others = self.paper, []
        openings = {key: heading for heading in reversed(paper.headings) if (key := part_key(heading.para.text))}
        if not openings.keys() & {"abstract_cn", "abstract_en", "acknowledgements"}:
            unread("没有找到摘要和致谢")
        for name, (pattern, part) in KEYWORDS.items():
            if part in openings:
                yield from self._pictures_and_tables(openings[part], self._keywords(pattern, part), others)
        if "acknowledgements" in openings:
            yield from self._thanks(openings["acknowledgements"], others)
        if others:
            self.partly["F-8"] = "；".join(dict.fromkeys(others))

    def _pictures_and_tables(self, heading, keywords, others):
        paper = self.paper
        name = "英文摘要" if heading.part == "abstract_en" else "摘要"
        end = paper.position[id(keywords[0])] if keywords else None
        if end is None or end < heading.position or paper.part_of(keywords[0]) != heading.part:
            if any((para.drawn or para.table is not None) and paper.part_of(para) == heading.part for para in paper.paras):
                others.append(f"{name}里的图和表没有核对，没有找到关键词，看不出摘要到哪里为止")
            return
        tables = defaultdict(list)
        for para in paper.paras[heading.position + 1:end]:
            if para.table is not None:
                tables[para.table].append(para)
            elif para.drawn and not para.text.replace(OBJECT, "").strip():
                yield self.spot("摘要里有图", f"{name}里放了图片，摘要不能有图", para)
            elif para.picture and not para.equation:
                others.append(f"{name}里有夹在文字中间的小图、画出来的图形或文本框，没有核对")
        for paras in tables.values():
            rows = Counter(para.row for para in paras if not para.blank)
            first = next((para for para in paras if not para.blank), paras[0])
            if any(para.ruled for para in paras) and sum(count >= 2 for count in rows.values()) >= 2:
                yield self.spot("摘要里有表", f"{name}里放了表格，摘要不能有表", first, around(first.text))
            else:
                others.append(f"{name}里有没有框线或只有一行一列的表格，没有核对")

    def _thanks(self, heading, others):
        """Only sentences count for certain. A signature or a date below them may not belong to the text."""
        paper, sentences, rest = self.paper, 0, 0
        for para in paper.paras[heading.position + 1:]:
            text = para.text.strip()
            short = len(text) < 40 and not SENTENCE.search(text)
            if paper.part_of(para) != "acknowledgements" or short and (OFFICIAL_TITLE.search(text) or para.centered and HAN.search(text)):
                break  # The next part, also when its title was not recognized.
            characters = len(HAN.findall(text))
            if para.source == "body" and para.outline is None and (len(text) > 30 or SENTENCE.search(text)):
                sentences += characters
            else:
                rest += characters
        if sentences > MOST_THANKS:
            yield self.spot("致谢超长", f"致谢有 {sentences} 个汉字，应不超过 {MOST_THANKS} 个", heading.para, around(heading.para.text))
        elif sentences + rest > MOST_THANKS:
            others.append("致谢的字数没有核对，加上小标题、落款等才超过 1000 个汉字")

    # The cover

    def _cover_text(self):
        """The lines of the Chinese cover, each with the item it opens. The English cover begins with the first English line after them."""
        lines, started = [], False
        for para in self._cover():
            start = 0
            for text in plain(para.text).split("\n"):
                line = _Line(para, start, text)
                start += len(text) + 1
                if not text.replace(OBJECT, "").strip():
                    continue
                if started and not HAN.search(text) and self.ENGLISH_LINE.search(text):
                    return lines
                self._label(line)
                started |= line.name not in (None, "题目")
                lines.append(line)
        return lines

    def _label(self, line):
        places = [place for place, char in enumerate(line.text) if not re.match(r"[\s()/、\ufffc]", char)]
        compact = "".join(line.text[place] for place in places)
        after = lambda count: places[count] if count < len(places) else len(line.text)
        if match := TITLE_LABEL.match(compact):
            if match[0][-1] in ":：" or match.end() == len(compact):
                line.name, line.value = "题目", after(match.end())
                return
        for name, pattern in self.COVER_ITEMS:
            if match := re.match(rf"(?:{pattern})(?=[:：]|$|_|[^\u4e00-\u9fff])[:：]?", compact):
                line.name, line.value = name, after(match.end())
                return
            stripped = line.text.lstrip()
            if name not in ("姓名", "专业") and (match := re.match(rf"(?:{pattern})(?=\s)", stripped)):
                line.name, line.value = name, len(line.text) - len(stripped) + match.end()
                return

    def f14(self):
        """The title, what is filled in for the author and the supervisor, and the date."""
        lines, unknown, others, read = self._cover_text(), defaultdict(list), [], 0
        if not lines:
            unread("没有读到封面的文字")
        used, sizes = set(), []
        for place, line in enumerate(lines):
            if line.name in (None, "题目"):
                continue
            used.add(place)
            if not line.filled and place + 1 < len(lines) and lines[place + 1].name is None and not self._date(lines[place + 1]):
                place += 1
                used.add(place)
            value = lines[place]
            if not value.filled or self.TEMPLATE.search(value.filled):
                continue  # C-13 reports it.
            read += 1
            piece = value.piece()
            sizes += [face.size for face in piece.faces if face and face.size]
            yield from self._report("作者信息", value.para, self._compare(piece, PERSON, spacing=False), unknown)
            if line.name == "院系" and re.match(r"北京大学(?!.*医院).", re.sub(r"\s", "", value.filled)):
                yield self.spot("院系写法不对", f"院系写成“{value.filled}”，前面不写“北京大学”", value.para, value.filled)
            if line.name == "导师":
                yield from self._position(lines, place, used, others)
        if not read:
            others.append("没有认出姓名、学号等项目，作者和导师信息没有核对")
        titles = self._title_lines(lines, max(sizes, default=0))
        if titles:
            read += 1
            yield from self._title(titles, unknown)
        else:
            others.append("没有认准封面的题目，没有核对")
        first = min(used, default=len(lines))
        date = next((line for place, line in enumerate(lines) if place > first and place not in used and self._date(line)), None)
        if date:
            read += 1
            yield from self._date_look(date, unknown)
        else:
            others.append("没有认出封面的日期，没有核对")
        if not read:
            unread("没有认出封面上的题目、姓名、日期等内容")
        self._tell_unknown("F-14", "处", unknown, others)

    def _position(self, lines, place, used, others):
        """After the name of a supervisor stands a position, in the same line or in the next."""
        value = lines[place].filled
        following = lines[place + 1] if place + 1 < len(lines) and lines[place + 1].name is None else None
        if POSITION.search(value) or following and POSITION.search(following.text):
            return
        names = [name for name in re.split(r"[\s,，、;；/]+", value) if name]
        if all(PERSON_NAME.fullmatch(name) for name in names) or PERSON_NAME.fullmatch("".join(names)):
            yield self.spot("缺导师职称", f"导师写成“{value}”，姓名后应有职称，如“教授”", lines[place].para, value)
        else:
            others.append("导师职称没有核对，看不出写的是不是职称")

    @staticmethod
    def _date(line):
        text = DATE_LABEL.sub("", re.sub(r"\s", "", line.text), count=1)
        return ANY_DATE.fullmatch(text) or HAN_DATE.fullmatch(text)

    def _date_look(self, line, unknown):
        shown = self._date(line)[0]
        if not HAN_DATE.fullmatch(shown):
            yield self.spot("日期写法不对", f"日期写成“{shown}”，应该用汉字，如“二〇二六年六月”", line.para, line.text.strip())
        piece = line.piece(value_only=False)
        # The template's own cover has 年 and 月 in another font.
        piece.faces = [None if char in "年月日" or place < len(piece.text) - len(piece.text.lstrip()) else face
                       for place, (char, face) in enumerate(zip(piece.text, piece.faces, strict=True))]
        label = re.match(r"\s*[^\d〇○零一二三四五六七八九]*[:：]", piece.text)
        for place in range(label.end() if label else 0):
            piece.faces[place] = None
        yield from self._report("日期", line.para, self._compare(piece, DATE, spacing=False), unknown)

    def _title_lines(self, lines, size):
        """The lines of the title, or nothing when they are not certain. `size` is that of the author's name and so on."""
        for place, line in enumerate(lines):
            if line.name == "题目":
                if not line.filled and place + 1 < len(lines) and lines[place + 1].name is None:
                    line = lines[place + 1]
                return [line] if line.filled and not self.TEMPLATE.search(line.filled) else []
        end = next((place for place, line in enumerate(lines) if line.name), None)
        if end is None:
            return []
        places = [place for place, line in enumerate(lines[:end]) if HAN.search(line.text) and not self._date(line)
                  and not re.match(r"\s*[-‐‑–—―─]", line.text) and not PRINTED.fullmatch(re.sub(r"\s", "", line.text))]
        found = [lines[place] for place in places]
        if not found or len(found) > 3 or places[-1] - places[0] >= len(places):
            return []
        usual = []
        for line in found:
            piece = line.piece(value_only=False)
            counted = Counter(face.size for char, face in zip(piece.text, piece.faces, strict=True) if face and HAN.match(char))
            usual.append(counted.most_common(1)[0][0] if counted else None)
        if None in usual or max(usual) - min(usual) >= CLOSE or usual[0] < size:
            return []
        return found

    def _title(self, lines, unknown):
        """The title is one place, however many lines it has."""
        wrong = {}
        for line in lines:
            for aspect, message, evidence in self._compare(line.piece(), TITLE, spacing=False):
                if aspect == "对齐" and (line.para.placed or line.text[:1].isspace()):
                    message, evidence = None, "放在表格或文本框里，或用空格顶到中间"
                if message is None:
                    if lines[0].para not in unknown[aspect, evidence]:
                        unknown[aspect, evidence].append(lines[0].para)
                else:
                    wrong.setdefault(aspect, (line.para, message, evidence))
        for aspect, (para, message, evidence) in wrong.items():
            yield self.spot(f"题目{aspect}不对", message, para, *evidence)
