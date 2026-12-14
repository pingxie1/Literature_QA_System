"""把模型输出解析成答案草稿。引用是否真实由校验器决定。"""

from __future__ import annotations

import json
import re

from src.schemas.answer import AnswerResult, AnswerStatus


def parse_answer(response: str, *, question: str, mode: str) -> AnswerResult:
    """解析 JSON 或普通文本。解析失败时保留原文，状态先标为 answered，交给引用校验降级。"""

    payload = _load_json(response)
    if payload is None:
        return AnswerResult(
            question=question,
            answer=response.strip(),
            citations=[],
            evidence_ids=_loose_ids(response),
            retrieval_results=[],
            status=AnswerStatus.ANSWERED,
            mode=mode,
            notice="模型输出不是 JSON，引用将只保留能对上证据的部分。",
        )
    status = str(payload.get("status") or AnswerStatus.ANSWERED)
    if status not in {AnswerStatus.ANSWERED, AnswerStatus.INSUFFICIENT, AnswerStatus.ERROR}:
        status = AnswerStatus.ANSWERED
    evidence_ids = [str(item) for item in payload.get("evidence_ids") or []]
    return AnswerResult(
        question=question,
        answer=str(payload.get("answer") or "").strip(),
        citations=[],
        evidence_ids=evidence_ids,
        retrieval_results=[],
        status=status,
        mode=mode,
    )


def is_json_payload(response: str) -> bool:
    """响应是否是可解析的 JSON 对象。缓存只收这种：纯文本兜底不重复固化。"""

    return _load_json(response) is not None


def _load_json(response: str) -> dict | None:
    text = response.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL)
    if fenced:
        text = fenced.group(1)
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            payload = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    return payload if isinstance(payload, dict) else None


def _loose_ids(response: str) -> list[str]:
    return re.findall(r"\[([^\[\]\n]{3,80})\]", response)
