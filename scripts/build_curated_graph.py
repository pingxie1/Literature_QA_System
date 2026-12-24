# -*- coding: utf-8 -*-
"""Build curated citation subgraph v1 from human-reviewed decisions (scheme A).

Reads decisions, worksheets, shadow graphs; writes entities/relations/
review_item_resolutions/manifest under an output directory.
Does not modify source files. Default refuses to overwrite existing outputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from _bootstrap import ROOT  # noqa: F401
except ImportError:
    ROOT = Path(__file__).resolve().parents[1]

SCHEMA_VERSION = "curated_graph_v1"
DATASET_VERSION = "v1"
DEFAULT_DECISIONS = ROOT / 'storage' / 'logs' / 'review_decisions_v1.json'
DEFAULT_WORKSHEETS_DIR = ROOT / 'storage' / 'logs' / 'review_worksheets'
DEFAULT_MANIFEST = DEFAULT_WORKSHEETS_DIR / 'manifest.json'
DEFAULT_SHADOW_DIR = ROOT / 'data' / 'graph' / 'v2' / '_shadow'
DEFAULT_REVIEW_REPORT = ROOT / 'docs' / 'REVIEW_K1_REPORT.md'
DEFAULT_OUTPUT_DIR = ROOT / 'data' / 'graph' / 'curated' / 'v1'
BUSINESS_FILES = ('entities.json', 'relations.json', 'review_item_resolutions.json')
ALL_FILES = BUSINESS_FILES + ('manifest.json',)

class CuratedBuildError(Exception):
    def __init__(self, message: str, review_key: str | None = None, path: str | None = None):
        super().__init__(message)
        self.review_key = review_key
        self.path = path

def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding='utf-8'))

def dump_json_bytes(obj: Any) -> bytes:
    text = json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=False) + '\n'
    return text.encode('utf-8')

def stable_write(path: Path, obj: Any) -> str:
    data = dump_json_bytes(obj)
    path.write_bytes(data)
    return sha256_bytes(data)

def problem_type(item: dict) -> str | None:
    itype = item.get('issue_type')
    md = item.get('metadata') or {}
    if itype == 'citation_matching':
        if md.get('problems') or md.get('numbers'):
            return 'numeric_multiple_problems'
        if 'number' in md:
            return 'numeric_no_ref'
        if 'year' in md:
            return 'author_year_no_ref'
        if 'position' in md:
            return 'ref_entry_uncited'
        return 'citation_matching_unknown'
    if md.get('code') == 'category_missing':
        return 'category_missing'
    if md.get('kind') == 'self_named_entities':
        return 'self_named_entities'
    if itype == 'schema_issue':
        return 'unmapped_method'
    return itype

def git_info(cwd: Path) -> dict:
    info = {'branch': None, 'head': None, 'status_short': None, 'note': None}
    try:
        info['branch'] = subprocess.check_output(['git', 'branch', '--show-current'], cwd=cwd, text=True).strip()
        info['head'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=cwd, text=True).strip()
        info['status_short'] = subprocess.check_output(['git', 'status', '--short'], cwd=cwd, text=True)
    except Exception as exc:
        info['note'] = f'git unavailable: {exc}'
    return info

def load_worksheets(worksheets_dir: Path, manifest: dict) -> dict[str, dict]:
    by_key: dict[str, dict] = {}
    for batch in manifest['batches']:
        path = worksheets_dir / batch['json_file']
        if not path.exists():
            raise CuratedBuildError(f'missing worksheet {path}', path=str(path))
        data = load_json(path)
        for item in data.get('items') or []:
            rk = item['review_key']
            if rk in by_key:
                raise CuratedBuildError('duplicate review_key in worksheets', review_key=rk)
            by_key[rk] = item
    return by_key

def load_shadow(shadow_dir: Path) -> tuple[dict, dict, list[dict]]:
    autos = sorted(shadow_dir.glob('P*_auto.json'))
    if len(autos) != 19:
        raise CuratedBuildError(f'expected 19 shadow autos, got {len(autos)}', path=str(shadow_dir))
    ents_by: dict[str, dict[str, dict]] = {}
    rels_by: dict[str, dict[str, dict]] = {}
    file_hashes = []
    for path in autos:
        data = load_json(path)
        pid = data.get('paper_id') or path.name.split('_')[0]
        ents_by[pid] = {e['entity_id']: e for e in (data.get('entities') or [])}
        rels_by[pid] = {r['relation_id']: r for r in (data.get('relations') or [])}
        file_hashes.append({'path': f'data/graph/v2/_shadow/{path.name}', 'sha256': sha256_file(path)})
    report = shadow_dir / 'shadow_report.json'
    if not report.exists():
        raise CuratedBuildError('shadow_report.json missing', path=str(report))
    file_hashes.append({'path': 'data/graph/v2/_shadow/shadow_report.json', 'sha256': sha256_file(report)})
    return ents_by, rels_by, file_hashes

def build_curated(
    decisions_path: Path,
    worksheets_dir: Path,
    manifest_path: Path,
    shadow_dir: Path,
    review_report: Path | None = None,
) -> dict:
    decisions_obj = load_json(decisions_path)
    decisions = decisions_obj['items']
    keys = [d['review_key'] for d in decisions]
    if len(keys) != len(set(keys)):
        dup = [k for k, c in Counter(keys).items() if c > 1]
        raise CuratedBuildError(f'duplicate review_key in decisions: {dup[:5]}', review_key=dup[0] if dup else None)

    pending = [d['review_key'] for d in decisions if d.get('human_decision') in (None, '', 'pending') or str(d.get('human_decision','')).lower()=='pending']
    # also treat missing human_decision as pending
    pending = [d['review_key'] for d in decisions if not d.get('human_decision')]
    if pending:
        raise CuratedBuildError(f'pending decisions block curated build: {len(pending)}', review_key=pending[0])

    manifest = load_json(manifest_path)
    ws_by = load_worksheets(worksheets_dir, manifest)
    ents_by, rels_by, shadow_hashes = load_shadow(shadow_dir)

    relations_out: list[dict] = []
    resolutions_out: list[dict] = []
    entity_patches: dict[str, dict] = {}  # entity_id -> {canonical_name, original, review_keys}
    excluded = Counter()
    rel_reviewed = 0
    b2_reviewed = 0

    for d in decisions:
        rk = d['review_key']
        bt = d.get('batch_type')
        hd = d.get('human_decision')
        fa = d.get('final_action')
        pid = d.get('paper_id')

        if bt in ('focus', 'candidate'):
            rel_reviewed += 1
            if hd != 'CONFIRMED':
                excluded['relation_rejected_or_hold'] += 1
                continue
            rid = d['id']
            shadow_rel = (rels_by.get(pid) or {}).get(rid)
            if not shadow_rel:
                raise CuratedBuildError('shadow relation not found', review_key=rk, path=f'{pid}/{rid}')
            sid = shadow_rel['source_entity_id']
            tid = shadow_rel['target_entity_id']
            paper_ents = ents_by.get(pid) or {}
            if sid not in paper_ents:
                raise CuratedBuildError('source entity missing in shadow', review_key=rk, path=sid)
            if tid not in paper_ents:
                raise CuratedBuildError('target entity missing in shadow', review_key=rk, path=tid)
            rt = d.get('resolved_target')
            target_resolved = bool(rt)
            if target_resolved:
                if tid not in entity_patches:
                    entity_patches[tid] = {'canonical_name': rt, 'original_canonical_name': paper_ents[tid].get('canonical_name'), 'review_keys': [rk], 'paper_id': pid}
                else:
                    prev = entity_patches[tid]
                    if prev['canonical_name'] != rt:
                        raise CuratedBuildError('conflicting resolved_target for same entity_id', review_key=rk, path=tid)
                    prev['review_keys'].append(rk)
            relations_out.append({
                'relation_id': rid,
                'relation_type': shadow_rel.get('relation_type'),
                'source_entity_id': sid,
                'target_entity_id': tid,
                'evidence': shadow_rel.get('evidence'),
                'confidence': shadow_rel.get('confidence'),
                'review_key': rk,
                'paper_id': pid,
                'shadow_path': f'data/graph/v2/_shadow/{pid}_auto.json',
                'target_resolved': target_resolved,
                'human_decision': hd,
                'reviewer': d.get('reviewer'),
                'reviewed_at': d.get('reviewed_at'),
            })
            continue

        if bt == 'review_item':
            b2_reviewed += 1
            ws = ws_by.get(rk)
            if not ws:
                raise CuratedBuildError('worksheet item missing for decision', review_key=rk)
            if hd != 'CONFIRMED':
                excluded['b2_rejected_or_hold'] += 1
                continue
            if fa not in ('KEEP', 'FIX'):
                raise CuratedBuildError('B2 CONFIRMED requires KEEP/FIX', review_key=rk)
            note = d.get('human_note') or ''
            if fa == 'FIX' and not str(note).strip():
                raise CuratedBuildError('FIX missing human_note content', review_key=rk)
            # AI proposed_fix must not be used as applied fix
            resolutions_out.append({
                'review_key': rk,
                'item_id': d.get('id') or ws.get('item_id') or ws.get('id'),
                'paper_id': pid,
                'issue_type': ws.get('issue_type'),
                'problem_type': problem_type(ws),
                'description': ws.get('description'),
                'related_entity_ids': ws.get('related_entity_ids'),
                'related_relation_ids': ws.get('related_relation_ids'),
                'raw_ref': ws.get('raw_ref'),
                'metadata': ws.get('metadata'),
                'human_decision': hd,
                'final_action': fa,
                'human_note': note,
                'reviewer': d.get('reviewer'),
                'reviewed_at': d.get('reviewed_at'),
                'fix_source': 'human_note' if fa == 'FIX' else None,
                'fix_applied': False,
                'schema_note': 'scheme_A_no_resolved_fix; FIX recorded only, not applied to entities/relations',
            })
            continue

        raise CuratedBuildError(f'unknown batch_type {bt!r}', review_key=rk)

    # entities from confirmed relation endpoints only
    endpoint_ids: set[str] = set()
    for rel in relations_out:
        endpoint_ids.add(rel['source_entity_id'])
        endpoint_ids.add(rel['target_entity_id'])

    entities_out: list[dict] = []
    seen_ids: set[str] = set()
    # index entity by id across papers (IDs are paper-scoped unique already)
    all_ents: dict[str, tuple[str, dict]] = {}
    for pid, emap in ents_by.items():
        for eid, ent in emap.items():
            if eid in endpoint_ids:
                if eid in all_ents and all_ents[eid][0] != pid:
                    # same id in different papers should not happen; if does, fail
                    raise CuratedBuildError('entity_id collision across papers', path=eid)
                all_ents[eid] = (pid, ent)

    for eid in sorted(endpoint_ids):
        if eid not in all_ents:
            raise CuratedBuildError('endpoint entity not found in any shadow', path=eid)
        pid, ent = all_ents[eid]
        if eid in seen_ids:
            raise CuratedBuildError('duplicate entity_id in output', path=eid)
        seen_ids.add(eid)
        out = {
            'entity_id': eid,
            'entity_type': ent.get('entity_type'),
            'canonical_name': ent.get('canonical_name'),
            'original_canonical_name': ent.get('canonical_name'),
            'aliases': list(ent.get('aliases') or []),
            'description': ent.get('description'),
            'evidence': ent.get('evidence'),
            'external': ent.get('external'),
            'paper_id': pid,
            'name_resolved': False,
            'name_resolution_review_keys': [],
        }
        if eid in entity_patches:
            patch = entity_patches[eid]
            out['canonical_name'] = patch['canonical_name']
            out['original_canonical_name'] = patch['original_canonical_name']
            out['name_resolved'] = True
            out['name_resolution_review_keys'] = list(patch['review_keys'])
        entities_out.append(out)

    # sort outputs for stability
    relations_out.sort(key=lambda r: (r['paper_id'], r['relation_id']))
    entities_out.sort(key=lambda e: e['entity_id'])
    resolutions_out.sort(key=lambda r: r['review_key'])

    shadow_rel_total = sum(len(v) for v in rels_by.values())
    shadow_ent_total = sum(len(v) for v in ents_by.values())
    source_counts = Counter(r['paper_id'] for r in relations_out)
    rel_type_counts = Counter(r['relation_type'] for r in relations_out)
    keep_n = sum(1 for r in resolutions_out if r['final_action'] == 'KEEP')
    fix_n = sum(1 for r in resolutions_out if r['final_action'] == 'FIX')
    target_true = sum(1 for r in relations_out if r['target_resolved'])
    target_false = sum(1 for r in relations_out if not r['target_resolved'])

    input_hashes = {
        'decisions': {'path': str(decisions_path.as_posix() if False else decisions_path), 'sha256': sha256_file(decisions_path)},
        'manifest': {'path': str(manifest_path), 'sha256': sha256_file(manifest_path)},
    }
    # normalize paths relative to ROOT when possible
    def rel_to_root(p: Path) -> str:
        try:
            return p.resolve().relative_to(ROOT.resolve()).as_posix()
        except Exception:
            return str(p)

    input_hashes = {
        'decisions': {'path': rel_to_root(decisions_path), 'sha256': sha256_file(decisions_path)},
        'manifest': {'path': rel_to_root(manifest_path), 'sha256': sha256_file(manifest_path)},
        'worksheets_dir': rel_to_root(worksheets_dir),
        'shadow_dir': rel_to_root(shadow_dir),
        'worksheet_files': [
            {'file': b['json_file'], 'sha256': sha256_file(worksheets_dir / b['json_file'])}
            for b in manifest['batches']
        ],
        'shadow_files': shadow_hashes,
    }
    report_meta = None
    if review_report and review_report.exists():
        report_meta = {'path': rel_to_root(review_report), 'sha256': sha256_file(review_report)}

    script_path = Path(__file__).resolve()
    payload = {
        'entities': entities_out,
        'relations': relations_out,
        'review_item_resolutions': resolutions_out,
        'stats': {
            'entities': len(entities_out),
            'relations': len(relations_out),
            'resolutions': len(resolutions_out),
            'keep': keep_n,
            'fix': fix_n,
            'target_resolved_true': target_true,
            'target_resolved_false': target_false,
            'relation_types': dict(rel_type_counts),
            'source_paper_counts': dict(sorted(source_counts.items())),
            'source_papers': sorted(source_counts),
            'excluded': dict(excluded),
            'relation_reviewed': rel_reviewed,
            'b2_reviewed': b2_reviewed,
            'shadow_entities': shadow_ent_total,
            'shadow_relations': shadow_rel_total,
            'shadow_relations_unreviewed': shadow_rel_total - rel_reviewed,
            'closure': {
                'relation_reviewed_equals_kept_plus_excluded': rel_reviewed == len(relations_out) + excluded.get('relation_rejected_or_hold', 0),
                'b2_reviewed_equals_resolutions_plus_excluded': b2_reviewed == len(resolutions_out) + excluded.get('b2_rejected_or_hold', 0),
            },
        },
        'input_hashes': input_hashes,
        'review_report': report_meta,
        'script_sha256': sha256_file(script_path) if script_path.exists() else None,
        'git': git_info(ROOT),
    }
    return payload

def validate_curated_dir(output_dir: Path, expected_input_hashes: dict | None = None) -> dict:
    missing = [f for f in ALL_FILES if not (output_dir / f).exists()]
    if missing:
        raise CuratedBuildError(f'missing curated files: {missing}', path=str(output_dir))
    entities = load_json(output_dir / 'entities.json')
    relations = load_json(output_dir / 'relations.json')
    resolutions = load_json(output_dir / 'review_item_resolutions.json')
    manifest = load_json(output_dir / 'manifest.json')
    # hash check vs manifest
    for name in BUSINESS_FILES:
        h = sha256_file(output_dir / name)
        exp = (manifest.get('output_files') or {}).get(name, {}).get('sha256')
        if exp and exp != h:
            raise CuratedBuildError(f'output hash drift for {name}', path=str(output_dir / name))
    ent_ids = [e['entity_id'] for e in entities]
    if len(ent_ids) != len(set(ent_ids)):
        raise CuratedBuildError('duplicate entity_id in curated entities')
    endpoints = set()
    for r in relations:
        if r.get('human_decision') != 'CONFIRMED':
            raise CuratedBuildError('non-CONFIRMED relation in curated', review_key=r.get('review_key'))
        endpoints.add(r['source_entity_id']); endpoints.add(r['target_entity_id'])
        if r['source_entity_id'] not in ent_ids or r['target_entity_id'] not in ent_ids:
            raise CuratedBuildError('dangling endpoint', review_key=r.get('review_key'))
    if set(ent_ids) != endpoints:
        raise CuratedBuildError('entities set != relation endpoints')
    for r in resolutions:
        if r.get('human_decision') != 'CONFIRMED' or r.get('final_action') not in ('KEEP', 'FIX'):
            raise CuratedBuildError('illegal resolution row', review_key=r.get('review_key'))
        if r.get('final_action') == 'FIX' and r.get('fix_applied') is not False:
            raise CuratedBuildError('FIX must have fix_applied=false', review_key=r.get('review_key'))
        if r.get('final_action') == 'FIX' and r.get('fix_source') != 'human_note':
            raise CuratedBuildError('FIX fix_source must be human_note', review_key=r.get('review_key'))
    if expected_input_hashes:
        cur = manifest.get('inputs') or {}
        # compare decisions hash if present
        exp_dec = expected_input_hashes.get('decisions', {}).get('sha256')
        got_dec = (cur.get('decisions') or {}).get('sha256')
        if exp_dec and got_dec and exp_dec != got_dec:
            raise CuratedBuildError('input decisions hash drift blocks validation')
    return {
        'entities': len(entities),
        'relations': len(relations),
        'resolutions': len(resolutions),
        'ok': True,
    }

def write_curated(output_dir: Path, payload: dict, allow_overwrite: bool = False) -> dict:
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    existing = [f for f in ALL_FILES if (output_dir / f).exists()]
    if existing and not allow_overwrite:
        raise CuratedBuildError(f'refusing to overwrite existing curated files: {existing}', path=str(output_dir))

    ent_hash = stable_write(output_dir / 'entities.json', payload['entities'])
    rel_hash = stable_write(output_dir / 'relations.json', payload['relations'])
    res_hash = stable_write(output_dir / 'review_item_resolutions.json', payload['review_item_resolutions'])

    generated_at = datetime.now().astimezone().isoformat()
    manifest = {
        'schema_version': SCHEMA_VERSION,
        'dataset_version': DATASET_VERSION,
        'generated_at': generated_at,
        'build_script': {
            'path': 'scripts/build_curated_graph.py',
            'sha256': payload.get('script_sha256'),
        },
        'git': payload.get('git'),
        'review_report': payload.get('review_report'),
        'inputs': payload.get('input_hashes'),
        'output_files': {
            'entities.json': {'sha256': ent_hash, 'count': len(payload['entities'])},
            'relations.json': {'sha256': rel_hash, 'count': len(payload['relations'])},
            'review_item_resolutions.json': {'sha256': res_hash, 'count': len(payload['review_item_resolutions'])},
        },
        'stats': payload['stats'],
        'semantics': {
            'fix_applied': 'Always false in v1 scheme A. FIX human_note is recorded but not applied to entities/relations/shadow.',
            'resolved_target': 'Only human resolved_target renames target Paper canonical_name; AI target_should_be is ignored.',
            'scope': 'Confirmed CITES subgraph endpoints only; B2 resolutions are disposition records, not graph edges.',
        },
        'known_limits': [
            'No USES/PROPOSES in curated v1',
            'Rejected citation alerts do not create CITES edges',
            'Method category/name FIX not applied',
            'Not imported to Neo4j; not KG_READY',
        ],
    }
    stable_write(output_dir / 'manifest.json', manifest)
    return {'output_dir': str(output_dir), 'manifest': manifest, 'business_hashes': {'entities.json': ent_hash, 'relations.json': rel_hash, 'review_item_resolutions.json': res_hash}}

def eligible_v2(edge, metrics):
    if edge["verified_by"] in {"agent", "human"}:
        return True
    metric = metrics.get(edge["relation_type"], {})
    return (edge["verified_by"] == "none" and edge["origin"] in {"seed_structured", "citation_matched"}
            and metric.get("passed") is True and metric.get("wilson_lower", 0) >= .85)


def build_v2(full, precision, *, version="v2"):
    from src.extraction.global_registry import validate_global_index

    stats = load_json(precision)
    if stats.get("pending") != 0:
        raise CuratedBuildError("A3 仍有未确认的争议")
    files = sorted(full.glob("P???_graph.json"))
    docs = [load_json(path) for path in files]
    index_path = full / "global_index.json"
    index = load_json(index_path)
    if not docs:
        raise CuratedBuildError("没有逐篇产物")
    validate_global_index(index, docs, load_json(ROOT / "data/graph/aliases/global_registry.json"))
    groups = {g["global_id"]: g for g in index}
    entities, relations, resolutions = [], [], []
    for doc in docs:
        pid = doc["paper_id"]
        allowed = {e["entity_id"]: e for e in doc["entities"] if not e.get("unmatched_reference")}
        used = set()
        for r in doc["relations"]:
            ends = {r["source_entity_id"], r["target_entity_id"]}
            definition = r["relation_type"] == "DEFINED_AS"
            eligible = (version == "v3" and r.get("origin") == "definition_channel"
                        and r.get("confidence") == "high" and r.get("definition_entry_id")
                        if definition else eligible_v2(r, stats["relations"]))
            if ends <= allowed.keys() and eligible:
                used.update(ends)
                relations.append(dict(r, paper_id=pid))
        for eid, e in allowed.items():
            if eid in used:
                group = groups[e["global_id"]]
                entities.append(dict(e, paper_id=pid, global_name=group["canonical_name"],
                                     global_aliases=group["aliases"]))
        table_path = ROOT / "data/graph/aliases/v2" / (pid + ".json")
        table = load_json(table_path)
        for key, decision in table.get("review_decisions", {}).items():
            resolutions.append(dict(decision, paper_id=pid, row_id=key))
        for pos, item in table["citations"].items():
            if item.get("verified_by") == "human" and item["decision"] == "NOT_CITED":
                resolutions.append(dict(item, paper_id=pid, position=int(pos)))
    return dict(entities=entities, relations=relations, review_item_resolutions=resolutions,
                input_hashes={p.name: sha256_file(p) for p in [*files, index_path, precision]},
                stats=dict(entities=len(entities), relations=len(relations),
                           types=dict(Counter(r["relation_type"] for r in relations))))


def write_v2(args):
    if args.output_dir.resolve() == DEFAULT_OUTPUT_DIR.resolve():
        raise CuratedBuildError("禁止覆盖 v1")
    if args.version == "v3":
        from src.corpus.isolation import assert_isolated_target
        if args.output_dir.resolve() != DEFAULT_OUTPUT_DIR.parent.resolve() / "v3":
            assert_isolated_target(args.output_dir)
        report = load_json(args.full_dir / "extraction_report.json")
        if report["totals"]["errors"] or report["totals"]["warnings"] or not report.get("definitions_sha256"):
            raise CuratedBuildError("v3 需要通过校验的定义图谱")
    payload = build_v2(args.full_dir, args.precision, version=args.version)
    if args.version == "v3":
        payload["input_hashes"]["term_definitions.jsonl"] = report["definitions_sha256"]
        if not payload["stats"]["types"].get("DEFINED_AS"):
            raise CuratedBuildError("v3 缺少定义关系")
    if not args.dry_run:
        out = args.output_dir
        if not args.allow_overwrite and any((out / f).exists() for f in ALL_FILES):
            raise CuratedBuildError(f"{args.version} 输出目录已有文件")
        out.mkdir(parents=True, exist_ok=True)
        outputs = {}
        for name in BUSINESS_FILES:
            values = payload[Path(name).stem]
            outputs[name] = dict(count=len(values), sha256=stable_write(out / name, values))
        stable_write(out / "manifest.json", dict(schema_version=f"curated_graph_{args.version}", dataset_version=args.version,
                                                 inputs=payload["input_hashes"], output_files=outputs,
                                                 stats=payload["stats"]))
    print(json.dumps(payload["stats"], ensure_ascii=False))
    return 0


def build_and_write(args: argparse.Namespace) -> int:
    payload = build_curated(
        decisions_path=args.decisions,
        worksheets_dir=args.worksheets_dir,
        manifest_path=args.manifest,
        shadow_dir=args.shadow_dir,
        review_report=args.review_report,
    )
    if args.dry_run:
        print(json.dumps({'dry_run': True, 'stats': payload['stats']}, ensure_ascii=False, indent=2))
        return 0
    result = write_curated(args.output_dir, payload, allow_overwrite=args.allow_overwrite)
    validate_curated_dir(args.output_dir)
    print(json.dumps({'ok': True, 'output_dir': result['output_dir'], 'business_hashes': result['business_hashes'], 'stats': payload['stats']}, ensure_ascii=False, indent=2))
    return 0

def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description='Build curated citation subgraph v1 from K1 review decisions')
    p.add_argument('--decisions', type=Path, default=DEFAULT_DECISIONS)
    p.add_argument('--worksheets-dir', type=Path, default=DEFAULT_WORKSHEETS_DIR)
    p.add_argument('--manifest', type=Path, default=DEFAULT_MANIFEST)
    p.add_argument('--shadow-dir', type=Path, default=DEFAULT_SHADOW_DIR)
    p.add_argument('--review-report', type=Path, default=DEFAULT_REVIEW_REPORT)
    p.add_argument('--version', choices=['v1', 'v2', 'v3'], default='v1')
    p.add_argument('--full-dir', type=Path)
    p.add_argument('--precision', type=Path, default=ROOT / 'storage/logs/kg_v3_precision.json')
    p.add_argument('--output-dir', type=Path)
    p.add_argument('--dry-run', action='store_true')
    p.add_argument('--validate-only', action='store_true')
    p.add_argument('--allow-overwrite', action='store_true', help='Permit replacing existing curated outputs (default: refuse)')
    return p

def main(argv: list[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    args.output_dir = args.output_dir or DEFAULT_OUTPUT_DIR.with_name(args.version)
    try:
        if args.version in {"v2", "v3"}:
            args.full_dir = args.full_dir or ROOT / "data/graph" / args.version / "full"
            if args.validate_only:
                from src.knowledge_graph.curated_import import load_curated_bundle, summarize_bundle
                print(json.dumps(summarize_bundle(load_curated_bundle(args.output_dir, dataset_id=f"curated_{args.version}"))))
                return 0
            return write_v2(args)
        if args.validate_only:
            info = validate_curated_dir(args.output_dir)
            print(json.dumps({'ok': True, 'validate_only': True, **info}, ensure_ascii=False, indent=2))
            return 0
        return build_and_write(args)
    except CuratedBuildError as exc:
        err = {'ok': False, 'error': str(exc), 'review_key': exc.review_key, 'path': exc.path}
        print(json.dumps(err, ensure_ascii=False, indent=2), file=sys.stderr)
        return 2
    except Exception as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}, ensure_ascii=False, indent=2), file=sys.stderr)
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
