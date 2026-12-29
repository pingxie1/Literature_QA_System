"""Streamlit 文献问答入口。使用当前环境的模型配置。"""
from __future__ import annotations

import hashlib
import html
import json
import re
from copy import deepcopy

from src.schemas.answer import AnswerStatus


def show_graph_status(slot, status, note):
    if status == "KG_READY":
        slot.success(f"Neo4j 就绪 · {status} · {note}")
    else:
        slot.warning(f"Neo4j 已降级 · {status} · {note}。请检查 litqa-local 和 Bolt 端口。")


def page_label(item: dict) -> str:
    pages = item.get("pdf_pages")
    if not pages:
        return f"页码 {item.get('page') or '未标注'}"
    label = "PDF 第 " + "、".join(map(str, pages)) + " 页"
    if item.get("printed_pages") and item["printed_pages"] != pages:
        label += "（印刷页 " + "、".join(map(str, item["printed_pages"])) + "）"
    return label


def show_diagnostics(st, result, trace: dict) -> None:
    runtime = result.runtime
    if runtime:
        kg = "图谱就绪" if runtime.kg_capability == "KG_READY" else "图谱降级"
        if result.mode != "hybrid_kg":
            kg = "未请求图谱"
        source = "实时调用" if runtime.llm_called else "未调用"
        if runtime.cache_hit:
            source = "缓存命中"
        st.caption(
            f"{kg}（{runtime.kg_capability}） · 图证据 {runtime.graph_results} 条 · {source} · "
            f"LLM {runtime.llm_status or '未调用'} · 模型耗时 {runtime.llm_latency_ms} ms · "
            f"总耗时 {trace.get('elapsed_seconds', 0):.2f} s"
        )
        if runtime.degraded:
            st.warning(runtime.failure_reason or trace.get("graph_degradation")
                       or "本次服务降级，请核对可用证据与生成状态。")

    validation = trace.get("validation") or {}
    warnings = validation.get("warnings", [])
    dropped = validation.get("dropped_sentences", 0)
    if trace.get("evidence_count") == 0:
        st.warning("未检到证据，请检查论文范围和检索条件。")
    elif result.status == AnswerStatus.INSUFFICIENT:
        if trace.get("draft_status") == AnswerStatus.INSUFFICIENT:
            st.warning("模型主动拒答，认为检索证据不足。")
        elif trace.get("draft_status") == AnswerStatus.ANSWERED:
            reason = "模型未提供引用" if trace.get("draft_evidence_count") == 0 else "校验后无可用回答"
            st.warning(f"引用校验器裁剪降级为 insufficient_evidence（{reason}）。")
    if dropped:
        st.warning(f"引用校验器已删除 {dropped} 句缺少证据支持的内容。")
    for reason in [*validation.get("errors", []), *warnings]:
        # 校验器的删除记录含原始句子，界面只报告原因。
        if not reason.startswith("已删除无证据支撑的句子"):
            st.text(f"引用校验 · {reason.partition('（句子:')[0]}")
    # notice 末尾已包含同一组校验警告，避免重复展示。
    notice = (result.notice or "").removesuffix("；".join(warnings)).rstrip("；")
    if runtime and runtime.degraded and trace.get("graph_degradation"):
        notice = notice.removesuffix(trace["graph_degradation"]).rstrip("；")
    if trace.get("rerank_degradation"):
        notice = notice.removesuffix(trace["rerank_degradation"]).rstrip("；")
    if trace.get("embedding_degradation"):
        notice = notice.removesuffix(trace["embedding_degradation"]).rstrip("；")
    if notice and result.status != AnswerStatus.ERROR:
        st.info(notice)


EXAMPLES = (
    ("定义组件", "P002", "RAG 使用什么检索器和生成器？"),
    ("跨篇两跳", None, "哪些论文和 P002 使用了相同的数据集？"),
    ("角色辨析", "P002", "DPR 是 P002 提出的方法，还是它使用的检索器？"),
    ("入向引用", None, "哪些论文引用了 DPR？"),
    ("证据不足", "P001", "P001 的作者在实验当天午餐吃了什么？"),
)


def fill_example(state, index):
    _, paper, question = EXAMPLES[index]
    state["paper_id"] = paper
    state["question"] = question


def remember(state, question, params, result, trace):
    """历史仅用于展示，既不保存草稿，也不参与后续请求。"""
    record = dict(question=question, params=params.copy(), answer=result.answer,
                  citations=deepcopy(result.citations), diagnostics={
                      "status": result.status, "elapsed_seconds": trace.get("elapsed_seconds"),
                      "validation_ok": (trace.get("validation") or {}).get("ok"),
                      "degraded": bool(result.runtime and result.runtime.degraded)})
    state["history"] = [*state.get("history", []), record][-10:]


def highlight_citations(answer, citations):
    ids = {c["evidence_id"] for c in citations}

    def badge(match):
        labels = [s.strip() for s in re.split("[,，]", match[1])]
        if labels and all(label in ids for label in labels):
            return " ".join(f":blue-background[**{label}**]" for label in labels)
        return match[0]

    return re.sub(r"\[([^\[\]\n]+)\]", badge, answer)


def page_preview(item, root):
    pid = item.get("paper_id", "")
    pages = item.get("pdf_pages") or []
    if not re.fullmatch(r"P\d{3}", pid) or not pages:
        return None
    path = root / "data" / "pdfs" / f"{pid}.pdf"
    if not path.is_file() or not isinstance(pages[0], int) or pages[0] < 1:
        return None
    page = pages[0]
    try:
        import pypdfium2
        with pypdfium2.PdfDocument(str(path)) as document:
            if page > len(document):
                return None
            sheet = document[page - 1]
            return sheet.render(scale=min(2, 1100 / sheet.get_width())).to_pil().copy()
    except Exception:
        try:
            from pdf2image import convert_from_path
            return convert_from_path(str(path), first_page=page, last_page=page, size=1100, timeout=3)[0]
        except Exception:
            return None


def source_context(item, root):
    """只高亮原文里实际匹配的片段，允许清理后的换行差异。"""
    pid = item.get("paper_id", "")
    if not re.fullmatch(r"P\d{3}", pid):
        return None
    try:
        raw = (root / "data" / "raw" / f"{pid}_clean.md").read_text("utf-8-sig")
    except (OSError, UnicodeError):
        return None
    text = " ".join(raw.split())
    quote = " ".join((item.get("quote") or item.get("evidence_text") or "").split())
    if not quote:
        return None
    for n in (len(quote), 120, 64, 32):
        if n > len(quote):
            continue
        start = text.find(quote[:n])
        if start >= 0:
            return (text[max(0, start - 240):start], text[start:start+n], text[start+n:start+n+240])
    return None


def show_preview(st, item, root):
    page = page_preview(item, root)
    if page is not None:
        st.image(page, caption=page_label(item))
    elif context := source_context(item, root):
        left, match, right = map(html.escape, context)
        st.html(f"<p>{left}<mark>{match}</mark>{right}</p>")
    else:
        st.caption("未找到可核对的本地页面或连续原文，请参阅引用摘录。")


def show_hits(st, hits, timings):
    st.caption(f"检索耗时 {timings.get('total', 0):.3f} s · 共 {len(hits)} 条证据")
    names = {"vector": "向量", "bm25": "BM25", "graph": "图谱", "definition": "定义"}
    for rank, hit in enumerate(hits[:5], 1):
        paths = hit.child.metadata.get("retrieval_paths") or [hit.child.source_type.value]
        channels = [p.get("source_type") if isinstance(p, dict) else p for p in paths]
        label = " / ".join(dict.fromkeys(names.get(c, c) for c in channels if c))
        st.markdown(f"{rank}. `{hit.result_id}` · {label}")


def config_signature(cfg):
    from src.chunking.store import active_version
    signature = f"{active_version()}|{cfg.model_dump_json()}"
    return hashlib.sha256(signature.encode()).hexdigest()


def render_result(st, result, trace, root):
    st.subheader("回答")
    if trace.get("question"):
        st.caption(trace["question"])
    st.markdown(highlight_citations(result.answer, result.citations))
    st.caption(f"状态 {result.status} · 模式 {result.mode}")
    show_diagnostics(st, result, trace)
    st.subheader("引用追溯")
    if not result.citations:
        st.caption("没有可落地的引用。")
    for item in result.citations:
        with st.container(border=True):
            st.markdown(f"**{item['paper_id']}** · {item.get('section') or '未标注章节'} · {page_label(item)}")
            st.caption(item["evidence_id"])
            if item.get("relation_id"):
                st.text(f"{item['source_name']} → {item['relation_type']} → {item['target_name']}")
            if ref := item.get("reference"):
                st.text(f"共享概念 {item['concept']} · {ref['paper_id']} [{ref['relation_id']}] · "
                        f"{page_label(ref)} · {item['paper_id']} [{item['relation_id']}]")
                st.text(ref["evidence_text"])
            st.text(item.get("quote", ""))
            with st.expander("展开原页上下文 / PDF 预览"):
                if ref:
                    show_preview(st, ref, root)
                    # 两跳引文的 quote 以第一篇证据开头，第二篇应使用自己的原文。
                    peer = next((h for h in result.retrieval_results
                                 if h["result_id"] == item["evidence_id"]), {})
                    quote = (peer.get("metadata") or {}).get("evidence_text")
                    item = dict(item, quote=quote or item.get("quote"))
                show_preview(st, item, root)
    st.subheader("全部检索证据")
    for hit in result.retrieval_results:
        with st.expander(hit["result_id"]):
            st.text(hit["content"])
            meta = hit.get("metadata") or {}
            st.json({key: meta[key] for key in ("page", "pdf_pages", "printed_pages", "page_methods",
                                                "section", "source_id", "target_id",
                                                "relation_type", "relation_id") if key in meta})


def main() -> None:
    import streamlit as st
    from src.config.settings import load_config
    from src.paths import PAPERS_META_DIR, PROJECT_ROOT
    from src.pipeline.qa_pipeline import build_shared_backbone, build_session_pipeline

    @st.cache_resource(show_spinner="正在加载嵌入后端与检索索引…")
    def get_shared_backbone(config_signature, _settings):
        return build_shared_backbone(_settings)

    st.set_page_config(page_title="文献智能问答", layout="wide")
    st.title("科研文献智能问答")
    state = st.session_state
    cfg = load_config()
    papers = {p.stem: json.loads(p.read_bytes())["title"] for p in sorted(PAPERS_META_DIR.glob("P*.json"))}
    label = "定义通道已启用" if cfg.retrieval.definition_channel.enabled else "定义通道已关闭"
    st.caption(f"{len(papers)} 篇论文 · 图谱 {cfg.neo4j.dataset_id} · {label}")
    state.setdefault("history", [])
    state.setdefault("question", "DPR 在 Natural Questions 上如何评测？")
    strategies = {"默认": None, "A · 文本混合": "A", "B · 原始图谱": "B",
                  "S · 严格出向引用": "S", "S3 · 严格出向引用，保留 3 条图证据": "S3"}
    with st.sidebar:
        st.header("检索设置")
        paper = st.selectbox("论文范围", [None, *papers], key="paper_id",
                             format_func=lambda p: f"{p} · {papers[p]}" if p else "全部论文")
        strategy = strategies[st.selectbox("检索策略", list(strategies))]
        if strategy is None:
            mode = st.radio("检索模式", ["vector", "hybrid", "hybrid_kg"], index=2)
        else:
            mode = "hybrid" if strategy == "A" else "hybrid_kg"
            st.caption(f"检索模式 {mode} · 图候选上限 30")
        if strategy in {"S", "S3"} and not paper:
            st.info("请选择一篇论文查询其引用的工作。全库范围下严格策略只检索文本。")
        top_k = st.slider("返回证据数", 1, 12, 5)
        structured = st.checkbox("在提示词中展示图关系的来源、方向和目标")
        bypass_cache = st.checkbox("跳过缓存强制重跑", key="bypass_cache")
        st.divider()
        st.caption(
            f"model_name={cfg.llm.model_name} · reasoning_effort={cfg.llm.reasoning_effort or '服务端默认'} · "
            f"embedding={cfg.embedding.provider}:{cfg.embedding.model_name}"
        )
        badge = st.empty()

    st.html("<style>.st-key-examples button {border-radius: 2rem;}</style>")
    with st.container(key="examples"):
        for idx, (col, (title, _, sample)) in enumerate(zip(st.columns(5), EXAMPLES)):
            col.button(title, key=f"example_{idx}", help=sample, use_container_width=True,
                       on_click=fill_example, args=(state, idx))
    question = st.text_area("问题", key="question", placeholder="输入关于论文、方法或数据集的问题…")
    submit = st.button("提交问题", key="submit", type="primary", disabled=not question.strip())
    signature = config_signature(cfg)
    if state.get("runtime_signature") != signature or "qa_runtime" not in state:
        old = state.pop("qa_runtime", None)
        if old is not None:
            old.close()
        try:
            state.qa_runtime = build_session_pipeline(get_shared_backbone(signature, cfg))
        except Exception as exc:
            st.error(f"检索资源加载失败（{type(exc).__name__}），请检查本地索引与模型配置。")
            return
        state.runtime_signature = signature
    pipeline = state.qa_runtime
    if submit:
        params = dict(mode=mode, top_k=top_k, paper_id=paper, strategy=strategy,
                      graph_candidate_k=30 if strategy else None, bypass_cache=bypass_cache,
                      prompt_style="structured_graph" if structured else "legacy")
        with st.status("正在检索文献…", expanded=True) as progress:
            def retrieved(hits, timings):
                show_hits(st, hits, timings)
                progress.update(label="检索完成，正在生成并校验引用…")

            result = pipeline.answer_question(question.strip(), **params, on_retrieved=retrieved)
            trace = pipeline.last_answer_trace or {}
            failed = (result.status == AnswerStatus.ERROR
                      or (trace.get("validation") or {}).get("ok") is not True)
            progress.update(label="未能生成通过校验的回答" if failed else "已完成检索与引用校验",
                            state="error" if failed else "complete", expanded=failed)
        if failed:
            state.pop("last_result", None)
            st.error("本次回答未通过校验或生成失败，请核对检索条件与服务状态。")
            show_diagnostics(st, result, trace)
        else:
            state.last_result = (result, trace)
            remember(state, question.strip(), params, result, trace)
    show_graph_status(badge, *pipeline.graph_status(refresh=False))
    if "last_result" in state:
        render_result(st, *state.last_result, PROJECT_ROOT)
    st.divider()
    st.subheader("本次会话")
    st.caption("仅保留最近 10 轮，历史内容不会发送给模型或用于检索。")
    if st.button("清空历史", key="clear_history", disabled=not state.history):
        state.history = []
        pipeline.last_answer_trace = None
        state.pop("last_result", None)
        st.rerun()
    for row in reversed(state.history):
        with st.expander(row["question"]):
            st.markdown(highlight_citations(row["answer"], row["citations"]))
            st.json({k: row[k] for k in ("params", "citations", "diagnostics")})


if __name__ == "__main__":
    main()
