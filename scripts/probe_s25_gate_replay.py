"""S25 gate replay with current citation_validator for f93ae / 904bb."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from _bootstrap import ROOT  # noqa: F401
from src.generation.answer_parser import parse_answer
from src.generation.citation_validator import _IDENTIFIER_SPAN, _NUMBER, _atoms, validate_citations
from src.schemas.retrieval import RetrievalResult, SourceType

CACHE_PATH = ROOT / "storage" / "cache" / "llm_responses.json"
OUT_PATH = ROOT / "data" / "evaluation" / "s25_gate_replay.json"
TARGET_PREFIXES = ("f93ae0764d50", "904bb1b03191")
FENCE = "```"

def active_chunks_path() -> Path:
    active = (ROOT / "data" / "chunks" / "ACTIVE").read_text(encoding="utf-8").strip()
    return ROOT / "data" / "chunks" / active / "chunks.jsonl"

def load_chunk_map() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    with active_chunks_path().open(encoding='utf-8') as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            obj = json.loads(line)
            cid = obj.get("chunk_id") or obj.get("id")
            if cid:
                out[cid] = obj
    return out

def evidence_from_ids(raw_ids: list[str], chunk_map: dict[str, dict[str, Any]]) -> list[RetrievalResult]:
    results: list[RetrievalResult] = []
    for raw in raw_ids:
        if ":" in raw and raw.split(":", 1)[0] in {"vector", "bm25", "graph"}:
            source, chunk_id = raw.split(":", 1)
        else:
            source, chunk_id = "bm25", raw
        obj = chunk_map.get(chunk_id) or {}
        content = obj.get("content") or obj.get("text") or ""
        try:
            source_type = SourceType(source)
        except Exception:
            source_type = SourceType.BM25
        result_id = raw if raw.startswith(('vector:', 'bm25:', 'graph:')) else f'{source}:{chunk_id}'
        results.append(
            RetrievalResult(
                result_id=result_id,
                source_type=source_type,
                content=content,
                score=1.0,
                paper_id=chunk_id.split(":")[0] if ":" in chunk_id else None,
                chunk_id=chunk_id,
                evidence=content,
                metadata={},
            )
        )
    return results

def strip_fence(raw_text: str) -> str:
    body = raw_text.strip()
    if body.startswith(FENCE):
        body = body[len(FENCE):]
        if body.startswith('json'):
            body = body[4:]
        body = body.lstrip('\n')
        if body.endswith(FENCE):
            body = body[: -len(FENCE)].rstrip()
    return body

def main() -> int:
    cache = json.loads(CACHE_PATH.read_text(encoding='utf-8'))
    entries = cache.get("entries", cache)
    chunk_map = load_chunk_map()
    print(f'chunks loaded: {len(chunk_map)}', flush=True)
    replays = []
    for key, entry in entries.items():
        if not any(key.startswith(p) for p in TARGET_PREFIXES):
            continue
        body = strip_fence(entry.get("text") or "")
        try:
            payload = json.loads(body)
        except json.JSONDecodeError:
            m = re.search(r'\{.*\}', body, re.S)
            payload = json.loads(m.group(0)) if m else {"answer": body, "evidence_ids": []}
        answer = payload.get("answer") or ""
        evidence_ids = list(payload.get("evidence_ids") or [])
        evidence = evidence_from_ids(evidence_ids, chunk_map)
        draft = parse_answer(
            json.dumps({'answer': answer, 'evidence_ids': evidence_ids, 'status': payload.get('status') or 'answered'}, ensure_ascii=False),
            question='replay',
            mode='hybrid',
        )
        result = validate_citations(draft, evidence)
        grounded = result.details["answer"]
        kept = grounded.get("answer") or ""
        atoms = _atoms(answer)
        bare_from_identifiers = []
        for match in _IDENTIFIER_SPAN.finditer(answer):
            span = match.group(0)
            for num in _NUMBER.finditer(span):
                if any(a == num.group(0) and is_num for a, is_num in atoms):
                    bare_from_identifiers.append({'span': span, 'number': num.group(0)})
        item = {
            'key': key[:12],
            'full_key': key,
            'answer': answer,
            'evidence_ids': evidence_ids,
            'evidence_chunk_ids': [e.chunk_id for e in evidence],
            'evidence_chars': [len(e.content or '') for e in evidence],
            'kept': kept,
            'status': grounded.get('status'),
            'warnings': list(result.warnings or []),
            'atoms_in_answer': [{'surface': a, 'is_number': n} for a, n in atoms],
            'bare_numbers_from_identifiers': bare_from_identifiers,
            'identifier_digits_still_checked_alone': bool(bare_from_identifiers),
            'contains_11_8': '11.8%' in answer,
            'kept_has_11_8': '11.8%' in kept,
            'metrics_mentioned': [a for a, n in atoms if not n],
            'semicolon_truncation_suspect': (('；' in answer or ';' in answer) and kept.endswith(('；', ';')) and len(kept) < len(answer)),
        }
        replays.append(item)
        print('===', key[:12], '===', flush=True)
        print('evidence=', evidence_ids, flush=True)
        print('kept=', repr(kept), flush=True)
        print('bare_from_id=', bare_from_identifiers, flush=True)
        print('warnings=', item['warnings'], flush=True)
        print('atoms=', item['atoms_in_answer'], flush=True)
    OUT_PATH.write_text(json.dumps(replays, ensure_ascii=False, indent=2), encoding='utf-8')
    print('wrote', OUT_PATH, flush=True)
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
