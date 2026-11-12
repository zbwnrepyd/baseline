"""Conservative identity and source resolution."""

import unicodedata
from uuid import NAMESPACE_URL, uuid5

from baseline.domain.models import EntityAliasDTO, EntityDTO
from baseline.domain.ports import Repository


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
    aliases = repo.list_entity_aliases()
    for claim in repo.list_claims(document_id):
        for field in ("subject", "object"):
            ref = getattr(claim, field)
            if field == "object" and ref.kind in ("text", "unknown"):
                continue
            links = [f for f in feedback if f.target_type == "claim" and f.target_id == claim.id
                     and f.operation == "link_entity" and f.payload.get("field", "subject") == field]
            if links:
                ref.entity_id = links[-1].payload.get("entity_id")
                continue
            if ref.entity_id:
                continue
            key = _key(ref.text)
            if not key:
                claim.review_state = "needs_review"
                continue
            ids = {entity.id for entity in entities if _key(entity.canonical_key) == key
                   or _key(entity.name) == key}
            ids.update(alias.entity_id for alias in aliases if alias.normalized_alias == key)
            if len(ids) > 1:
                claim.review_state = "needs_review"
                continue
            if ids:
                ref.entity_id = next(iter(ids))
            else:
                entity = EntityDTO(name=ref.text.strip(), canonical_key=key, kind=ref.kind)
                repo.save_entity(entity)
                entities.append(entity)
                ref.entity_id = entity.id
                alias = EntityAliasDTO(entity_id=entity.id, alias=ref.text, normalized_alias=key)
                repo.save_entity_alias(alias)
                aliases.append(alias)
        repo.save_claim(claim)
