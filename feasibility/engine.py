"""Candidate implementation goes here."""

from __future__ import annotations

import math
import bisect
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from collections import defaultdict

from feasibility.models import Client, CreditorRules, Offer, monthly_payment_dates, default_first_payment_date

@dataclass
class ScheduleRow:
    date: date
    creditor_payment_cents: int
    program_fee_cents: int
    bank_fee_cents: int
    balance_cents: int

@dataclass
class FundsOption:
    amount_cents: int
    within_guardrail: bool
    reason: str
    date: date | None = None
    num_drafts: int | None = None

@dataclass
class AdditionalFunds:
    lump_sum: FundsOption
    monthly_increment: FundsOption

@dataclass
class Result:
    feasible: bool
    pay_shape_used: str | None = None
    schedule: list[ScheduleRow] | None = None
    additional_funds: AdditionalFunds | None = None

    def to_dict(self) -> dict:
        out: dict = {"feasible": self.feasible, "pay_shape_used": self.pay_shape_used}
        if self.schedule is not None:
            out["schedule"] = [
                {
                    "date": r.date.isoformat(),
                    "creditor_payment_cents": r.creditor_payment_cents,
                    "program_fee_cents": r.program_fee_cents,
                    "bank_fee_cents": r.bank_fee_cents,
                    "balance_cents": r.balance_cents,
                }
                for r in self.schedule
            ]
        else:
            out["schedule"] = None

        if self.additional_funds is None:
            out["additional_funds"] = None
        else:
            def opt(o: FundsOption) -> dict:
                d = {
                    "amount_cents": o.amount_cents,
                    "within_guardrail": o.within_guardrail,
                    "reason": o.reason,
                }
                if o.date is not None:
                    d["date"] = o.date.isoformat()
                if o.num_drafts is not None:
                    d["num_drafts"] = o.num_drafts
                return d

            out["additional_funds"] = {
                "lump_sum": opt(self.additional_funds.lump_sum),
                "monthly_increment": opt(self.additional_funds.monthly_increment),
            }
        return out


def _round_half_up(val: float) -> int:
    return math.floor(val + 0.5)

def get_best_V(L, floors_for_blocks, offer_total):
    m = len(L)
    g = L[-1]
    for x in L[:-1]: g = math.gcd(g, x)
    if offer_total % g != 0: return None
        
    def solve(idx, rem_sum, min_v):
        if idx == m - 1:
            if rem_sum % L[idx] == 0:
                v = rem_sum // L[idx]
                if v >= min_v: return [v]
            return None
        rem_L_sum = sum(L[idx+1:])
        rem_weighted_sum = sum(L[j] * (j - idx) for j in range(idx+1, m))
        max_v = (rem_sum - rem_weighted_sum) // rem_L_sum
        g_rem = L[-1]
        for j in range(idx+1, m-1): g_rem = math.gcd(g_rem, L[j])
        for v in range(min_v, max_v + 1):
            if (rem_sum - L[idx] * v) % g_rem == 0:
                next_min_v = max(v + 1, floors_for_blocks[idx+1])
                res = solve(idx + 1, rem_sum - L[idx] * v, next_min_v)
                if res is not None: return [v] + res
        return None
    return solve(0, offer_total, floors_for_blocks[0])

def get_all_compositions(k, max_parts):
    def solve(rem_k, rem_parts):
        if rem_parts == 1:
            if rem_k > 0: yield [rem_k]
            return
        for i in range(1, rem_k):
            for tail in solve(rem_k - i, rem_parts - 1):
                yield [i] + tail
    for m in range(1, max_parts + 1): yield from solve(k, m)

def get_staircase(k, offer_total, floors, max_segments):
    best_p = None
    for L in get_all_compositions(k, max_segments):
        floors_for_blocks = [floors[sum(L[:i]) + length - 1] for i, length in enumerate(L)]
        V = get_best_V(L, floors_for_blocks, offer_total)
        if V is not None:
            p = []
            for length, v in zip(L, V): p.extend([v] * length)
            if best_p is None or p < best_p: best_p = p
    return best_p

def compute_floors(k, rules):
    floors = []
    for i in range(1, k + 1):
        f = rules.min_payment_cents
        if i > rules.max_token_pays:
            f = max(f, rules.min_payment_cents + 1)
        for from_p, min_c in rules.min_payment_tiers:
            if i >= from_p:
                f = max(f, min_c)
        floors.append(f)
    return floors

def generate_even_pays(k, offer_total, floors):
    base = offer_total // k
    rem = offer_total % k
    p = [base] * (k - rem) + [base + 1] * rem
    if all(p[i] >= floors[i] for i in range(k)):
        return p
    return None

def generate_balloon(k, offer_total, floors):
    if k == 1:
        if offer_total >= floors[0]: return [offer_total]
        return None
    p = []
    for i in range(k - 1): p.append(floors[i])
    last_p = offer_total - sum(p)
    req_last = max(floors[-1], p[-1] if p else 0)
    if last_p >= req_last:
        p.append(last_p)
        return p
    return None

def get_p_for_k(k, shape_str, offer_total, floors, rules):
    if shape_str == "even":
        return generate_even_pays(k, offer_total, floors)
    elif shape_str == "balloon":
        return generate_balloon(k, offer_total, floors)
    else:
        return get_staircase(k, offer_total, floors, rules.max_segments)

def evaluate_offer(client: Client, offer: Offer, rules: CreditorRules) -> Result:
    offer_total = _round_half_up(offer.settlement_pct * offer.current_balance_cents)
    total_fee = _round_half_up(rules.program_fee_pct * offer.original_balance_cents)
    
    first_pay = offer.first_payment_date or default_first_payment_date(client)
    
    dates_C = []
    i = 1
    while True:
        d = monthly_payment_dates(first_pay, i)[-1]
        if d > client.last_draft_date:
            break
        dates_C.append(d)
        i += 1
        
    M = len(dates_C)
    max_k = min(rules.max_payments, rules.max_terms)
    if M < max_k: max_k = M
    
    if rules.even_pays:
        shape_str = "even"
    elif rules.is_ballooning_allowed:
        shape_str = "balloon"
    else:
        shape_str = "staircase"
        
    best_feasible_p = None
    best_fee_seq = None
    best_schedule = None
    
    min_lump = float('inf')
    min_lump_date = None
    min_X = float('inf')
    min_X_drafts = 0
    
    draft_dates = sorted([entry.date for entry in client.ledger if entry.date > client.as_of_date and entry.type == "credit"])

    for k in range(1, max_k + 1):
        floors = compute_floors(k, rules)
        p = get_p_for_k(k, shape_str, offer_total, floors, rules)
        if not p: continue
        
        events = defaultdict(lambda: {'credits': 0, 'debits': 0})
        for entry in client.ledger:
            if entry.date > client.as_of_date:
                if entry.type == "credit":
                    events[entry.date]['credits'] += entry.amount_cents
                else:
                    events[entry.date]['debits'] += entry.amount_cents
                    
        for j, d in enumerate(dates_C):
            events[d]['credits'] += 0
            if j < k:
                events[d]['debits'] += p[j] + rules.bank_fee_cents
                
        sorted_dates = sorted(events.keys())
        
        S_base = {}
        running = client.current_balance_cents
        for d in sorted_dates:
            running += events[d]['credits']
            running -= events[d]['debits']
            S_base[d] = running
            
        min_future = {}
        cur_min = float('inf')
        for d in reversed(sorted_dates):
            cur_min = min(cur_min, S_base[d])
            min_future[d] = cur_min
            
        is_feasible = True
        for d in sorted_dates:
            if S_base[d] < 0:
                is_feasible = False
                break
                
        if dates_C and min_future.get(dates_C[-1], float('inf')) < total_fee:
            is_feasible = False
            
        if is_feasible:
            F = 0
            fees_collected = []
            fee_seq = []
            for j, C_j in enumerate(dates_C):
                target_F = min(total_fee, min_future[C_j])
                fee_here = target_F - F
                fees_collected.append(fee_here)
                fee_seq.append(target_F)
                F = target_F
                
            schedule = []
            for j, C_j in enumerate(dates_C):
                creditor_pay = p[j] if j < k else 0
                bank_fee = rules.bank_fee_cents if j < k else 0
                program_fee = fees_collected[j]
                balance = S_base[C_j] - fee_seq[j]
                if creditor_pay > 0 or bank_fee > 0 or program_fee > 0:
                    schedule.append(ScheduleRow(
                        date=C_j,
                        creditor_payment_cents=creditor_pay,
                        program_fee_cents=program_fee,
                        bank_fee_cents=bank_fee,
                        balance_cents=balance
                    ))
            
            if best_fee_seq is None or tuple(fee_seq) > best_fee_seq:
                best_fee_seq = tuple(fee_seq)
                best_feasible_p = p
                best_schedule = schedule
                
        max_deficit = 0
        for d in sorted_dates:
            max_deficit = max(max_deficit, -S_base[d])
        if dates_C:
            req_at_end = total_fee - min_future.get(dates_C[-1], float('inf'))
            if req_at_end > 0:
                max_deficit = max(max_deficit, req_at_end)
                
        lump_sum_amt = max_deficit
        lump_sum_date = sorted_dates[0] if sorted_dates else client.as_of_date + timedelta(days=1)
        
        if lump_sum_amt < min_lump:
            min_lump = lump_sum_amt
            min_lump_date = lump_sum_date
            
        X = 0
        X_possible = True
        for d in sorted_dates:
            if S_base[d] < 0:
                c = bisect.bisect_right(draft_dates, d)
                if c == 0:
                    X_possible = False
                    break
                else:
                    X = max(X, (-S_base[d] + c - 1) // c)
        if X_possible and dates_C:
            C_M = dates_C[-1]
            for d in sorted_dates:
                if d >= C_M:
                    req = total_fee - S_base[d]
                    if req > 0:
                        c = bisect.bisect_right(draft_dates, d)
                        if c == 0:
                            X_possible = False
                            break
                        else:
                            X = max(X, (req + c - 1) // c)
        if not X_possible:
            X = float('inf')
            
        if X < min_X:
            min_X = X
            min_X_drafts = len(draft_dates)
            
    if best_feasible_p is not None:
        return Result(feasible=True, pay_shape_used=shape_str, schedule=best_schedule, additional_funds=None)
        
    if min_lump == float('inf'):
        lump_opt = FundsOption(amount_cents=0, within_guardrail=False, reason="No valid creditor sequence exists")
        x_opt = FundsOption(amount_cents=0, within_guardrail=False, reason="No valid creditor sequence exists")
    else:
        lump_limit = _round_half_up(0.65 * offer_total)
        inc_limit = max(10000, _round_half_up(0.40 * client.draft_amount_cents))
        
        if min_lump > lump_limit:
            lump_opt = FundsOption(amount_cents=min_lump, within_guardrail=False, reason="exceeds guardrail", date=min_lump_date)
        else:
            lump_opt = FundsOption(amount_cents=min_lump, within_guardrail=True, reason="", date=min_lump_date)
            
        if min_X == float('inf'):
            x_opt = FundsOption(amount_cents=0, within_guardrail=False, reason="Impossible to fix with increments", num_drafts=min_X_drafts)
        elif min_X > inc_limit:
            x_opt = FundsOption(amount_cents=min_X, within_guardrail=False, reason="exceeds guardrail", num_drafts=min_X_drafts)
        else:
            x_opt = FundsOption(amount_cents=min_X, within_guardrail=True, reason="", num_drafts=min_X_drafts)
            
    add_funds = AdditionalFunds(lump_sum=lump_opt, monthly_increment=x_opt)
    return Result(feasible=False, pay_shape_used=None, schedule=None, additional_funds=add_funds)
