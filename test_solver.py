"""I used test_solver.py earlier as a temporary sandbox to design, test, and prove out the complex math logic behind the "Lexicographically Smallest Search" algorithm (specifically, the segment partitioning and the Frobenius coin constraint math).
This file is not used in the final solution but was crucial for developing the core mathematical solver and verifying it with small, concrete examples before moving to the full constraint satisfaction solver in feasibility/solver.py.
"""
 
import math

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
                if res is not None:
                    return [v] + res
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
    for m in range(1, max_parts + 1):
        yield from solve(k, m)

def get_staircase(k, offer_total, floors, max_segments):
    best_p = None
    for L in get_all_compositions(k, max_segments):
        floors_for_blocks = []
        cur = 0
        for length in L:
            floors_for_blocks.append(floors[cur + length - 1])
            cur += length
            
        V = get_best_V(L, floors_for_blocks, offer_total)
        if V is not None:
            p = []
            for length, v in zip(L, V):
                p.extend([v] * length)
            if best_p is None or p < best_p:
                best_p = p
    return best_p

print(get_staircase(12, 100000, [2500]*12, 4))
print(get_staircase(6, 100000, [2500]*6, 2))
