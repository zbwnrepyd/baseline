"""Explicitly fictional fixtures for demonstrating the document-to-pattern flow."""

from dataclasses import dataclass
from typing import Any

from baseline.discovery import ReviewResult
from baseline.domain.models import CaseDTO, PatternStatement


@dataclass(frozen=True)
class DemoRecord:
    title: str
    text: str
    source_url: str
    origin_group_id: str
    fixture: dict[str, Any]


_PATTERN_TEXT = "发布免费工具满足具体需求，让潜在用户接触产品"


def demo_records() -> list[DemoRecord]:
    """Return fresh fictional documents and explicitly simulated extraction outputs."""
    samples = [
        ("云杉盒子", "预算计算器", "记录了新增注册用户", "新增注册用户"),
        ("星湾工坊", "排班计算器", "报告了新增试用用户", "新增试用用户"),
        ("青屿软件", "报价模板", "报告了新增付费用户", "新增付费用户"),
        ("纸鸢工具", "项目计划模板", "报告付费用户数没有增长", "付费用户数没有增长"),
    ]
    records = []
    for index, (company, tool, outcome, outcome_object) in enumerate(samples, start=1):
        action_quote = f"{company}发布了免费{tool}"
        outcome_quote = f"{company}{outcome}"
        origin = f"demo-origin-{index}"
        records.append(
            DemoRecord(
                title=f"【虚构演示】{company}的免费工具",
                text=f"【虚构演示资料】{action_quote}。随后，{outcome_quote}。",
                source_url=f"https://example.invalid/baseline-demo/{index}",
                origin_group_id=origin,
                fixture={
                    "origin_hint": origin,
                    "claims": [
                        {
                            "subject": {"text": company, "kind": "company"},
                            "predicate": "发布",
                            "object": {"text": f"免费{tool}", "kind": "text"},
                            "claim_kind": "event",
                            "modality": "reported",
                            "event_status": "actual",
                            "evidence": {"quote": action_quote},
                        },
                        {
                            "subject": {"text": company, "kind": "company"},
                            "predicate": "报告",
                            "object": {"text": outcome_object, "kind": "text"},
                            "claim_kind": "statement",
                            "modality": "reported",
                            "causal_relation": "none",
                            "event_status": "actual",
                            "evidence": {"quote": outcome_quote},
                        },
                    ],
                    "case_drafts": [
                        {
                            "subject_text": company,
                            "action": f"发布免费{tool}",
                            "target": "有具体需求的潜在用户",
                            "mechanism_text": "通过实用工具让潜在用户接触产品",
                            "outcome_summary": outcome,
                            "pattern_text": _PATTERN_TEXT,
                            "claim_refs": [
                                {"claim_index": 0, "role": "action"},
                                {"claim_index": 1, "role": "outcome"},
                            ],
                        }
                    ],
                },
            )
        )
    return records


class DemoEmbedder:
    """Deterministic fixture vectors, never a general semantic model."""

    def encode(self, texts):
        vectors = []
        known = {f"主体类型：company\n动作：发布\n对象：{record.fixture['claims'][0]['object']['text']}"
                 for record in demo_records()}
        for text in texts:
            if text not in known:
                raise ValueError("no demo fixture embedding configured for this text")
            vectors.append([1.0, 0.0])
        return vectors


class DemoReviewer:
    """Fixture review for this known fictional example; not a model assessment."""

    def review(self, cases: list[CaseDTO]) -> ReviewResult:
        expected = {record.fixture["claims"][0]["subject"]["text"] for record in demo_records()}
        if not cases or any(case.subject_name not in expected for case in cases):
            raise ValueError("no demo fixture review configured for these cases")
        return ReviewResult(
            name="【演示】免费工具触达潜在用户",
            summary="演示数据：虚构案例展示以免费工具接触潜在用户，结果未经真实模型复核。",
            mechanism="为具体需求提供免费工具，使潜在用户接触产品。",
            accepted=True,
            conditions=["目标用户存在可通过工具满足的具体需求"],
            tags=["演示数据", "免费工具"],
            statement=PatternStatement(actor="软件企业", action="发布免费工具", target="潜在用户",
                                       text="软件企业发布免费工具，让有具体需求的潜在用户接触产品。"),
            supporting_claim_ids={case.id: case.action_claim_ids for case in cases},
        )
