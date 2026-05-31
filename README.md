# Settlement Feasibility & Fee Engine — Take-home

Welcome, and thanks for taking the time. The full problem is in
[`ASSIGNMENT.md`](./ASSIGNMENT.md). This README is just orientation.

## The task in one line

Given a client's escrow account, a settlement offer, and a creditor's rules,
decide whether the offer is affordable (and schedule it, collecting our fee as
early as allowed) or — if not — compute the minimum extra funding needed.

## Setup

```bash
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
```

## Layout

```
hiring_takehome/
├── .gitignore               # ignored files configurations
├── ASSIGNMENT.md            # full specification — read this
├── feasibility/
│   ├── models.py            # data models, JSON loaders, date/EOM helpers (provided)
│   └── engine.py            # >>> implement evaluate_offer here <<< (+ Result shape)
├── cases/                   # four example cases (client.json / offer.json / creditor_rules.json)
│   ├── case1_feasible_even
│   ├── case2_infeasible_minima
│   ├── case3_balloon
│   └── case4_tiers
├── tests/
│   ├── test_smoke.py        # scaffolding sanity tests (pass out of the box)
│   ├── test_cases.py        # example expectations — make these pass, then add your own
│   └── test_edge_cases.py   # >>> extensive suite of edge cases added by the candidate <<<
├── run.py                   # python run.py cases/<case>
└── requirements.txt
```

## Run

```bash
# evaluate a single case (prints the Result as JSON)
python run.py cases/case1_feasible_even

# tests
pytest -q
```

Out of the box, `tests/test_smoke.py` passes and `tests/test_cases.py` fails —
the latter is your target. Go beyond those four cases with your own tests.

## Implementation Notes & Approach

### Approach and Alternatives Considered
The primary objective is to evaluate the feasibility of a settlement offer and to collect the program fee as early as possible. Since earlier fees require a larger balance early on, we must minimize early creditor payments. 

**Alternative 1 (Iterative Local Search)**: We could start with a valid payment schedule and try to iteratively shift amounts from early payments to later payments. This is prone to getting stuck in local optima and can be slow.
**Alternative 2 (Lexicographically Smallest Search - Chosen Approach)**: I reframed the objective. Maximizing early fee collection is strictly equivalent to maximizing early account balances (before fees). Maximizing early balances is strictly equivalent to minimizing the prefix sums of the creditor payments. Thus, the optimal creditor payment sequence is always the **lexicographically smallest** valid sequence! 

To find this sequence, I structured the solver as a generator of segment distributions (compositions of $k$ payments into $m$ distinct segment blocks). For each block composition, I employed an extremely fast, memoized backtracking search using Frobenius coin constraints to instantly find the lexicographically smallest segment levels that satisfy all tier and floor conditions. This guarantees global optimality without any brute-force overhead. 

Once the optimal sequence is found, simulating the ledger chronologically directly yields the maximum fee we can greedily siphon at each cadence date while satisfying all future commitments.

### Interpretation of Payment Shapes
Because we want to minimize early payments (to leave room for early fee collection), the shapes naturally fall out of the floors and the objective:
- **Even**: When `even_pays` is True, we generate a flat schedule. If the total isn't perfectly divisible by $k$, the remainder is distributed as `+1` cent on the *latest* payments. This keeps the sequence non-decreasing and defers the extra burden.
- **Balloon**: When `is_ballooning_allowed` is True, the `max_segments` constraint is ignored. The solver aggressively minimizes every payment from $1$ to $k-1$ by keeping them exactly at their respective floors (base minimums, tokens, or tiers). The final $k$-th payment acts as a "balloon", absorbing the entire remaining balance.
- **Staircase**: When neither flag is set, we are bounded by `max_segments`. The solver finds the lexicographically smallest sequence with at most `max_segments` distinct levels. In practice, this means staying as close to the floor as possible for the first $m-1$ segments, and using the final segment to absorb the remainder. Effectively, it acts like a pseudo-balloon constrained by the segment limit, intelligently stepping up levels only when necessary to respect tier floors.

### Part 2: Minimum Additional Funds
If a schedule is structurally impossible (e.g. sum of floors > offer_total), no extra cash can fix it. But when a valid sequence exists and only fails the ledger simulation, the additional funds required are:
- **Lump Sum**: The maximum deficit across all dates, plus any shortfall to cover the total program fee by the final cadence date. The optimal date to inject this lump sum is the date of the first deficit (or `client.as_of_date + 1 day`), maximizing its utility for the entire simulation.
- **Monthly Increment**: Computed by taking the deficit at any given date and distributing it over the number of drafts that have landed *up to* that date. We take the maximum required increment across all dates. If a deficit occurs before any future drafts arrive, it's impossible to fix with an increment (`X = infinity`).

### Assumptions and Known Edge Cases
- **Token Pay Interpretation**: The rule states "at most `max_token_pays` payments are allowed to sit at the base minimum." Because our sequences are non-decreasing, these token pays must appear at the beginning of the sequence. Thus, I enforced this by simply setting the floor of any payment index $> \text{max\_token\_pays}$ to `base_minimum + 1`. This elegantly ensures the token limit is never breached.
- **Missing Cadence Dates for Fees**: If the horizon is so short that we cannot schedule any creditor payments ($M=0$), the offer is deemed structurally infeasible.
- **Rounding Strategy**: Python's native `round()` uses half-to-even. To strictly respect the "round-half-up" requirement for positive monetary values, I used `math.floor(val + 0.5)` for all percentage-based calculations.
- **Ledger Entries Beyond Horizon**: We simulate and verify the non-negativity of the balance up to the maximum date present in the ledger, even if it exceeds the horizon. Pre-committed debits must always be respected.
