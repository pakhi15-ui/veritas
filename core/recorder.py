"""
TraceRecorder
=============
The interface an agent (or the LangGraph node wrapping it) actually calls
while reasoning. Design goal: recording a decision should be nearly as
cheap as a log statement, but produce a structured, replayable trace.

Usage pattern inside an agent node:

    recorder = TraceRecorder(store, agent_id="triage_sentinel")

    trace = recorder.start_decision(parent_trace_id=prev_trace_id)
    trace.add_observation("tool:ticket_db", "3 open P1 tickets found")
    trace.add_candidate("escalate", {"priority": "P1"}, confidence=0.9)
    trace.add_candidate("auto_close", {}, confidence=0.1,
                         rejected_reason="insufficient evidence to close")
    trace.choose("escalate", {"priority": "P1"})

    trace_id = await recorder.commit(trace)
"""

from __future__ import annotations

from typing import Any, Optional

from .models import CandidateAction, DecisionOutcome, DecisionTrace, Observation
from .trace_store import TraceStore


class TraceBuilder:
    """Mutable helper for assembling a DecisionTrace step by step."""

    def __init__(self, agent_id: str, parent_trace_id: Optional[str] = None):
        self._trace = DecisionTrace(agent_id=agent_id, parent_trace_id=parent_trace_id)

    def add_observation(self, source: str, summary: str,
                         relevance: float = 1.0, raw_ref: Optional[str] = None) -> "TraceBuilder":
        self._trace.observations.append(
            Observation(source=source, content_summary=summary,
                        relevance_score=relevance, raw_ref=raw_ref)
        )
        return self

    def set_reasoning(self, summary: str) -> "TraceBuilder":
        self._trace.reasoning_summary = summary
        return self

    def add_candidate(self, action_type: str, parameters: dict[str, Any],
                       confidence: float = 0.0, risk: float = 0.0,
                       rejected_reason: Optional[str] = None) -> "TraceBuilder":
        self._trace.candidates_considered.append(
            CandidateAction(action_type=action_type, parameters=parameters,
                             estimated_confidence=confidence, estimated_risk=risk,
                             rejected_reason=rejected_reason)
        )
        return self

    def choose(self, action_type: str, parameters: dict[str, Any],
               confidence: float = 1.0, risk: float = 0.0) -> "TraceBuilder":
        """Mark which candidate (or a new action) was actually chosen."""
        chosen = CandidateAction(action_type=action_type, parameters=parameters,
                                  estimated_confidence=confidence, estimated_risk=risk)
        self._trace.chosen_action = chosen
        return self

    def build(self) -> DecisionTrace:
        return self._trace


class TraceRecorder:
    """Bound to one agent_id; produces and commits DecisionTrace objects."""

    def __init__(self, store: TraceStore, agent_id: str):
        self.store = store
        self.agent_id = agent_id

    def start_decision(self, parent_trace_id: Optional[str] = None) -> TraceBuilder:
        return TraceBuilder(agent_id=self.agent_id, parent_trace_id=parent_trace_id)

    async def commit(self, builder: TraceBuilder,
                      outcome: DecisionOutcome = DecisionOutcome.PENDING_APPROVAL) -> str:
        trace = builder.build()
        trace.outcome = outcome
        return await self.store.record(trace)

    async def mark_outcome(self, trace_id: str, outcome: DecisionOutcome,
                            invariant_violations: Optional[list[str]] = None) -> None:
        """Update a trace's outcome after invariant checking / execution completes."""
        trace = await self.store.get(trace_id)
        if trace is None:
            return
        trace.outcome = outcome
        if invariant_violations:
            trace.invariant_violations = invariant_violations
        await self.store.record(trace)
