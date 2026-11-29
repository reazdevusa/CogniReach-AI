"""Structured output contracts for the cognitive agents."""
from __future__ import annotations

from pydantic import BaseModel, Field


class CitedEvidence(BaseModel):
    claim: str = Field(description="The factual claim the agent is making")
    source_excerpt: str = Field(
        description="VERBATIM excerpt copied from the provided source data that proves the claim"
    )


class GapFinding(BaseModel):
    gap_type: str = Field(description="e.g. missing_ai_workflow, manual_process, tech_gap, ops_inefficiency")
    title: str
    description: str
    quantified_impact: str = Field(description="Estimated business impact with units, or 'unquantifiable'")
    evidence: list[CitedEvidence] = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)


class GapAnalysisResult(BaseModel):
    gaps: list[GapFinding]
    summary: str


class PitchOutput(BaseModel):
    icebreaker: str = Field(description="1-2 sentences referencing a VERIFIED post/news item supplied in context")
    gap_observation: str = Field(description="Quantified inefficiency tied to a verified gap")
    soft_cta: str = Field(description="Low-friction invitation to review a custom audit or demo video")
    subject: str = Field(default="", description="Email subject (cold_email channel only)")
    full_body: str
    evidence_refs: list[str] = Field(description="List of source_excerpt strings actually used")


class SentimentResult(BaseModel):
    label: str = Field(description="positive | info_requested | objection | not_interested | neutral | out_of_office")
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str
    suggested_action: str = Field(description="pause_sequence | notify_human | book_call | nurture | unsubscribe")


class NeedScoreOutput(BaseModel):
    """Prospect Scout's verdict on a discovered candidate."""
    need_score: int = Field(ge=0, le=100, description="How badly they need the offered product")
    reasoning: str = Field(description="1-2 sentence plain-English read on their situation")
    top_signal: str = Field(default="", description="The single strongest need signal detected")


class InviteOutput(BaseModel):
    """A personalized invitation letter written for one discovered prospect."""
    subject: str = Field(description="Short, human subject line — no clickbait")
    body: str = Field(description="The full invitation letter, max 170 words")
