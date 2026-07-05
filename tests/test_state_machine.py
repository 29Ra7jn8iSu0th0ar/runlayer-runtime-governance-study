import pytest

from src.models import ExecutionState, LEGAL_TRANSITIONS


def test_terminal_states_have_no_outgoing_transitions():
    """
    DENIED and FAILED are true terminal states — nothing follows them.
    EXECUTED is deliberately NOT terminal anymore: adding the FAILED
    transition (to close the gap in docs/04-tradeoffs.md and
    docs/05-open-questions.md) means a successfully-authorized action can
    still move to FAILED if the downstream tool call itself errors. That's
    a real, intentional change to the state machine's shape, not a bug —
    this test used to assert EXECUTED was terminal, and had to be corrected
    here once the FAILED transition was added.
    """
    for terminal in (ExecutionState.DENIED, ExecutionState.FAILED):
        assert LEGAL_TRANSITIONS[terminal] == set()
    assert LEGAL_TRANSITIONS[ExecutionState.EXECUTED] == {ExecutionState.FAILED}


def test_policy_evaluated_can_reach_all_four_outcomes():
    """
    Every one of the five AARM decisions must be reachable from
    POLICY_EVALUATED (ALLOW and MODIFY both map to EXECUTED, so four
    distinct target states, five decisions). If a decision existed with no
    reachable state, that would be a design bug, not just a missing test.
    """
    reachable = LEGAL_TRANSITIONS[ExecutionState.POLICY_EVALUATED]
    assert reachable == {
        ExecutionState.EXECUTED,
        ExecutionState.DENIED,
        ExecutionState.AWAITING_STEP_UP,
        ExecutionState.AWAITING_APPROVAL,
    }


def test_no_pre_evaluation_state_can_skip_straight_to_a_gated_outcome():
    """
    This is the test that encodes AARM R1's 'no fail-open mode that bypasses
    policy evaluation' as an actual invariant rather than a comment.

    The real invariant: RECEIVED and CONTEXT_ACCUMULATED (the two states that
    exist *before* a policy decision has been made) must never have a direct
    transition to EXECUTED or DENIED. AWAITING_STEP_UP and AWAITING_APPROVAL
    reaching EXECUTED/DENIED is *not* a bypass — that's the correct resolution
    of a decision policy already made; those states only exist downstream of
    POLICY_EVALUATED in the first place.

    (First draft of this test asserted the wrong thing — it flagged
    AWAITING_STEP_UP -> EXECUTED as a bypass, which is actually the intended
    post-step-up resolution, not a policy skip. Left the correction visible
    rather than quietly fixing it, since catching your own test's incorrect
    invariant is exactly the kind of thing worth being honest about in a
    document that claims intellectual honesty as its main quality bar.)
    """
    pre_evaluation_states = {ExecutionState.RECEIVED, ExecutionState.CONTEXT_ACCUMULATED}
    gated_outcomes = {ExecutionState.EXECUTED, ExecutionState.DENIED}

    for state in pre_evaluation_states:
        targets = LEGAL_TRANSITIONS[state]
        assert not (targets & gated_outcomes), (
            f"{state} can reach {targets & gated_outcomes} directly, "
            f"bypassing POLICY_EVALUATED entirely — this would be a real fail-open bug"
        )
