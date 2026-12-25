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
PROMPT_VERSION = "qa-answer-v11-pdf-pages"
PROMPT_VERSION_STRUCTURED_GRAPH = "qa-answer-v12-structured-graph-pdf-pages"


def _as_matched(item: Matched | RetrievalResult) -> Matched:
    return item if isinstance(item, Matched) else Matched(child=item)


def render_evidence_body(
    child: RetrievalResult,
    *,
    structured_graph_evidence: bool = False,
) -> str:
    """渲染单条 EVIDENCE 正文。

    默认保持历史行为：evidence or content。
    当 structured_graph_evidence=True 且结果为图关系时，使用元数据结构化呈现，
    避免数字引用标记覆盖完整关系事实。名称/方向只来自结果元数据，不用 gold 填补。
    """

    if child.metadata.get("evidence_text") and child.result_id.startswith("graph:") and (
            child.metadata.get("relation_type") != "CITES"):
        return child.content + "\n回答须保留所列数据集、模型变体与设置，并区分提出和使用。"
    if not structured_graph_evidence:
        return child.evidence or child.content
    is_graph = (
        getattr(child, "source_type", None) is not None
        and str(getattr(child.source_type, "value", child.source_type)) == "graph"
    ) or str(child.result_id).startswith("graph:")
    if not is_graph:
        return child.evidence or child.content
    meta = dict(child.metadata or {})
    # 正式可引用编号只有 EVIDENCE header 的 [result_id] 一处；正文不再重复方括号编号。
    # 名称缺失时退回真实节点 ID，禁止编造 UNKNOWN_* 占位；review_key 仅保留在后台元数据。
    source_name = meta.get("source_name") or meta.get("source_id") or ""
    target_name = meta.get("target_name") or meta.get("target_id") or ""
    relation_type = meta.get("relation_type") or "CITES"
    raw_evidence = child.evidence or ""
    section = meta.get("section")
    page = meta.get("page")
    lines = [
        f"来源论文：{source_name}",
        f"关系：{relation_type}（来源论文引用目标论文）",
        f"目标论文：{target_name}",
        f"原始证据：{raw_evidence}",
        f"来源位置：section={section} page={page}",
    ]
    return "\n".join(lines)


def build_prompt(
    question: str,
    evidence: Sequence[Matched | RetrievalResult],
    *,
    parent_max_chars: int = 1800,
    structured_graph_evidence: bool = False,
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
        "不要对证据中的条目自行计数、加减或做数值换算。原文未写阿拉伯数字“4”时，不要写“共 4 个数据集”。",
        "每句只引用直接包含该句事实的 evidence id。事实分属不同证据时，拆成多句分别引用。",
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
    direct = [item.result_id for item in matched if item.child.metadata.get("definition_entry_id")]
    if direct:
        lines.append(
            "本题要求简洁回答定义或组件身份。每个组件或术语单独写一句，句末只标一个最直接的证据 id。"
            "优先核对以下原文块 " + "、".join(direct) + "。"
            "如果这些块已完整回答问题，answer 和 evidence_ids 中都只引用这些块，"
            "不要为同一个事实追加其他背景或重复引用。不要补充未问的性能、任务或训练细节。"
        )
    if not matched:
        lines.append("没有检索到证据。")
    for item in matched:
        page = item.child.metadata.get("page")
        if item.child.metadata.get("pdf_pages"):
            page = ",".join(map(str, item.child.metadata["pdf_pages"]))
        section = item.child.metadata.get("section")
        header = (
            f"[{item.result_id}] paper={item.paper_id} source={item.channel} "
            f"section={section} page={page}"
        )
        if item.context_label:
            header = f"{header} context={item.context_label}"
        lines.append(header)
        lines.append(
            render_evidence_body(
                item.child,
                structured_graph_evidence=structured_graph_evidence,
            )
        )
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
