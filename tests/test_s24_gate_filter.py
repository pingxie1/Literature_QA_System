from src.generation.citation_validator import _SENTENCE_SPLIT, _grounded_sentences
from src.retrieval.index_text import filter_indexable
from src.schemas.chunk import BlockType, Chunk

def test_sentence_split_cuts_chinese_semicolon_only():
    text = '开放域用 Exact Match；FEVER 用 label accuracy。'
    parts = [p.strip() for p in _SENTENCE_SPLIT.split(text) if p.strip()]
    assert len(parts) == 2
    assert 'Exact Match' in parts[0]
    assert 'label accuracy' in parts[1]
    cite = 'Prior work (Lewis, 2019; Karpukhin, 2020) reports Exact Match.'
    cite_parts = [p.strip() for p in _SENTENCE_SPLIT.split(cite) if p.strip()]
    assert len(cite_parts) == 1

def test_chinese_semicolon_preserves_grounded_half():
    answer = '开放域问答使用 Exact Match；FEVER 的 F1 为 44.9。'
    evidence = 'We report Exact Match (EM) scores.'
    kept, kept_sents, unsupported = _grounded_sentences(answer, evidence)
    assert 'Exact Match' in kept
    assert '44.9' not in kept

def test_filter_indexable_requires_explicit_true():
    a = Chunk(chunk_id='P1:c1', paper_id='P1', content='x'*200, block_type=BlockType.PARAGRAPH, metadata={})
    b = Chunk(chunk_id='P1:c2', paper_id='P1', content='y'*200, block_type=BlockType.PARAGRAPH, metadata={'indexable': False})
    c = Chunk(chunk_id='P1:c3', paper_id='P1', content='z'*200, block_type=BlockType.PARAGRAPH, metadata={'indexable': True})
    out = filter_indexable([a, b, c])
    assert [x.chunk_id for x in out] == ['P1:c3']