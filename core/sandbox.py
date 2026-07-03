"""
Capability Sandbox & Rollback — Pillar 3
==========================================
Every state-changing action an agent takes runs inside a sandbox that:
  1. snapshots current state BEFORE the action runs (a "checkpoint")
  2. executes the action via a registered handler
  3. on success, keeps the new state (commit)
  4. on failure (exception, or a post-execution invariant violation),
     restores state to the checkpoint (rollback) — as if the action
     never happened

This is what makes it SAFE to let an agent take real actions: even if
something goes wrong mid-execution, you can always get back to a known
good state. The DecisionTrace.checkpoint_id field (from Pillar 1) links
a decision to the exact checkpoint that was active before it ran, so an
audit can show precisely what state existed at every point in time.

Design note: state is deep-copied on checkpoint. That's the simplest
correct approach — for a portfolio project, correctness and clarity
beat premature optimization (a production system might use
copy-on-write or a diff/patch log instead, worth mentioning if asked).
"""

from __future__ import annotations

import copy
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable

from core.models import CandidateAction


class ExecutionStatus(str, Enum):
    COMMITTED = "committed"
    ROLLED_BACK = "rolled_back"


@dataclass
class Checkpoint:
    checkpoint_id: str
    state_snapshot: dict[str, Any]
    timestamp: float = field(default_factory=time.time)
    label: str = ""   # e.g. agent_id or reason, for readability in audits


@dataclass
class ExecutionResult:
    status: ExecutionStatus
    checkpoint_id: str
    error: str | None = None
    state_after: dict[str, Any] | None = None


class CapabilitySandbox:
    """
    Wraps a mutable state dict and mediates all changes to it through
    checkpoint -> execute -> commit/rollback.

    State is intentionally a plain dict (not a specific schema) so this
    sandbox can wrap anything: a simulated bank balance, a ticket queue,
    a fleet of robots — whatever the agent's world model is.
    """

    def __init__(self, initial_state: dict[str, Any] | None = None):
        self._state: dict[str, Any] = initial_state or {}
        self._checkpoints: dict[str, Checkpoint] = {}
        self._handlers: dict[str, Callable[[dict[str, Any], dict[str, Any]], None]] = {}

    # ------------------------------------------------------------------
    # Handler registration: each action_type maps to a function that
    # mutates `state` in place given `parameters`. Handlers should raise
    # an exception if the action can't be applied (e.g. insufficient
    # balance) — that's what triggers rollback.
    # ------------------------------------------------------------------
    def register_handler(self, action_type: str,
                          handler: Callable[[dict[str, Any], dict[str, Any]], None]) -> None:
        self._handlers[action_type] = handler

    @property
    def state(self) -> dict[str, Any]:
        """Read-only view of current committed state."""
        return self._state

    def checkpoint(self, label: str = "") -> str:
        """Snapshot current state. Returns checkpoint_id."""
        cid = str(uuid.uuid4())
        self._checkpoints[cid] = Checkpoint(
            checkpoint_id=cid,
            state_snapshot=copy.deepcopy(self._state),
            label=label,
        )
        return cid

    def rollback(self, checkpoint_id: str) -> None:
        """Restore state to exactly what it was at the given checkpoint."""
        cp = self._checkpoints.get(checkpoint_id)
        if cp is None:
            raise KeyError(f"Unknown checkpoint_id: {checkpoint_id}")
        self._state = copy.deepcopy(cp.state_snapshot)

    def execute(self, candidate: CandidateAction,
                post_condition: Callable[[dict[str, Any]], bool] | None = None,
                label: str = "") -> ExecutionResult:
        """
        Run `candidate` inside a checkpoint/rollback boundary.

        1. checkpoint current state
        2. look up handler for candidate.action_type, run it against a
           WORKING COPY of state (never mutate committed state directly
           until we know the action succeeded)
        3. if the handler raises, OR post_condition(new_state) returns
           False, roll back (working copy is discarded, nothing changes)
        4. otherwise commit: working copy becomes the new state
        """
        checkpoint_id = self.checkpoint(label=label or candidate.action_type)

        handler = self._handlers.get(candidate.action_type)
        if handler is None:
            return ExecutionResult(
                status=ExecutionStatus.ROLLED_BACK,
                checkpoint_id=checkpoint_id,
                error=f"No handler registered for action_type '{candidate.action_type}'",
            )

        working_copy = copy.deepcopy(self._state)
        try:
            handler(working_copy, candidate.parameters)

            if post_condition is not None and not post_condition(working_copy):
                raise ValueError("post_condition failed after execution")

        except Exception as e:
            # rollback: committed state (self._state) was never touched,
            # since we only mutated working_copy. Nothing to restore, but
            # we call rollback() explicitly for a consistent/explicit path
            # and so the checkpoint's role in the audit trail is clear.
            self.rollback(checkpoint_id)
            return ExecutionResult(
                status=ExecutionStatus.ROLLED_BACK,
                checkpoint_id=checkpoint_id,
                error=str(e),
            )

        # success: commit the working copy
        self._state = working_copy
        return ExecutionResult(
            status=ExecutionStatus.COMMITTED,
            checkpoint_id=checkpoint_id,
            state_after=copy.deepcopy(self._state),
        )
