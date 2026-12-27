"""引用校验。页码和文献编号只来自检索证据，不相信模型自己写的出处。

除 id 必须命中检索证据外，回答里的数字和评价指标还必须出现在所引子块的
``content`` 原文里。对不上的句子整句删除：不留半句带非法数字的 answered。
"""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from collections.abc import Sequence

from src.chunking.pages import page_metadata
from src.schemas.answer import AnswerResult, AnswerStatus
from src.schemas.retrieval import Matched, RetrievalResult
from src.schemas.validation import ValidationResult
from src.text_utils import normalize_for_match

_REFUSAL = "根据当前检索证据，无法确定。"

#: 答案正文里以引用形式出现的 id，不应被当成数字/指标内容。
_INLINE_ID = re.compile(
    r"\[[^\[\]\n]*:[^\[\]\n]*\]"
    r"|(?<![A-Za-z0-9_])(?:vector|bm25|graph|def|definition):[^\s\[\],，;；。]+"
    r"|(?<![A-Za-z0-9_])[A-Za-z0-9_]+:(?:c|r)\d+(?![A-Za-z0-9_])"
)
# 中文紧贴数字是常态（「约11.8%」），所以边界只排除 ASCII 数字/字母/小数点，
# 不能用 \w（会把 CJK 也当作词字符而漏掉数字）。
_NUMBER = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:[.,]\d+)*(?:%|‰)?")
_METRIC = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"exact\s+match|bleu(?:-\d+)?|meteor|cider|rouge(?:-[a-z0-9]+)?|"
    r"precision|recall|accuracy|"
    r"b-\d+|r-\d+|r-l|r@(?:\d+|k)|p@(?:\d+|k)|map@(?:\d+|k)|"
    r"mrr(?:@(?:\d+|k))?|ndcg(?:@(?:\d+|k))?|hits?@(?:\d+|k)|"
    r"em|f1(?:@(?:\d+|k))?"
    r")(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?；])\s*|\n+|(?<!\bvs\.)(?<=\.)\s+(?=\S)", re.I)
_LEADING_INLINE_CITATIONS = re.compile(
    r"^\s*((?:\[[^\[\]\n]*:[^\[\]\n]*\][ \t]*)+)"
)
_BARE_CHUNK_ID = re.compile(r"[A-Za-z0-9_]+:(?:c|r)\d+")
_ID_TOKEN = re.compile(
    r"(?:vector|bm25|graph|def|definition):[^\s\[\],，;；。]+|[A-Za-z0-9_]+:(?:c|r)\d+"
)
#: 多 id 并列引用时用于判断「直接支撑」的锚点：缩写/专名短语/数字与指标。
#: 只取大写缩写（DPR/BART）、连字符专名（RAG-Sequence）与首字母大写短语（Dense Passage Retriever）。
_ACRONYM = re.compile(r"\b[A-Z][A-Z0-9]{1,}(?:[-'][A-Za-z0-9]+)*\b")
_HYPHEN_NAME = re.compile(r"\b[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+\b")
_CAP_PHRASE = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b")

#: 评价指标定义不足的降级警告前缀（answer_diagnostic 按前缀计数）。
METRIC_DEFINITION_MISSING_WARNING = (
    "问题要求给出评价指标的定义，但所引证据未给出该指标的定义或计算方式"
)

# 等价日期表达：中文年月日 / ISO / 英文月份名（December 2018、20 Dec 2018 等）。
_MONTH_NAME = (
    r"(?:january|february|march|april|may|june|july|august|september|"
    r"october|november|december|sept|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)\.?"
)
_MONTH_VALUES = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "sept": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_CHINESE_DATE = re.compile(
    r"(?<!\d)(\d{4})\s*年(?:\s*(\d{1,2})\s*月(?:\s*(\d{1,2})\s*[日号])?)?"
)
_CHINESE_MONTH_DAY = re.compile(r"(?<!\d)(\d{1,2})\s*月(?:\s*(\d{1,2})\s*[日号])?")
_ISO_DATE = re.compile(
    r"(?<!\d)(\d{4})\s*[-/.]\s*(\d{1,2})(?:\s*[-/.]\s*(\d{1,2}))?(?!\d)"
)
_MONTH_DAY_YEAR = re.compile(
    rf"(?<![A-Za-z])({_MONTH_NAME})\s+(\d{{1,2}})(?:st|nd|rd|th)?\.?,?\s+(\d{{4}})(?!\d)",
    re.IGNORECASE,
)
_DAY_MONTH_YEAR = re.compile(
    rf"(?<!\d)(\d{{1,2}})(?:st|nd|rd|th)?\s+({_MONTH_NAME})\s*,?\s+(\d{{4}})(?!\d)",
    re.IGNORECASE,
)
_MONTH_YEAR = re.compile(
    rf"(?<![A-Za-z])({_MONTH_NAME})\s*,?\s+(\d{{4}})(?!\d)", re.IGNORECASE
)
_YEAR_MONTH = re.compile(
    rf"(?<!\d)(\d{{4}})\s+({_MONTH_NAME})(?![A-Za-z])", re.IGNORECASE
)

# 指标定义类问题的判定与证据侧定义/计算方式检测。
_DEFINITION_ZH_CUES = (
    "定义",
    "含义",
    "怎么计算",
    "怎么算",
    "如何计算",
    "如何算",
    "计算方式",
    "计算公式",
    "如何衡量",
    "怎么衡量",
    "解释",
    "何为",
    "指的是",
    "是指",
    "是什么",
    "是什么意思",
)
_EN_DEFINITION_CUE = re.compile(
    r"\b(?:defin(?:e|es|ed|ing|ition)|meaning|explain(?:s|ed|ing|ation)?|"
    r"how\s+(?:is|are|do|does)\s+\S+(?:\s+\S+){0,6}\s+"
    r"(?:computed|calculated|measured|defined)|"
    r"how\s+to\s+(?:compute|calculate)|(?:computed|calculated)\s+as)\b",
    re.IGNORECASE,
)
_METRIC_CUES = ("评价指标", "指标", "metric", "measure")
_METRIC_STOPWORDS = {
    "the",
    "and",
    "for",
    "with",
    "what",
    "which",
    "how",
    "does",
    "this",
    "that",
    "paper",
    "used",
    "uses",
    "use",
    "are",
    "is",
    "in",
    "of",
    "to",
    "on",
    "by",
    "as",
    "metric",
    "metrics",
    "measure",
    "measures",
    "evaluation",
    "definition",
    "define",
    "defined",
    "explain",
    "llm",
    "model",
    "models",
}
_METRIC_DEFINITION_CUE = re.compile(
    r"(?:"
    r"\b(?:is|are)\s+(?:defined|calculated|computed|measured|obtained|evaluated|determined)\s+(?:as|by)\b"
    r"|\b(?:defined|calculated|computed|measured|evaluated|determined)\s+(?:as|by)\b"
    r"|\b(?:definition|formula|means|refers\s+to|denotes|stands\s+for|equals?)\b"
    r"|\b(?:measures?|computes?|calculates?)\b"
    r"|\bassess(?:es|ed|ing)?\s+(?:whether|the\s+(?:accuracy|precision|recall|proportion|fraction|percentage|top|quality))\b"
    r"|\bevaluat(?:es|ed|ing)\s+(?:whether|the\s+(?:accuracy|precision|recall|proportion|fraction|percentage))\b"
    r"|\b(?:is|are)\s+the\s+(?:percentage|fraction|proportion|ratio|number|count|average)\b"
    r"|\b(?:percentage|fraction|proportion|ratio|number|count)\s+of\b"
    r"|[=＝]|定义为|定义是|计算方法|计算方式|计算公式|指的是|是指|衡量|占比|比例|百分比|即"
    r")",
    re.IGNORECASE,
)


def _extract_dates(text: str) -> list[tuple[int, int, tuple[int | None, int | None, int | None]]]:
    """抽取等价日期表达，返回 ``(start, end, (year, month, day))``。"""

    candidates: list[tuple[int, int, tuple[int | None, int | None, int | None]]] = []

    def add(match: re.Match[str], year: int | None, month: int | None, day: int | None) -> None:
        if month is not None and not 1 <= month <= 12:
            return
        if day is not None and not 1 <= day <= 31:
            return
        if year is not None and not 1000 <= year <= 2999:
            return
        if year is None and month is None and day is None:
            return
        candidates.append((match.start(), match.end(), (year, month, day)))

    def month_value(raw: str) -> int | None:
        key = raw.strip().rstrip(".").casefold()
        return _MONTH_VALUES.get(key) or _MONTH_VALUES.get(key[:3])

    for match in _CHINESE_DATE.finditer(text):
        add(
            match,
            int(match.group(1)),
            int(match.group(2)) if match.group(2) else None,
            int(match.group(3)) if match.group(3) else None,
        )
    for match in _CHINESE_MONTH_DAY.finditer(text):
        add(
            match,
            None,
            int(match.group(1)),
            int(match.group(2)) if match.group(2) else None,
        )
    for match in _ISO_DATE.finditer(text):
        add(
            match,
            int(match.group(1)),
            int(match.group(2)),
            int(match.group(3)) if match.group(3) else None,
        )
    for match in _MONTH_DAY_YEAR.finditer(text):
        add(match, int(match.group(3)), month_value(match.group(1)), int(match.group(2)))
    for match in _DAY_MONTH_YEAR.finditer(text):
        add(match, int(match.group(3)), month_value(match.group(2)), int(match.group(1)))
    for match in _MONTH_YEAR.finditer(text):
        add(match, int(match.group(2)), month_value(match.group(1)), None)
    for match in _YEAR_MONTH.finditer(text):
        add(match, int(match.group(1)), month_value(match.group(2)), None)

    # 长匹配优先，丢弃被更长日期表达覆盖的碎片（如 “December 2018” 里的 “2018”）。
    candidates.sort(key=lambda item: (-(item[1] - item[0]), item[0]))
    chosen: list[tuple[int, int, tuple[int | None, int | None, int | None]]] = []
    for candidate in candidates:
        if all(
            candidate[1] <= kept[0] or candidate[0] >= kept[1] for kept in chosen
        ):
            chosen.append(candidate)
    chosen.sort(key=lambda item: item[0])
    return chosen


def _date_equivalent(
    sentence_date: tuple[int | None, int | None, int | None],
    evidence_date: tuple[int | None, int | None, int | None],
) -> bool:
    """答案中写出的日期分量都能在证据的某个日期表达中找到等价分量。"""

    present = [index for index, value in enumerate(sentence_date) if value is not None]
    if not present:
        return False
    return all(
        evidence_date[index] is not None and evidence_date[index] == sentence_date[index]
        for index in present
    )


def _mask_supported_dates(sentence: str, evidence_text: str) -> str:
    """把「与证据等价」的日期表达替换为空格，避免中英文月份写法差异误删数字。"""

    cleaned_sentence = _INLINE_ID.sub(" ", sentence)
    sentence_dates = _extract_dates(cleaned_sentence)
    if not sentence_dates or not evidence_text:
        return cleaned_sentence
    cleaned_evidence = _INLINE_ID.sub(" ", evidence_text)
    evidence_dates = [date for _start, _end, date in _extract_dates(cleaned_evidence)]
    if not evidence_dates:
        return cleaned_sentence
    chars = list(cleaned_sentence)
    for start, end, date in sentence_dates:
        if any(_date_equivalent(date, evidence_date) for evidence_date in evidence_dates):
            for index in range(start, end):
                chars[index] = " "
    return "".join(chars)


def _metric_definition_terms(question: str) -> list[str] | None:
    """若问题在追问指标的定义/含义/计算方式，返回目标指标词列表；否则返回 None。"""

    text = normalize_for_match(question or "")
    if not text:
        return None
    folded = text.casefold()
    has_definition_cue = any(cue in text for cue in _DEFINITION_ZH_CUES) or bool(
        _EN_DEFINITION_CUE.search(folded)
    )
    if not has_definition_cue:
        return None
    terms: list[str] = []
    for match in _METRIC.finditer(text):
        key = normalize_for_match(match.group(0)).casefold()
        if key and key not in terms:
            terms.append(key)
    has_metric_cue = bool(terms) or any(cue in folded for cue in _METRIC_CUES)
    if not has_metric_cue:
        return None
    if not terms:
        for match in re.finditer(r"[A-Za-z][A-Za-z0-9@\-]{2,}", text):
            key = normalize_for_match(match.group(0)).casefold()
            if key in _METRIC_STOPWORDS or key in terms:
                continue
            terms.append(key)
    return terms


_AT_K_METRIC = re.compile(r"^([a-z]+?)s?@(\d+)$")
_LIST_PREFIX = re.compile(
    r"^[ \t]*(?:[（(][1-9]\d?[）)]|[1-9]\d?(?:[、)）]|\.(?!\d)))", re.MULTILINE
)
_INTEGER_SET = re.compile(r"\\?\{\s*\d+(?:\s*[,，]\s*\d+)+\s*\\?\}")
_TOP_SECTION_NUMBER = re.compile(
    r"(?:第\s*|(?<![A-Za-z0-9.]))([1-9]\d?)\s*[节章]|"
    r"(?<![A-Za-z0-9])(?:Section|Sec\.?)\s+([1-9]\d?)(?![A-Za-z0-9.])", re.I
)
_SECTION_NUMBER = re.compile(r"(?<![\d.])\d+(?:\.\d+)+(?![\d.])")

_ZH_MAGNITUDE = re.compile(
    r"(?<![A-Za-z0-9_.])(\d+(?:,\d{3})*(?:\.\d+)?)\s*(十亿|千万|百万|亿|万)"
)
_EN_MAGNITUDE = re.compile(
    r"(?<![A-Za-z0-9_.])(\d+(?:,\d{3})*(?:\.\d+)?)\s*(billion|million|thousand|[bmk])(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
_RAW_LARGE_INT = re.compile(
    r"(?<![A-Za-z0-9_.])(\d{1,3}(?:,\d{3})+|\d{5,})(?![A-Za-z0-9_.])"
)
_ZH_MULTIPLIERS = {
    "万": Decimal("10000"),
    "百万": Decimal("1000000"),
    "千万": Decimal("10000000"),
    "亿": Decimal("100000000"),
    "十亿": Decimal("1000000000"),
}
_EN_MULTIPLIERS = {
    "k": Decimal("1000"),
    "thousand": Decimal("1000"),
    "m": Decimal("1000000"),
    "million": Decimal("1000000"),
    "b": Decimal("1000000000"),
    "billion": Decimal("1000000000"),
}
_ZH_CHOICE = re.compile(r"(?<![A-Za-z0-9_.])([2-9]|1\d|20)\s*选\s*1(?![A-Za-z0-9_.])")
_EN_CHOICE_DIGIT = re.compile(
    r"(?<![A-Za-z0-9_])([2-9]|1\d|20)\s*[- ]?\s*(?:way|choices?|options?)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
_EN_CHOICE_WORD = re.compile(
    r"(?<![A-Za-z0-9_])(two|three|four|five|six|seven|eight|nine|ten)\s*[- ]?\s*(?:way|choices?|options?)(?![A-Za-z0-9_])",
    re.IGNORECASE,
)
_WORD_NUMBERS = {
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}


def _parse_decimal(raw: str) -> Decimal | None:
    try:
        return Decimal(raw.replace(",", ""))
    except InvalidOperation:
        return None


def _extract_magnitude_values(text: str) -> set[Decimal]:
    """抽取带数量级单位的数值及万级以上整数的精确 Decimal 值。"""

    cleaned = _INLINE_ID.sub(" ", normalize_for_match(text))
    values: set[Decimal] = set()
    for match in _ZH_MAGNITUDE.finditer(cleaned):
        num = _parse_decimal(match.group(1))
        if num is not None:
            values.add((num * _ZH_MAGNITUDE_MULT(match.group(2))).normalize())
    for match in _EN_MAGNITUDE.finditer(cleaned):
        num = _parse_decimal(match.group(1))
        if num is not None:
            values.add((num * _EN_MULTIPLIERS[match.group(2).casefold()]).normalize())
    for match in _RAW_LARGE_INT.finditer(cleaned):
        num = _parse_decimal(match.group(1))
        if num is not None and num >= Decimal("1000"):
            values.add(num.normalize())
    return values


def _ZH_MAGNITUDE_MULT(unit: str) -> Decimal:
    return _ZH_MULTIPLIERS[unit]


def _mask_supported_magnitudes(sentence: str, blocks: Sequence[str]) -> str:
    """放行与所引块数量级严格等价的中英文大数改写（如 45M <-> 4500 万）。"""

    if not blocks:
        return sentence
    evidence_values: set[Decimal] = set()
    for block in blocks:
        evidence_values.update(_extract_magnitude_values(block))
    if not evidence_values:
        return sentence

    def mask_zh(match: re.Match[str]) -> str:
        num = _parse_decimal(match.group(1))
        if num is not None and (num * _ZH_MULTIPLIERS[match.group(2)]).normalize() in evidence_values:
            return " " * (match.end() - match.start())
        return match.group(0)

    def mask_en(match: re.Match[str]) -> str:
        num = _parse_decimal(match.group(1))
        if num is not None and (num * _EN_MULTIPLIERS[match.group(2).casefold()]).normalize() in evidence_values:
            return " " * (match.end() - match.start())
        return match.group(0)

    out = _ZH_MAGNITUDE.sub(mask_zh, sentence)
    return _EN_MAGNITUDE.sub(mask_en, out)


def _mask_supported_choices(sentence: str, blocks: Sequence[str]) -> str:
    """放行与所引块选项数完全一致的中文 N 选 1 表达（如 4-way <-> 4 选 1）。"""

    if not blocks or "选" not in sentence:
        return sentence
    arities: set[int] = set()
    for block in blocks:
        norm = normalize_for_match(block)
        for match in _EN_CHOICE_DIGIT.finditer(norm):
            arities.add(int(match.group(1)))
        for match in _EN_CHOICE_WORD.finditer(norm):
            arities.add(_WORD_NUMBERS[match.group(1).casefold()])
    if not arities:
        return sentence

    def mask_choice(match: re.Match[str]) -> str:
        if int(match.group(1)) in arities:
            return " " * (match.end() - match.start())
        return match.group(0)

    return _ZH_CHOICE.sub(mask_choice, sentence)


_NUMBERED_NAME = re.compile(
    r"(?<![A-Za-z0-9_-])[A-Za-z]+(?:-[A-Za-z]+)*-\d+(?![A-Za-z0-9_%‰-]|[.,]\d)"
)
_NEGATED_OBJECT = re.compile(
    r"""
    (?:
        (?<!不是)(?<!并非)(?<!没有)(?<!不)(?<!而非)
        (?:
            (?:没有|并未|未|不)(?:使用|采用|包含|评测|用|在|涉及)
          | (?:并非|而非|不是|并未)(?:使用|采用|用|将|把)?
          | 无法(?:确定|确认)\s*(?:P\d{3}\s*)?是否(?:使用|采用)
          # “文献中未提及 Pxxx 使用…”只允许有限的中间成分。
          | (?:(?:没有|并未|未|不|无法)(?:提及|提到|出现|显示|说明|表明|支持|证明|确认)
             | 没有证据|无证据|没有(?:任何)?关于)
            (?:了|过)?(?:任何)?(?:关于|表明|显示|支持)?\s*(?:P\d{3}\s*)?(?:使用|采用|用|将|把)?
        )(?:了|过)?
      | (?<!\w)(?:does\s+not\s+use|did\s+not\s+use|not\s+used|instead\s+of|rather\s+than
                | no\s+evidence(?:\s+of|\s+for|\s+that\s+P\d{3}\s+(?:uses|used))?)\s+
    )[\s“「"'*]*\Z
    """,
    re.IGNORECASE | re.VERBOSE,
)
_NEGATED_SUBJECT = re.compile(r"\s+(?:(?:was|is|were|are)\s+)?not used\b|(?:并未|未)被(?:使用|采用)", re.I)


def _mask_negated_question_entities(sentence: str, question: str | None) -> str:
    """只在数字检查副本上屏蔽被直接否定的问句原名，避免跨分句或前缀误配。"""
    names = set(_NUMBERED_NAME.findall(question or ""))
    if not names:
        return sentence

    def mask(match: re.Match[str]) -> str:
        if match.group() not in names:
            return match.group()
        before = sentence[:match.start()]
        after = sentence[match.end():].lstrip("”」\"'*")
        if _NEGATED_OBJECT.search(before) or _NEGATED_SUBJECT.match(after):
            return " "
        return match.group()

    return _NUMBERED_NAME.sub(mask, sentence)


def _mask_supported_notation(sentence: str, cited: Sequence[RetrievalResult]) -> str:
    """只忽略与所引块完全相符的集合写法和章节号，不把标题中的数值用于正文。"""
    def set_key(match):
        return re.findall(r"\d+", match.group())

    def mask_set(match):
        if any(set_key(m) == set_key(match) for item in cited for m in _INTEGER_SET.finditer(item.content)):
            return " "
        return match.group()

    def mask_section(match):
        tail = match.string[match.start():]
        for item in cited:
            section = str(item.metadata.get("section") or "").strip()
            if not re.match(re.escape(match.group()) + r"(?:\s|$)", section):
                continue
            # “4.2 节”和“4.2 Datasets 节”都必须与该块的章节元数据一致。
            if re.match(r"\s*节", match.string[match.end():]) or re.match(re.escape(section) + r"\s*节", tail):
                return " "
        return match.group()

    def mask_top_section(match):
        num = match.group(1) or match.group(2)
        if any(re.match(rf"^{num}(?:\s|$)", str(item.metadata.get("section") or "").strip())
               for item in cited):
            return " "
        return match.group()

    sentence = _TOP_SECTION_NUMBER.sub(mask_top_section, sentence)
    return _SECTION_NUMBER.sub(mask_section, _INTEGER_SET.sub(mask_set, sentence))


def _metric_term_patterns(term: str, block: str) -> list[str]:
    """为指标词生成精确匹配与参数化 @k 匹配模式（如 hit@1 -> hits?@1 / hits?@k）。"""

    patterns = [r"(?<![a-z0-9_])" + re.escape(term) + r"(?![a-z0-9_])"]
    matched = _AT_K_METRIC.match(term)
    if matched:
        base, num = matched.group(1), matched.group(2)
        stem = re.escape(base) + ("s?" if base == "hit" else "")
        patterns.append(rf"(?<![a-z0-9_]){stem}@{re.escape(num)}(?![a-z0-9_])")
        if re.search(rf"(?<![a-z0-9_@])k\s*=\s*{num}(?![a-z0-9_%]|[.,]\d)", block):
            patterns.append(rf"(?<![a-z0-9_]){stem}@k(?![a-z0-9_])")
    return patterns


def _evidence_defines_metric(evidence_text: str, metric_terms: Sequence[str]) -> bool:
    """所引证据是否在目标指标词附近给出定义、计算方式或公式。"""

    folded = normalize_for_match(evidence_text).casefold()
    if not folded:
        return False
    if not metric_terms:
        return _METRIC_DEFINITION_CUE.search(folded) is not None
    for term in metric_terms:
        for pattern in _metric_term_patterns(term, folded):
            for match in re.finditer(pattern, folded):
                start = max(0, match.start() - 180)
                end = min(len(folded), match.end() + 220)
                if _METRIC_DEFINITION_CUE.search(folded[start:end]):
                    return True
    return False


def _children(evidence: Sequence[Matched | RetrievalResult]) -> list[RetrievalResult]:
    """引用只能落到子块：父块是上下文附随品，不参与 citation（FIX-4 第 3 条）。"""

    return [item.child if isinstance(item, Matched) else item for item in evidence]


def _normalize_declared_id(raw: str) -> str:
    """只去掉声明 ID 的首尾空白与最外层一对方括号。

    模型偶尔把 ``"vector:P002:c0063"`` 写成 ``"[vector:P002:c0063]"``；
    这里只放宽外围格式，解析后的 ID 仍必须命中本次检索证据。
    """

    text = str(raw or "").strip()
    if text.startswith("[") and text.endswith("]"):
        text = text[1:-1].strip()
    return text


def _resolve_id(
    raw: str,
    by_id: dict[str, RetrievalResult],
    evidence: Sequence[RetrievalResult],
) -> str | None:
    """接受完整 result_id；也接受与唯一命中绑定一致的裸 chunk_id。

    容错前先规范化声明 ID 的外围空白/一对方括号；未知 ID、``C1``（父块上下文
    编号）与 ``P999:c0001``（未命中）仍然直接丢弃。
    """

    normalized = _normalize_declared_id(raw)
    if normalized in by_id:
        return normalized
    if normalized.startswith(("def:", "definition:")):
        alternate = ("def:" if normalized.startswith("definition:") else "definition:") + normalized.split(":", 1)[1]
        return alternate if alternate in by_id else None
    if not _BARE_CHUNK_ID.fullmatch(normalized):
        return None
    matches = {
        item.result_id for item in evidence if item.chunk_id == normalized
    }
    if len(matches) == 1:
        return next(iter(matches))
    return None


#: 数字若落在这些标识片段内，不再单独当作裸数字（如 B-1、R@2、Hits@1、3-way）。
_IDENTIFIER_SPAN = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"b-\d+|r-\d+|r-l|r@(?:\d+|k)|p@(?:\d+|k)|map@(?:\d+|k)|"
    r"mrr(?:@(?:\d+|k))?|ndcg(?:@(?:\d+|k))?|hits?@(?:\d+|k)|"
    r"f1(?:@(?:\d+|k))?|bleu(?:-\d+)?|rouge(?:-[a-z0-9]+)?|"
    r"\d+-way"
    r")(?![A-Za-z0-9])",
    re.IGNORECASE,
)


def _mask_spans(text: str, pattern: re.Pattern[str]) -> str:
    chars = list(text)
    for match in pattern.finditer(text):
        for index in range(match.start(), match.end()):
            chars[index] = " "
    return "".join(chars)


def _atoms(text: str) -> list[tuple[str, bool]]:
    """抽取数字/百分数与指标名。返回 ``(surface, is_number)``，按出现顺序去重。"""

    cleaned = _INLINE_ID.sub(" ", text)
    found: list[tuple[int, str, bool]] = []
    for match in _METRIC.finditer(cleaned):
        found.append((match.start(), match.group(0), False))
    # 先遮住 B-1 / R@2 / 3-way 等标识，再抽裸数字，避免把标识里的数字拆出来。
    number_text = _mask_spans(cleaned, _LIST_PREFIX)
    number_text = _mask_spans(number_text, _IDENTIFIER_SPAN)
    number_text = _mask_spans(number_text, _METRIC)
    for match in _NUMBER.finditer(number_text):
        found.append((match.start(), match.group(0), True))
    found.sort(key=lambda item: item[0])
    seen: set[str] = set()
    atoms: list[tuple[str, bool]] = []
    for _start, surface, is_number in found:
        key = normalize_for_match(surface).casefold()
        if key and key not in seen:
            seen.add(key)
            atoms.append((surface, is_number))
    return atoms


def _supported(atom: str, evidence_text: str, *, is_number: bool) -> bool:
    needle = normalize_for_match(atom).casefold()
    haystack = normalize_for_match(evidence_text).casefold()
    if not needle:
        return True
    if not is_number:
        if _AT_K_METRIC.match(needle):
            return any(re.search(p, haystack) for p in _metric_term_patterns(needle, haystack))
        return needle in haystack
    # 数字要按完整数词匹配：答案写 1 时，证据里的 10 / 21 / 1.5 / 1,000 都不算，
    # 但英文句末句号或逗号后的年份（如 "Peters et al., 2018." / "2018, NAACL"）应视为合法边界。
    pattern = r"(?<!\d)(?<!\d[.,])" + re.escape(needle) + r"(?!\d)(?![.,]\d)"
    return re.search(pattern, haystack) is not None


def _split_with_citation_tail(text: str) -> list[str]:
    """切句，并把紧跟在句末之后的内联引用归回前一句。

    模型常把 ``[vector:P002:c0045]`` 放在句号之后。按句校验时，如果把这个
    引用切成下一句的开头或一个无内容的句子，前一句就会失去自己的证据边界。
    这里把句末之后、下一句正文之前的引用归回前一句。
    """

    merged: list[str] = []
    # 英文句号切分会将「1. 正文」分成两段，保留序号与正文的绑定。
    prefix = ""
    for segment in _SENTENCE_SPLIT.split(text):
        if not segment.strip():
            continue
        if re.fullmatch(r"[1-9]\d?\.", segment.strip()):
            prefix = segment.strip() + " "
            continue
        segment = prefix + segment
        prefix = ""
        # 句号后的引用会被切成下一段的开头；把它移回前一句，作为前一句
        # 的证据归属，而不是让下一句「继承」上一句的引用。
        leading = _LEADING_INLINE_CITATIONS.match(segment)
        if leading and merged:
            merged[-1] = f"{merged[-1].rstrip()} {leading.group(1).strip()}"
            segment = segment[leading.end() :]
            if not segment.strip():
                continue
        citation_only = not _INLINE_ID.sub("", segment).strip()
        if citation_only and merged:
            merged[-1] = f"{merged[-1].rstrip()} {segment.strip()}"
        else:
            merged.append(segment)
    return merged


def _sentence_inline_ids(
    sentence: str,
    by_id: dict[str, RetrievalResult],
    allowed_ids: Sequence[str],
    evidence: Sequence[RetrievalResult],
) -> list[str]:
    """提取一句话里能解析到「已声明检索证据」的内联引用。"""

    allowed = set(allowed_ids)
    found: list[str] = []
    for raw in _INLINE_ID.findall(sentence):
        candidate = raw.strip()
        pieces = [candidate]
        if candidate.startswith("[") and candidate.endswith("]"):
            inner = candidate[1:-1].strip()
            # 兼容模型把多个 id 写进同一对括号的格式：
            # [vector:P002:c0045, vector:P002:c0046]
            tokens = _ID_TOKEN.findall(inner)
            if tokens:
                pieces = tokens
            else:
                pieces = [inner]
        for piece in pieces:
            resolved = _resolve_id(piece.strip(), by_id, evidence)
            if resolved in allowed and resolved not in found:
                found.append(resolved)
    return found


def _anchor_terms(sentence: str, question: str) -> list[str]:
    """抽取句子的关键事实锚点（专名/缩写/数字/指标），并排除问句本身已含的主题词。"""

    q_norm = normalize_for_match(question or "").casefold()
    anchors: list[str] = []

    def add(surface: str) -> None:
        norm = normalize_for_match(surface)
        if len(norm) < 2:
            return
        key = norm.casefold()
        if q_norm and key in q_norm:
            return
        if norm not in anchors:
            anchors.append(norm)

    for pattern in (_ACRONYM, _HYPHEN_NAME, _CAP_PHRASE):
        for match in pattern.finditer(sentence):
            add(match.group(0))
    for surface, _is_number in _atoms(sentence):
        add(surface)
    return anchors


def _indirect_inline_ids(
    sentence: str,
    inline_ids: Sequence[str],
    by_id: dict[str, RetrievalResult],
    question: str | None,
) -> tuple[list[str], list[str]]:
    """把「同句并列引用」拆成直接支撑与仅主题相关两组。

    多 id 同句引用时，每个 id 的正文都必须至少点出该句的一个关键锚点
    （专名/缩写/数字/指标）；一个都点不出、只是主题相关的 id 属于过引用。
    只有一个 id、或没有任何锚点、或全部 id 都不命中锚点时一律不拆，避免误伤
    合理改写与跨块综合（宁可漏判，不把正确引用删掉）。
    """

    if question is None or len(inline_ids) < 2:
        return list(inline_ids), []
    anchors = [item.casefold() for item in _anchor_terms(sentence, question)]
    if not anchors:
        return list(inline_ids), []
    direct: list[str] = []
    indirect: list[str] = []
    for result_id in inline_ids:
        content = normalize_for_match(by_id[result_id].content).casefold()
        if any(anchor in content for anchor in anchors):
            direct.append(result_id)
        else:
            indirect.append(result_id)
    if not direct or not indirect:
        return list(inline_ids), []
    return direct, indirect


def _strip_result_ids(text: str, result_ids: Sequence[str]) -> str:
    """从句子中移除指定 result_id 的内联引用（支持同括号多 id 与裸 id）。"""

    targets = set(result_ids)

    def repl(match: re.Match[str]) -> str:
        inner = match.group(0)[1:-1]
        tokens = [piece.strip() for piece in re.split(r"[,，]", inner) if piece.strip()]
        if not tokens or not any(token in targets for token in tokens):
            return match.group(0)
        kept = [token for token in tokens if token not in targets]
        return f"[{', '.join(kept)}]" if kept else ""

    out = re.sub(r"\[[^\[\]\n]*\]", repl, text)
    for result_id in targets:
        out = re.sub(
            r"(?<![A-Za-z0-9_:])" + re.escape(result_id) + r"(?![A-Za-z0-9_])",
            "",
            out,
        )
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+([。！？；，,.!?])", r"\1", out)
    return out.strip()


def _grounded_sentences(
    text: str,
    evidence_text: str,
    *,
    by_id: dict[str, RetrievalResult] | None = None,
    allowed_ids: Sequence[str] | None = None,
    evidence: Sequence[RetrievalResult] | None = None,
    question: str | None = None,
    pruned_out: list[dict] | None = None,
) -> tuple[str, list[str], list[str]]:
    """删除含未落地数字/指标的句子，返回（剩余正文、保留句、未落地原子）。

    有内联引用的回答按句使用该句引用的子块做落地校验；没有内联引用的旧式
    回答保持原来的全局校验，避免把历史输出直接降级成拒答。
    传入 ``question`` 时，还会把同句多引里「仅主题相关」的 id 从句子引用中
    移除（只删引用标记，不删句子），并通过 ``pruned_out`` 回传明细。
    """

    kept: list[str] = []
    dropped: list[str] = []
    unsupported: list[str] = []
    sentences = (
        _split_with_citation_tail(text)
        if by_id is not None and allowed_ids is not None and evidence is not None
        else [sentence for sentence in _SENTENCE_SPLIT.split(text) if sentence.strip()]
    )
    inline_by_sentence: list[list[str]] = []
    if by_id is not None and allowed_ids is not None and evidence is not None:
        inline_by_sentence = [
            _sentence_inline_ids(sentence, by_id, allowed_ids, evidence)
            for sentence in sentences
        ]
    for index, sentence in enumerate(sentences):
        inline_ids = inline_by_sentence[index] if inline_by_sentence else []
        if inline_ids and by_id is not None and question is not None and len(inline_ids) > 1:
            direct, indirect = _indirect_inline_ids(sentence, inline_ids, by_id, question)
            if indirect:
                pruned_text = _strip_result_ids(sentence, [by_id[item].result_id for item in indirect])
                if pruned_out is not None:
                    pruned_out.append(
                        {
                            "sentence": sentence.strip(),
                            "pruned": [by_id[item].result_id for item in indirect],
                            "kept": [by_id[item].result_id for item in direct],
                        }
                    )
                sentence = pruned_text
                inline_by_sentence[index] = direct
                inline_ids = direct
        # 只有整篇回答至少有一处有效内联引用时，才启用逐句证据边界。
        # 逐句无引用的句子仍以已声明的全部证据作兜底，保证旧模型输出兼容。
        cited = [by_id[item] for item in (inline_ids or allowed_ids)] if by_id and allowed_ids else []
        blocks = [item.content for item in cited] or [evidence_text]
        sentence_evidence = "\n".join(blocks)
        atom_source = _mask_negated_question_entities(sentence, question)
        atom_source = _mask_supported_dates(atom_source, sentence_evidence)
        atom_source = _mask_supported_notation(atom_source, cited)
        atom_source = _mask_supported_magnitudes(atom_source, blocks)
        atom_source = _mask_supported_choices(atom_source, blocks)
        missing = [
            surface
            for surface, is_number in _atoms(atom_source)
            if not any(_supported(surface, block, is_number=is_number) for block in blocks)
        ]
        if missing:
            dropped.append(sentence.strip())
            for surface in missing:
                if surface not in unsupported:
                    unsupported.append(surface)
        else:
            kept.append(sentence)
    return "".join(kept).strip(), dropped, unsupported


def validate_citations(
    answer: AnswerResult,
    evidence: Sequence[Matched | RetrievalResult],
) -> ValidationResult:
    """检查草稿引用与数字/指标落地，并在 ``details['answer']`` 给出落地后的答案。"""

    evidence = _children(evidence)
    by_id = {item.result_id: item for item in evidence}
    warnings: list[str] = []
    errors: list[str] = []
    kept_ids: list[str] = []
    for raw_id in answer.evidence_ids:
        resolved = _resolve_id(raw_id, by_id, evidence)
        if resolved is None:
            warnings.append(f"丢弃无法对应检索证据的引用: {raw_id}")
        elif resolved not in kept_ids:
            kept_ids.append(resolved)

    if answer.status == AnswerStatus.INSUFFICIENT or not kept_ids:
        if answer.status == AnswerStatus.ANSWERED and answer.evidence_ids:
            errors.append("模型给出的引用都不在检索证据中")
        grounded = answer.model_copy(
            update={
                "answer": _REFUSAL,
                "citations": [],
                "evidence_ids": [],
                "status": AnswerStatus.INSUFFICIENT,
                "retrieval_results": [item.model_dump(mode="json") for item in evidence],
            }
        )
        return ValidationResult(
            ok=not errors,
            errors=errors,
            warnings=warnings,
            details={"answer": grounded.model_dump(mode="json")},
        )

    evidence_text = "\n".join(by_id[evidence_id].content for evidence_id in kept_ids)
    pruned: list[dict] = []
    answer_text, dropped, unsupported = _grounded_sentences(
        answer.answer,
        evidence_text,
        by_id=by_id,
        allowed_ids=kept_ids,
        evidence=evidence,
        question=answer.question,
        pruned_out=pruned,
    )
    if unsupported:
        warnings.append(
            "删除未在所引证据中出现的数字/指标: " + "、".join(unsupported)
        )
    for item in pruned:
        warnings.append(
            "移除仅主题相关、未直接支撑该句的引用: "
            + "、".join(item["pruned"])
            + f"（句子: {item['sentence'][:80]}）"
        )
    for sentence in dropped:
        warnings.append(f"已删除无证据支撑的句子: {sentence}")

    # 裁剪后的正文仍有内联引用时，citations 与 evidence_ids 只保留最终正文
    # 仍引用的有效结果 ID；无内联引用的历史式回答（含裁剪后只剩无引用句子的
    # 情况）沿用原有“声明证据全局并集”兼容行为。
    present_ids = set(
        _sentence_inline_ids(answer_text, by_id, kept_ids, evidence)
    )
    final_ids = (
        [evidence_id for evidence_id in kept_ids if evidence_id in present_ids]
        if present_ids
        else kept_ids
    )

    citations = []
    for index, evidence_id in enumerate(final_ids, start=1):
        item = by_id[evidence_id]
        citation = {
            "citation_index": index,
            "evidence_id": item.result_id,
            "paper_id": item.paper_id,
            "chunk_id": item.chunk_id,
            "page": item.metadata.get("page"),
            **page_metadata(item.metadata),
            "section": item.metadata.get("section"),
            "source_type": item.source_type.value,
            "quote": (item.evidence or item.content)[:400],
        }
        if item.source_type.value == "graph":
            meta = dict(item.metadata or {})
            source_id = meta.get("source_id")
            target_id = meta.get("target_id")
            relation_type = meta.get("relation_type")
            direction_verified = bool(
                source_id and target_id and relation_type and source_id != target_id
            )
            citation.update(
                {
                    "relation_id": meta.get("relation_id"),
                    **({"reference": meta["reference"], "concept": meta["concept"]}
                       if meta.get("reference") else {}),
                    "relation_type": relation_type,
                    "source_id": source_id,
                    "target_id": target_id,
                    "source_name": meta.get("source_name"),
                    "target_name": meta.get("target_name"),
                    "direction": "source_to_target" if relation_type else None,
                    "direction_verified": direction_verified,
                }
            )
            if not direction_verified:
                warnings.append(
                    f"图谱引用缺少有效方向元数据（source_id/target_id/relation_type）: {item.result_id}"
                )
        citations.append(citation)

    if not final_ids or not any(
        char.isalnum() for char in _INLINE_ID.sub("", answer_text)
    ):
        grounded = answer.model_copy(
            update={
                "answer": _REFUSAL,
                "citations": [],
                "evidence_ids": [],
                "status": AnswerStatus.INSUFFICIENT,
                "retrieval_results": [item.model_dump(mode="json") for item in evidence],
            }
        )
    else:
        grounded = answer.model_copy(
            update={
                "answer": answer_text,
                "citations": citations,
                "evidence_ids": final_ids,
                "status": AnswerStatus.ANSWERED,
                "retrieval_results": [item.model_dump(mode="json") for item in evidence],
            }
        )
    metric_terms = _metric_definition_terms(answer.question)
    if (
        grounded.status == AnswerStatus.ANSWERED
        and final_ids
        and metric_terms is not None
    ):
        if not any(_evidence_defines_metric(by_id[eid].content, metric_terms) for eid in final_ids):
            warnings.append(
                f"{METRIC_DEFINITION_MISSING_WARNING}（指标: {'、'.join(metric_terms) or '未识别'}）"
            )
            grounded = answer.model_copy(
                update={
                    "answer": _REFUSAL,
                    "citations": [],
                    "evidence_ids": [],
                    "status": AnswerStatus.INSUFFICIENT,
                    "retrieval_results": [
                        item.model_dump(mode="json") for item in evidence
                    ],
                }
            )
    return ValidationResult(
        ok=True,
        errors=errors,
        warnings=warnings,
        details={"answer": grounded.model_dump(mode="json"), "dropped_sentences": len(dropped)},
    )
