"""Faithful simulator of gnark v0.16.4 sw_emulated.scalarMulGLV (classic GLV path)."""
import random
from bls import p, r, LAMBDA, G, OMEGA, phi, add, neg, mul, inv, on_curve, LAT1, LAT2

TAB = {0: (-3, -3), 1: (1, -3), 2: (-3, 1), 3: (1, 1),
       4: (-1, -3), 5: (3, -3), 6: (-1, 1), 7: (3, 1)}

def nbits_of():
    n = (r.bit_length() >> 1) + 2
    if n % 2 == 0:
        return n, True      # first-iteration block runs
    return n + 1, False

def simulate(Q, s1, s2, neg1=False, neg2=False, free=None, trace=False):
    """free: dict {iteration_index: lambda1} injecting a forged chord slope."""
    free = free or {}
    nbits, firstblock = nbits_of()
    b1 = [(s1 >> i) & 1 for i in range(nbits + 2)]
    b2 = [(s2 >> i) & 1 for i in range(nbits + 2)]
    e1, e2 = (-1 if neg1 else 1), (-1 if neg2 else 1)
    Q1 = (Q[0], e1 * Q[1] % p)
    Q2 = (phi(Q)[0], e2 * phi(Q)[1] % p)
    T2v = add(Q1, Q2)                      # B1 = Q + Phi(Q)
    T5 = neg(T2v)
    T6 = neg(add(mul(3, Q1), mul(3, Q2)))
    T3 = add(mul(3, Q1), Q2)
    T7 = neg(add(Q1, mul(3, Q2)))
    T10 = add(Q1, neg(mul(3, Q2)))
    T11 = add(mul(3, Q1), neg(mul(3, Q2)))
    T12 = add(neg(Q2), Q1)
    T15 = neg(T12)
    T14 = neg(add(mul(3, Q1), neg(Q2)))
    Tlist = {0: T6, 1: T10, 2: T14, 3: T2v, 4: T7, 5: T11, 6: T15, 7: T3}
    Acc = T2v
    info = {"exceptional": [], "nbits": nbits}
    if firstblock:
        xr = T15 if (b1[nbits-1] ^ b2[nbits-1]) else T12
        ysel = (b1[nbits-1], b2[nbits-1])
        ymap = {(0,0): T5, (1,0): T12, (0,1): T15, (1,1): T2v}
        T = (xr[0], ymap[ysel][1])
        Acc = mul(2, Acc)
        Acc = add(Acc, T)
    for i in range(nbits-2, 0, -2):
        selY = b1[i] + 2*b2[i] + 4*b1[i-1] + 8*b2[i-1]
        selX = selY if selY < 8 else 15 - selY
        T = Tlist[selX]
        if b2[i-1]:
            T = neg(T)
        if Acc is None or Acc[1] == 0:
            raise RuntimeError("2-torsion doubling at i=%d" % i)
        P2 = mul(2, Acc)
        if P2[0] == T[0]:
            if P2[1] != T[1]:
                raise RuntimeError("p = -q at i=%d" % i)
            info["exceptional"].append((i, P2))
            if i in free:
                lam1 = free[i] % p
            else:
                lam1 = (3*P2[0]*P2[0]) * inv(2*P2[1]) % p
        else:
            lam1 = (T[1]-P2[1]) * inv((T[0]-P2[0]) % p) % p
        x2 = (lam1*lam1 - P2[0] - T[0]) % p
        if (x2 - P2[0]) % p == 0:
            raise RuntimeError("lambda2 denominator 0 at i=%d" % i)
        lam2 = (lam1 + 2*P2[1]*inv((x2-P2[0]) % p)) % p
        x3 = (lam2*lam2 - P2[0] - x2) % p
        y3 = (lam2*(x3-P2[0]) - P2[1]) % p
        Acc = (x3, y3)
        if trace:
            print("  i=%3d selX=%d T=%s" % (i, selX, ("inf" if T is None else "(%d,%d)" % T)), "acc.x=", hex(Acc[0])[:14])
    # i = 0: complete (AddUnified) corrections
    tmp = add(neg(Q1), Acc)
    Acc = Acc if b1[0] else tmp
    tmp = add(neg(Q2), Acc)
    Acc = Acc if b2[0] else tmp
    return Acc, info

if __name__ == "__main__":
    ok = True
    for (a, b) in [(1,0),(0,1),(1,1),(2,0),(0,2),(3,3),(7,7),(7,0),(0,7),(5,3)]:
        got, info = simulate(G, a, b)
        want = mul(a + LAMBDA*b, G)
        print("s1=%d s2=%d match=%s" % (a, b, got == want)); ok &= (got == want)
    for t in range(3):
        s1 = random.randrange(1, 1 << 126); s2 = random.randrange(1, 1 << 126)
        n1, n2 = bool(random.getrandbits(1)), bool(random.getrandbits(1))
        Q = mul(random.randrange(1, r), G)
        got, info = simulate(Q, s1, s2, n1, n2)
        s = ((-s1 if n1 else s1) + LAMBDA*(-s2 if n2 else s2)) % r
        print("random honest", t, got == mul(s, Q)); ok &= (got == mul(s, Q))
    # v0.16.5 "reporter" decomposition
    s1, s2 = 2*LAMBDA+9, 7
    got, info = simulate(G, s1, s2)
    print("reporter: exceptional at", [i for i, _ in info["exceptional"]], "result==[s]P:",
          got == mul((s1+LAMBDA*s2) % r, G))
    print("ALL OK:", ok)