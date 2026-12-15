"""引用校验。页码和文献编号只来自检索证据，不相信模型自己写的出处。

除 id 必须命中检索证据外，回答里的数字和评价指标还必须出现在所引子块的
``content`` 原文里。对不上的句子整句删除：不留半句带非法数字的 answered。
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from src.schemas.answer import AnswerResult, AnswerStatus
from src.schemas.retrieval import Matched, RetrievalResult
from src.schemas.validation import ValidationResult
from src.text_utils import normalize_for_match

_REFUSAL = "根据当前检索证据，无法确定。"

#: 答案正文里以引用形式出现的 id，不应被当成数字/指标内容。
_INLINE_ID = re.compile(
    r"\[[^\[\]\n]*:[^\[\]\n]*\]"
    r"|(?<![A-Za-z0-9_])(?:vector|bm25|graph):[^\s\[\],，;；。]+"
    r"|(?<![A-Za-z0-9_])[A-Za-z0-9_]+:(?:c|r)\d+(?![A-Za-z0-9_])"
)
# 中文紧贴数字是常态（「约11.8%」），所以边界只排除 ASCII 数字/字母/小数点，
# 不能用 \w（会把 CJK 也当作词字符而漏掉数字）。
_NUMBER = re.compile(r"(?<![A-Za-z0-9_.])\d+(?:[.,]\d+)*(?:%|‰)?")
_METRIC = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"exact\s+match|bleu(?:-\d+)?|meteor|cider|rouge(?:-[a-z0-9]+)?|"
    r"precision|recall|accuracy|"
    r"b-\d+|r-\d+|r-l|r@\d+|p@\d+|map@\d+|mrr(?:@\d+)?|ndcg(?:@\d+)?|hit@\d+|"
    r"em|f1(?:@\d+)?"
    r")(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_SENTENCE_SPLIT = re.compile(r"(?<=[。！？!?；])\s*|\n+|(?<=\.)\s+(?=\S)")
_LEADING_INLINE_CITATIONS = re.compile(
    r"^\s*((?:\[[^\[\]\n]*:[^\[\]\n]*\][ \t]*)+)"
)
_BARE_CHUNK_ID = re.compile(r"[A-Za-z0-9_]+:(?:c|r)\d+")
_ID_TOKEN = re.compile(
    r"(?:vector|bm25|graph):[^\s\[\],，;；。]+|[A-Za-z0-9_]+:(?:c|r)\d+"
)


def _children(evidence: Sequence[Matched | RetrievalResult]) -> list[RetrievalResult]:
    """引用只能落到子块：父块是上下文附随品，不参与 citation（FIX-4 第 3 条）。"""

    return [item.child if isinstance(item, Matched) else item for item in evidence]


def _resolve_id(
    raw: str,
    by_id: dict[str, RetrievalResult],
    evidence: Sequence[RetrievalResult],
) -> str | None:
    """接受完整 result_id；也接受与唯一命中绑定一致的裸 chunk_id。

    ``C1``（父块上下文编号）与 ``P999:c0001``（未命中）都不满足，直接丢弃。
    """

    if raw in by_id:
        return raw
    if not _BARE_CHUNK_ID.fullmatch(raw):
        return None
    matches = {item.result_id for item in evidence if item.chunk_id == raw}
    if len(matches) == 1:
        return next(iter(matches))
    return None


#: 数字若落在这些标识片段内，不再单独当作裸数字（如 B-1、R@2、3-way）。
_IDENTIFIER_SPAN = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"b-\d+|r-\d+|r-l|r@\d+|p@\d+|map@\d+|mrr(?:@\d+)?|ndcg(?:@\d+)?|hit@\d+|"
    r"f1(?:@\d+)?|bleu(?:-\d+)?|rouge(?:-[a-z0-9]+)?|"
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
    number_text = _mask_spans(cleaned, _IDENTIFIER_SPAN)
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
        return needle in haystack
    # 数字要按完整数词匹配：答案写 1 时，证据里的 10 / 21 / 1.5 都不算。
    pattern = r"(?<![\d.,])" + re.escape(needle) + r"(?![\d.,])"
    return re.search(pattern, haystack) is not None


def _split_with_citation_tail(text: str) -> list[str]:
    """切句，并把紧跟在句末之后的内联引用归回前一句。

    模型常把 ``[vector:P002:c0045]`` 放在句号之后。按句校验时，如果把这个
    引用切成下一句的开头或一个无内容的句子，前一句就会失去自己的证据边界。
    这里把句末之后、下一句正文之前的引用归回前一句。
    """

    merged: list[str] = []
    for segment in _SENTENCE_SPLIT.split(text):
        if not segment.strip():
            continue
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


def _grounded_sentences(
    text: str,
    evidence_text: str,
    *,
    by_id: dict[str, RetrievalResult] | None = None,
    allowed_ids: Sequence[str] | None = None,
    evidence: Sequence[RetrievalResult] | None = None,
) -> tuple[str, list[str], list[str]]:
    """删除含未落地数字/指标的句子，返回（剩余正文、保留句、未落地原子）。

    有内联引用的回答按句使用该句引用的子块做落地校验；没有内联引用的旧式
    回答保持原来的全局校验，避免把历史输出直接降级成拒答。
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
        # 只有整篇回答至少有一处有效内联引用时，才启用逐句证据边界。
        # 逐句无引用的句子仍以已声明的全部证据作兜底，保证旧模型输出兼容。
        if inline_ids:
            sentence_evidence = "\n".join(by_id[item].content for item in inline_ids)
        else:
            sentence_evidence = evidence_text
        missing = [
            surface
            for surface, is_number in _atoms(sentence)
            if not _supported(surface, sentence_evidence, is_number=is_number)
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
    answer_text, dropped, unsupported = _grounded_sentences(
        answer.answer,
        evidence_text,
        by_id=by_id,
        allowed_ids=kept_ids,
        evidence=evidence,
    )
    if unsupported:
        warnings.append(
            "删除未在所引证据中出现的数字/指标: " + "、".join(unsupported)
        )
    for sentence in dropped:
        warnings.append(f"已删除无证据支撑的句子: {sentence}")

    citations = []
    for index, evidence_id in enumerate(kept_ids, start=1):
        item = by_id[evidence_id]
        citations.append(
            {
                "citation_index": index,
                "evidence_id": item.result_id,
                "paper_id": item.paper_id,
                "chunk_id": item.chunk_id,
                "page": item.metadata.get("page"),
                "section": item.metadata.get("section"),
                "source_type": item.source_type.value,
                "quote": (item.evidence or item.content)[:400],
            }
        )

    if not any(char.isalnum() for char in _INLINE_ID.sub("", answer_text)):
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
                "evidence_ids": kept_ids,
                "status": AnswerStatus.ANSWERED,
                "retrieval_results": [item.model_dump(mode="json") for item in evidence],
            }
        )
    return ValidationResult(
        ok=True,
        errors=errors,
        warnings=warnings,
        details={"answer": grounded.model_dump(mode="json")},
    )
