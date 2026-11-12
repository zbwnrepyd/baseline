import json

import httpx

from baseline.domain.models import ExtractionResult


class CompatibleExtractor:
    """Extract sourced claims through a configured OpenAI-compatible endpoint."""

    def __init__(
        self,
        *,
        base_url: str,
        model: str,
        api_key: str = "",
        client: httpx.Client | None = None,
        prompt_version: str = "v1",
    ):
        if not base_url or not model:
            raise ValueError("MODEL_BASE_URL and MODEL_NAME are required for live extraction")
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.client = client
        self.prompt_version = prompt_version

    def extract(self, document_id: str, text: str) -> ExtractionResult:
        prompt = (
            "从原文抽取有证据的陈述与行动案例。陈述不是已验证事实。"
            "只输出JSON对象：claims为数组，每项含subject:{text},predicate,object:{text},"
            "evidence:{quote}，可选claim_kind、modality、event_time、qualifiers、"
            "causal_relation；case_drafts为数组，每项含subject_text、action、"
            "pattern_text和claim_refs:[{claim_index,role}]。role为action、context、"
            "outcome或counter，每个案例至少引用一个action。没有行动时返回空案例数组。"
            "引句必须逐字来自原文；不要将时间先后表述成因果。"
        )
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        request = {
            "model": self.model,
            "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": text}],
            "response_format": {"type": "json_object"},
        }
        if self.client:
            response = self.client.post(
                f"{self.base_url}/chat/completions", headers=headers, json=request, timeout=90
            )
        else:
            with httpx.Client(timeout=90) as client:
                response = client.post(
                    f"{self.base_url}/chat/completions", headers=headers, json=request
                )
        response.raise_for_status()
        try:
            payload = json.loads(response.json()["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("model returned an invalid extraction response") from exc
        if not isinstance(payload, dict):
            raise TypeError("model extraction must be a JSON object")
        payload["document_id"] = document_id
        payload["extractor_id"] = self.model
        payload["prompt_version"] = self.prompt_version
        for claim in payload.get("claims", []):
            claim["document_id"] = document_id
            evidence = claim.get("evidence", {})
            quote = evidence.get("quote", "")
            if isinstance(quote, str) and quote:
                start = text.find(quote)
                unique = start >= 0 and text.find(quote, start + 1) == -1
                evidence["start"] = start if unique else None
                evidence["end"] = start + len(quote) if unique else None
        return ExtractionResult.model_validate(payload)
