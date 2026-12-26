"""S21-C：缓存键覆盖、失效与「命中不绕过校验」。"""

from __future__ import annotations

import json

from src.generation.llm_cache import LLMResponseCache, cache_key, prompt_digest
from src.generation.prompt_builder import PROMPT_VERSION, build_prompt
from src.retrieval.parent import expand_to_parents
from src.schemas.chunk import Chunk
from src.schemas.retrieval import RetrievalResult

BASE = {
    "model_name": "glm-5.3-flash",
    "endpoint": "https://example.invalid/v4",
    "temperature": 0.2,
    "max_tokens": 2000,
    "prompt_version": PROMPT_VERSION,
    "messages": [{"role": "user", "content": "Q"}],
}


def _key(**overrides) -> str:
    payload = dict(BASE)
    payload.update(overrides)
    return cache_key(**payload)


def _child(chunk_id: str = "P001:c0001", content: str = "证据正文", parent_id: str | None = None) -> RetrievalResult:
    metadata = {"page": None, "section": "实验"}
    if parent_id:
        metadata["parent_id"] = parent_id
    return RetrievalResult(
        result_id=f"vector:{chunk_id}",
        source_type="vector",
        content=content,
        score=0.5,
        paper_id=chunk_id.split(":")[0],
        chunk_id=chunk_id,
        evidence=content,
        metadata=metadata,
    )


def _parent(content: str, section: str = "实验") -> Chunk:
    return Chunk(
        chunk_id="P001:p0001",
        paper_id="P001",
        content=content,
        section=section,
        page=None,
        block_type="paragraph",
        metadata={
            "level": "parent",
            "child_ids": ["P001:c0001"],
            "section_path": [section],
        },
    )


def _messages(question="问", child_content="证据正文", context: str | None = None) -> list[dict]:
    child = _child(content=child_content, parent_id="P001:p0001" if context else None)
    matched = expand_to_parents(
        [child],
        [_parent(f"{context}的父块正文", section=context or "实验")] if context else [],
    )
    return build_prompt(question, matched)


# --- 键的稳定性与区分度 ------------------------------------------------


def test_same_input_same_key():
    assert _key() == _key()


def test_question_evidence_context_change_the_key():
    base = _key(messages=_messages("问 A", "证据一", "上下文一"))
    assert base != _key(messages=_messages("问 B", "证据一", "上下文一"))
    assert base != _key(messages=_messages("问 A", "证据二", "上下文一"))


def test_context_change_only_changes_key():
    without = _key(messages=_messages("问 A", "证据一", None))
    with_ctx = _key(messages=_messages("问 A", "证据一", "上下文一"))
    other_ctx = _key(messages=_messages("问 A", "证据一", "另一个上下文"))
    assert len({without, with_ctx, other_ctx}) == 3


def test_parent_toggle_changes_key():
    on = _key(messages=_messages("问 A", "证据一", "上下文一"))
    off = _key(messages=_messages("问 A", "证据一", None))
    assert on != off


def test_model_params_and_version_change_the_key():
    base = _key()
    assert base == _key(thinking=None)
    assert base == _key(reasoning_effort=None)
    assert len({_key(reasoning_effort=e) for e in (None, "low", "high", "max")}) == 4
    assert len({base, _key(thinking="enabled"), _key(thinking="disabled")}) == 3
    assert base != _key(model_name="other-model")
    assert base != _key(temperature=0.7)
    assert base != _key(max_tokens=1024)
    assert base != _key(prompt_version="qa-answer-v0-old")
    assert base != _key(endpoint="https://elsewhere.invalid/v4")


def test_message_order_matters():
    a = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
    b = [{"role": "user", "content": "u"}, {"role": "system", "content": "s"}]
    assert _key(messages=a) != _key(messages=b)
    assert prompt_digest(a) != prompt_digest(b)


# --- 读写 ---------------------------------------------------------------


def test_miss_then_hit(tmp_path):
    cache = LLMResponseCache(tmp_path / "c.json")
    key = _key()
    assert cache.get(key) is None
    assert cache.put(key, '{"answer": "x"}') is True
    assert cache.get(key) == '{"answer": "x"}'


def test_empty_text_is_not_cached(tmp_path):
    cache = LLMResponseCache(tmp_path / "c.json")
    assert cache.put("k", "   ") is False
    assert cache.get("k") is None


def test_disabled_cache_reads_and_writes_nothing(tmp_path):
    path = tmp_path / "c.json"
    cache = LLMResponseCache(path, enabled=False)
    assert cache.put("k", "text") is False
    assert cache.get("k") is None
    assert not path.exists()


def test_eviction_keeps_newest(tmp_path):
    cache = LLMResponseCache(tmp_path / "c.json", max_entries=2)
    for index in range(3):
        cache.put(f"k{index}", f"text{index}")
    assert len(cache) == 2
    assert cache.get("k0") is None
    assert cache.get("k2") == "text2"


def test_corrupt_cache_file_does_not_crash(tmp_path):
    path = tmp_path / "c.json"
    path.write_text("{not json", encoding="utf-8")
    cache = LLMResponseCache(path)
    assert cache.get("k") is None
    assert cache.put("k", "text") is True


def test_cache_file_contains_no_credentials(tmp_path):
    path = tmp_path / "c.json"
    cache = LLMResponseCache(path)
    cache.put("k", "answer", model_name="glm", prompt_version=PROMPT_VERSION)
    raw = path.read_text(encoding="utf-8")
    payload = json.loads(raw)
    assert set(payload) == {"schema", "entries"}
    blob = json.dumps(payload, ensure_ascii=False).lower()
    for marker in ("bearer", "authorization", "api_key", "sk-"):
        assert marker not in blob


def test_cache_survives_reload(tmp_path):
    path = tmp_path / "c.json"
    LLMResponseCache(path).put("k", "text")
    assert LLMResponseCache(path).get("k") == "text"
