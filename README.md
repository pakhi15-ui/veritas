# VERITAS — Verifiable & Interpretable Agent Runtime

A runtime layer for autonomous AI agents that makes their decisions
**auditable**, their actions **safe by construction**, and their
mistakes **reversible** — the trust layer that lets you actually deploy
autonomous agents in production instead of just demoing them.

Built as a companion project to [AEGIS](#) (Autonomous Enterprise
Support Intelligence System), extracting and generalizing its
governance concepts into standalone, reusable infrastructure.

## Why this exists

Most "agentic AI" projects show an agent *doing* things. Very few show
the infrastructure that makes it *safe* to let an agent act
autonomously — with real capabilities, in production, without a human
approving every step. VERITAS is that infrastructure.

## Architecture — Four Pillars

1. **Causal Decision Tracing** (`core/models.py`, `core/trace_store.py`,
   `core/recorder.py`) — every agent decision is recorded as a
   structured, replayable graph node: what was observed, what
   alternatives were considered and rejected, and why the chosen action
   was picked. `TraceStore.replay_reasoning_chain()` reconstructs a full
   multi-step reasoning chain from a single trace ID — no logs required.

2. **Runtime Invariant Engine** (`core/invariants.py`) — declarative
   safety rules checked against every candidate action *before* it's
   allowed to execute. Supports both hard blocks (flat refusal) and
   soft blocks (requires human approval), with a full audit of every
   invariant checked, not just the ones that failed.

3. **Capability Sandbox & Rollback** (`core/sandbox.py`) — every
   state-changing action runs inside a checkpoint/execute/commit
   boundary. If an action fails or violates a post-execution invariant,
   state rolls back completely — as if the action never happened.

4. **Live Observability** (in progress) — real-time dashboard over
   decision traces, invariant checks, and rollback events.

`core/runtime.py` (`AgentRuntime`) ties Pillars 1–3 into a single
entrypoint: `execute_decision()` — check invariants, execute safely,
record the outcome, every time.

## Status

- [x] Pillar 1 — Causal Decision Tracing
- [x] Pillar 2 — Runtime Invariant Engine
- [x] Pillar 3 — Capability Sandbox & Rollback
- [x] Unified `AgentRuntime` integrating Pillars 1–3
- [ ] Pillar 4 — Live Audit Dashboard

## Running the tests

```bash
pip install -r requirements.txt
python3 test_pillar1.py
python3 test_pillar2.py
python3 test_pillar3.py
python3 test_runtime_integration.py
```

Each test is self-contained and runs against in-memory state (Redis is
optional — `TraceStore` falls back automatically if unavailable).

## Example

```python
runtime = AgentRuntime("billing_agent", trace_store, invariant_engine, sandbox)

decision = runtime.recorder.start_decision()
decision.add_observation("tool:invoice_db", "Invoice #4521 due, $300")
decision.set_reasoning("Invoice is valid and within normal spend range.")
decision.choose("debit", {"account": "acct_1", "amount": 300}, confidence=0.95)

result = await runtime.execute_decision(decision)
# -> invariants checked, action sandboxed, trace recorded, all in one call
```
