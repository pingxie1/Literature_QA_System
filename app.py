"""Streamlit 文献问答入口。使用当前环境的模型配置。"""
from __future__ import annotations

import json
import time

from src.schemas.answer import AnswerStatus


def initial_graph_status(cfg):
    """启动时只验证图谱，不加载向量和重排模型。"""
    from src.knowledge_graph.status import kg_capability
    from src.pipeline.qa_pipeline import _bootstrap_graph

    if not cfg.neo4j.uri or cfg.neo4j.uri.startswith("mock:"):
        return "KG_UNAVAILABLE", "未配置真实图谱"
    try:
        _, _, client = _bootstrap_graph([], cfg)
        try:
            status = kg_capability(client).value
            return status, "投影已校验" if status == "KG_READY" else "提交问题时重新检查"
        finally:
            client.close()
    except Exception:
        return "KG_UNAVAILABLE", "请检查连接配置与投影"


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
            st.warning(trace.get("graph_degradation") or "本次服务降级，请核对可用证据与生成状态。")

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
        st.text(f"引用校验 · {reason}")
    # notice 末尾已包含同一组校验警告，避免重复展示。
    notice = (result.notice or "").removesuffix("；".join(warnings)).rstrip("；")
    if runtime and runtime.degraded and trace.get("graph_degradation"):
        notice = notice.removesuffix(trace["graph_degradation"]).rstrip("；")
    if notice:
        st.info(notice)


def main() -> None:
    try:
        import streamlit as st
    except ImportError as exc:
        raise SystemExit("请先安装 streamlit 并配置 .env。") from exc
    from src.config.settings import load_config
    from src.paths import PAPERS_META_DIR
    from src.pipeline.qa_pipeline import build_runtime

    st.set_page_config(page_title="文献智能问答", layout="wide")
    st.title("科研文献智能问答")
    cfg = load_config()
    papers = {p.stem: json.loads(p.read_text(encoding="utf-8"))["title"]
              for p in sorted(PAPERS_META_DIR.glob("P*.json"))}
    dataset_id = cfg.neo4j.dataset_id
    if dataset_id == "curated_v3":
        kg_label = "图谱 curated_v3（20 篇 · 8 类关系，含 DEFINED_AS）"
    elif dataset_id == "curated_v2":
        kg_label = "图谱 curated_v2（20 篇 · 7 类关系）"
    else:
        kg_label = f"图谱 {dataset_id}（引用子图）"
    def_label = "定义通道已启用" if cfg.retrieval.definition_channel.enabled else "定义通道已关闭"
    pipeline = st.session_state.get("qa_runtime")
    channel = getattr(pipeline, "llm_channel", cfg.llm)
    st.caption(f"{len(papers)} 篇论文 · model_name={channel.model_name} · "
               f"reasoning_effort={channel.reasoning_effort or '服务端默认'} · {kg_label} · {def_label}")
    badge = st.empty()
    paper = st.selectbox("论文范围", [None, *papers],
                         format_func=lambda p: f"{p} · {papers[p]}" if p else "全部论文")
    strategies = {"默认": None, "A · 文本混合": "A", "B · 原始图谱": "B",
                  "S · 严格出向引用": "S", "S3 · 严格出向引用，至少保留 3 条可用图证据": "S3"}
    strategy = strategies[st.selectbox("检索策略", list(strategies))]
    if strategy is None:
        mode = st.radio("检索模式", ["vector", "hybrid", "hybrid_kg"], index=2, horizontal=True)
    else:
        mode = "hybrid" if strategy == "A" else "hybrid_kg"
        st.caption(f"检索模式 {mode} · 图候选上限 30")
    if strategy in {"S", "S3"} and not paper:
        st.info("请选定一篇论文以查询其引用的工作。全库范围下严格策略只检索文本。")
    structured = st.checkbox("在提示词中展示图关系的来源、方向和目标")
    bypass_cache = st.checkbox("跳过缓存强制重跑", key="bypass_cache")
    top_k = st.slider("返回证据数", 1, 8, 5)
    question = st.text_area("问题", value="DPR 在 Natural Questions 上如何评测？")
    if not st.button("提交问题", type="primary", disabled=not question.strip()):
        if pipeline is not None:
            show_graph_status(badge, *pipeline.graph_status(refresh=True))
        else:
            probe = st.session_state.get("graph_probe")
            if not probe or time.monotonic() - probe[0] > 10:
                probe = (time.monotonic(), initial_graph_status(cfg))
                st.session_state.graph_probe = probe
            show_graph_status(badge, *probe[1])
        return
    with st.spinner("正在检索并核对引用"):
        if "qa_runtime" not in st.session_state:
            st.session_state.qa_runtime = build_runtime(settings=cfg)
        pipeline = st.session_state.qa_runtime
        result = pipeline.answer_question(
            question.strip(), mode=mode, top_k=top_k, paper_id=paper, strategy=strategy,
            graph_candidate_k=30 if strategy else None,
            bypass_cache=bypass_cache,
            prompt_style="structured_graph" if structured else "legacy")
    show_graph_status(badge, *pipeline.graph_status(refresh=result.mode != "hybrid_kg"))
    st.subheader("回答")
    st.text(result.answer)
    st.caption(f"状态 {result.status} · 模式 {result.mode}")
    show_diagnostics(st, result, pipeline.last_answer_trace or {})
    st.subheader("引用追溯")
    if not result.citations:
        st.write("没有可落地的引用。")
    for item in result.citations:
        st.text(f"[{item['evidence_id']}]  {item['paper_id']}  "
                f"{item.get('section') or ''}  {page_label(item)}")
        if item.get("relation_id"):
            st.text(f"{item['source_name']} → {item['relation_type']} → {item['target_name']}")
        if ref := item.get("reference"):
            st.text(f"共享概念 {item['concept']} · {ref['paper_id']} [{ref['relation_id']}] · "
                    f"{page_label(ref)} · {item['paper_id']} [{item['relation_id']}]")
            st.text(ref["evidence_text"])
        st.text(item.get("quote", ""))
    st.subheader("全部检索证据")
    for hit in result.retrieval_results:
        with st.expander(hit["result_id"]):
            st.text(hit["content"])
            meta = hit.get("metadata") or {}
            st.json({key: meta[key] for key in ("page", "pdf_pages", "printed_pages", "page_methods",
                                                "section", "source_id", "target_id",
                                                "relation_type", "relation_id") if key in meta})


if __name__ == "__main__":
    main()
