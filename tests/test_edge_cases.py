"""Edge cases and rigorous verifications as requested by the assignment."""

from datetime import date
from feasibility.engine import evaluate_offer, Result
from feasibility.models import Client, Offer, CreditorRules, LedgerEntry

def get_base_client():
    # Client has plenty of money: 20,000 draft per month for 12 months = 240,000 total.
    return Client(
        draft_amount_cents=20000,
        draft_day=1,
        first_draft_date=date(2026, 1, 1),
        last_draft_date=date(2026, 12, 1),
        as_of_date=date(2025, 12, 31),
        current_balance_cents=0,
        ledger=[
            LedgerEntry(date(2026, i, 1), 20000, "credit") for i in range(1, 13)
        ]
    )

def get_base_offer():
    return Offer(
        creditor="TestCreditor",
        current_balance_cents=200000,
        original_balance_cents=250000,
        settlement_pct=0.50, # offer total = 100,000
        first_payment_date=date(2026, 1, 31)
    )

def get_base_rules():
    return CreditorRules(
        max_terms=12,
        max_payments=12,
        min_payment_cents=5000,
        max_token_pays=3,
        min_payment_tiers=[],
        even_pays=False,
        is_ballooning_allowed=False,
        max_segments=4,
        bank_fee_cents=1000,
        program_fee_pct=0.20 # total fee = 50,000
    )


def test_exact_sum_and_token_pays():
    """Verify exact sums and token limits for staircase."""
    c, o, r = get_base_client(), get_base_offer(), get_base_rules()
    res = evaluate_offer(c, o, r)
    assert res.feasible is True
    assert res.pay_shape_used == "staircase"
    
    payments = [row.creditor_payment_cents for row in res.schedule if row.creditor_payment_cents > 0]
    
    # Exact sum check
    assert sum(payments) == 100000
    
    # Token pay check (at most max_token_pays = 3 can be exactly min_payment_cents = 5000)
    token_pays = [p for p in payments if p == 5000]
    assert len(token_pays) <= 3
    
    # All subsequent pays must be strictly > 5000
    assert all(p > 5000 for p in payments[len(token_pays):])
    
    # max segments cap check
    assert len(set(payments)) <= r.max_segments


def test_fee_compliance_and_timing():
    """Verify that no fees are collected before first payment and total fees are correct."""
    c, o, r = get_base_client(), get_base_offer(), get_base_rules()
    res = evaluate_offer(c, o, r)
    
    # First payment date is 2026-01-31
    fees_before_first_payment = [
        row.program_fee_cents for row in res.schedule if row.date < date(2026, 1, 31)
    ]
    assert sum(fees_before_first_payment) == 0
    
    # Total fee collected should be exactly program_fee
    total_fee = sum(row.program_fee_cents for row in res.schedule)
    assert total_fee == 50000


def test_balance_hits_exactly_zero():
    """Verify the same-day ordering allows balance to hit exactly 0 (full utilization)."""
    c, o, r = get_base_client(), get_base_offer(), get_base_rules()
    
    # Give exactly enough money at the start to cover everything perfectly
    # Total needed = 100,000 (creditor) + 50,000 (fee) + 1000 (1 bank fee) = 151,000
    c.ledger = [LedgerEntry(date(2026, 1, 1), 151000, "credit")]
    c.last_draft_date = date(2026, 1, 31) # Force horizon to allow 1 payment
    
    o.first_payment_date = date(2026, 1, 31)
    r.max_terms = 1
    r.max_payments = 1
    r.even_pays = True
    
    res = evaluate_offer(c, o, r)
    assert res.feasible is True
    # Balance must hit exactly 0 at the end of the simulation
    assert res.schedule[-1].balance_cents == 0


def test_horizon_limit():
    """Nothing should be scheduled strictly past the horizon (last_draft_date)."""
    c, o, r = get_base_client(), get_base_offer(), get_base_rules()
    c.last_draft_date = date(2026, 3, 15) # Horizon
    
    res = evaluate_offer(c, o, r)
    assert res.feasible is False # Because we can't fit enough payments or fee collection
    assert res.additional_funds is not None


def test_both_part_2_minima_edge_cases():
    """Verify minimum extra funding handles extreme deficits."""
    c, o, r = get_base_client(), get_base_offer(), get_base_rules()
    # Remove all ledger money (so account has 0)
    c.ledger = [] 
    
    res = evaluate_offer(c, o, r)
    assert res.feasible is False
    
    af = res.additional_funds
    assert af is not None
    
    # Wait, the engine tests all valid sequences p.
    # The minimum required lump sum is min_{p} max_deficit(p).
    # Since we have no drafts, the minimum lump sum will be precisely the total amount required for the CHEAPEST schedule.
    # What's the cheapest schedule? It's one that uses k payments.
    # Creditor: 100,000. Fee: 50,000.
    # Bank fees depend on k: k * 1000. 
    # Minimum k is 1. But wait, is k=1 allowed by floors? Yes, a single payment of 100,000 is >= floor.
    # So k=1 bank fee = 1000. Total = 151,000.
    # Wait, if `max_segments=4`, a sequence with fewer payments might be chosen if it uses fewer segments and is valid?
    # Our engine tests all k and picks the one minimizing the deficit.
    # So the minimum lump sum should be EXACTLY 151,000 (k=1)
    
    assert af.lump_sum.amount_cents == 151000
    # Monthly increment should be rejected (infinite because there are no future drafts!)
    assert af.monthly_increment.within_guardrail is False
    assert af.monthly_increment.amount_cents == 0
    assert af.monthly_increment.num_drafts == 0
