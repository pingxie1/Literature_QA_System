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
#: 多 id 并列引用时用于判断「直接支撑」的锚点：缩写/专名短语/数字与指标。
#: 只取大写缩写（DPR/BART）、连字符专名（RAG-Sequence）与首字母大写短语（Dense Passage Retriever）。
_ACRONYM = re.compile(r"\b[A-Z][A-Z0-9]{1,}(?:[-'][A-Za-z0-9]+)*\b")
_HYPHEN_NAME = re.compile(r"\b[A-Z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+\b")
_CAP_PHRASE = re.compile(r"\b[A-Z][a-z]+(?:\s+[A-Z][a-z]+)+\b")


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
    if not _BARE_CHUNK_ID.fullmatch(normalized):
        return None
    matches = {
        item.result_id for item in evidence if item.chunk_id == normalized
    }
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
    return ValidationResult(
        ok=True,
        errors=errors,
        warnings=warnings,
        details={"answer": grounded.model_dump(mode="json")},
    )
