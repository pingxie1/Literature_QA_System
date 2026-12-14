"""S23 固定离线探针：只跑检索，不调用在线 LLM。

默认读取 ``config.yaml``（正式配置通常是本地 BGE-M3，需要模型与依赖）。
没有模型时可显式加 ``--provider hash`` 只做检索链路冒烟；哈希结果不是语义
召回基线，不能据此给阶段 3/4 的召回成功率下结论。

探针问题与 S22 的五类问题一一对应；答案数字必须出现在所引子块里这一约束
由 ``tests/test_optimization.py`` 的引用闸门夹具保证。
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass

from _bootstrap import ROOT  # noqa: F401
from src.config.settings import load_config
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import build_runtime


@dataclass(frozen=True)
class Probe:
    probe_id: str
    question: str
    paper_id: str
    expected_sections: tuple[str, ...]
    allowed_grounded_atoms: tuple[str, ...] = ()


PROBES: tuple[Probe, ...] = (
    Probe(
        "Q1",
        "RAG 使用什么检索器和生成器？",
        "P002",
        ("2.2", "2.3"),
        ("DPR", "BART"),
    ),
    Probe(
        "Q2",
        "RAG 如何把检索到的文档送入生成器？",
        "P002",
        ("2.2", "2.3"),
    ),
    Probe(
        "Q3",
        "RAG 在哪些开放域问答数据集上做实验？",
        "P002",
        ("3.1",),
        ("Natural Questions", "NQ", "TriviaQA", "TQA", "WebQuestions", "WQ", "CuratedTrec", "CT"),
    ),
    Probe(
        "Q4",
        "RAG 在开放域问答和 FEVER 上分别使用什么评价指标？",
        "P002",
        ("3.1", "3.4"),
        ("Exact Match", "EM", "label accuracy"),
    ),
    Probe(
        "Q5",
        "无法从检索文档中直接抽取答案时，RAG 在 NQ 上能达到多少准确率？",
        "P002",
        ("4.1",),
        ("11.8%",),
    ),
)


def _section_of(result) -> str:
    metadata = result.metadata or {}
    path = metadata.get("section_path") or []
    if path:
        return " > ".join(str(item) for item in path)
    return str(metadata.get("section") or "")


def main() -> int:
    parser = argparse.ArgumentParser(description="S23 固定检索探针（不调用在线 LLM）")
    parser.add_argument("--mode", choices=("vector", "hybrid", "hybrid_kg"), default="hybrid")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument(
        "--provider",
        choices=("local", "hash"),
        default=None,
        help="显式覆盖 embedding.provider；--provider hash 仅作离线冒烟。",
    )
    args = parser.parse_args()

    settings = load_config()
    if args.provider:
        settings.embedding.provider = args.provider
    runtime = build_runtime(settings=settings, llm=MockLLM())

    print(f"mode={args.mode} top_k={args.top_k} provider={settings.embedding.provider}")
    for probe in PROBES:
        matched = runtime._retrieve(probe.question, args.mode, args.top_k, paper_id=probe.paper_id)
        hits = [item.child for item in matched]
        sections = [_section_of(item) for item in hits]
        recalled = any(
            expected in section for expected in probe.expected_sections for section in sections
        )
        pure_scope = all(item.paper_id == probe.paper_id for item in hits)
        print(f"\n[{probe.probe_id}] {probe.question}")
        print(
            f"recall_success={recalled} paper_filter_ok={pure_scope} "
            f"expected={'/'.join(probe.expected_sections)}"
        )
        for rank, (item, section) in enumerate(zip(hits, sections), start=1):
            print(f"  {rank}. {item.chunk_id} | {section} | score={item.score:.4f}")
        print(f"  allowed_atoms={list(probe.allowed_grounded_atoms)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
