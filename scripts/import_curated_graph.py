"""Import a curated graph into Neo4j with dataset isolation."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from _bootstrap import ROOT  # noqa: F401
from src.config.settings import load_config
from src.knowledge_graph.curated_import import (
    DEFAULT_DATASET_ID,
    DEFAULT_INPUT_DIR,
    CuratedImportError,
    curated_version_number,
    is_projected_dataset,
    load_curated_bundle,
    summarize_bundle,
)
from src.knowledge_graph.curated_neo4j import (
    detect_conflicts,
    import_bundle,
    verify_against_bundle,
)
from src.knowledge_graph.neo4j_client import Neo4jClient


def _resolve_input_dir(value: str | None) -> Path:
    path = Path(value) if value else (ROOT / DEFAULT_INPUT_DIR)
    if not path.is_absolute():
        path = ROOT / path
    return path


def _safe_client_from_settings(dataset_id: str) -> Neo4jClient:
    settings = load_config()
    neo = settings.neo4j
    if not neo.uri or str(neo.uri).startswith("mock:"):
        raise CuratedImportError("NEO4J_URI 未配置或为 mock，拒绝真实导入。")
    if not neo.user or not neo.password:
        raise CuratedImportError("Neo4j 用户名或密码未配置。")
    return Neo4jClient(
        uri=neo.uri,
        user=neo.user,
        password=neo.password,
        database=neo.database or "neo4j",
        dataset_id=dataset_id,
    )


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", metavar="vN", default="v1")
    parser.add_argument("--input-dir")
    parser.add_argument("--dataset-id")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--allow-unfrozen-hashes", action="store_true")
    parser.add_argument("--mock-uri", default=None)
    args = parser.parse_args(argv)

    version = curated_version_number(f"curated_{args.version}")
    if version is None or args.version != f"v{version}":
        parser.error("--version 需要 v 加正整数，隔离后缀请用 --dataset-id 指定")
    args.input_dir = args.input_dir or str(DEFAULT_INPUT_DIR.with_name(args.version))
    args.dataset_id = args.dataset_id or (f"curated_{args.version}" if args.version != "v1" else DEFAULT_DATASET_ID)
    modes = [args.dry_run, args.validate_only, args.verify_only, args.execute]
    if sum(1 for m in modes if m) > 1:
        print("只能选择一种模式：--dry-run / --validate-only / --verify-only / --execute")
        return 2
    if not any(modes):
        args.validate_only = True

    input_dir = _resolve_input_dir(args.input_dir)
    try:
        bundle = load_curated_bundle(
            input_dir,
            dataset_id=args.dataset_id,
            require_frozen_hashes=not args.allow_unfrozen_hashes,
        )
    except CuratedImportError as exc:
        _print_json({"ok": False, "error": str(exc)})
        return 2

    summary = summarize_bundle(bundle)
    if args.validate_only:
        _print_json({"ok": True, "mode": "validate-only", "summary": summary})
        return 0

    try:
        if args.mock_uri:
            client = Neo4jClient(uri=args.mock_uri, dataset_id=args.dataset_id)
        else:
            client = _safe_client_from_settings(args.dataset_id)
        client.connect()
    except Exception as exc:  # noqa: BLE001
        _print_json({"ok": False, "error": f"connect_failed: {type(exc).__name__}"})
        return 3

    try:
        before = {
            "entity_count": client.entity_count(),
            "relation_count": client.relation_count(),
            "is_mock": client.is_mock,
        }
        if args.verify_only:
            report = verify_against_bundle(client, bundle)
            _print_json({"ok": report["ok"], "mode": "verify-only", "before": before, "verify": report, "summary": summary})
            return 0 if report["ok"] else 4

        conflicts = detect_conflicts(client, bundle)
        if conflicts:
            _print_json({"ok": False, "mode": "conflict", "conflicts": conflicts, "before": before})
            return 5

        if args.dry_run:
            counts = {"entities": len(bundle.entities), "relations": len(bundle.relations)}
            if is_projected_dataset(bundle.dataset_id) and not client.is_mock:
                from src.knowledge_graph.curated_v2 import write_projection
                counts = write_projection(client, bundle, explain=True)
            _print_json({
                "ok": True,
                "mode": "dry-run",
                "would_write": counts,
                "before": before,
                "summary": summary,
                "resolutions_not_imported": len(bundle.resolutions),
            })
            return 0

        written = import_bundle(client, bundle)
        verify = verify_against_bundle(client, bundle)
        after = {
            "entity_count": client.entity_count(),
            "relation_count": client.relation_count(),
        }
        payload = {
            "ok": verify["ok"],
            "mode": "execute",
            "written": written,
            "before": before,
            "after": after,
            "verify": verify,
            "summary": summary,
            "resolutions_not_imported": len(bundle.resolutions),
        }
        _print_json(payload)
        return 0 if verify["ok"] else 4
    finally:
        client.close()


if __name__ == "__main__":
    sys.exit(main())
