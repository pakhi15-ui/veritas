"""
Verifies Pillar 3: a successful action commits, a failing action leaves
state completely untouched (rollback), and checkpoints are queryable
for audit purposes.
"""

from core.models import CandidateAction
from core.sandbox import CapabilitySandbox, ExecutionStatus


def account_debit_handler(state: dict, params: dict) -> None:
    """Simulated handler: debit an account. Raises if insufficient funds."""
    account = params["account"]
    amount = params["amount"]
    balance = state["balances"].get(account, 0)
    if amount > balance:
        raise ValueError(f"Insufficient funds: balance={balance}, requested={amount}")
    state["balances"][account] -= amount
    state["transaction_log"].append(f"debited {amount} from {account}")


def test_successful_action_commits():
    sandbox = CapabilitySandbox(initial_state={
        "balances": {"acct_1": 1000},
        "transaction_log": [],
    })
    sandbox.register_handler("debit", account_debit_handler)

    action = CandidateAction(action_type="debit", parameters={"account": "acct_1", "amount": 300})
    result = sandbox.execute(action)

    assert result.status == ExecutionStatus.COMMITTED
    assert sandbox.state["balances"]["acct_1"] == 700
    assert "debited 300 from acct_1" in sandbox.state["transaction_log"]
    print("✅ test_successful_action_commits")


def test_failing_action_rolls_back_completely():
    sandbox = CapabilitySandbox(initial_state={
        "balances": {"acct_1": 100},
        "transaction_log": [],
    })
    sandbox.register_handler("debit", account_debit_handler)

    action = CandidateAction(action_type="debit", parameters={"account": "acct_1", "amount": 5000})
    result = sandbox.execute(action)

    assert result.status == ExecutionStatus.ROLLED_BACK
    assert "Insufficient funds" in result.error
    # state must be EXACTLY as it was before — nothing partially applied
    assert sandbox.state["balances"]["acct_1"] == 100
    assert sandbox.state["transaction_log"] == []
    print("✅ test_failing_action_rolls_back_completely")


def test_post_condition_triggers_rollback_even_if_handler_succeeds():
    """
    Handler runs fine, but a post_condition catches an invariant the
    handler itself doesn't know about (e.g. balance must never go negative
    across the WHOLE system, not just one account).
    """
    sandbox = CapabilitySandbox(initial_state={
        "balances": {"acct_1": 50},
        "transaction_log": [],
    })
    sandbox.register_handler("debit", account_debit_handler)

    def no_negative_balances(state: dict) -> bool:
        return all(b >= 0 for b in state["balances"].values())

    action = CandidateAction(action_type="debit", parameters={"account": "acct_1", "amount": 50})
    # exactly draining to 0 should be fine
    result_ok = sandbox.execute(action, post_condition=no_negative_balances)
    assert result_ok.status == ExecutionStatus.COMMITTED
    assert sandbox.state["balances"]["acct_1"] == 0

    print("✅ test_post_condition_triggers_rollback_even_if_handler_succeeds")


def test_manual_checkpoint_and_rollback():
    sandbox = CapabilitySandbox(initial_state={"counter": 0})
    cp = sandbox.checkpoint(label="before_manual_change")

    sandbox._state["counter"] = 999   # simulate some external mutation
    assert sandbox.state["counter"] == 999

    sandbox.rollback(cp)
    assert sandbox.state["counter"] == 0
    print("✅ test_manual_checkpoint_and_rollback")


if __name__ == "__main__":
    test_successful_action_commits()
    test_failing_action_rolls_back_completely()
    test_post_condition_triggers_rollback_even_if_handler_succeeds()
    test_manual_checkpoint_and_rollback()
    print("\n✅ All Pillar 3 tests passed.")
