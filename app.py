"""Streamlit 问答页：接入 19 篇复核文献 + GLM-4.7-Flash。

运行前需要另行安装 streamlit 并在 .env 填写 LLM_API_KEY。
自动化测试不依赖本页面。
"""

from __future__ import annotations


def main() -> None:
    try:
        import streamlit as st
    except ImportError as exc:
        raise SystemExit("未安装 streamlit。请先 pip install streamlit 并填写 .env 中的 LLM_API_KEY。") from exc

    from src.pipeline.qa_pipeline import build_runtime

    st.set_page_config(page_title="文献智能问答", layout="wide")
    st.title("融合 RAG 与知识图谱的科研文献智能问答")
    st.caption("语料：19 篇已复核文献（PASS_WITH_REVIEW）　生成器：GLM-4.7-Flash")

    question = st.text_area("问题", value="DPR 在 Natural Questions 上如何评测？")
    mode = st.radio("检索模式", ["vector", "hybrid", "hybrid_kg"], index=2, horizontal=True)
    top_k = st.slider("Top-K", min_value=1, max_value=8, value=5)
    if st.button("提交问题", type="primary"):
        pipeline = build_runtime()
        result = pipeline.answer_question(question, mode=mode, top_k=top_k)
        st.subheader("回答")
        st.write(result.answer)
        st.write(f"状态：{result.status}　模式：{result.mode}")
        if result.notice:
            st.info(result.notice)
        st.subheader("文献引用")
        if result.citations:
            st.json(result.citations)
        else:
            st.write("没有可落地的引用。")
        st.subheader("检索证据")
        st.json(result.retrieval_results)


if __name__ == "__main__":
    main()
