"""S32 只读审计：CITES 证据规则、P001–P003 关系状态与 73/479 台账核对。"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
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
    return 0


if __name__ == "__main__":
    sys.exit(main())
