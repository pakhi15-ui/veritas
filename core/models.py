"""
VERITAS Core Data Models
=========================
Structured representations for causal decision tracing.

The key design idea: an agent's decision is not a log line, it's a
graph node with typed edges to (a) the observations that fed it,
(b) the alternatives that were considered and rejected, and (c) the
action that was ultimately taken. This is what makes traces
*replayable* and *queryable* instead of just readable.
"""

from __future__ import annotations

import uuid
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


class DecisionOutcome(str, Enum):
    EXECUTED = "executed"
    BLOCKED_BY_INVARIANT = "blocked_by_invariant"
    ROLLED_BACK = "rolled_back"
    PENDING_APPROVAL = "pending_approval"
    FAILED = "failed"


@dataclass
class Observation:
    """A single piece of context the agent had access to when deciding."""
    source: str                # e.g. "tool:web_search", "memory:chromadb", "user_input"
    content_summary: str       # short, human-readable summary (not full payload)
    relevance_score: float = 1.0
    raw_ref: Optional[str] = None   # pointer to full content (e.g. Redis key), not inlined


@dataclass
class CandidateAction:
    """An action the agent considered, whether or not it was chosen."""
    action_type: str           # e.g. "send_email", "call_api", "modify_db"
    parameters: dict[str, Any] = field(default_factory=dict)
    estimated_confidence: float = 0.0
    estimated_risk: float = 0.0
    rejected_reason: Optional[str] = None   # None if this was the chosen action


@dataclass
class DecisionTrace:
    """
    A single agent decision, fully causal:
    observations -> reasoning -> candidates considered -> action chosen -> outcome.
    """
    trace_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    agent_id: str = ""
    parent_trace_id: Optional[str] = None   # links multi-step reasoning chains
    timestamp: float = field(default_factory=time.time)

    observations: list[Observation] = field(default_factory=list)
    reasoning_summary: str = ""             # short natural-language "why"
    candidates_considered: list[CandidateAction] = field(default_factory=list)
    chosen_action: Optional[CandidateAction] = None

    outcome: DecisionOutcome = DecisionOutcome.PENDING_APPROVAL
    invariants_checked: list[str] = field(default_factory=list)
    invariant_violations: list[str] = field(default_factory=list)

    checkpoint_id: Optional[str] = None     # sandbox checkpoint before this action ran

    def to_dict(self) -> dict[str, Any]:
        d = {
            "trace_id": self.trace_id,
            "agent_id": self.agent_id,
            "parent_trace_id": self.parent_trace_id,
            "timestamp": self.timestamp,
            "observations": [o.__dict__ for o in self.observations],
            "reasoning_summary": self.reasoning_summary,
            "candidates_considered": [c.__dict__ for c in self.candidates_considered],
            "chosen_action": self.chosen_action.__dict__ if self.chosen_action else None,
            "outcome": self.outcome.value,
            "invariants_checked": self.invariants_checked,
            "invariant_violations": self.invariant_violations,
            "checkpoint_id": self.checkpoint_id,
        }
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "DecisionTrace":
        obs = [Observation(**o) for o in d.get("observations", [])]
        cands = [CandidateAction(**c) for c in d.get("candidates_considered", [])]
        chosen = CandidateAction(**d["chosen_action"]) if d.get("chosen_action") else None
        return cls(
            trace_id=d["trace_id"],
            agent_id=d["agent_id"],
            parent_trace_id=d.get("parent_trace_id"),
            timestamp=d["timestamp"],
            observations=obs,
            reasoning_summary=d.get("reasoning_summary", ""),
            candidates_considered=cands,
            chosen_action=chosen,
            outcome=DecisionOutcome(d.get("outcome", "pending_approval")),
            invariants_checked=d.get("invariants_checked", []),
            invariant_violations=d.get("invariant_violations", []),
            checkpoint_id=d.get("checkpoint_id"),
        )
