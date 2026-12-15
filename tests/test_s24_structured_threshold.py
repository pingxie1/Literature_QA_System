from src.chunking.packer import pack_children
from src.config.settings import load_config

def _block(order, content, block_type='table_caption'):
    return {
        'order': order,
        'block_type': block_type,
        'content': content,
        'section': 'S',
        'section_path': ['S'],
        'section_instance_id': 's0001',
        'zone': 'body',
        'page': None,
        'paper_id': 'PX01',
        'paper_title': 'T',
        'block_id': f'PX01:B{order:04d}',
    }

def test_structured_short_caption_is_indexable_at_60():
    cfg = load_config().chunking.model_dump()
    assert cfg['min_indexable_chars_structured'] == 60
    children = pack_children([_block(1, 'Table 4: Human assessments.' )], cfg)  # 27 chars? make longer
    # 67-char like P002:c0090
    content = 'Table 5: Ratio of distinct to total tri-grams for generation tasks.'
    assert len(content) >= 60
    children = pack_children([_block(1, content)], cfg)
    assert children[0].metadata['indexable'] is True
    short = 'Table X: hi'
    children = pack_children([_block(2, short)], cfg)
    assert len(short) < 60
    assert children[0].metadata['indexable'] is False