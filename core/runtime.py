"""
AgentRuntime — the single entrypoint that ties Pillars 1-3 together.

Flow for every decision an agent wants to act on:

  1. Agent builds a DecisionTrace via TraceBuilder (observations,
     reasoning, candidates considered, chosen action) — Pillar 1.
  2. Runtime checks the chosen action against all registered
     invariants — Pillar 2. Result is written onto the trace.
  3. If invariants pass, runtime executes the action inside the
     sandbox (checkpoint -> handler -> commit/rollback) — Pillar 3.
     The checkpoint_id is recorded on the trace BEFORE execution,
     so even a rollback is fully auditable.
  4. Final trace (with outcome, violations, checkpoint_id) is
     committed to the TraceStore.

This is the one method your Triage Sentinel (or any agent) should
call once it has decided what it wants to do.
"""

from __future__ import annotations

from typing import Any, Optional

from core.invariants import InvariantEngine
from core.models import DecisionOutcome
from core.recorder import TraceBuilder, TraceRecorder
from core.sandbox import CapabilitySandbox, ExecutionStatus
from core.trace_store import TraceStore


class AgentRuntime:
    def __init__(self, agent_id: str, trace_store: TraceStore,
                 invariant_engine: InvariantEngine, sandbox: CapabilitySandbox):
        self.agent_id = agent_id
        self.recorder = TraceRecorder(trace_store, agent_id=agent_id)
        self.invariant_engine = invariant_engine
        self.sandbox = sandbox

    async def execute_decision(self, builder: TraceBuilder,
                                context: Optional[dict[str, Any]] = None) -> dict[str, Any]:
        """
        Run a fully-built decision (builder.choose(...) must have been
        called already) through invariant checking and sandboxed
        execution, then persist the resulting trace.

        Returns a summary dict: {trace_id, outcome, error?}
        """
        context = context or {}
        trace = builder.build()

        if trace.chosen_action is None:
            raise ValueError("Decision has no chosen_action — call builder.choose() first")

        # --- Pillar 2: invariant check ---
        check_result = self.invariant_engine.check(trace.chosen_action, context)
        self.invariant_engine.apply_result_to_trace(trace, check_result)

        if not check_result.passed:
            # blocked or pending approval — do NOT execute, but still
            # commit the trace so the decision (and why it was stopped)
            # is fully auditable.
            trace_id = await self.recorder.store.record(trace)
            return {
                "trace_id": trace_id,
                "outcome": trace.outcome.value,
                "violations": trace.invariant_violations,
            }

        # --- Pillar 3: sandboxed execution ---
        exec_result = self.sandbox.execute(trace.chosen_action, label=self.agent_id)
        trace.checkpoint_id = exec_result.checkpoint_id

        if exec_result.status == ExecutionStatus.COMMITTED:
            trace.outcome = DecisionOutcome.EXECUTED
        else:
            trace.outcome = DecisionOutcome.ROLLED_BACK

        trace_id = await self.recorder.store.record(trace)

        return {
            "trace_id": trace_id,
            "outcome": trace.outcome.value,
            "error": exec_result.error,
            "state_after": exec_result.state_after,
        }
