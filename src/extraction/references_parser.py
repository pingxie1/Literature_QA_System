"""参考条目解析：从 ``reference_entry`` 块取出可用于匹配的身份三元组（FINAL §6.2）。

CITES 建边要求「正文有引用 + 参考文献有条目 + 身份可确认」三者同时满足，
所以先要有稳定的身份键：``(第一作者姓, 年份, 年份后缀)``。

三个实测坑，规则都是被数据逼出来的：

1. **两作者没有逗号**。``Petr Baudiš and Jan Šedivý. 2015.`` 首个逗号在标题之后，
   "首个逗号前的末词" 会取到标题词。补 ``and`` 分支：P001 有 11/48 条是这种。
2. **单作者也没逗号**。``David A Ferrucci. 2012.`` 直接取年份前末词。
3. **标题前可能有大写缩写**。``2019. AAAI. Real Title Here.`` 首个句点是缩写，
   要跳过纯大写片段再取标题。

解析失败（无年份 / 无可用姓氏）返回 ``None``，由调用方落 ``citation_matching``，
**不建实体**——造一个没有身份的 Paper 节点比漏一条引用更糟。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

YEAR_TOKEN = re.compile(r"\b(19|20)\d{2}[a-z]?\b")
YEAR_CORE = re.compile(r"((?:19|20)\d{2})([a-z])?")

#: 纯大写缩写（``AAAI`` / ``EMNLP`` / ``NIPS``），用来跳过句点后的出版方缩写。
ACRONYM = re.compile(r"^[A-Z][A-Z0-9&\-]{1,10}$")

#: 作者串与年份之间的分隔符里出现这些词，说明前面不是人名。
NOT_A_NAME = frozenset({"in", "proceedings", "of", "the", "and", "pages", "volume"})

#: 标题最短长度：短于此的片段多为缩写或页码，不足以为身份佐证。
MIN_TITLE_CHARS = 12

#: Markdown 里残留的 LaTeX 上下标：``R$^{3}$`` 实为 ``R3``。
#: 不还原会让同一篇论文在两处产出不同 canonical_name（P001 实测 2/48 条）。
LATEX_SCRIPT = re.compile(r"\$\^\{([^}]*)\}\$|\$_\{([^}]*)\}\$")

#: 条目编号前缀：``[31] Karpukhin…`` / ``(31) Lee…``。
#: 7/19 篇用数字引用（``$[31]$``），编号是这些篇唯一可用的定位方式。
NUMBER_PREFIX = re.compile(r"^\s*[\[\(](\d{1,3})[\]\)]\s*")


@dataclass(frozen=True)
class ReferenceIdentity:
    """一条参考条目的身份键。``suffix`` 为 ``a``/``b`` 这类同年区分字母。"""

    surname: str
    year: int
    suffix: str | None = None
    title: str | None = None
    raw: str = ""
    #: 条目自带的 ``[n]`` 编号（无编号时为 ``None``）。
    number: int | None = None
    #: 在 References 中的位置（1-based），用于把 ``[n]`` 映射到 ``CITED{position:03d}``。
    position: int = 0

    @property
    def key(self) -> tuple[str, int, str | None]:
        return (self.surname.casefold(), self.year, self.suffix)

    @property
    def year_text(self) -> str:
        return f"{self.year}{self.suffix or ''}"


def _first_surname(before_year: str) -> str | None:
    """年份之前的作者串 → 第一作者姓。"""

    text = before_year.strip().rstrip(".").strip()
    if not text:
        return None

    if "," in text:
        head = text.split(",")[0]
    elif " and " in text:
        # 两作者、无逗号：``A B and C D.``，第一作者在 ``and`` 之前
        head = text.split(" and ")[0]
    else:
        head = text

    words = [word for word in re.split(r"\s+", head.strip()) if word]
    if not words:
        return None
    surname = words[-1].strip(".,;:")
    if not surname or surname.casefold() in NOT_A_NAME:
        return None
    if not surname[0].isalpha():
        return None
    return surname


def _author_end(text: str) -> int:
    """作者串结束位置：第一个「句点+空格」，且前面确实是作者而不是缩写。

    作者列表以 ``… and Caiming Xiong.`` / ``… et al.`` / ``AGRAWAL, G., … LIU, H.``
    这类形式收尾，所以第一个句点+空格就是分隔点。唯一的坑是名缩写（``A. B. Smith``）
    也会产生句点+空格，因此要求句点前出现过至少一个 ≥2 字符的字母词。
    """

    body = NUMBER_PREFIX.sub("", text, count=1)
    offset = len(text) - len(body)
    for match in re.finditer(r"\.\s+", body):
        head = body[: match.start()].strip()
        if not re.search(r"[A-Za-z\u00C0-\u024F]{2,}", head):
            continue
        return offset + match.end()
    return 0


#: 姓氏里的介词（``de Masson d'Autume`` / ``van der Berg``）。
NAME_PARTICLES = frozenset(
    {"de", "den", "der", "di", "da", "del", "la", "le", "van", "von", "dos", "du"}
)


def _looks_like_author_list(text: str) -> bool:
    """片段是否其实是作者名单（``Ottaviano, P`` / ``Johnson Premkumar, and C``）。

    作者串结束点判错时，标题会从半个作者列表开始。这类片段没有句子结构：
    **一定有逗号**，且逗号分隔的每段只是「姓（可含介词、可多词）」或「首字母」。
    没有逗号的短语不判——``Graph Neural Networks`` 这种全大写标题不能被误伤。
    """

    stripped = text.strip().rstrip(".")
    if not stripped or len(stripped) > 40 or "," not in stripped:
        return False

    for part in stripped.split(","):
        part = part.strip()
        if not part:
            return False
        part = re.sub(r"^(?:and|&)\s+", "", part, flags=re.IGNORECASE)
        words = part.split()
        if not words or len(words) > 3:
            return False
        for word in words:
            core = word.strip(".'")
            if not core:
                return False
            if core.isupper() and len(core) == 1:
                continue
            if core[0].isupper() or core.split("'")[-1][:1].isupper():
                continue
            if core.casefold() in NAME_PARTICLES:
                continue
            return False
    return True


def _first_title_segment(text: str) -> str | None:
    """取首个有效句子片段作为标题，跳过纯大写缩写与出版信息。"""

    tail = text.lstrip(" .)")
    # 标题以 ``?`` / ``!`` 结尾时会连着出版信息一起吞掉（实测 1/48 条），
    # 所以按句末标点切分，而不只是句点
    for chunk in re.split(r"(?<=[.?!])\s+", tail):
        candidate = chunk.strip().rstrip(".").strip()
        if not candidate:
            continue
        if ACRONYM.match(candidate):
            continue
        if _looks_like_author_list(candidate):
            continue
        if candidate.lower().startswith("in "):
            # ``In Proceedings of ...`` 已是出版信息，标题到此为止
            return None
        if len(candidate) < MIN_TITLE_CHARS:
            continue
        return _clean_title(candidate)
    return None


#: 出版信息特征词。``_title_of`` 用它判断「年份后取到的那段到底是不是标题」：
#: P002 的 ``July 2019. Association for Computational Linguistics.`` 会被取成标题。
PUBLICATION_MARK = re.compile(
    r"\b(?:Proceedings|Conference|Association|Press|arXiv|URL|ISSN|pages|"
    r"Preprint|Springer|ACM|IEEE|Inc\.|Ltd\.)\b",
    re.IGNORECASE,
)

#: 纯出版标识：整条都不是标题，只能退回 ``{姓} {年}``。
#: 与 ``PUBLICATION_MARK`` 分开——``Proceedings of the Sixth FEVER Workshop``
#: 既是出版方也可能是真标题，不能一律丢掉。
PURE_PUBLICATION = re.compile(r"^(?:URL\s|ISSN\s|arXiv\s*preprint|arXiv:|https?://)", re.IGNORECASE)


def _title_of(text: str, year_start: int, year_end: int) -> str | None:
    """标题 = 作者串之后的第一个句子片段；年份若在前则跳过。

    19 篇里有三种格式，只按「年份之后」取会让 5 篇（P002/P004/P008/P017/P018）
    把出版方当成标题：

    - ``Authors. 2020. Title. In Venue.``        （P001）
    - ``[31] Authors. Title. In Venue, 2020.``   （P002 / P008）
    - ``[1] AI@Meta. Title. 2024. URL …``        （P004 / P017）
    """

    after = _first_title_segment(text[year_end:])

    rest = text[_author_end(text) :]
    leading = rest.lstrip(" .")
    year = YEAR_TOKEN.match(leading)
    if year is not None:
        rest = leading[year.end() :]
    before = _first_title_segment(rest)

    after = None if after and PURE_PUBLICATION.match(after) else after
    before = None if before and PURE_PUBLICATION.match(before) else before

    if after is None:
        return before
    if before is None:
        return after
    # 年份后取到的是出版方（``Association for Computational Linguistics`` /
    # ``URL https://…`` / ``Nature, pages 1–3``）才改用作者串后那段。
    # 反例必须保留：P001 有一条作者串含名缩写 ``Quoc V. Le``，作者串判定会提前切断，
    # 但它的年份后那一段是正确的标题——此时不能因为 before 存在就替换。
    if PUBLICATION_MARK.search(after) and not PUBLICATION_MARK.search(before):
        return before
    return after


def _clean_title(text: str) -> str:
    """去掉 LaTeX 上下标标记，保留内容。"""

    cleaned = LATEX_SCRIPT.sub(lambda m: m.group(1) or m.group(2) or "", text)
    return re.sub(r"\s+", " ", cleaned).strip()


def parse_reference_number(text: str) -> int | None:
    """条目开头的 ``[n]`` 编号。单独成函数是因为身份解析失败时编号仍可用。"""

    if not text:
        return None
    match = NUMBER_PREFIX.match(text)
    if match is None:
        return None
    return int(match.group(1))


def parse_reference(text: str, position: int = 0) -> ReferenceIdentity | None:
    """解析一条参考条目。失败返回 ``None``（调用方落 review，不建实体）。"""

    if not text or not text.strip():
        return None
    match = YEAR_TOKEN.search(text)
    if match is None:
        return None

    surname = _first_surname(text[: match.start()])
    if surname is None:
        return None

    core = YEAR_CORE.match(match.group(0))
    if core is None:
        return None
    year = int(core.group(1))
    suffix = core.group(2)

    return ReferenceIdentity(
        surname=surname,
        year=year,
        suffix=suffix,
        title=_title_of(text, match.start(), match.end()),
        raw=text,
        number=parse_reference_number(text),
        position=position,
    )


def parse_references(blocks: list) -> tuple[list[ReferenceIdentity], list[str]]:
    """批量解析参考条目块。

    ``blocks`` 可以是 ``Chunk`` 对象（取 ``.content``）或纯字符串。
    返回 ``(身份列表, 解析失败的原文片段)``——失败项交给调用方落 review。
    """

    identities: list[ReferenceIdentity] = []
    failed: list[str] = []
    for index, block in enumerate(blocks, start=1):
        text = getattr(block, "content", block)
        if not isinstance(text, str):
            failed.append(str(text)[:120])
            continue
        identity = parse_reference(text, position=index)
        if identity is None:
            failed.append(text[:120])
            continue
        identities.append(identity)
    return identities, failed


def build_reference_index(
    identities: list[ReferenceIdentity],
) -> dict[tuple[str, int, str | None], list[ReferenceIdentity]]:
    """按身份键建索引。同键多条时保留全部，交给匹配阶段判歧义。"""

    index: dict[tuple[str, int, str | None], list[ReferenceIdentity]] = {}
    for identity in identities:
        index.setdefault(identity.key, []).append(identity)
    return index


def build_number_index(
    identities: list[ReferenceIdentity],
) -> tuple[dict[int, int], list[str]]:
    """``[n]`` → References 位置（1-based）。返回 ``(映射, 问题清单)``。

    **按编号映射，不按位置**：条目缺失或排序异常时，``[31]`` 仍指向标着 ``[31]`` 的
    那一条，而不是「第 31 个块」。两者在 19 篇里恰好一致，但只有按编号才在数据
    缺条时不会静默错位。

    同一编号出现两次 → 整体不可用（``{}``），调用方应把所有数字引用记 ``not_processed``：
    宁可漏边，也不能指向两个候选之一。
    """

    mapping: dict[int, int] = {}
    problems: list[str] = []
    for identity in identities:
        if identity.number is None:
            continue
        if identity.number in mapping:
            problems.append(
                f"编号 [{identity.number}] 同时出现在第 {mapping[identity.number]} 条"
                f"与第 {identity.position} 条"
            )
            continue
        mapping[identity.number] = identity.position
    if problems:
        return {}, problems
    return mapping, []


def distinct_surname_keys(
    index: dict[tuple[str, int, str | None], list[ReferenceIdentity]],
) -> dict[tuple[str, int], list[ReferenceIdentity]]:
    """``(姓, 年份)`` → 条目，用于「同姓同年、正文未带后缀」的消歧判定。"""

    grouped: dict[tuple[str, int], list[ReferenceIdentity]] = {}
    for identity_list in index.values():
        for identity in identity_list:
            grouped.setdefault((identity.surname.casefold(), identity.year), []).append(identity)
    return grouped
