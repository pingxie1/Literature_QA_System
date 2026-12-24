"""在未扩展的问题上判定定义意图。先排除引用、结果比较和数据列表。"""
import re
from dataclasses import dataclass
from typing import Literal

from src.generation.citation_validator import _METRIC, _metric_definition_terms
from src.retrieval.entity_strategy import classify_citation_intent


@dataclass(frozen=True)
class DefinitionIntentResult:
    intent: Literal["component_identity", "term_definition", "metric_definition", "none"]
    roles: tuple[str, ...] = ()
    terms: tuple[str, ...] = ()
    reason: str = ""


_ROLES = {
    "retriever": r"检索器|检索组件|\bretriever\b|\bretrieval component\b",
    "generator": r"生成器|生成组件|\bgenerator\b|\bgeneration component\b",
    "encoder": r"编码器|\bencoder\b",
    "reranker": r"重排器|\breranker\b",
}
_NUMBER = re.compile(r"多少|几倍|提升幅度|相比|差距|对比|比较|高于|低于|结果如何|"
                     r"\b(?:how (?:many|much)|difference|versus|vs|compared|improvement)\b|"
                     r"\b(?:accuracy|score|performance|precision|recall) (?:on|for|of|achieved)\b", re.I)
_DEFINE = re.compile(r"是什么|什么是|什么意思|含义|定义|指的是|是指|什么架构|如何计算|怎么计算|计算(?:方式|方法|公式)|"
                     r"\b(?:what (?:is|are)|define|definition of|architecture of|stands? for|calculated|computed)\b", re.I)
_IDENTITY = re.compile(r"是什么|使用(?:了)?(?:什么|哪)|采用(?:了)?(?:什么|哪)|用(?:的)?(?:是)?(?:什么|哪)|"
                       r"基于(?:什么|哪)|哪个模型|(?:what|which) (?:\w+ )?(?:retriever|generator|encoder|reranker)\b", re.I)
_TERM = re.compile(r"[A-Za-z][A-Za-z0-9@+²-]+")
_STOP = set("what which does is the how are definition define of architecture for in on a an and or use "
            "based calculated computed model method metric evaluation stands stand mean".split())


def classify_definition_intent(query: str, *, include_metrics: bool = True) -> DefinitionIntentResult:
    def none(reason):
        return DefinitionIntentResult("none", reason=reason)

    if classify_citation_intent(query) != "none":
        return none("citation")
    if _NUMBER.search(query):
        return none("numeric_or_comparison")
    if re.search(r"数据集|语料库|\bdatasets?\b", query, re.I) and not re.search(r"定义|计算|defined|computed", query, re.I):
        return none("datasets")
    roles = tuple(role for role, pat in _ROLES.items() if re.search(pat, query, re.I))
    terms = tuple(dict.fromkeys(t for t in _TERM.findall(query)
                               if t.lower() not in _STOP and t.lower() not in _ROLES
                               and not re.fullmatch(r"P\d{3}", t, re.I)))
    metrics = _metric_definition_terms(query)
    if metrics is None and _DEFINE.search(query):
        metrics = [m[0] for m in _METRIC.finditer(query)] or None
    if metrics is not None or (_DEFINE.search(query) and re.search(
            r"指标|准确率|召回率|精确率|\b(?:accuracy|precision|recall|exact match|EM|F1|BLEU|metrics?)\b", query, re.I)):
        if not include_metrics:
            return none("metrics_disabled")
        targets = tuple(metrics or terms) or tuple(re.findall(r"准确率|召回率|精确率", query))
        if not targets:
            return none("missing_metric")
        return DefinitionIntentResult("metric_definition", ("metric",), targets, "metric")
    if roles and _IDENTITY.search(query) and not re.search(r"架构|architecture of|双编码器|bi-encoder", query, re.I):
        return DefinitionIntentResult("component_identity", roles, terms, "role_selection")
    if not terms and _DEFINE.search(query):
        terms = tuple(re.findall(r"双编码器|稠密段落检索|检索增强生成|序列到序列", query))
    if _DEFINE.search(query) and terms:
        return DefinitionIntentResult("term_definition", (), terms, "named_term")
    return none("no_definition")