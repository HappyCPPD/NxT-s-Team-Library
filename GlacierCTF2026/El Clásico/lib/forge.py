"""Forge the chord slope: the exceptional doubleAndAdd(U, U) leaves lambda1
free, so the garbage the ladder returns is a one-parameter family of points.
Solve (x3-a)^3 == (y3+b)^2 for lambda1 (degree-8 polynomial over Fp)."""
import random
import sympy
from bls import p, r, LAMBDA, G, phi, add, neg, mul, inv, on_curve
from ladder import simulate

U_SYM = sympy.Symbol('u')
DEC = None


def set_decomposition(d):
    global DEC
    DEC = d


def out_of_slope(pt, uu):
    """literal doubleAndAddGeneric(p, pt, false) with the chord slope forced to uu"""
    x, y = pt
    x2 = (uu*uu - 2*x) % p
    lam = (uu + 2*y*inv((x2 - x) % p)) % p
    x3 = (lam*lam - x - x2) % p
    y3 = (lam*(x3 - x) - y) % p
    return (x3, y3)


def poly_roots(coeffs, p):
    def trim(f):
        f = [c % p for c in f]
        while len(f) > 1 and f[-1] == 0:
            f.pop()
        return f
    def iszero(f):
        return len(f) == 1 and f[0] == 0
    def pmod(f, g):
        f = trim(f); g = trim(g)
        if iszero(g):
            raise ZeroDivisionError
        dg = len(g) - 1
        if dg == 0:
            return [0]
        il = inv(g[-1], p)
        while len(f) - 1 >= dg and not iszero(f):
            c = f[-1]*il % p
            sh = len(f) - 1 - dg
            if c:
                for i in range(dg+1):
                    f[sh+i] = (f[sh+i] - c*g[i]) % p
            f = trim(f)
        return f
    def pmul(a, b):
        o = [0]*(len(a)+len(b)-1)
        for i, ai in enumerate(a):
            if ai:
                for j, bj in enumerate(b):
                    o[i+j] = (o[i+j] + ai*bj) % p
        return trim(o)
    def ppowmod(base, e, mod):
        res = [1]; base = pmod(base, mod)
        while e:
            if e & 1: res = pmod(pmul(res, base), mod)
            base = pmod(pmul(base, base), mod); e >>= 1
        return res
    def pgcd(x, y):
        x, y = trim(x), trim(y)
        while not iszero(y) and len(y) > 1:
            x, y = y, pmod(x, y)
        return x if iszero(y) else [1]
    f = trim(coeffs)
    if len(f) < 2:
        return []
    xp = ppowmod([0, 1], p, f)
    if len(xp) == 1:
        xp = [(xp[0] - 1) % p]
    else:
        xp[1] = (xp[1] - 1) % p
    g = pgcd(f, xp)
    roots, stack = [], ([g] if len(g) > 1 else [])
    while stack:
        h = stack.pop()
        if len(h) < 2:
            continue
        if len(h) == 2:
            roots.append((-h[0]*inv(h[1], p)) % p)
            continue
        ok = False
        for _ in range(300):
            d = random.randrange(p)
            t = ppowmod([d, 1], (p-1)//2, h)
            t = [(t[0]-1) % p] if len(t) == 1 else (t[:1] + [(t[1]-1) % p] + t[2:])
            if iszero(t):
                continue
            gg = pgcd(h, t)
            if 1 < len(gg) < len(h):
                rest = pmod(h, gg)
                stack.append(gg)
                if not iszero(rest):
                    stack.append(rest)
                ok = True
                break
        if not ok:
            return []
    return sorted(set(roots))


def slope_roots(pt, a, b):
    x, y = pt
    L = (U_SYM**3 - 3*x*U_SYM + 2*y) / (U_SYM**2 - 3*x)
    x3 = L**2 + x - U_SYM**2
    y3 = L*(x3 - x) - y
    F = sympy.cancel((x3 - a)**3 - (y3 + b)**2)
    num, _ = sympy.fraction(F)
    P = sympy.Poly(sympy.expand(num), U_SYM)
    return poly_roots([int(c) % p for c in reversed(P.all_coeffs())], p)


def build(a, b, tries=400):
    e1, e2 = DEC["e1"], DEC["e2"]
    t1, t2 = DEC["t1"], DEC["t2"]
    j = (e1*t1 + LAMBDA*e2*t2) % r          # table point  T = [t1]Q +/- [t2]Phi(Q)
    for _ in range(tries):
        P = mul(random.randrange(1, r), G)   # our input point, in G1
        ptab = mul(j, P)                     # the accumulator that must equal T
        for u in slope_roots(ptab, a, b):
            Q = out_of_slope(ptab, u)
            if (Q[0] - a)**3 % p != (Q[1] + b)**2 % p:
                continue
            if Q[0] % p == a % p:
                continue
            got, _ = simulate(P, DEC["s1"], DEC["s2"], DEC["neg1"], DEC["neg2"],
                              free={2: u})
            if got != Q:
                continue
            return dict(P=P, u=u, Q=Q, ptab=ptab, dec=DEC)
    return None


if __name__ == "__main__":
    import sys
    from decomp import enumerate_decompositions
    set_decomposition(enumerate_decompositions()[0])
    a, b = int(sys.argv[1]), int(sys.argv[2])
    res = build(a, b)
    print("P     :", res["P"])
    print("slope :", res["u"])
    print("Q     :", res["Q"], " on cubic:",
          (res["Q"][0]-a)**3 % p == (res["Q"][1]+b)**2 % p)
    print("s     :", res["dec"]["s"], " s%9 =", res["dec"]["s"] % 9)