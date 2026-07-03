"""
Verifies Pillar 1 end-to-end: record a two-step reasoning chain
(as if from a real agent), then replay it and confirm we can
answer "why did the agent do X" from the trace alone.
"""

import asyncio

from core.models import DecisionOutcome
from core.recorder import TraceRecorder
from core.trace_store import TraceStore


async def main():
    store = TraceStore(redis_url=None)   # in-memory mode for this test
    await store.connect()

    recorder = TraceRecorder(store, agent_id="triage_sentinel")

    # --- Step 1: agent observes a ticket and decides to investigate ---
    step1 = recorder.start_decision()
    step1.add_observation("tool:ticket_db", "3 open P1 tickets, all from same customer", relevance=0.9)
    step1.set_reasoning("Multiple P1s from one customer suggests a systemic issue, not isolated noise.")
    step1.add_candidate("auto_close", {}, confidence=0.1, rejected_reason="insufficient evidence to close")
    step1.add_candidate("investigate_pattern", {"customer_id": "cust_44"}, confidence=0.85)
    step1.choose("investigate_pattern", {"customer_id": "cust_44"}, confidence=0.85)
    step1_id = await recorder.commit(step1, outcome=DecisionOutcome.EXECUTED)

    # --- Step 2: agent investigates and decides to escalate, chained to step 1 ---
    step2 = recorder.start_decision(parent_trace_id=step1_id)
    step2.add_observation("tool:log_search", "Same stack trace across all 3 tickets", relevance=1.0)
    step2.set_reasoning("Shared stack trace confirms systemic bug, not user error. Escalating to on-call.")
    step2.add_candidate("escalate", {"priority": "P1", "team": "platform"}, confidence=0.92)
    step2.add_candidate("wait_for_more_reports", {}, confidence=0.2,
                         rejected_reason="risk of customer churn too high to wait")
    step2.choose("escalate", {"priority": "P1", "team": "platform"}, confidence=0.92)
    step2_id = await recorder.commit(step2, outcome=DecisionOutcome.EXECUTED)

    # --- Replay: reconstruct the full reasoning chain from the final decision ---
    chain = await store.replay_reasoning_chain(step2_id)

    print(f"Reasoning chain length: {len(chain)}")
    for i, trace in enumerate(chain, 1):
        print(f"\n--- Step {i} (trace_id={trace.trace_id[:8]}...) ---")
        print(f"Reasoning: {trace.reasoning_summary}")
        print(f"Observations: {[o.content_summary for o in trace.observations]}")
        print(f"Chosen action: {trace.chosen_action.action_type} {trace.chosen_action.parameters}")
        rejected = [c for c in trace.candidates_considered if c.rejected_reason]
        for r in rejected:
            print(f"  Rejected '{r.action_type}': {r.rejected_reason}")

    assert len(chain) == 2, "chain should have exactly 2 steps"
    assert chain[0].trace_id == step1_id
    assert chain[1].trace_id == step2_id
    assert chain[1].chosen_action.action_type == "escalate"
    print("\n✅ Pillar 1 (Causal Decision Tracing) verified.")


if __name__ == "__main__":
    asyncio.run(main())
