"""Structured result schema returned by the campaign planner agent."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


MetricStatus = Literal["confirmed", "pending", "unavailable", "partial_window", "projected"]


class ScopeRef(BaseModel):
    scope_id: str


class Metric(BaseModel):
    name: str
    value: float | int | None
    unit: str
    status: MetricStatus


class SecondaryMetric(Metric):
    operator: Literal["<=", ">="]
    limit: float
    meets_limit: bool | None


class DecisionMetric(BaseModel):
    ad_variant_id: str
    scope: ScopeRef
    spend_usd: float | None = None
    qualifying_outcomes: int | None = None
    primary: Metric
    secondary: SecondaryMetric


class Allocation(BaseModel):
    ad_variant_id: str
    scope: ScopeRef
    allocation_usd: float


class CreativeRecommendation(BaseModel):
    ad_variant_id: str | None
    element: str
    proposed_change: str
    reference: str | None = None


class Comparison(BaseModel):
    status: Literal["analyzed", "proposed"]
    comparison_id: str | None
    arms: list[str]
    varied: list[str]
    held_fixed: list[str]
    finding: str | None = None
    decision_rule: str | None = None
    estimated_cost_usd: float | None = None
    available_for_test_usd: float | None = None
    fits_budget: bool | None = None
    fits_deadline: bool | None = None


class EvidenceRef(BaseModel):
    source_id: str
    detail: str


class CampaignPlan(BaseModel):
    case_id: str
    allocations: list[Allocation] = Field(default_factory=list)
    unallocated_budget_usd: float
    decision_metrics: list[DecisionMetric] = Field(default_factory=list)
    creative_recommendations: list[CreativeRecommendation] = Field(default_factory=list)
    comparisons: list[Comparison] = Field(default_factory=list)
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    rationale: str
