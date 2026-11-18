import json

import httpx

from baseline.ingest import import_text
from baseline.store.sqlite import SQLiteRepository


def test_comment_boundary_keeps_body_discussion_and_preserves_coordinates(tmp_path):
    text = ('正文报道：鱼皮制作插件来隐藏评论账号。\n\n图片\n\n'
            '```js\nconst emoji = "🙈"\n```\n\n留言 12\n\n读者甲\n广东\n昨天\n3\n'
            '我做了工具。\n\n作者乙\n作者\n昨天\n给工具补充说明。\n')
    doc = import_text(SQLiteRepository(tmp_path / 'db.sqlite'), '正文', text)
    assert doc.raw_text == doc.normalized_text == text
    assert doc.cleaning_version
    assert any(s.kind == 'body' and '隐藏评论账号' in text[s.start:s.end]
               for s in doc.source_segments)
    assert any(s.kind == 'body' and '🙈' in text[s.start:s.end] for s in doc.source_segments)
    assert any(s.kind == 'boilerplate' and text[s.start:s.end].strip() == '图片'
               for s in doc.source_segments)
    comments = [s for s in doc.source_segments if s.kind == 'comment']
    assert any(s.speaker == '读者甲' and '我做了工具' in text[s.start:s.end] for s in comments)
    assert all(text[s.start:s.end] for s in doc.source_segments)


def test_comment_word_and_short_code_are_not_removed(tmp_path):
    text = '评论是这篇文章讨论的主题。\n\n北京\n\n昨天发布的程序只有1KB。\n\nprint(1)'
    doc = import_text(SQLiteRepository(tmp_path / 'db.sqlite'), '短文', text)
    assert all(s.kind == 'body' for s in doc.source_segments)


def test_live_extract_omits_comments_but_locates_quote_in_original(tmp_path):
    from baseline.extract.provider import CompatibleExtractor

    text = '甲公司\n\n上线工具。\n\n留言 2\n\n读者甲\n广东\n昨天\n做了另一个工具。\n\n读者乙\n北京\n昨天\n很好。'
    doc = import_text(SQLiteRepository(tmp_path / 'db.sqlite'), '正文', text)
    requests = []
    payload = {'claims': [{'subject': {'text': '甲公司'}, 'predicate': '上线',
                           'object': {'text': '工具'}, 'evidence': {'quote': '甲公司 上线工具。'}}],
               'case_drafts': []}

    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200, json={'choices': [{'message': {'content': json.dumps(payload)}}]})

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = CompatibleExtractor(base_url='https://example.test/v1', model='model', client=client,
                                     source_segments=doc.source_segments).extract(doc.id, text)
    assert '做了另一个工具' not in requests[0]['messages'][1]['content']
    claim = result.claims[0]
    assert claim.evidence.quote == '甲公司\n\n上线工具。'
    assert text[claim.evidence.start:claim.evidence.end] == claim.evidence.quote
    assert claim.source_section == 'body'


def test_paragraph_identity_resolves_repeated_quote_and_rejects_character_edits():
    from baseline.extract.provider import parse_result

    text = '甲上线工具。\n\n甲上线工具。'
    payload = {'claims': [{'subject': {'text': '甲'}, 'predicate': '上线', 'object': {'text': '工具'},
                           'evidence': {'quote': '甲上线工具。', 'paragraph_id': 'p8'}}], 'case_drafts': []}
    result = parse_result(payload, 'doc', text, 'test', 'test', paragraphs={'p8': (8, len(text))})
    assert result.claims[0].evidence.start == 8
    payload['claims'][0]['evidence']['quote'] = '甲未上线工具。'
    result = parse_result(payload, 'doc', text, 'test', 'test', paragraphs={'p8': (8, len(text))})
    assert result.claims[0].review_state == 'needs_review'


def test_quote_cannot_cross_an_excluded_region():
    from baseline.domain.models import SourceSegment
    from baseline.extract.provider import parse_result

    text = '甲上线工具。图片读者声称收入翻倍。'
    payload = {'claims': [{'subject': {'text': '甲'}, 'predicate': '收入', 'object': {'text': '翻倍'},
                           'evidence': {'quote': text}}], 'case_drafts': []}
    result = parse_result(payload, 'doc', text, 'test', 'test',
                          source_segments=[SourceSegment(start=0, end=6, kind='body')])
    assert result.claims[0].review_state == 'needs_review'


def test_explicit_comment_selection_keeps_speaker_without_promoting_origin(tmp_path):
    from baseline.extract.provider import CompatibleExtractor

    text = '正文。\n\n留言 2\n\n读者甲\n广东\n昨天\n我做了工具。\n\n读者乙\n北京\n昨天\n很好。'
    doc = import_text(SQLiteRepository(tmp_path / 'db.sqlite'), '正文', text)
    comment = next(s for s in doc.source_segments if s.speaker == '读者甲')
    output = {'claims': [{'subject': {'text': '我', 'resolved_name': '读者甲'}, 'predicate': '做了',
                          'object': {'text': '工具'}, 'evidence': {'quote': '我做了工具。'}}], 'case_drafts': []}
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(
        200, json={'choices': [{'message': {'content': json.dumps(output)}}]}))) as client:
        result = CompatibleExtractor(base_url='https://example.test', model='test', client=client,
                                     source_segments=doc.source_segments,
                                     include_comment_starts=[comment.start]).extract(doc.id, text)
    assert result.claims[0].source_section == 'comment'
    assert result.claims[0].speaker == '读者甲'
    assert doc.origin_group_id is None


def test_paragraph_citations_restore_continuous_source_including_media_placeholder():
    from baseline.domain.models import SourceSegment
    from baseline.extract.provider import parse_result

    text = '水世界。\n图片\n一共97K。'
    segments = [SourceSegment(start=0, end=5, kind='body'),
                SourceSegment(start=5, end=8, kind='boilerplate'),
                SourceSegment(start=8, end=len(text), kind='body')]
    payload = {'claims': [{'subject': {'text': '水世界'}, 'predicate': '大小为', 'object': {'text': '97K'},
                           'evidence': {'paragraph_ids': ['p0', 'p8']}}], 'case_drafts': []}
    result = parse_result(payload, 'doc', text, 'test', 'test', paragraphs={'p0': (0, 5), 'p8': (8, len(text))},
                          source_segments=[segments[0], segments[2]], all_segments=segments)
    assert result.claims[0].evidence.quote == text
    assert result.claims[0].source_section == 'body'
    assert result.claims[0].review_state == 'auto'
    segments[1].kind = 'comment'
    result = parse_result(payload, 'doc', text, 'test', 'test', paragraphs={'p0': (0, 5), 'p8': (8, len(text))},
                          source_segments=[segments[0], segments[2]], all_segments=segments)
    assert result.claims[0].review_state == 'needs_review'


def test_unlisted_comment_locations_do_not_leak_or_inherit_previous_speaker():
    from baseline.ingest.cleaning import segment_text

    text = '正文。\n\n留言 2\n读者甲\n广东\n昨天\n甲的工具。\n\n读者乙\n印度\n昨天\n乙的工具。'
    segments = segment_text(text)
    second = next(s for s in segments if '乙的工具' in text[s.start:s.end])
    assert second.kind == 'comment' and second.speaker == '读者乙'
    only = '留言 1\n读者甲\n印度\n昨天\n我已推出工具。'
    assert all(s.kind == 'comment' for s in segment_text(only))
    ambiguous = '正文。\n\n留言 2\n读者甲\n广东\n昨天\n甲的工具。\n\n未识别发言者\n日期缺失\n乙的工具。'
    unknown = next(s for s in segment_text(ambiguous) if '乙的工具' in ambiguous[s.start:s.end])
    assert unknown.speaker is None


def test_longer_code_fence_and_damaged_comment_are_preserved_and_flagged():
    from baseline.ingest.cleaning import segment_text

    code = '````markdown\n```\n图片\n```\n````'
    assert all(s.kind == 'body' for s in segment_text(code))
    text = '留言 1\n读者甲\n广东\n昨天\n乱码�内容'
    damaged = next(s for s in segment_text(text) if '�' in text[s.start:s.end])
    assert damaged.kind == 'comment' and '替换字符' in damaged.reason


def test_comment_header_blank_lines_keep_identity_until_its_content():
    from baseline.ingest.cleaning import segment_text

    text = '正文。\n\n留言1\n\n读者甲\n\n广东\n\n昨天\n\n我做了工具。'
    comment = next(s for s in segment_text(text) if '我做了工具' in text[s.start:s.end])
    assert comment.kind == 'comment' and comment.speaker == '读者甲'


def test_overlapping_quote_occurrences_are_ambiguous_even_after_whitespace_recovery():
    from baseline.extract.provider import parse_result

    text = '甲上线。甲上线。甲上线。'
    for quote in ('甲上线。甲上线。', '甲上线。 甲上线。'):
        payload = {'claims': [{'subject': {'text': '甲'}, 'predicate': '上线', 'object': {'text': '工具'},
                               'evidence': {'quote': quote}}], 'case_drafts': []}
        assert parse_result(payload, 'doc', text, 'test', 'test').claims[0].review_state == 'needs_review'


def test_numeric_comment_content_does_not_extend_speaker_to_unknown_paragraph():
    from baseline.ingest.cleaning import segment_text

    text = '正文。\n\n留言2\n读者甲\n广东\n昨天\n666\n\n未识别发言者\n日期缺失\n乙的工具。'
    unknown = next(s for s in segment_text(text) if '乙的工具' in text[s.start:s.end])
    assert unknown.speaker is None
