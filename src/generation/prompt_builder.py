"""构造只允许依据检索证据作答的提示词。

两段渲染（FIX-4 / D-3）：

- ``EVIDENCE`` = 子块（``Matched.child``），唯一可引用的区域，编号即 ``result_id``；
- ``CONTEXT`` = 父块（``Matched.parent``），只帮助理解语境，**不给引用资格**。

D-3：没有任何父块时整段不输出 ``CONTEXT`` 区块，不留空标题——
空标题会被模型当成一段证据，也会白烧 token。

``PROMPT_VERSION`` 是缓存键的一部分：只要本文件的渲染格式变了就必须改它，
否则旧缓存会被新代码当成同一份输入命中。
"""

from __future__ import annotations

from collections.abc import Sequence

from src.retrieval.parent import collect_contexts
from src.schemas.retrieval import Matched, RetrievalResult

#: 提示词模板版本（缓存键组成项）。改渲染格式必须同步 +1。
PROMPT_VERSION = "qa-answer-v3-strict-number"

_SENTENCE_ENDS = "。！？.!?;；"
_TRUNCATION_NOTE = "[上下文按 parent_max_chars={limit} 截断]"


def _as_matched(item: Matched | RetrievalResult) -> Matched:
    return item if isinstance(item, Matched) else Matched(child=item)


def _clip_parent(text: str, limit: int) -> str:
    """按句界截断父块；无句界可用时硬切。超限即留标记，不静默改内容。"""

    if limit <= 0 or len(text) <= limit:
        return text
    head = text[:limit]
    cut = max(head.rfind(char) for char in _SENTENCE_ENDS)
    body = head[: cut + 1] if cut > 0 else head
    return f"{body}\n{_TRUNCATION_NOTE.format(limit=limit)}"


def build_prompt(
    question: str,
    evidence: Sequence[Matched | RetrievalResult],
    *,
    parent_max_chars: int = 1800,
) -> list[dict]:
    """返回 OpenAI 兼容的 messages。证据编号由程序分配。"""

    matched = [_as_matched(item) for item in evidence]
    lines = [
        f"EVIDENCE_COUNT: {len(matched)}",
        "EVIDENCE（唯一可引用区域）：下面每条是一段检索到的子块原文，方括号内是它的 evidence id。",
        "事实性结论只能来自 EVIDENCE。不能补充证据之外的文献、页码或实验结论。",
        # S22 实测：模型会用参数记忆补出证据里没有的数字（11.8%），引用却指向不含该数字的块；
        # 也会在证据已给出直接依据时拒答。两条约束分别收口这两种失败模式。
        "回答中的每个数字、指标名和实验结论，都必须能在你所引用的那条 EVIDENCE 原文里逐字找到；找不到就不要写。",
        "evidence_ids 里的每个 id 必须真正支撑它对应的事实，不要用一条证据支撑它没有提到的内容。",
        "只有 EVIDENCE 完全没有涉及该问题时，才用 insufficient_evidence；"
        "EVIDENCE 已给出直接依据时必须据此作答并引用对应 id。",
        "输出一个 JSON 对象，键为 answer、evidence_ids、status。",
        "evidence_ids 只能从 EVIDENCE 的方括号 id 中选择。",
        "",
    ]
    if not matched:
        lines.append("没有检索到证据。")
    for item in matched:
        page = item.child.metadata.get("page")
        section = item.child.metadata.get("section")
        header = (
            f"[{item.result_id}] paper={item.paper_id} source={item.channel} "
            f"section={section} page={page}"
        )
        if item.context_label:
            header = f"{header} context={item.context_label}"
        lines.append(header)
        lines.append(item.child.evidence or item.child.content)
        lines.append("")
    contexts = collect_contexts(matched)
    if contexts:
        lines.append(f"CONTEXT_COUNT: {len(contexts)}")
        lines.append(
            "CONTEXT（不可引用区域）：父块只用于理解 EVIDENCE 所在的章节背景、消歧和上下文衔接，"
            "它本身不是证据，也没有 evidence id。"
        )
        lines.append(
            "CONTEXT 中出现、但 EVIDENCE 没有支持的内容，不得当作确定事实输出；"
            "也不得为 CONTEXT 生成任何引用编号。证据不足时只能说明不足，不能从 CONTEXT 补造结论。"
        )
        for number, parent, hits in contexts:
            # 不用方括号包编号：方括号是 evidence id 的形态，父块不能有「可引用」的外观
            lines.append(
                f"CONTEXT C{number} | parent={parent.chunk_id} paper={parent.paper_id} "
                f"section={parent.section} hits={hits}"
            )
            lines.append(_clip_parent(parent.content, parent_max_chars))
            lines.append("")
    lines.append(f"问题：{question}")
    return [
        {
            "role": "system",
            "content": (
                "你是科研文献问答助手。回答必须受检索证据约束。"
                "用户消息里 EVIDENCE 是唯一可引用区域，CONTEXT 只是背景："
                "不得用 CONTEXT 里未被 EVIDENCE 支持的内容下结论，也不得为 CONTEXT 编造引用。"
                "不得编造论文编号、作者、页码或引用关系。"
                "证据不足时明确回答无法确定。"
            ),
        },
        {"role": "user", "content": "\n".join(lines)},
    ]
