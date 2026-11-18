from fastapi.testclient import TestClient

from baseline.api.server import create_app
from baseline.domain.models import (
    CaseDTO,
    ClaimDTO,
    EntityAliasDTO,
    EntityDTO,
    EntityRef,
    Evidence,
    ExtractionResult,
)
from baseline.services.query import QueryService
from baseline.store.sqlite import SQLiteRepository


class MeaningEmbedder:
    def __init__(self):
        self.calls = []

    def encode(self, texts):
        self.calls.append(list(texts))
        return [[1.0, 0.0] if ('流程封装' in text or text == '可复用工作流产品') else [0.0, 1.0] for text in texts]


def seed(repo, name, action, *, status='actual'):
    from baseline.services.commands import CommandService

    doc = CommandService(repo).import_document(text=f'{name}{action}。')
    claim = ClaimDTO(document_id=doc.id, subject=EntityRef(text=name, entity_id=name), predicate=action,
                     object=EntityRef(text='工具'), event_status=status,
                     evidence=Evidence(quote=doc.normalized_text))
    claim_id = repo.save_extraction(ExtractionResult(document_id=doc.id, claims=[claim]))[0]
    case = CaseDTO(primary_entity_id=name, subject_name=name, action=action, action_claim_ids=[claim_id])
    repo.save_case(case)
    return doc, claim_id, case


def test_related_search_ranks_exact_then_similar_without_duplicate_and_does_not_write(tmp_path):
    repo = SQLiteRepository(tmp_path / 'db.sqlite')
    _, _, similar = seed(repo, '创作者', '流程封装')
    _, _, exact = seed(repo, '公司', '可复用工作流产品')
    _, _, irrelevant = seed(repo, '店铺', '搬迁地址')
    embedder = MeaningEmbedder()
    client = TestClient(create_app(repository=repo, embedder=embedder))
    revision = repo.discovery_revision()
    first = client.get('/api/library/cases', params={'query': '可复用工作流产品', 'search_mode': 'related', 'limit': 1}).json()
    second = client.get('/api/library/cases', params={'query': '可复用工作流产品', 'search_mode': 'related', 'limit': 1, 'offset': 1}).json()
    assert first['total'] == second['total'] == 2
    assert first['items'][0]['id'] == exact.id and first['items'][0]['match_kind'] == 'keyword'
    assert second['items'][0]['id'] == similar.id and second['items'][0]['match_kind'] == 'similar'
    assert irrelevant.id not in [x['id'] for x in first['items'] + second['items']]
    assert len(embedder.calls[-1]) == 1  # unchanged record vectors are reused across pages
    assert repo.discovery_revision() == revision


def test_related_search_filters_before_ranking_and_searches_beyond_first_page(tmp_path):
    repo = SQLiteRepository(tmp_path / 'db.sqlite')
    for i in range(24):
        seed(repo, f'其他主体{i}', '搬迁地址')
    doc, claim_id, case = seed(repo, '目标主体', '流程封装', status='planned')
    embedder = MeaningEmbedder()
    service = QueryService(repo, embedder=embedder)
    matches = service.browse_library('claims', '可复用工作流产品', 20, 0, search_mode='related')
    assert [c.id for c in matches.items] == [claim_id]
    filtered = service.browse_library('claims', '可复用工作流产品', 20, 0, search_mode='related', event_status='actual')
    assert filtered.total == 0
    found = service.browse_library('cases', '可复用工作流产品', 20, 0, search_mode='related', document_id=doc.id, entity_id='目标主体')
    assert [c.id for c in found.items] == [case.id]


def test_related_search_alias_and_cache_invalidation(tmp_path):
    repo = SQLiteRepository(tmp_path / 'db.sqlite')
    _, claim_id, case = seed(repo, '京东', '流程封装')
    repo.save_entity(EntityDTO(id='京东', name='京东', canonical_key='京东', kind='company'))
    repo.save_entity_alias(EntityAliasDTO(entity_id='京东', alias='JD', normalized_alias='jd'))
    embedder = MeaningEmbedder()
    service = QueryService(repo, embedder=embedder)
    result = service.browse_library('cases', 'JD', 20, 0, search_mode='related')
    assert result.items[0].id == case.id and result.items[0].match_kind == 'keyword'
    service.browse_library('claims', '可复用工作流产品', 20, 0, search_mode='related')
    claim = repo.get_claim(claim_id)
    claim.predicate = '搬迁地址'
    claim.evidence.quote = '搬迁地址'
    repo.save_claim(claim)
    assert service.browse_library('claims', '可复用工作流产品', 20, 0, search_mode='related').total == 0
    assert len(embedder.calls[-1]) == 2


def test_keyword_and_empty_queries_skip_embedder_and_related_failure_keeps_keyword_matches(tmp_path):
    class Unavailable:
        def encode(self, texts):
            raise RuntimeError('model unavailable')

    repo = SQLiteRepository(tmp_path / 'db.sqlite')
    _, _, case = seed(repo, '京东', '流程封装')
    client = TestClient(create_app(repository=repo, embedder=Unavailable()))
    assert client.get('/api/library/cases').json()['total'] == 1
    exact = client.get('/api/library/cases', params={'query': '京东'}).json()
    assert exact['total'] == 1 and not exact.get('search_warning')
    seed(repo, '其他公司', '搬迁地址')
    related = client.get('/api/library/cases', params={'query': '京东', 'search_mode': 'related'}).json()
    assert related['items'][0]['id'] == case.id
    assert related.get('search_warning')
    assert client.get('/api/library/documents', params={'search_mode': 'related'}).status_code == 400


def test_known_entity_query_matches_action_participants_without_semantic_expansion(tmp_path):
    class MustNotEncode:
        def encode(self, texts):
            raise AssertionError('known entity query must not load a semantic model')

    repo = SQLiteRepository(tmp_path / 'db.sqlite')
    _, _, owned = seed(repo, '京东', '流程封装')
    _, partner_claim, partner = seed(repo, '合作方', '签署合作')
    seed(repo, '京东工业', '流程封装')
    repo.save_entity(EntityDTO(id='京东', name='京东', canonical_key='京东', kind='company'))
    repo.save_entity_alias(EntityAliasDTO(entity_id='京东', alias='JD', normalized_alias='jd'))
    claim = repo.get_claim(partner_claim)
    claim.object = EntityRef(text='京东', entity_id='京东', kind='company')
    repo.save_claim(claim)
    service = QueryService(repo, embedder=MustNotEncode())
    result = service.browse_library('cases', 'JD', 20, 0, search_mode='related')
    assert {item.id for item in result.items} == {owned.id, partner.id}
    assert all(item.match_kind == 'keyword' for item in result.items)
    claim.object = EntityRef(text='京东', kind='company')
    repo.save_claim(claim)
    assert {item.id for item in service.browse_library('cases', 'JD', 20, 0, search_mode='related').items} == {owned.id, partner.id}


def test_case_related_search_includes_action_evidence_not_just_case_title(tmp_path):
    repo = SQLiteRepository(tmp_path / 'db.sqlite')
    _, claim_id, case = seed(repo, '创作者', '发布工具')
    claim = repo.get_claim(claim_id)
    claim.evidence.quote = '我把日常写作流程封装成自动化工具。'
    repo.save_claim(claim)
    service = QueryService(repo, embedder=MeaningEmbedder())
    result = service.browse_library('cases', '可复用工作流产品', 20, 0, search_mode='related')
    assert [item.id for item in result.items] == [case.id]
    claim.evidence.quote = '改为只记录地址搬迁。'
    repo.save_claim(claim)
    assert service.browse_library('cases', '可复用工作流产品', 20, 0, search_mode='related').total == 0
