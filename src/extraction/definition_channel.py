"""本地抽取、定位和校验定义。索引与图谱共享同一组原文锚点。"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from src.chunking.packer import reconstruct_block
from src.exceptions import CorpusNotReadyError
from src.extraction.alias import normalized_key
from src.extraction.locator import locate_quote
from src.extraction.validators import repair_truncated
from src.generation.citation_validator import _METRIC_DEFINITION_CUE
from src.retrieval.entity_matcher import _name_in_text
from src.schemas.chunk import BlockType, Chunk
from src.schemas.definition import TermDefinitionEntry

SCHEMA = 1
_ARCH = re.compile(r"\b([\w-]+) follows an? ([\w-]+) architecture\b", re.I)
_USE = re.compile(r"\b[Ww]e use ([A-Z][\w-]+)(?: \[\d+\])?, an? (?:pre-trained )?"
                  r"([\w-]+ (?:transformer|model|encoder|decoder|retriever|generator))\b", re.I)
_BASED = re.compile(r"\b(retrieval|retriever|generator|generation|encoder|reranker) component "
                    r"[^.]{0,100}?is based on ([\w-]+)", re.I)
_METHOD = re.compile(r"\b([A-Z][\w-]+) (?:is an?|is (?:defined|denoted) as) ([^.,:;]{3,90})")
_METRIC = re.compile(r"\b(?:report(?:ing)?|evaluat\w* (?:with|using|by|via)|metric[s]?|"
                     r"denoted as|considered correct|is a variant of|we use|we assess|call it)\b", re.I)
_ROLE = {"retriever": "retriever", "retrieval": "retriever", "generator": "generator",
         "generation": "generator", "encoder": "component", "reranker": "component"}


def corpus_digest(chunks):
    digest = hashlib.sha256()
    for c in chunks:
        digest.update(c.model_dump_json().encode())
        digest.update(b"\n")
    return digest.hexdigest()


def load_entries(directory: Path, version: str, chunks: list[Chunk]) -> list[TermDefinitionEntry]:
    try:
        manifest = json.loads((directory / "manifest.json").read_bytes())
        data = (directory / "term_definitions.jsonl").read_bytes()
        if (manifest["chunk_version"] != version or manifest["schema_version"] != SCHEMA
                or manifest["sha256"] != hashlib.sha256(data).hexdigest()
                or manifest["corpus_fingerprint"] != corpus_digest(chunks)):
            raise ValueError("版本、语料指纹或文件哈希不匹配")
        entries = [TermDefinitionEntry.model_validate_json(line) for line in data.splitlines()]
        if not entries or len(entries) != manifest["entry_count"]:
            raise ValueError("条目数量不符或为空")
        by_id = {c.chunk_id: c for c in chunks}
        for e in entries:
            c = by_id[e.chunk_id]
            if (c.paper_id != e.paper_id or c.metadata.get("chunk_uid") != e.chunk_uid
                    or e.evidence_text not in c.content or c.metadata.get("pdf_pages") != e.pdf_pages):
                raise ValueError(f"定义锚点失效 {e.entry_id}")
        return entries
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise CorpusNotReadyError(f"定义索引不可用 {directory}: {exc}") from exc


def _seeds(paper):
    method = paper.get("method") or {}
    for field, rows in (("metrics", paper.get("metrics")), ("method.proposed", method.get("proposed")),
                        ("method.used_not_proposed", method.get("used_not_proposed"))):
        for i, row in enumerate(rows or []):
            yield f"paper.{field}[{i}]", row


def _candidates(chunk, names, seeds):
    section = (chunk.section or "").lower()
    component = next((role for word, role in _ROLE.items() if re.search(rf"\b{word}\s*:", section)), None)
    text = chunk.content.strip()
    for match in _ARCH.finditer(text):
        term, target = match.groups()
        role = component or ("retriever" if "retrieval component" in text.lower() else "architecture")
        yield term, role, target.title(), text if len(text) < 200 else match[0], "high", None
    for match in _BASED.finditer(text):
        word, term = match.groups()
        if not _ARCH.search(text) and term.lower() not in {"a", "an", "the", "our"}:
            yield term, _ROLE[word.lower()], word, match[0], "medium", None
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        for match in _USE.finditer(sentence):
            term, target = match.groups()
            if term.lower() in names or term[:1].isupper():
                yield term, component or "method", target, sentence, "high", None
        for match in _METHOD.finditer(sentence):
            term, target = match.groups()
            if term.lower() in names or (term.isupper() and len(term) > 2):
                yield term, "method", target, sentence, "medium", None
        for match in re.finditer(r"\b([A-Z][A-Za-z-]+(?: [A-Z][A-Za-z-]+){1,6}) \(([A-Z][A-Z0-9-]{1,})\)", sentence):
            full, short = match.groups()
            if short.casefold() in names and names[short.casefold()]["entity_type"] == "Method":
                yield short, "method", full, sentence, "medium", None
        for match in re.finditer(r"\b([A-Z]{2,}) \(([A-Z][a-zA-Z-]+(?: [A-Za-z-]+){1,6})\)", sentence):
            if match[1].lower() in names:
                yield match[1], "method", match[2], sentence, "medium", None
        if _METRIC_DEFINITION_CUE.search(sentence.replace("=", "")) or _METRIC.search(sentence):
            for name, entity in names.items():
                if entity["entity_type"] == "Metric" and _name_in_text([name], sentence.lower()):
                    yield entity["canonical_name"], "metric", sentence, sentence, "medium", entity
    for entity, quote, row in seeds:
        metric = entity["entity_type"] == "Metric"
        term = entity["canonical_name"]
        if metric:
            if not (_METRIC.search(quote) or _METRIC_DEFINITION_CUE.search(quote.replace("=", ""))):
                continue
        elif not re.search(r"\b(?:we (?:introduce|propose|present|refer to)|called|denoted as|"
                           r"is (?:an? |defined as)|refers? to|stands for)\b", quote, re.I):
            continue
        if _name_in_text([term, *entity["aliases"]], quote.lower()):
            yield term, "metric" if metric else "method", row.get("definition") or quote, quote, "high", entity


def extract_entries(chunks, graph, paper, reviews=None):
    """只收单原子块完整覆盖的证据。跨块或无法逐字复核的候选记录在报告里。"""
    names, seeds = {}, defaultdict(list)
    rows = dict(_seeds(paper))
    for entity in graph.get("entities", []):
        if entity["entity_type"] not in {"Method", "Metric"}:
            continue
        entity = dict(entity, aliases=list(entity.get("aliases", [])))
        for ev in entity["evidence"]:
            row = rows.get(ev.get("source_field"), {})
            if row.get("name"):
                entity["aliases"].append(row["name"])
            for cid in ev.get("chunk_ids", []):
                seeds[cid].append((entity, ev["evidence_text"], row))
        for name in [entity["canonical_name"], *entity["aliases"]]:
            names.setdefault(name.lower(), entity)
    # 补入尚未建图的抽取项，只有原文能定位时才参与。
    for field, row in rows.items():
        name = row.get("name", "")
        quote = (row.get("evidence") or {}).get("quote")
        if not name or name.lower() in names or not quote:
            continue
        term = re.split(r"[（(:：\u4e00-\u9fff]", name)[0].strip() or name
        entity = dict(canonical_name=term, aliases=[name],
                      entity_type="Metric" if field.startswith("paper.metrics[") else "Method")
        names.setdefault(term.lower(), entity)
        for c in chunks:
            if quote[:30] in c.content:
                seeds[c.chunk_id].append((names[term.lower()], quote, row))
    parts = defaultdict(list)
    for c in chunks:
        parts[c.metadata.get("block_id")].append(c)
    accepted, rejected = {}, []
    for c in chunks:
        meta = c.metadata
        if meta.get("zone") != "body" or c.block_type not in {BlockType.PARAGRAPH, BlockType.TABLE_CAPTION}:
            continue
        block_id = meta.get("block_id")
        siblings = parts[block_id]
        for term, role, target, quote, confidence, seed in _candidates(c, names, seeds[c.chunk_id]):
            entity = seed or names.get(term.lower(), {})
            if entity and (entity["entity_type"] == "Metric") != (role == "metric"):
                continue
            blocks = [dict(block_id=block_id, content=reconstruct_block(siblings), block_type=c.block_type.value)]
            loc = locate_quote(quote, blocks, siblings)
            if not loc.found or quote not in c.content:
                quote, loc = repair_truncated(quote, blocks, siblings) or (quote, loc)
            if (not block_id or not meta.get("chunk_uid") or not meta.get("pdf_pages")
                    or loc.chunk_ids != [c.chunk_id] or quote not in c.content):
                rejected.append(dict(chunk_id=c.chunk_id, term=term, reason="missing_anchor_or_pages",
                                     coverage=loc.chunk_ids))
                continue
            key = (c.paper_id, meta["chunk_uid"], normalized_key(term), role)
            eid = f"def:{c.paper_id}:" + hashlib.sha1("|".join(key).encode()).hexdigest()[:10]
            review = (reviews or {}).get(eid, "none")
            if review == "reject":
                rejected.append(dict(chunk_id=c.chunk_id, term=term, reason="review_rejected"))
                continue
            aliases = list(entity.get("aliases", []))
            label = target
            if target.lower() == "bi-encoder":
                aliases.extend(["bi-encoder architecture", "双编码器", "双编码器检索器"])
                label = "双编码器检索器" if role == "retriever" else "双编码器"
            elif role == "generator" and "seq2seq" in target:
                label = "seq2seq 生成器"
            entry = TermDefinitionEntry(
                entry_id=eid, paper_id=c.paper_id, term=term, role=role,
                canonical_name=entity.get("canonical_name", term), aliases=sorted(set(aliases)),
                definition_target=target, definition_summary=f"{term} → {label}",
                evidence_text=quote, chunk_id=c.chunk_id, block_id=block_id, chunk_uid=meta["chunk_uid"],
                page=c.page, section=c.section, parent_id=meta.get("parent_id"),
                section_path=meta.get("section_path", []), pdf_pages=meta["pdf_pages"],
                printed_pages=meta.get("printed_pages", []), page_methods=meta.get("page_methods", []),
                entity_id=entity.get("entity_id"), global_id=entity.get("global_id"),
                origin="reviewed" if review != "none" else "extraction_seed" if seed else "corpus_pattern",
                confidence=confidence, verified_by=review)
            if key not in accepted or confidence == "high" and accepted[key].confidence != "high":
                accepted[key] = entry
    return list(accepted.values()), rejected