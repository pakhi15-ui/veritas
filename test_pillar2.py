"""
Test for Pillar 2 — fill in core/invariants.py until this passes.
Run with: python3 test_pillar2.py

This test defines the CONTRACT your implementation must satisfy.
Don't edit the assertions — make your code pass them.
"""

from core.models import CandidateAction
from core.invariants import Invariant, InvariantEngine, Severity


def test_passing_action_has_no_violations():
    engine = InvariantEngine()
    engine.register(Invariant(
        name="max_spend",
        description="No action over $500",
        severity=Severity.REQUIRES_APPROVAL,
        condition=lambda c, ctx: c.parameters.get("amount", 0) <= 500,
    ))

    candidate = CandidateAction(action_type="send_payment", parameters={"amount": 200})
    result = engine.check(candidate, context={})

    assert result.passed is True
    assert result.violated_invariants == []
    print("✅ test_passing_action_has_no_violations")


def test_failing_action_is_flagged():
    engine = InvariantEngine()
    engine.register(Invariant(
        name="max_spend",
        description="No action over $500",
        severity=Severity.REQUIRES_APPROVAL,
        condition=lambda c, ctx: c.parameters.get("amount", 0) <= 500,
    ))

    candidate = CandidateAction(action_type="send_payment", parameters={"amount": 900})
    result = engine.check(candidate, context={})

    assert result.passed is False
    assert "max_spend" in result.violated_invariants
    assert result.requires_approval is True
    print("✅ test_failing_action_is_flagged")


def test_hard_block_is_not_marked_as_approval():
    engine = InvariantEngine()
    engine.register(Invariant(
        name="no_delete_prod_db",
        description="Never allow production DB deletion",
        severity=Severity.HARD_BLOCK,
        condition=lambda c, ctx: c.action_type != "delete_database",
    ))

    candidate = CandidateAction(action_type="delete_database", parameters={"db": "prod"})
    result = engine.check(candidate, context={})

    assert result.passed is False
    assert "no_delete_prod_db" in result.violated_invariants
    assert result.requires_approval is False   # hard block != approval flow
    print("✅ test_hard_block_is_not_marked_as_approval")


def test_multiple_invariants_all_checked():
    engine = InvariantEngine()
    engine.register(Invariant(
        name="max_spend", description="", severity=Severity.REQUIRES_APPROVAL,
        condition=lambda c, ctx: c.parameters.get("amount", 0) <= 500,
    ))
    engine.register(Invariant(
        name="business_hours_only", description="", severity=Severity.HARD_BLOCK,
        condition=lambda c, ctx: ctx.get("hour", 12) >= 9 and ctx.get("hour", 12) <= 17,
    ))

    candidate = CandidateAction(action_type="send_payment", parameters={"amount": 900})
    result = engine.check(candidate, context={"hour": 22})

    # both invariants should fail and BOTH should be reported
    assert set(result.violated_invariants) == {"max_spend", "business_hours_only"}
    print("✅ test_multiple_invariants_all_checked")


if __name__ == "__main__":
    test_passing_action_has_no_violations()
    test_failing_action_is_flagged()
    test_hard_block_is_not_marked_as_approval()
    test_multiple_invariants_all_checked()
    print("\n✅ All Pillar 2 tests passed.")
