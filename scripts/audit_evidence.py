"""审计 extraction 里的 evidence 是否可作图谱证据（FIX-3）。

用法::

    E:/anaconda/python.exe scripts/audit_evidence.py

输出四项数字：证据总数、被拒数（按原因分）、未知字段放行数（需人工确认）、
真实正文定位率（可用 ``data/raw/*_clean.md`` 反查的占比）。

退出码：书目字段中有证据被放行 → 1（说明白名单被改坏）；否则 0。
"""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config.settings import load_config  # noqa: E402
from src.paths import EXTRACTION_DIR, RAW_DIR  # noqa: E402
from src.schemas.evidence import (  # noqa: E402
    REJECT_DENIED_FIELD,
    canonical_field,
    field_is_whitelisted,
    reject_reason,
)
from src.text_utils import normalize_for_match  # noqa: E402


def walk_evidence(node: dict, path: str = "", out: list | None = None) -> list:
    """收集 ``{"evidence": {...}}`` 及其字段路径。"""

    out = [] if out is None else out
    if isinstance(node, dict):
        if isinstance(node.get("evidence"), dict):
            out.append((path, node["evidence"]))
        for key, value in node.items():
            if key != "evidence":
                walk_evidence(value, f"{path}.{key}" if path else key, out)
    elif isinstance(node, list):
        for item in node:
            walk_evidence(item, path, out)
    return out


def main() -> int:
    policy = load_config().evidence_policy()
    files = sorted(EXTRACTION_DIR.glob("P0*.json"))
    if not files:
        print(f"找不到抽取产物: {EXTRACTION_DIR}")
        return 2

    total = 0
    reasons: collections.Counter[str] = collections.Counter()
    unknown_fields: collections.Counter[str] = collections.Counter()
    denied_fields: collections.Counter[str] = collections.Counter()
    denied_leaks: list[tuple[str, str]] = []
    located = 0
    checked_for_location = 0
    denied = {canonical_field(item) for item in policy.denylist_fields}

    for file in files:
        paper_id = file.name[:4]
        payload = json.loads(file.read_text(encoding="utf-8"))
        raw_file = RAW_DIR / f"{paper_id}_clean.md"
        raw = normalize_for_match(raw_file.read_text(encoding="utf-8")) if raw_file.is_file() else None

        for field, evidence in walk_evidence(payload.get("paper", {})):
            total += 1
            quote = evidence.get("quote") or ""
            reason = reject_reason(quote, field, policy)
            if reason:
                reasons[reason] += 1
                if reason == REJECT_DENIED_FIELD:
                    denied_fields[f"paper.{canonical_field(field)}"] += 1
                continue
            # 走到这里说明放行；书目字段放行才是真泄漏。
            if canonical_field(field) in denied:
                denied_leaks.append((paper_id, field))
                continue
            if not field_is_whitelisted(field, policy):
                unknown_fields[f"paper.{field}"] += 1
            if raw is not None:
                checked_for_location += 1
                if normalize_for_match(quote) in raw:
                    located += 1

    rejected = sum(reasons.values())
    print(f"证据总数        {total}")
    print(f"可引用          {total - rejected}")
    print(f"被拒            {rejected}")
    for reason, count in reasons.most_common():
        print(f"  - {reason:<22}{count}")
    if denied_fields:
        print("  · 书目字段明细")
        for field, count in denied_fields.most_common():
            print(f"      {field:<28}{count}")
    print(f"未知字段放行    {sum(unknown_fields.values())}")
    for field, count in unknown_fields.most_common():
        print(f"  - {field:<32}{count}")
    if checked_for_location:
        print(
            f"正文可定位      {located}/{checked_for_location} "
            f"({100 * located / checked_for_location:.1f}%)"
        )

    if denied_leaks:
        print(f"\n[FAIL] 书目字段有证据被放行: {denied_leaks[:5]}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
