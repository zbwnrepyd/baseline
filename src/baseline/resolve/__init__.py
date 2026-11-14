"""Conservative identity and source resolution."""

import unicodedata
from uuid import NAMESPACE_URL, uuid5

from baseline.domain.models import EntityAliasDTO, EntityDTO
from baseline.domain.ports import Repository

UNRESOLVED_SUBJECTS = {
    "我", "我们", "你", "你们", "他", "她", "它", "他们", "她们", "它们",
    "该公司", "这家公司", "该团队", "一些团队", "有人", "团队", "公司",
}


def _key(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def resolve_document(repo: Repository, document_id: str) -> None:
    document = repo.get_document(document_id)
    if document is None:
        raise LookupError(f"document not found: {document_id}")
    feedback = sorted(repo.list_feedback(), key=lambda item: (item.created_at, item.id))
    origin_feedback = [f for f in feedback if f.target_type == "document"
                       and f.target_id == document_id and f.operation == "set_origin_group"]
    if origin_feedback:
        document.origin_group_id = origin_feedback[-1].payload.get("origin_group_id")
    elif document.origin_hint:
        legacy_id = str(uuid5(NAMESPACE_URL, "baseline:origin:" + _key(document.origin_hint)))
        if document.origin_group_id == legacy_id:
            document.origin_group_id = None
    repo.update_document(document)

    entities = repo.list_entities()
    by_id = {entity.id: entity for entity in entities}
    aliases = repo.list_entity_aliases()
    for claim in repo.list_claims(document_id):
        for field in ("subject", "object"):
            ref = getattr(claim, field)
            if field == "object" and ref.kind in ("text", "unknown"):
                continue
            links = [f for f in feedback if f.target_type == "claim" and f.target_id == claim.id
                     and f.operation == "link_entity"
                     and f.payload.get("role", f.payload.get("field", "subject")) == field]
            if links:
                ref.entity_id = links[-1].payload.get("entity_id")
                linked = by_id.get(ref.entity_id)
                ref.resolved_name = linked.name if linked else None
                continue
            name = (ref.resolved_name or ref.text).strip()
            key = _key(name)
            if key in UNRESOLVED_SUBJECTS:
                ref.entity_id = None
                if field == "subject":
                    claim.review_state = "needs_review"
                continue
            existing = by_id.get(ref.entity_id)
            if existing and (not ref.resolved_name or _key(existing.name) == key):
                ref.resolved_name = existing.name
                continue
            if not key:
                claim.review_state = "needs_review"
                continue
            ids = {entity.id for entity in entities if _key(entity.canonical_key) == key
                   or _key(entity.name) == key}
            ids.update(alias.entity_id for alias in aliases if alias.normalized_alias == key)
            if len(ids) > 1:
                ref.entity_id = None
                claim.review_state = "needs_review"
                continue
            if ids:
                ref.entity_id = next(iter(ids))
                ref.resolved_name = by_id[ref.entity_id].name
            else:
                entity = EntityDTO(name=name, canonical_key=key, kind=ref.kind)
                repo.save_entity(entity)
                entities.append(entity)
                by_id[entity.id] = entity
                ref.entity_id = entity.id
                ref.resolved_name = entity.name
                alias = EntityAliasDTO(entity_id=entity.id, alias=name, normalized_alias=key)
                repo.save_entity_alias(alias)
                aliases.append(alias)
        repo.save_claim(claim)
