"""Enumerate bounded dishonest classic-GLV decompositions for BLS12-381 G1.

s = eps1*s1 + lambda*eps2*s2 (mod r), |s1|,|s2| < 2^129, that park the
accumulator of the last loop iteration on the table entry -- i.e. the pair
(2A1-t1, 2A2-t2) is a (short) vector of the GLV lattice."""
import random
from bls import p, r, LAMBDA, G, phi, add, neg, mul, inv, on_curve
from ladder import simulate


def gauss_reduce(b1, b2):
    b1 = tuple(b1); b2 = tuple(b2)
    while True:
        n1 = b1[0]*b1[0] + b1[1]*b1[1]
        n2 = b2[0]*b2[0] + b2[1]*b2[1]
        if n2 < n1:
            b1, b2 = b2, b1
            n1 = n2
        dot = b1[0]*b2[0] + b1[1]*b2[1]
        if dot >= 0:
            mu = (2*dot + n1) // (2*n1)
        else:
            mu = -((-2*dot + n1) // (2*n1))
        if mu == 0:
            return b1, b2
        b2 = (b2[0] - mu*b1[0], b2[1] - mu*b1[1])


def lattice_basis():
    V1, V2 = gauss_reduce((r, 0), (-LAMBDA, 1))
    assert (V1[0] + LAMBDA*V1[1]) % r == 0 and (V2[0] + LAMBDA*V2[1]) % r == 0
    return V1, V2


def split_coord(U):
    """signed odd U -> (s, t, eps) with eps*(2A-t) == U, A odd > 0"""
    eps = 1 if U > 0 else -1
    Ub = abs(U)
    for tt in (3, 1, -1, -3):
        A = Ub + tt
        if A & 1:
            continue
        A >>= 1
        if A <= 0 or not (A & 1):
            continue
        low = {3: 0b110, 1: 0b100, -1: 0b010, -3: 0b000}[tt] | 1
        s = ((A-1) << 2) + low
        return s, tt, eps
    return None


def build(U, V):
    c1, c2 = split_coord(U), split_coord(V)
    if not c1 or not c2:
        return None
    s1, t1, e1 = c1
    s2, t2, e2 = c2
    s = (e1*s1 + LAMBDA*e2*s2) % r
    if s == 0 or s % 9 == 0 or s1.bit_length() > 129 or s2.bit_length() > 129:
        return None
    return dict(s1=s1, s2=s2, neg1=(e1 < 0), neg2=(e2 < 0), t1=t1, t2=t2,
                e1=e1, e2=e2, s=s, U=U, V=V)


def enumerate_decompositions(rng=range(-8, 9)):
    V1, V2 = lattice_basis()
    out = []
    for a in rng:
        for b in rng:
            if a == 0 and b == 0:
                continue
            U = a*V1[0] + b*V2[0]
            V = a*V1[1] + b*V2[1]
            if U == 0 or V == 0 or not (U & 1) or not (V & 1):
                continue
            d = build(U, V)
            if not d:
                continue
            # confirm with the simulator: exception must land at i = 2
            Q = mul(random.randrange(1, r), G)
            _, info = simulate(Q, d["s1"], d["s2"], d["neg1"], d["neg2"])
            if [i for i, _ in info["exceptional"]] == [2]:
                out.append(d)
    return out


if __name__ == "__main__":
    for d in enumerate_decompositions():
        print("U,V bits=(%d,%d) t=(%d,%d) eps=(%d,%d) s1bits=%d s2bits=%d s%%9=%d" % (
            abs(d["U"]).bit_length(), abs(d["V"]).bit_length(), d["t1"], d["t2"],
            d["e1"], d["e2"], d["s1"].bit_length(), d["s2"].bit_length(), d["s"] % 9))
        print("  s1 =", d["s1"]); print("  s2 =", d["s2"]); print("  s  =", d["s"])