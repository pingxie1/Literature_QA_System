"""S32 只读审计：CITES 证据规则、P001–P003 关系状态与 73/479 台账核对。"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from src.knowledge_graph.phase_c_audit import run_phase_c_audit, write_phase_c_outputs
from src.knowledge_graph.shadow_cites_audit import run_audit, write_audit_outputs


def _resolve(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def _display_path(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shadow-dir", default="data/graph/v2/_shadow")
    parser.add_argument("--papers", default="P001,P002,P003", help="逐条关系盘点论文列表")
    parser.add_argument("--logs-dir", default="storage/logs")
    parser.add_argument(
        "--phase-c",
        action="store_true",
        help="额外输出阶段 C 只读审计：208 条分类、10 条红旗、重复归因与全量人工复核包",
    )
    args = parser.parse_args()

    shadow_dir = _resolve(args.shadow_dir)
    logs_dir = _resolve(args.logs_dir)
    papers = [item.strip().upper() for item in args.papers.split(",") if item.strip()]
    payload = run_audit(shadow_dir, papers)
    payload["generated_at"] = datetime.now(timezone.utc).astimezone().isoformat(
        timespec="seconds"
    )
    paths = write_audit_outputs(payload, logs_dir)
    summary = payload["relation_status_summary"]["status_counts"]
    evidence = payload["cites_evidence_audit"]
    recon = payload["review_reconciliation"]
    print(
        "AUDIT_COMPLETE_PENDING_HUMAN_DECISION "
        f"papers={payload['scope']['review_papers']} "
        f"relations={summary['total_relations']} "
        f"mock_pass={summary['mock_import_pass']} "
        f"needs_human={summary['needs_human_review']} "
        f"unreviewed={summary['unreviewed']} "
        f"human_confirmed={summary['human_confirmed']} "
        f"candidate_relations={recon['candidates']['total']} "
        f"review_items={recon['review_items']['total']} "
        f"overlap={recon['matching']['overlap_count']} "
        f"s31_matches_report={evidence['s31_verification']['matches_s31_report']} "
        f"blind_spot_relations={evidence['machine_screen']['blind_spot_total_relations']}"
    )
    for name, path in paths.items():
        print(f"{name}={_display_path(path)}")

    if args.phase_c:
        phase_payload = run_phase_c_audit(
            shadow_dir, tuple(papers), audit_payload=payload
        )
        phase_payload["generated_at"] = datetime.now(timezone.utc).astimezone().isoformat(
            timespec="seconds"
        )
        phase_paths = write_phase_c_outputs(phase_payload, logs_dir)
        classification = phase_payload["citation_classification"]
        register = phase_payload["name_red_flag_register"]
        duplicates = phase_payload["duplicate_analysis"]
        package = phase_payload["review_package"]["summary"]
        print(
            "PHASE_C_AUDIT_COMPLETE_PENDING_HUMAN_DECISION "
            f"classifications={classification['total']} "
            f"categories={classification['category_counts']} "
            f"red_flags={register['total_relations']} "
            f"flag_counts={register['flag_counts']} "
            "duplicate_target_groups="
            f"{duplicates['target_name_duplicate_groups']['total_groups']} "
            "cross_paper_identical_reference_groups="
            f"{duplicates['cross_paper_identical_reference_groups']['total_groups']} "
            f"review_package={package}"
        )
        for name, path in phase_paths.items():
            print(f"{name}={_display_path(path)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
