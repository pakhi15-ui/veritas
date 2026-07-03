"""
Runtime Invariant Engine — Pillar 2
=====================================
YOUR TASK: implement the logic marked with TODO.

Goal: before a CandidateAction becomes the chosen_action that actually
executes, check it against a list of declarative rules ("invariants").
If any rule fails, the action gets blocked (or flagged for human
approval) instead of running.

Design questions to answer as you implement:
  1. How do you represent a rule as DATA (so new rules can be added
     via config, not new Python code)?
  2. What does an invariant need access to besides the CandidateAction
     itself? (hint: think about rate limits, "no more than N actions
     of this type per hour" -> needs recent trace history)
  3. What's the difference between a HARD_BLOCK severity and a
     REQUIRES_APPROVAL severity, and how should each affect the
     DecisionTrace.outcome?
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional

from core.models import CandidateAction, DecisionOutcome, DecisionTrace


class Severity(str, Enum):
    HARD_BLOCK = "hard_block"           # action is refused outright
    REQUIRES_APPROVAL = "requires_approval"   # action pauses, needs a human


@dataclass
class Invariant:
    """
    A single declarative safety rule.

    `condition` is a function that receives (candidate, context) and
    returns True if the invariant is SATISFIED (i.e. the action is
    safe to proceed). Return False to trigger `severity`.

    `context` will be a dict you define — decide what an invariant
    might need: recent trace history for this agent? a running total
    of $ spent this hour? Design it.
    """
    name: str
    description: str
    severity: Severity
    condition: Callable[[CandidateAction, dict[str, Any]], bool]

    # TODO (optional): anything else an invariant needs?


@dataclass
class InvariantCheckResult:
    passed: bool
    violated_invariants: list[str] = field(default_factory=list)
    requires_approval: bool = False

    # TODO: what else does the caller (TraceRecorder / agent runtime)
    # need from this result to decide what to do next?


class InvariantEngine:
    """
    Holds a registry of invariants and checks candidate actions against
    all of them before they're allowed to execute.
    """

    def __init__(self):
        self._invariants: list[Invariant] = []

    def register(self, invariant: Invariant) -> None:
        """Add an invariant to the registry."""
        self._invariants.append(invariant)

    def check(self, candidate: CandidateAction, context: dict[str, Any]) -> InvariantCheckResult:
        """
        Run `candidate` against every registered invariant.

        We deliberately do NOT stop at the first failure: collecting all
        violations gives a much better audit trail (an action might break
        three rules at once, and you want to see all three).

        HARD_BLOCK failures never set requires_approval=True — a hard
        block is a flat refusal, not something a human can wave through.
        """
        violated: list[str] = []
        any_requires_approval = False

        for invariant in self._invariants:
            satisfied = invariant.condition(candidate, context)
            if not satisfied:
                violated.append(invariant.name)
                if invariant.severity == Severity.REQUIRES_APPROVAL:
                    any_requires_approval = True

        passed = len(violated) == 0
        return InvariantCheckResult(
            passed=passed,
            violated_invariants=violated,
            requires_approval=(not passed) and any_requires_approval,
        )

    def apply_result_to_trace(self, trace: DecisionTrace, result: InvariantCheckResult) -> None:
        """Mutate `trace` based on the check result."""
        trace.invariants_checked = [inv.name for inv in self._invariants]
        trace.invariant_violations = result.violated_invariants

        if result.passed:
            trace.outcome = DecisionOutcome.EXECUTED
        elif result.requires_approval:
            trace.outcome = DecisionOutcome.PENDING_APPROVAL
        else:
            trace.outcome = DecisionOutcome.BLOCKED_BY_INVARIANT


# ---------------------------------------------------------------------
# Example invariants to get you started thinking about the shape of
# `context` and `condition` — DON'T just copy these, design your own
# too once these make sense.
# ---------------------------------------------------------------------

def _example_spend_limit_invariant() -> Invariant:
    def condition(candidate: CandidateAction, context: dict[str, Any]) -> bool:
        return candidate.parameters.get("amount", 0) <= 500

    return Invariant(
        name="max_single_action_spend",
        description="No single action may spend more than $500 without approval",
        severity=Severity.REQUIRES_APPROVAL,
        condition=condition,
    )
