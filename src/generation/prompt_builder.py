"""构造只允许依据检索证据作答的提示词。

两段渲染（FIX-4 / D-3）：

- ``EVIDENCE`` = 子块（``Matched.child``），唯一可引用的区域，编号即 ``result_id``；
- ``CONTEXT`` = 父块（``Matched.parent``）的章节路径定位，**不放邻块正文**，也不给引用资格。

父块仍按节组装，但只有命中子块的正文能进提示词，避免邻块里独有的事实被模型
当作已知信息（S22 实测数字跨块泄漏）。没有任何父块时整段不输出 ``CONTEXT``。

``PROMPT_VERSION`` 是缓存键的一部分：只要本文件的渲染格式变了就必须改它，
否则旧缓存会被新代码当成同一份输入命中。
"""

from __future__ import annotations

from collections.abc import Sequence

from src.retrieval.parent import collect_contexts, section_path_text
from src.schemas.retrieval import Matched, RetrievalResult

#: 提示词模板版本（缓存键组成项）。改渲染格式必须同步 +1。
PROMPT_VERSION = "qa-answer-v6-direct-citations"


def _as_matched(item: Matched | RetrievalResult) -> Matched:
    return item if isinstance(item, Matched) else Matched(child=item)


def build_prompt(
    question: str,
    evidence: Sequence[Matched | RetrievalResult],
    *,
    parent_max_chars: int = 1800,
) -> list[dict]:
    """返回 OpenAI 兼容的 messages。证据编号由程序分配。

    ``parent_max_chars`` 仅为调用兼容保留；父块正文已不进入提示词，不再需要截断。
    """

    del parent_max_chars
    matched = [_as_matched(item) for item in evidence]
    lines = [
        f"EVIDENCE_COUNT: {len(matched)}",
        "EVIDENCE（唯一可引用区域）：下面每条是一段检索到的子块原文，方括号内是它的 evidence id。",
        "事实性结论只能来自 EVIDENCE。不能补充证据之外的文献、页码或实验结论。",
        # S22 实测：模型会用参数记忆补出证据里没有的数字（11.8%），引用却指向不含该数字的块；
        # 也会在证据已给出直接依据时拒答。两条约束分别收口这两种失败模式。
        "回答中的每个数字、指标名和实验结论，都必须能在你所引用的那条 EVIDENCE 原文里逐字找到；找不到就不要写。",
        "answer 中每句事实性表述末尾用方括号内联标注所依据的 evidence id，例如 [vector:P002:c0045]；"
        "一句依据多个子块时并列标注多个 id。不要用纯数字编号或章节路径的 C 编号代替 evidence id。",
        "一句话并列引用多个 id 时，每个 id 的 EVIDENCE 原文都必须直接包含该句的关键事实（数字、指标或专有名词）；"
        "只是主题相关、但没有点出该事实的 id 不要塞进同一句的引用里。",
        "evidence_ids 里的每个 id 必须真正支撑它对应的事实，不要用一条证据支撑它没有提到的内容。",
        "evidence_ids 列出 answer 中内联引用的全部 id，正文里的每个内联 id 也必须出现在 evidence_ids 中。",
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
            "CONTEXT（不可引用区域）：这里只给出命中的 EVIDENCE 在论文中的章节路径，"
            "用于知道你正在哪一节；不包含任何邻块正文。"
        )
        lines.append(
            "不得从 CONTEXT 路径推断论文事实；也不得为 CONTEXT 生成任何引用编号。"
            "证据不足时只能说明不足，不能用路径补造结论。"
        )
        for number, parent, hits in contexts:
            # 不用方括号包编号：方括号是 evidence id 的形态，父块不能有「可引用」的外观
            lines.append(
                f"CONTEXT C{number} | parent={parent.chunk_id} paper={parent.paper_id} "
                f"section={parent.section} hits={hits}"
            )
            lines.append(f"章节路径：{section_path_text(parent) or '（无）'}")
            lines.append("")
    lines.append(f"问题：{question}")
    return [
        {
            "role": "system",
            "content": (
                "你是科研文献问答助手。回答必须受检索证据约束。"
                "用户消息里 EVIDENCE 是唯一可引用区域，CONTEXT 只有章节路径："
                "不得从路径推断事实，也不得为 CONTEXT 编造引用。"
                "不得编造论文编号、作者、页码或引用关系。"
                "证据不足时明确回答无法确定。"
            ),
        },
        {"role": "user", "content": "\n".join(lines)},
    ]
