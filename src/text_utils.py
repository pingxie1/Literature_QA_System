"""中英文混合的轻量分词，供 BM25 与哈希向量共用。不是正式 Embedding。"""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata

_LATIN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)?", re.IGNORECASE)
_CJK = re.compile(r"[\u4e00-\u9fff]")
_WHITESPACE = re.compile(r"\s+")
_INVISIBLE = {0x200B: None, 0x200C: None, 0x200D: None, 0xFEFF: None}


def normalize_for_match(text: str) -> str:
    """比对用归一化：只动空白、兼容字符与不可见字符，不动语义字符。

    必须对「原文」与「证据 quote」使用同一函数，否则子串校验会出现假阴性。
    """

    if not text:
        return ""
    normalized = unicodedata.normalize("NFKC", text).translate(_INVISIBLE)
    return _WHITESPACE.sub(" ", normalized).strip()


def tokenize(text: str) -> list[str]:
    """拉丁词用词面，汉字用单字。大小写不敏感。"""

    if not text:
        return []
    lowered = text.lower()
    tokens = _LATIN.findall(lowered)
    tokens.extend(_CJK.findall(lowered))
    return tokens


def sha_bucket(token: str, dimension: int) -> tuple[int, float]:
    digest = hashlib.sha256(token.encode("utf-8")).digest()
    index = int.from_bytes(digest[:4], "little") % dimension
    sign = 1.0 if digest[4] % 2 == 0 else -1.0
    return index, sign


def l2_normalize(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(value * value for value in vector))
    if norm == 0:
        return vector
    return [value / norm for value in vector]


def cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return dot / (left_norm * right_norm)
