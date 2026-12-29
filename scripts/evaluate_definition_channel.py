"""开发集和一次性留出集检索评测。只对同一问题的相同候选复用本地 BGE 分数。"""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import mean

from _bootstrap import ROOT
from src.chunking.store import active_version, load_artifacts
from src.config.settings import load_config
from src.embedding.vector_store import embedding_manifest_identity
from src.evaluation.kg_metrics import ndcg_at_k, recall_at_k
from src.generation.llm_client import MockLLM
from src.pipeline.qa_pipeline import _load_definitions, build_runtime
from src.retrieval.definition_intent import classify_definition_intent
from src.retrieval.definition_quota import apply_definition_slots
from src.retrieval.graph_quota import restore_ranked_from_snapshot


class PairedScores:
    def __init__(self, reranker):
        self.reranker = reranker
        self.last = None

    def score(self, query, texts):
        key = query, tuple(texts)
        if self.last != key:
            self.values = self.reranker.score(query, texts)
            self.last = key
        return self.values


def probes(searcher, cfg):
    errors, false_positives = [], []
    items = json.loads((ROOT / "eval/definition_probe_v1.json").read_bytes())["items"]
    for item in items:
        query = item["question"]
        intent = classify_definition_intent(query, include_metrics=cfg.include_metrics)
        hits = searcher.search(query, item["paper_id"], intent=intent, min_score=cfg.min_score)
        actual = [h.chunk_id for h in hits[:cfg.max_slots]]
        if item["intent"] == "none" and (intent.intent != "none" or actual):
            false_positives.append(item["id"])
        disabled = item["intent"] == "metric_definition" and not cfg.include_metrics
        expected = "none" if disabled else item["intent"]
        gold = [] if disabled else item.get("gold_chunk_ids", [])
        if expected != intent.intent or not set(gold) <= set(actual):
            errors.append(item["id"])
    return dict(count=len(items), negatives=sum(i["intent"] == "none" for i in items),
                false_positives=false_positives, errors=errors)


def save_report(path, report):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def resume_checkpoint(path, signature, items):
    report = json.loads(path.read_bytes())
    rows = report["rows"]
    if (report["signature"] != signature or report["split"] != "heldout"
            or "summary" in report or len(rows) >= len(items)
            or [r["id"] for r in rows] != [i["id"] for i in items[:len(rows)]]):
        raise ValueError("已完成或评测配置、题序不一致，不能续跑")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=["dev", "heldout"], default="dev")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--dev-snapshot", type=Path, help="仅开发集可复算已冻结的全候选重排快照")
    parser.add_argument("--no-metrics", action="store_true")
    parser.add_argument("--resume", action="store_true", help="从中断的留出集记录继续，跳过已完成题目")
    args = parser.parse_args()
    if args.resume and args.split != "heldout":
        parser.error("--resume 仅用于中断的留出集评测")
    k = args.top_k
    if k < 1 or args.split == "heldout" and (args.dev_snapshot or args.no_metrics):
        parser.error("留出集禁止快照或消融，top-k 必须为正")
    settings = load_config()
    settings.neo4j.uri = "mock://offline"
    cfg = settings.retrieval.definition_channel
    cfg.enabled = True
    if args.no_metrics:
        cfg.include_metrics = False
    if not settings.retrieval.rerank.enabled or settings.embedding.provider not in {"local", "api"}:
        parser.error("必须使用真实语义向量模型（local 或 api）和真实重排")
    directory = ROOT / "storage/logs"
    directory.mkdir(parents=True, exist_ok=True)
    version = active_version()
    suffix = "" if cfg.include_metrics else "_no_metrics"
    output = directory / f"definition_{args.split}{suffix}.json"
    manifest = ROOT / cfg.definitions_dir / version / "manifest.json"
    redacted = settings.redacted()
    signature = dict(version=version, top_k=k, retrieval=redacted["retrieval"],
                     embedding=embedding_manifest_identity(settings.embedding),
                     manifest=hashlib.sha256(manifest.read_bytes()).hexdigest(),
                     code={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in [
                         *sorted((ROOT / "src/retrieval").glob("definition_*.py")),
                         ROOT / "src/pipeline/qa_pipeline.py", ROOT / "src/generation/citation_validator.py"]})
    if args.split == "heldout":
        dev = json.loads((directory / "definition_dev.json").read_bytes())
        if dev["signature"] != signature or not dev["passed"] or len(dev["rows"]) != 34:
            parser.error("需先以同一配置通过开发集")
        if output.exists() and not args.resume:
            parser.error("已有留出集记录，拒绝重复运行")
    items = [i for i in json.loads((ROOT / "eval/gold.json").read_bytes())["items"] if i["split"] == args.split]
    if len(items) != {"dev": 34, "heldout": 14}[args.split]:
        parser.error("评测集数量异常")
    report = dict(signature=signature, split=args.split, rows=[], passed=False,
                  snapshot=str(args.dev_snapshot) if args.dev_snapshot else None)
    if args.resume:
        report = resume_checkpoint(output, signature, items)
    rows = report["rows"]
    if args.dev_snapshot:
        snapshots = {r["id"]: r["ranked"] for r in map(json.loads, args.dev_snapshot.read_bytes().splitlines())}
        if set(snapshots) != {q["id"] for q in items}:
            parser.error("开发集快照与题目不一致")
        searcher = _load_definitions(settings, {c.chunk_id: c for c in load_artifacts()[0]})
    else:
        pipe = build_runtime(settings, llm=MockLLM())
        pipe.reranker = PairedScores(pipe.reranker)
        searcher = pipe.definition_searcher
    if args.split == "dev":
        report["probes"] = probes(searcher, cfg)
    elif not args.resume:
        with output.open("x", encoding="utf8") as stream:
            json.dump(report, stream, ensure_ascii=False)
    for item in items[len(rows):]:
        qid, query, pid = item["id"], item["question"], item["paper_id"]
        if args.dev_snapshot:
            snapshot = snapshots[qid]
            before = restore_ranked_from_snapshot(snapshot)
            intent = classify_definition_intent(query, include_metrics=cfg.include_metrics)
            hits = searcher.search(query, pid, intent=intent, min_score=cfg.min_score)
            after, decision = apply_definition_slots(before, hits, top_k=k, max_slots=cfg.max_slots, intent=intent)
        else:
            before = pipe.retrieve(query, "hybrid", k, pid, definition_channel=False, record_stages=True)
            snapshot = pipe.last_retrieval_stages["full_ranked_snapshot"]
            after = pipe.retrieve(query, "hybrid", k, pid, definition_channel=True)
            decision = pipe.last_definition_decision
        gold = item["gold_chunk_ids"]
        row = dict(id=qid, decision=decision.model_dump(mode="json"))
        if qid == "s24:Q1":
            row["baseline_dpr"] = next((r for r in snapshot if r["chunk_id"] == "P002:c0028"), None)
        for key, ranked in (("off", before), ("on", after)):
            row[key] = dict(ids=[r.chunk_id for r in ranked[:k]], recall=recall_at_k(ranked, gold, k),
                            ndcg=ndcg_at_k(ranked, gold, k))
        rows.append(row)
        print(qid, row["off"]["recall"], row["on"]["recall"], flush=True)
        save_report(output, report)
    summary = {key: {m: mean(r[key][m] for r in rows) for m in ("recall", "ndcg")} for key in ("off", "on")}
    passed = all(summary["on"][m] >= summary["off"][m] for m in ("recall", "ndcg"))
    if args.split == "dev":
        passed &= not report["probes"]["false_positives"] and all(
            r["on"] == r["off"] for r in rows if r["decision"]["intent"] == "none")
        if cfg.include_metrics:
            passed &= not report["probes"]["errors"]
        passed &= any(r["id"] == "s24:Q1" and "P002:c0028" in r["on"]["ids"] for r in rows)
    report.update(summary=summary, passed=passed)
    save_report(output, report)
    if not args.dev_snapshot:
        pipe.close()
    print(summary, report.get("probes"), "passed", passed)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())