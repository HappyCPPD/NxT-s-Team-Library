"""BLS12-381 G1 helpers + faithful simulator of gnark v0.16.4 scalarMulGLV (classic GLV)."""
import json, random

p = 0x1a0111ea397fe69a4b1ba7b6434bacd764774b84f38512bf6730d2a0f6b0f6241eabfffeb153ffffb9feffffffffaaab
r = 0x73eda753299d7d483339d80809a1d80553bda402fffe5bfeffffffff00000001
LAMBDA = 228988810152649578064853576960394133503
Gx = 0x17f1d3a73197d7942695638c4fa9ac0fc3688c4f9774b905a14e3a3f171bac586c55e83ff97a1aeffb3af00adb22c6bb
Gy = 0x08b3f481e3aaa0f1a09e30ed741d8ae4fcf5e095d5d00af600db18cb2c04b3edd03cc744a2888ae40caa232946c5e7e1
G = (Gx, Gy)

def inv(a, m=p):
    return pow(a, -1, m)

# ---- curve ops (short Weierstrass y^2 = x^3 + 4), None = infinity
def add(P, Q):
    if P is None: return Q
    if Q is None: return P
    x1, y1 = P; x2, y2 = Q
    if x1 == x2 and (y1 + y2) % p == 0: return None
    if P == Q:
        lam = (3 * x1 * x1) * inv(2 * y1) % p
    else:
        lam = (y2 - y1) * inv(x2 - x1) % p
    x3 = (lam * lam - x1 - x2) % p
    y3 = (lam * (x1 - x3) - y1) % p
    return (x3, y3)

def neg(P):
    return None if P is None else (P[0], (-P[1]) % p)

def mul(k, P):
    R = None
    if k < 0:
        P = neg(P); k = -k
    while k:
        if k & 1: R = add(R, P)
        P = add(P, P); k >>= 1
    return R

def on_curve(P):
    return P is not None and (P[1] * P[1] - P[0] ** 3 - 4) % p == 0

# cube root of unity used by the endomorphism  Phi(x,y) = (omega*x, y)
def find_omega():
    cands = set()
    for g in (2, 3, 5, 6, 7, 10, 11, 12):
        w = pow(g, (p-1)//3, p)
        if w != 1:
            cands.add(w); cands.add(w*w % p)
    for w in cands:
        cand = (w * Gx % p, Gy)
        if mul(LAMBDA, G) == cand:
            return w
    return None

OMEGA = find_omega()

def phi(P):
    return None if P is None else (OMEGA * P[0] % p, P[1])

# ---------------- GLV lattice: {(u,v) : u + lambda*v = 0 mod r}
def gauss_reduce(b1, b2):
    while True:
        if b2[0]*b2[0] + b2[1]*b2[1] < b1[0]*b1[0] + b1[1]*b1[1]:
            b1, b2 = b2, b1
        mu = round((b1[0]*b2[0] + b1[1]*b2[1]) / (b1[0]*b1[0] + b1[1]*b1[1]))
        if mu == 0:
            return b1, b2
        b2 = (b2[0] - mu*b1[0], b2[1] - mu*b1[1])

LAT1, LAT2 = gauss_reduce((r, 0), (-LAMBDA, 1))
assert (LAT1[0] + LAMBDA*LAT1[1]) % r == 0 and (LAT2[0] + LAMBDA*LAT2[1]) % r == 0

# ---------------- faithful ladder simulation
def digit_of(bits, i):
    """signed odd digit for window (i, i-1), matching the mux table"""
    return 4*bits[i] + 2*bits[i-1] - 3

# table index 0..7 -> (a,b) meaning  a*eps1*Q + b*eps2*Phi(Q)
TAB = {0: (-3, -3),   # T6
       1: ( 1, -3),   # T10
       2: (-3,  1),   # T14
       3: ( 1,  1),   # T2
       4: (-1, -3),   # T7
       5: ( 3, -3),   # T11
       6: (-1,  1),   # T15
       7: ( 3,  1)}   # T3

def simulate(Q, s1, s2, neg1, neg2, free_slope=None, trace=False):
    """Run the classic-GLV loop. free_slope: value of lambda1 to inject at an
    exceptional doubleAndAdd (p == q). Returns (result point, info dict)."""
    nbits = r.bit_length() >> 1
    nbits = (r.bit_length() >> 1) + 2
    if nbits % 2 == 0:
        nbits += 0   # first-iteration block would run
    else:
        nbits += 1   # else branch: nbits++
    b1 = [(s1 >> i) & 1 for i in range(nbits + 2)]
    b2 = [(s2 >> i) & 1 for i in range(nbits + 2)]
    e1 = -1 if neg1 else 1
    e2 = -1 if neg2 else 1
    Q1p = (Q[0], e1*Q[1] % p)
    Q2p = (phi(Q)[0], e2*phi(Q)[1] % p)
    Acc = add(Q1p, Q2p)
    info = {"exceptional": [], "nbits": nbits}
    for i in range(nbits-2, 0, -2):
        selY = b1[i] + 2*b2[i] + 4*b1[i-1] + 8*b2[i-1]
        selX = selY if selY < 8 else 15 - selY
        a, b = TAB[selX]
        T = (add(mul(a, Q1p), mul(b, Q2p)))
        if b2[i-1]:
            T = neg(T)
        # Acc = double(Acc)   (incomplete tangent)
        if Acc is None or Acc[1] % p == 0:
            raise RuntimeError("tangent degenerate at i=%d" % i)
        P2 = mul(2, Acc)
        # doubleAndAdd(P2, T)  (incomplete chord)
        if P2[0] % p == T[0] % p:
            if P2[1] % p != T[1] % p:
                raise RuntimeError("p = -q at i=%d (unsatisfiable)" % i)
            info["exceptional"].append((i, P2))
            if free_slope is None:
                lam1 = 3*P2[0]*P2[0] % p * inv(2*P2[1]) % p
            else:
                lam1 = free_slope % p
        else:
            lam1 = (T[1]-P2[1]) * inv(T[0]-P2[0]) % p
        x2 = (lam1*lam1 - 2*P2[0]) % p
        if (x2 - P2[0]) % p == 0:
            raise RuntimeError("lambda2 denominator zero at i=%d" % i)
        lam2 = (lam1 + 2*P2[1]*inv(x2-P2[0])) % p
        x3 = (lam2*lam2 - P2[0] - x2) % p
        y3 = (lam2*(x3-P2[0]) - P2[1]) % p
        Acc = (x3, y3)
        if trace:
            print(" i=%3d selX=%d T=(%d,%d) acc=" % (i, selX, a, b), hex(Acc[0])[:12])
    # i = 0 corrections (complete unified additions)
    if b1[0]:
        pass  # Select keeps Acc
    else:
        Acc = add(neg(Q1p), Acc) if True else Acc
    if b2[0]:
        pass
    else:
        if b1[0]:
            Acc = add(neg(Q2p), Acc)
        else:
            Acc = add(neg(Q2p), Acc)
    return Acc, info

def doubleAndAdd(p_pt, q_pt, lam1):
    """literal doubleAndAddGeneric(p,q,false) with free lam1"""
    x2 = (lam1*lam1 - p_pt[0] - q_pt[0]) % p
    lam2 = (lam1 + 2*p_pt[1]*inv((x2 - p_pt[0]) % p)) % p
    x3 = (lam2*lam2 - p_pt[0] - x2) % p
    y3 = (lam2*(x3 - p_pt[0]) - p_pt[1]) % p
    return (x3, y3)

def split_coord(U):
    """from v0.16.5 regression test: given |u| odd, return (s, t, ok)"""
    for tt in (3, 1, -1, -3):
        A = U + tt
        if A & 1:
            continue
        A >>= 1
        if A <= 0 or not (A & 1):
            continue
        low = {3: 0b110, 1: 0b100, -1: 0b010, -3: 0b000}[tt] | 1
        s = ((A-1) << 2) + low
        return s, tt
    return None, None

if __name__ == "__main__":
    print("omega =", OMEGA, "check omega^2+omega+1:", (OMEGA*OMEGA+OMEGA+1) % p == 0)
    print("lambda^2+lambda+1 mod r:", (LAMBDA*LAMBDA+LAMBDA+1) % r == 0)
    print("lattice basis:", LAT1, LAT2)
    # validate the simulation on an honest random decomposition
    for trial in range(3):
        s1 = random.randrange(1, 1 << 100)
        s2 = random.randrange(1, 1 << 100)
        neg1 = bool(random.getrandbits(1)); neg2 = bool(random.getrandbits(1))
        Q = mul(random.randrange(1, r), G)
        got, info = simulate(Q, s1, s2, neg1, neg2)
        s = ((-s1 if neg1 else s1) + LAMBDA * (-s2 if neg2 else s2)) % r
        want = mul(s, Q)
        print("honest trial", trial, "match:", got == want, "exceptional:", info["exceptional"])
    # the v0.16.5 "reporter" decomposition: s1 = 2*LAMBDA+9, s2 = 7
    s1 = 2*LAMBDA + 9; s2 = 7
    Q = G
    got, info = simulate(Q, s1, s2, False, False)
    s = (s1 + LAMBDA*s2) % r
    print("reporter decomposition: exceptional steps:", [(i,) for i, _ in info["exceptional"]],
          "result==[s]P:", got == mul(s, Q), " s==9*(lambda+1):", s == 9*(LAMBDA+1) % r)