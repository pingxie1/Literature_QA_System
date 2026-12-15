from src.chunking.packer import _attach_captions
from src.schemas.chunk import BlockType, Chunk

def _chunk(paper_id, chunk_id, block_type, order, block_id, content):
    return Chunk(
        chunk_id=chunk_id,
        paper_id=paper_id,
        content=content,
        block_type=block_type,
        metadata={'level': 'child', 'order': order, 'block_id': block_id},
    )

def test_attach_caption_prefers_following_table_same_paper():
    cap = _chunk('P002', 'P002:c0001', BlockType.TABLE_CAPTION, 10, 'P002:B0010', 'Table 1: Scores')
    table = _chunk('P002', 'P002:c0002', BlockType.TABLE, 11, 'P002:B0011', '| a | b |')
    _attach_captions([cap, table])
    assert table.metadata['caption_text'] == 'Table 1: Scores'
    assert table.metadata['caption_chunk_id'] == 'P002:c0001'
    assert cap.metadata['caption_for'] == 'P002:B0011'

def test_attach_caption_does_not_cross_papers():
    table_a = _chunk('P001', 'P001:c0009', BlockType.TABLE, 50, 'P001:B0050', '| old |')
    cap_b = _chunk('P002', 'P002:c0001', BlockType.TABLE_CAPTION, 1, 'P002:B0001', 'Table 1: New')
    table_b = _chunk('P002', 'P002:c0002', BlockType.TABLE, 2, 'P002:B0002', '| new |')
    _attach_captions([table_a, cap_b, table_b])
    assert 'caption_text' not in table_a.metadata
    assert table_b.metadata.get('caption_text') == 'Table 1: New'

def test_attach_caption_covers_all_table_parts():
    cap = _chunk('P002', 'P002:c0001', BlockType.TABLE_CAPTION, 10, 'P002:B0010', 'Table 6: Ablations')
    t1 = _chunk('P002', 'P002:c0002', BlockType.TABLE, 11, 'P002:B0011', '| part1 |')
    t2 = _chunk('P002', 'P002:c0003', BlockType.TABLE, 11, 'P002:B0011', '| part2 |')
    _attach_captions([cap, t1, t2])
    assert t1.metadata['caption_text'] == 'Table 6: Ablations'
    assert t2.metadata['caption_text'] == 'Table 6: Ablations'