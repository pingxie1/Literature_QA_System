"""报告语料、模型、索引和知识图谱的运行就绪状态，不修改任何文件。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from freeze_model_manifest import verify_manifest
from src.chunking.store import active_version, load_artifacts
from src.config.settings import load_config
from src.corpus.loader import load_corpus
from src.embedding.vector_store import index_exists
from src.exceptions import CorpusNotReadyError, DependencyError
from src.paths import PAPERS_META_DIR, vector_index_path


def _path_status(path_value: str | None) -> dict[str, object]:
    if not path_value:
        return {"configured": False, "exists": False}
    path = Path(path_value)
    if not path.is_absolute():
        path = ROOT / path
    return {
        "configured": True,
        "exists": path.exists(),
        "path": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
    }


def build_report() -> dict[str, object]:
    config = load_config()
    manifest = verify_manifest()
    report: dict[str, object] = {
        "project_root": str(ROOT),
        "models": {
            "embedding": {
                "provider": config.embedding.provider,
                "model": config.embedding.model_name,
                "api_key_configured": bool(config.embedding.api_key),
                "base_url_configured": bool(config.embedding.base_url),
                "cache_enabled": config.embedding.cache_enabled,
                "fallback_to_local": config.embedding.fallback_to_local,
                **_path_status(config.embedding.model_path),
            },
            "reranker": {
                "enabled": config.retrieval.rerank.enabled,
                "provider": config.retrieval.rerank.provider,
                "model": config.retrieval.rerank.model_name or "BAAI/bge-reranker-v2-m3",
                "api_key_configured": bool(config.retrieval.rerank.api_key),
                "base_url_configured": bool(config.retrieval.rerank.base_url),
                "cache_enabled": config.retrieval.rerank.cache_enabled,
                **_path_status(config.retrieval.rerank.model_path),
            },
            "llm": {
                "model": config.llm.model_name,
                "api_key_configured": bool(config.llm.api_key),
            },
            "manifest": {
                "status": manifest["status"],
                "ok": manifest["ok"],
                "mode": manifest["mode"],
                "file_count": manifest["actual_files"],
                "manifest_sha256": manifest.get("manifest_sha256"),
                "revisions": manifest.get("revisions"),
                "mismatches": manifest["mismatches"][:10],
            },
        },
        "neo4j": {
            "uri_configured": bool(config.neo4j.uri),
            "credentials_configured": bool(config.neo4j.user and config.neo4j.password),
            "database": config.neo4j.database,
            "dataset_id": config.neo4j.dataset_id,
            "curated_dir": _path_status(config.neo4j.curated_dir),
            "connection_tested": False,
        },
        "definition_channel": {
            "enabled": config.retrieval.definition_channel.enabled,
            "use_kg_defined_as": config.retrieval.definition_channel.use_kg_defined_as,
            "definitions_dir": config.retrieval.definition_channel.definitions_dir,
        },
    }

    try:
        papers = load_corpus(PAPERS_META_DIR)
        report["corpus"] = {
            "status": "READY",
            "paper_count": len(papers),
            "paper_ids": [paper.paper_id for paper in papers],
        }
    except (CorpusNotReadyError, OSError, ValueError) as exc:
        report["corpus"] = {"status": "NOT_READY", "reason": str(exc)}

    try:
        version = active_version()
        chunks, parents, manifest = load_artifacts(version)
        report["chunks"] = {
            "status": "READY",
            "version": version,
            "chunk_count": len(chunks),
            "parent_count": len(parents),
            "manifest_present": bool(manifest),
        }
        def_dir = Path(config.retrieval.definition_channel.definitions_dir)
        if not def_dir.is_absolute():
            def_dir = ROOT / def_dir
        def_version_dir = def_dir / version
        def_ready = (def_version_dir / "term_definitions.jsonl").is_file() and (
            def_version_dir / "manifest.json"
        ).is_file()
        report["definition_channel"]["active_version"] = version
        report["definition_channel"]["index_status"] = "READY" if def_ready else "NOT_READY"
        report["definition_channel"]["index_dir"] = (
            str(def_version_dir.relative_to(ROOT))
            if def_version_dir.is_relative_to(ROOT)
            else str(def_version_dir)
        )
    except (CorpusNotReadyError, OSError, ValueError, DependencyError) as exc:
        report["chunks"] = {"status": "NOT_READY", "reason": str(exc)}
        report["definition_channel"]["index_status"] = "NOT_READY"

    index_path = vector_index_path(embedding=config.embedding)
    report["vector_index"] = {
        "status": "READY" if index_path and index_exists(index_path) else "NOT_READY",
        "path": str(index_path.relative_to(ROOT)) if index_path else None,
    }

    graph_files = sorted((ROOT / "data" / "graph").glob("**/*_graph.json"))
    shadow_files = sorted((ROOT / "data" / "graph").glob("**/_shadow/*_auto.json"))
    report["graph_artifacts"] = {
        "manual_or_merged_count": len(graph_files),
        "shadow_count": len(shadow_files),
        "note": "Artifact presence does not prove relation validity; run scripts/validate_graph.py.",
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="检查运行时数据与组件是否就绪")
    parser.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    args = parser.parse_args()
    report = build_report()
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"语料: {report.get('corpus', {}).get('status')}")
        print(f"切块: {report.get('chunks', {}).get('status')}")
        print(f"向量索引: {report['vector_index']['status']}")
        models = report["models"]
        emb_info = models["embedding"]
        if emb_info.get("provider") == "api":
            print(
                f"Embedding: provider=api model={emb_info['model']} "
                f"api_key_configured={emb_info['api_key_configured']} "
                f"cache={emb_info['cache_enabled']} "
                f"fallback_to_local={emb_info['fallback_to_local']}"
            )
        else:
            print(f"Embedding: {emb_info['provider']} / {emb_info['model']} (weights={emb_info['exists']})")
        rerank_info = models["reranker"]
        if rerank_info.get("provider") == "api":
            print(
                f"Reranker: enabled={rerank_info['enabled']} provider=api "
                f"model={rerank_info['model']} api_key_configured={rerank_info['api_key_configured']} "
                f"cache={rerank_info['cache_enabled']}"
            )
        else:
            print(
                f"Reranker: enabled={rerank_info['enabled']} provider=local "
                f"weights={rerank_info['exists']} cache={rerank_info['cache_enabled']}"
            )
        print(f"LLM: {models['llm']['model']} (API key configured={models['llm']['api_key_configured']})")
        manifest_info = models.get("manifest") or {}
        print(
            f"模型权重清单: {manifest_info.get('status')} mode={manifest_info.get('mode')} "
            f"files={manifest_info.get('file_count')}"
        )
        neo4j_info = report["neo4j"]
        curated_info = neo4j_info.get("curated_dir") or {}
        def_info = report["definition_channel"]
        print(
            f"Neo4j: configured={neo4j_info['uri_configured']} dataset={neo4j_info['dataset_id']} "
            f"curated_dir={curated_info.get('path')} (exists={curated_info.get('exists')}, connectivity not tested)"
        )
        print(
            f"定义通道: enabled={def_info['enabled']} use_kg_defined_as={def_info['use_kg_defined_as']} "
            f"index={def_info.get('index_status')} ({def_info.get('index_dir') or '-'})"
        )
        print(f"图谱文件: merged={report['graph_artifacts']['manual_or_merged_count']} shadow={report['graph_artifacts']['shadow_count']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
