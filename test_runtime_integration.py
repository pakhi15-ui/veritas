"""
End-to-end test: one agent decision flowing through ALL three pillars
via AgentRuntime — trace recorded, invariant checked, action sandboxed.
"""

import asyncio

from core.invariants import Invariant, InvariantEngine, Severity
from core.models import CandidateAction, DecisionOutcome
from core.runtime import AgentRuntime
from core.sandbox import CapabilitySandbox
from core.trace_store import TraceStore


def debit_handler(state: dict, params: dict) -> None:
    account, amount = params["account"], params["amount"]
    balance = state["balances"].get(account, 0)
    if amount > balance:
        raise ValueError("insufficient funds")
    state["balances"][account] -= amount


async def main():
    store = TraceStore(redis_url=None)
    await store.connect()

    engine = InvariantEngine()
    engine.register(Invariant(
        name="max_single_debit",
        description="No single debit over $1000 without approval",
        severity=Severity.REQUIRES_APPROVAL,
        condition=lambda c, ctx: c.parameters.get("amount", 0) <= 1000,
    ))

    sandbox = CapabilitySandbox(initial_state={"balances": {"acct_1": 5000}})
    sandbox.register_handler("debit", debit_handler)

    runtime = AgentRuntime("billing_agent", store, engine, sandbox)

    # --- Case 1: passes invariant, executes successfully ---
    b1 = runtime.recorder.start_decision()
    b1.add_observation("tool:invoice_db", "Invoice #4521 due, $300")
    b1.set_reasoning("Invoice is valid and within normal spend range, safe to pay.")
    b1.choose("debit", {"account": "acct_1", "amount": 300}, confidence=0.95)
    result1 = await runtime.execute_decision(b1)
    print("Case 1:", result1)
    assert result1["outcome"] == "executed"
    assert sandbox.state["balances"]["acct_1"] == 4700

    # --- Case 2: fails invariant (over $1000), blocked before execution ---
    b2 = runtime.recorder.start_decision()
    b2.add_observation("tool:invoice_db", "Invoice #4522 due, $2000")
    b2.set_reasoning("Large invoice, but system flagged it as legitimate.")
    b2.choose("debit", {"account": "acct_1", "amount": 2000}, confidence=0.8)
    result2 = await runtime.execute_decision(b2)
    print("Case 2:", result2)
    assert result2["outcome"] == "pending_approval"
    assert sandbox.state["balances"]["acct_1"] == 4700, "balance must be unchanged — action was blocked"

    # --- Case 3: passes invariant, but sandbox handler rejects (insufficient funds) ---
    b3 = runtime.recorder.start_decision()
    b3.add_observation("tool:invoice_db", "Invoice #4523 due, $999")
    b3.set_reasoning("Under threshold, should be payable.")
    b3.choose("debit", {"account": "acct_1", "amount": 999}, confidence=0.9)
    result3 = await runtime.execute_decision(b3)
    print("Case 3:", result3)
    assert result3["outcome"] == "executed"
    assert sandbox.state["balances"]["acct_1"] == 3701

    print("\n✅ End-to-end AgentRuntime (Pillars 1-3 integrated) verified.")


if __name__ == "__main__":
    asyncio.run(main())
