"""K1 人工复核工作表导出与裁决合并脚本测试。

只读真实 shadow/审计输入，所有导出与合并输出写入 pytest 临时目录。
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import re
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHADOW_DIR = ROOT / "data" / "graph" / "v2" / "_shadow"


def _load(name: str):
    path = ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"{name}_test", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


EXPORT_MOD = _load("export_review_worksheet")
MERGE_MOD = _load("merge_review_decisions")


def _shadow_snapshot(shadow_dir: Path = SHADOW_DIR) -> dict:
    snapshot = {}
    for path in sorted(shadow_dir.rglob("*")):
        if path.is_file():
            data = path.read_bytes()
            snapshot[path.relative_to(shadow_dir).as_posix()] = (
                hashlib.sha256(data).hexdigest(),
                hashlib.md5(data).hexdigest(),
            )
    return snapshot


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    shadow_before = _shadow_snapshot()
    output_dir = tmp_path_factory.mktemp("review_worksheets") / "review_worksheets"
    result = EXPORT_MOD.export_worksheets(output_dir=output_dir)
    shadow_after = _shadow_snapshot()
    return {
        "output_dir": output_dir,
        "result": result,
        "shadow_before": shadow_before,
        "shadow_after": shadow_after,
    }


def _batch_items(output_dir: Path, batch: dict) -> list[dict]:
    return json.loads(
        (output_dir / batch["json_file"]).read_text(encoding="utf-8")
    )["items"]


def _all_exported_items(exported) -> list[tuple[str, dict]]:
    output_dir = exported["output_dir"]
    items = []
    for batch in exported["result"]["batches"]:
        for item in _batch_items(output_dir, batch):
            items.append((batch["batch_type"], item))
    return items


def test_export_batch_counts_and_split(exported):
    batches = exported["result"]["batches"]
    assert len(batches) == 40
    by_type = Counter(batch["batch_type"] for batch in batches)
    assert by_type == {"focus": 1, "candidate": 10, "review_item": 29}

    focus_batches = [b for b in batches if b["batch_type"] == "focus"]
    assert [b["batch_id"] for b in focus_batches] == ["P002_focus"]
    assert focus_batches[0]["item_count"] == 7

    candidate_batches = [b for b in batches if b["batch_type"] == "candidate"]
    assert sum(b["item_count"] for b in candidate_batches) == 66
    assert all(b["item_count"] <= 15 for b in candidate_batches)
    assert all(
        re.match(r"^candidates_P\d{3}_part\d{2}$", b["batch_id"])
        for b in candidate_batches
    )
    p017 = [
        (b["batch_id"], b["item_count"])
        for b in candidate_batches
        if b["batch_id"].startswith("candidates_P017_")
    ]
    assert p017 == [
        ("candidates_P017_part01", 15),
        ("candidates_P017_part02", 11),
    ]

    review_item_batches = [b for b in batches if b["batch_type"] == "review_item"]
    assert sum(b["item_count"] for b in review_item_batches) == 479
    assert all(b["item_count"] <= 20 for b in review_item_batches)
    assert all(
        re.match(r"^reviewitems_P\d{3}_part\d{2}$", b["batch_id"])
        for b in review_item_batches
    )
    assert ("reviewitems_P001_part01", 1) in [
        (b["batch_id"], b["item_count"]) for b in review_item_batches
    ]
    assert ("reviewitems_P002_part01", 20) in [
        (b["batch_id"], b["item_count"]) for b in review_item_batches
    ]


def test_export_b1_excludes_focus_ids(exported):
    cites = json.loads(
        (ROOT / "storage" / "logs" / "shadow_cites_review_p001_p003.json").read_text(
            encoding="utf-8"
        )
    )
    focus_ids = {item["relation_id"] for item in cites["focus_review_items"]}
    assert focus_ids == {
        "P002_R025",
        "P002_R034",
        "P002_R042",
        "P002_R043",
        "P002_R050",
        "P002_R051",
        "P002_R071",
    }
    output_dir = exported["output_dir"]
    candidate_items = []
    for batch in exported["result"]["batches"]:
        if batch["batch_type"] == "candidate":
            candidate_items.extend(_batch_items(output_dir, batch))
    assert len(candidate_items) == 66
    relation_ids = [item["relation_id"] for item in candidate_items]
    assert len(set(relation_ids)) == 66
    assert set(relation_ids).isdisjoint(focus_ids)
    assert all(item["review_key"] == f"relation:{item['id']}" for item in candidate_items)
    assert all(item["id_field"] == "relation_id" for item in candidate_items)


def test_export_md_and_json_order_match(exported):
    output_dir = exported["output_dir"]
    for batch in exported["result"]["batches"]:
        data = json.loads(
            (output_dir / batch["json_file"]).read_text(encoding="utf-8")
        )
        assert data["schema"] == "review_worksheet_v1"
        assert data["batch_id"] == batch["batch_id"]
        assert data["batch_type"] == batch["batch_type"]
        json_keys = [item["review_key"] for item in data["items"]]
        assert len(json_keys) == batch["item_count"]
        md = (output_dir / batch["md_file"]).read_text(encoding="utf-8")
        md_keys = re.findall(r"^## \d+\. `([^`]+)`$", md, flags=re.MULTILINE)
        assert md_keys == json_keys
        assert md.count("### 证据（evidence）") == len(json_keys)
        assert md.count("### 参考文献条目（reference_entry）") == len(json_keys)


def test_export_does_not_fill_ai_or_human_fields(exported):
    items = _all_exported_items(exported)
    assert len(items) == 552
    for batch_type, item in items:
        for field in EXPORT_MOD.NULL_DECISION_FIELDS:
            assert item[field] is None, (batch_type, item["review_key"], field)
        if batch_type in ("focus", "candidate"):
            assert item["relation_type"] == "CITES"
            assert item["join_status"] == "ok"
            assert item["reference_entry"]
            assert item["reference_entry_truncated"] is False
            assert isinstance(item["evidence_truncated"], bool)
            assert item["source_entity"] is not None
            assert item["target_entity"] is not None
        else:
            assert item["id_field"] == "item_id"
            assert item["item_id"] == item["id"]
            assert item["issue_type"]
            assert item["description"]
            assert "metadata" in item
            assert "evidence" in item


def test_b2_join_status_and_raw_fields(exported):
    output_dir = exported["output_dir"]
    review_items = []
    for batch in exported["result"]["batches"]:
        if batch["batch_type"] == "review_item":
            review_items.extend(_batch_items(output_dir, batch))
    assert len(review_items) == 479
    assert all(item["join_status"] == "ok" for item in review_items)
    assert all(item["evidence_available"] is False for item in review_items)
    assert all(item["related_entity_ids"] is not None for item in review_items)
    # shadow 原值：related_relation_ids 字段存在但为空 -> []，字段缺失 -> null
    assert sum(1 for item in review_items if item["related_relation_ids"] == []) == 252
    assert sum(1 for item in review_items if item["related_relation_ids"] is None) == 227
    # shadow 原值：evidence 字段存在但为空 -> []，字段缺失 -> null
    assert sum(1 for item in review_items if item["evidence"] == []) == 227
    assert sum(1 for item in review_items if item["evidence"] is None) == 252
    assert all(item["reference_entry"] is None for item in review_items)
    assert all(item["review_key"] == f"review_item:{item['item_id']}" for item in review_items)


def test_export_shadow_unchanged_and_manifest(exported):
    assert exported["shadow_before"] == exported["shadow_after"]
    manifest = json.loads(
        (exported["output_dir"] / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["schema"] == "review_worksheet_manifest_v1"
    assert manifest["generated_at"]
    assert len(manifest["batches"]) == 40
    assert sum(batch["item_count"] for batch in manifest["batches"]) == 552

    shadow_entries = manifest["shadow_files"]
    actual = exported["shadow_before"]
    assert len(shadow_entries) == len(actual)
    entries_by_rel = {}
    for entry in shadow_entries:
        rel = Path(entry["path"]).as_posix()
        prefix = "data/graph/v2/_shadow/"
        assert rel.startswith(prefix)
        entries_by_rel[rel[len(prefix) :]] = entry
    assert set(entries_by_rel) == set(actual)
    for rel, (sha256, md5) in actual.items():
        entry = entries_by_rel[rel]
        assert entry["sha256_before"] == sha256
        assert entry["sha256_after"] == sha256
        assert entry["md5_before"] == md5
        assert entry["md5_after"] == md5
        assert entry["unchanged"] is True
        if rel in {"P001_auto.json", "P002_auto.json", "P003_auto.json"}:
            assert entry["baseline_status"] == "match"
            assert entry["baseline_md5"] == md5
            assert entry["baseline_match"] is True
        else:
            assert entry["baseline_status"] == "not_in_baseline"
            assert entry["baseline_md5"] is None
            assert entry["baseline_match"] is None
    verification = manifest["shadow_verification"]
    assert verification["baseline_checked"] == 3
    assert verification["baseline_matched"] == 3
    assert verification["baseline_mismatches"] == []
    assert len(verification["baseline_not_in_baseline"]) == 17
    assert verification["all_shadow_unchanged"] is True
    assert verification["all_ok"] is True

    input_roles = {entry["role"]: entry for entry in manifest["inputs"]}
    assert set(input_roles) == {"cites", "checklist", "reconciliation", "md5_baseline"}
    for entry in manifest["inputs"]:
        file_path = Path(entry["path"])
        if not file_path.is_absolute():
            file_path = ROOT / file_path
        assert entry["sha256"] == hashlib.sha256(file_path.read_bytes()).hexdigest()


def test_export_refuses_to_overwrite_existing_output(tmp_path):
    output_dir = tmp_path / "review_worksheets"
    output_dir.mkdir()
    (output_dir / "existing.json").write_text("{}", encoding="utf-8")
    with pytest.raises(FileExistsError):
        EXPORT_MOD.export_worksheets(output_dir=output_dir)


def test_reference_entry_truncation_preserves_key_fields():
    long_ref = (
        "[12] Some Paper Title. In Proceedings of Test Conference. "
        "doi: 10.1234/abc.def arXiv:1704.05179 " + "x" * 5000
    )
    text, truncated = EXPORT_MOD._truncate_reference_entry(long_ref, "P002:B0105")
    assert truncated is True
    assert "[12]" in text
    assert "Some Paper Title" in text
    assert "10.1234/abc.def" in text
    assert "block_id: P002:B0105" in text
    short_text, short_truncated = EXPORT_MOD._truncate_reference_entry(
        "[1] Short Title.", "P002:B0001"
    )
    assert short_truncated is False
    assert short_text == "[1] Short Title."


def test_b2_related_relation_ids_empty_vs_missing_join_status():
    shadow_present = {
        "item_id": "P999_REV001",
        "issue_type": "schema_issue",
        "description": "desc",
        "evidence": [],
        "related_entity_ids": ["P999_PAPER"],
        "related_relation_ids": [],
        "metadata": {"k": "v"},
    }
    shadow_missing = {
        "item_id": "P999_REV002",
        "issue_type": "citation_matching",
        "description": "desc",
        "evidence": [],
        "related_entity_ids": ["P999_PAPER"],
        "metadata": {"k": "v"},
    }
    rec_present = {
        "paper_id": "P999",
        "item_id": "P999_REV001",
        "related_relation_ids": ["P999_R001"],
    }
    rec_missing = {
        "paper_id": "P999",
        "item_id": "P999_REV002",
        "related_relation_ids": ["P999_R002"],
    }
    item_present = EXPORT_MOD._build_review_item(
        shadow_present,
        rec_present,
        paper_id="P999",
        shadow_index_entry=None,
        paper_index=0,
    )
    item_missing = EXPORT_MOD._build_review_item(
        shadow_missing,
        rec_missing,
        paper_id="P999",
        shadow_index_entry=None,
        paper_index=1,
    )
    assert item_present["related_relation_ids"] == []
    assert item_present["evidence"] == []
    assert item_present["evidence_available"] is False
    assert item_present["join_status"] == "ok"
    assert item_missing["related_relation_ids"] is None
    assert item_missing["evidence"] == []
    assert item_missing["evidence_available"] is False
    assert item_missing["join_status"] == "ok"


# ---------------------------------------------------------------------------
# merge_review_decisions
# ---------------------------------------------------------------------------


def _make_item(review_key: str, *, batch_type: str, paper_id: str = "P002", **overrides) -> dict:
    prefix, _, ident = review_key.partition(":")
    item = {
        "review_key": review_key,
        "id": ident,
        "id_field": "item_id" if batch_type == "review_item" else "relation_id",
        "paper_id": paper_id,
        "batch_type": batch_type,
        "relation_type": None if batch_type == "review_item" else "CITES",
        "source_entity": None,
        "target_entity": None,
        "evidence": None,
        "evidence_truncated": False,
        "block_id": None,
        "section": None,
        "reference_entry": None,
        "reference_entry_truncated": False,
        "machine_screen_status": None,
        "join_status": "ok",
        "raw_ref": {"source_file": "test", "source_path": "test"},
        "suggestion": None,
        "suggestion_reason": None,
        "suggestion_confidence": None,
        "target_should_be": None,
        "proposed_fix": None,
        "resolved_target": None,
        "final_action": None,
        "human_decision": None,
        "human_note": None,
        "reviewer": None,
        "reviewed_at": None,
    }
    item.update(overrides)
    return item


def _run_merge(
    tmp_path: Path,
    batches: list[tuple[str, str, list[dict]]],
    suggestions: list[dict] | None = None,
    *,
    suggestions_dir_exists: bool = True,
) -> dict:
    worksheets_dir = tmp_path / "review_worksheets"
    worksheets_dir.mkdir(parents=True, exist_ok=True)
    manifest_batches = []
    for batch_id, batch_type, items in batches:
        json_file = f"{batch_id}.json"
        payload = {
            "schema": "review_worksheet_v1",
            "batch_id": batch_id,
            "batch_type": batch_type,
            "items": items,
        }
        (worksheets_dir / json_file).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (worksheets_dir / f"{batch_id}.md").write_text("", encoding="utf-8")
        manifest_batches.append(
            {
                "batch_id": batch_id,
                "batch_type": batch_type,
                "item_count": len(items),
                "json_file": json_file,
                "md_file": f"{batch_id}.md",
            }
        )
    manifest = {
        "schema": "review_worksheet_manifest_v1",
        "generated_at": "2026-12-18T00:00:00+00:00",
        "inputs": [],
        "shadow_files": [],
        "shadow_verification": {},
        "batches": manifest_batches,
    }
    (worksheets_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    suggestions_dir = tmp_path / "review_suggestions"
    if suggestions_dir_exists:
        suggestions_dir.mkdir(parents=True, exist_ok=True)
        if suggestions:
            lines = "\n".join(
                json.dumps(record, ensure_ascii=False) for record in suggestions
            )
            (suggestions_dir / "batch.suggestions.jsonl").write_text(
                lines + "\n", encoding="utf-8"
            )
    output_json = tmp_path / "out" / "review_decisions_v1.json"
    output_md = tmp_path / "out" / "review_decisions_v1.md"
    result = MERGE_MOD.merge_decisions(
        worksheets_dir=worksheets_dir,
        suggestions_dir=suggestions_dir,
        manifest_path=worksheets_dir / "manifest.json",
        output_json=output_json,
        output_md=output_md,
    )
    result["payload"] = json.loads(output_json.read_text(encoding="utf-8"))
    result["output_json"] = output_json
    result["output_md"] = output_md
    return result


def test_merge_suggestion_without_human_decision_is_pending_not_missing(tmp_path):
    items = [_make_item("relation:P002_R025", batch_type="focus")]
    suggestions = [
        {
            "relation_id": "P002_R025",
            "suggestion": "CONFIRM",
            "reason": "[10] 对应 SearchQA 条目",
            "target_should_be": "SearchQA: A New Q&A Dataset ...",
            "confidence": "high",
        }
    ]
    result = _run_merge(tmp_path, [("P002_focus", "focus", items)], suggestions)
    payload = result["payload"]
    item = payload["items"][0]
    assert item["suggestion"] == "CONFIRM"
    assert item["suggestion_reason"] == "[10] 对应 SearchQA 条目"
    assert item["suggestion_confidence"] == "high"
    assert item["target_should_be"] == "SearchQA: A New Q&A Dataset ..."
    assert item["human_decision"] is None
    assert payload["stats"]["by_batch_type"]["focus"] == {
        "total": 1,
        "CONFIRMED": 0,
        "REJECTED": 0,
        "HOLD": 0,
        "pending": 1,
    }
    assert payload["stats"]["suggestion_coverage"]["by_batch_type"]["focus"] == {
        "with_suggestion": 1,
        "missing_suggestion": 0,
    }
    assert payload["missing_suggestion_review_keys"]["focus"] == []
    assert payload["stats"]["suggestion_coverage"]["totals"]["missing_suggestion"] == 0
    md = result["output_md"].read_text(encoding="utf-8")
    assert "CONFIRM" in md
    assert "missing_suggestion" in md


@pytest.mark.parametrize("suggestions_dir_exists", [False, True])
def test_merge_without_suggestion_files_pending_and_missing(
    tmp_path, suggestions_dir_exists
):
    focus_item = _make_item("relation:P002_R025", batch_type="focus")
    review_item = _make_item("review_item:P002_REV001", batch_type="review_item")
    result = _run_merge(
        tmp_path,
        [
            ("P002_focus", "focus", [focus_item]),
            ("reviewitems_P002_part01", "review_item", [review_item]),
        ],
        suggestions=None,
        suggestions_dir_exists=suggestions_dir_exists,
    )
    payload = result["payload"]
    assert all(item["suggestion"] is None for item in payload["items"])
    assert all(item["human_decision"] is None for item in payload["items"])
    assert payload["stats"]["by_batch_type"]["focus"]["pending"] == 1
    assert payload["stats"]["by_batch_type"]["review_item"]["pending"] == 1
    assert payload["stats"]["totals"] == {
        "total": 2,
        "CONFIRMED": 0,
        "REJECTED": 0,
        "HOLD": 0,
        "pending": 2,
    }
    assert payload["stats"]["suggestion_coverage"]["totals"] == {
        "with_suggestion": 0,
        "missing_suggestion": 2,
    }
    assert payload["missing_suggestion_review_keys"] == {
        "focus": ["relation:P002_R025"],
        "candidate": [],
        "review_item": ["review_item:P002_REV001"],
    }
    md = result["output_md"].read_text(encoding="utf-8")
    assert "relation:P002_R025" in md
    assert "review_item:P002_REV001" in md
    assert "缺失 suggestion 的条目" in md


def test_merge_suggestion_and_human_decision_kept_separately(tmp_path):
    item = _make_item(
        "relation:P002_R025",
        batch_type="focus",
        human_decision="CONFIRMED",
        human_note="人工核对 [10] 条目",
        reviewer="tester",
        reviewed_at="2026-12-18T10:00:00+08:00",
    )
    suggestion = {
        "review_key": "relation:P002_R025",
        "suggestion": "CONFIRM",
        "reason": "证据支持",
        "target_should_be": "SearchQA",
    }
    result = _run_merge(
        tmp_path, [("P002_focus", "focus", [item])], [suggestion]
    )
    merged = result["payload"]["items"][0]
    assert merged["suggestion"] == "CONFIRM"
    assert merged["target_should_be"] == "SearchQA"
    assert merged["human_decision"] == "CONFIRMED"
    assert merged["human_note"] == "人工核对 [10] 条目"
    assert merged["reviewer"] == "tester"
    assert merged["reviewed_at"] == "2026-12-18T10:00:00+08:00"
    stats = result["payload"]["stats"]["by_batch_type"]["focus"]
    assert stats["CONFIRMED"] == 1
    assert stats["pending"] == 0
    assert result["payload"]["stats"]["suggestion_coverage"]["by_batch_type"]["focus"] == {
        "with_suggestion": 1,
        "missing_suggestion": 0,
    }


@pytest.mark.parametrize(
    "overrides",
    [
        {
            "human_decision": "CONFIRMED",
            "reviewer": None,
            "reviewed_at": "2026-12-18T10:00:00+08:00",
        },
        {
            "human_decision": "CONFIRMED",
            "reviewer": "tester",
            "reviewed_at": None,
        },
        {
            "human_decision": "CONFIRMED",
            "reviewer": "tester",
            "reviewed_at": "   ",
        },
        {
            "human_decision": "CONFIRMED",
            "reviewer": "   ",
            "reviewed_at": "2026-12-18T10:00:00+08:00",
        },
        {
            "human_decision": "CONFIRMED",
            "reviewer": None,
            "reviewed_at": None,
        },
        {
            "human_decision": "CONFIRMED",
            "reviewer": "tester",
            "reviewed_at": "not-a-timestamp",
        },
    ],
)
def test_merge_human_decision_requires_reviewer_and_parseable_time(
    tmp_path, overrides
):
    items = [_make_item("relation:P002_R025", batch_type="focus", **overrides)]
    with pytest.raises(MERGE_MOD.ReviewValidationError):
        _run_merge(tmp_path, [("P002_focus", "focus", items)])


@pytest.mark.parametrize("field", ["human_decision", "reviewer", "reviewed_at"])
def test_merge_suggestion_jsonl_forbidden_human_fields(tmp_path, field):
    items = [_make_item("relation:P002_R025", batch_type="focus")]
    record = {"relation_id": "P002_R025", "suggestion": "CONFIRM", "reason": "x"}
    record[field] = "AI-value"
    with pytest.raises(MERGE_MOD.ReviewValidationError, match=field):
        _run_merge(tmp_path, [("P002_focus", "focus", items)], [record])


@pytest.mark.parametrize(
    "field,value",
    [
        ("suggestion", "CONFIRM"),
        ("suggestion_reason", "AI reason"),
        ("suggestion_confidence", "high"),
        ("target_should_be", "Some title"),
        ("proposed_fix", "fix it"),
    ],
)
def test_merge_worksheet_suggestion_fields_non_null_errors(tmp_path, field, value):
    items = [_make_item("relation:P002_R025", batch_type="focus", **{field: value})]
    with pytest.raises(MERGE_MOD.ReviewValidationError):
        _run_merge(tmp_path, [("P002_focus", "focus", items)])


def test_merge_suggestion_non_null_in_worksheet_errors(tmp_path):
    items = [
        _make_item("relation:P002_R025", batch_type="focus", suggestion="CONFIRM")
    ]
    with pytest.raises(MERGE_MOD.ReviewValidationError, match="AI 建议字段"):
        _run_merge(tmp_path, [("P002_focus", "focus", items)])


def test_merge_conflicting_duplicate_suggestion_errors(tmp_path):
    items = [_make_item("relation:P002_R025", batch_type="focus")]
    suggestions = [
        {"relation_id": "P002_R025", "suggestion": "CONFIRM", "reason": "a"},
        {"relation_id": "P002_R025", "suggestion": "REJECT", "reason": "b"},
    ]
    with pytest.raises(MERGE_MOD.ReviewValidationError, match="重复且冲突"):
        _run_merge(tmp_path, [("P002_focus", "focus", items)], suggestions)


def test_merge_identical_duplicate_suggestion_allowed(tmp_path):
    items = [_make_item("relation:P002_R025", batch_type="focus")]
    record = {"relation_id": "P002_R025", "suggestion": "CONFIRM", "reason": "a"}
    result = _run_merge(
        tmp_path,
        [("P002_focus", "focus", items)],
        [dict(record), dict(record)],
    )
    assert result["payload"]["items"][0]["suggestion"] == "CONFIRM"


def test_merge_duplicate_review_key_conflicting_human_decision_errors(tmp_path):
    item_a = _make_item(
        "relation:P002_R025",
        batch_type="focus",
        human_decision="CONFIRMED",
        reviewer="tester",
        reviewed_at="2026-12-18T10:00:00+08:00",
    )
    item_b = _make_item(
        "relation:P002_R025",
        batch_type="candidate",
        human_decision="REJECTED",
        reviewer="tester",
        reviewed_at="2026-12-18T10:00:01+08:00",
    )
    with pytest.raises(MERGE_MOD.ReviewValidationError, match="重复 review_key"):
        _run_merge(
            tmp_path,
            [
                ("P002_focus", "focus", [item_a]),
                ("candidates_P002_part01", "candidate", [item_b]),
            ],
        )


@pytest.mark.parametrize(
    "suggestion,batch_type,review_key,paper_id",
    [
        ("CONFIRMED", "focus", "relation:P002_R025", "P002"),
        ("CONFIRM_KEEP", "candidate", "relation:P004_R036", "P004"),
        ("CONFIRM", "review_item", "review_item:P002_REV001", "P002"),
        ("MAYBE", "review_item", "review_item:P002_REV001", "P002"),
    ],
)
def test_merge_invalid_suggestion_enum_errors(
    tmp_path, suggestion, batch_type, review_key, paper_id
):
    item = _make_item(review_key, batch_type=batch_type, paper_id=paper_id)
    ident = review_key.partition(":")[2]
    if batch_type == "review_item":
        record = {"item_id": ident, "suggestion": suggestion, "reason": "x"}
    else:
        record = {"relation_id": ident, "suggestion": suggestion, "reason": "x"}
    batch_id = "P002_focus" if batch_type == "focus" else (
        "reviewitems_P002_part01" if batch_type == "review_item"
        else "candidates_P004_part01"
    )
    with pytest.raises(MERGE_MOD.ReviewValidationError, match="非法 suggestion"):
        _run_merge(tmp_path, [(batch_id, batch_type, [item])], [record])


def test_merge_invalid_human_decision_enum_errors(tmp_path):
    items = [
        _make_item(
            "relation:P002_R025",
            batch_type="focus",
            human_decision="MAYBE",
            reviewer="tester",
            reviewed_at="2026-12-18T10:00:00+08:00",
        )
    ]
    with pytest.raises(MERGE_MOD.ReviewValidationError, match="非法 human_decision"):
        _run_merge(tmp_path, [("P002_focus", "focus", items)])


def test_merge_review_item_suggestion_by_item_id(tmp_path):
    item = _make_item("review_item:P002_REV001", batch_type="review_item")
    suggestion = {
        "item_id": "P002_REV001",
        "suggestion": "CONFIRM_FIX",
        "reason": "canonical_name 含中文括注",
        "proposed_fix": "去中文括注",
        "confidence": "medium",
    }
    result = _run_merge(
        tmp_path,
        [("reviewitems_P002_part01", "review_item", [item])],
        [suggestion],
    )
    merged = result["payload"]["items"][0]
    assert merged["suggestion"] == "CONFIRM_FIX"
    assert merged["proposed_fix"] == "去中文括注"
    assert merged["suggestion_confidence"] == "medium"
    assert merged["human_decision"] is None


def test_merge_repeated_run_is_idempotent(tmp_path):
    focus_item = _make_item(
        "relation:P002_R025",
        batch_type="focus",
        human_decision="CONFIRMED",
        reviewer="tester",
        reviewed_at="2026-12-18T10:00:00+08:00",
    )
    review_item = _make_item("review_item:P002_REV001", batch_type="review_item")
    batches = [
        ("P002_focus", "focus", [focus_item]),
        ("reviewitems_P002_part01", "review_item", [review_item]),
    ]
    suggestions = [
        {"relation_id": "P002_R025", "suggestion": "CONFIRM", "reason": "ok"},
        {"item_id": "P002_REV001", "suggestion": "CONFIRM_KEEP", "reason": "ok"},
    ]
    first = _run_merge(tmp_path, batches, suggestions)
    first_json = first["output_json"].read_bytes()
    first_md = first["output_md"].read_bytes()
    second = _run_merge(tmp_path, batches, suggestions)
    assert second["output_json"].read_bytes() == first_json
    assert second["output_md"].read_bytes() == first_md
    assert second["payload"] == first["payload"]
