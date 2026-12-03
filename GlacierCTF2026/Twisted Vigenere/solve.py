#!/usr/bin/env python3
# Twisted Vigenere - GlacierCTF 2026
#
# gen.py XORs a Python-Mersenne-Twister byte stream with the flag used as a
# repeating key.  The plaintext is 2536 bytes:
#     2536 = 2496 + 40        and    2496 = 624 * 4
# One MT19937 state is 624 words = 2496 bytes, so the first 624 words fully
# determine the stream.  If the key is right, untempering the first 2496
# plaintext bytes gives a state that predicts the trailing 40 bytes.
#
# That gives 320 linear conditions over GF(2) on the unknown key bits.  But a
# window produced by a *seeded* random.Random is not an arbitrary 624-word
# array: 19968-bit windows only span a 19937-dimensional subspace (that is the
# 31 redundant bits of MT19937's state).  Sampling windows and taking the
# orthogonal complement of their span yields 31 more linear conditions.  With
# all 351 conditions the key is pinned down.
import base64, glob, os, random

os.chdir(os.path.dirname(os.path.abspath(__file__)))
CT = base64.b64decode("".join(open(glob.glob("**/output.txt", recursive=True)[0]).read().split()))
NB = len(CT)
W, WIN = 624, 2496           # 624 words = one MT state window
OVER = NB - WIN              # 40 trailing bytes = the overhang check
NW = WIN * 8                 # 19968 bits per window
A, U, LO, M = 0x9908b0df, 0x80000000, 0x7fffffff, 397


def temper(y):
    y ^= y >> 11
    y ^= (y << 7) & 0x9d2c5680
    y &= 0xffffffff
    y ^= (y << 15) & 0xefc60000
    y &= 0xffffffff
    return y ^ (y >> 18)


def _ir(y, s):
    x = 0
    for i in range(31, -1, -1):
        b = (y >> i) & 1
        if i + s < 32:
            b ^= (x >> (i + s)) & 1
        x |= b << i
    return x


def _il(y, s, m):
    x = 0
    for i in range(32):
        b = (y >> i) & 1
        if i - s >= 0:
            b ^= ((x >> (i - s)) & 1) & ((m >> i) & 1)
        x |= b << i
    return x


def untemper(y):
    y = _ir(y, 18)
    y = _il(y, 15, 0xefc60000)
    y = _il(y, 7, 0x9d2c5680)
    return _ir(y, 11)


def overhang(pt):
    mt = [untemper(int.from_bytes(pt[i * 4:i * 4 + 4], "little")) for i in range(W)]
    words = [temper(mt[i]) for i in range(W)]
    while len(words) < (NB + 3) // 4:
        for i in range(W):
            y = (mt[i] & U) | (mt[(i + 1) % W] & LO)
            mt[i] = mt[(i + M) % W] ^ (y >> 1) ^ (A if y & 1 else 0)
        words += [temper(mt[i]) for i in range(W)]
    s = 0
    for k in range(OVER):
        i = WIN + k
        d = ((words[i // 4] >> (8 * (i % 4))) & 0xff) ^ pt[i]
        for t in range(8):
            s |= ((d >> t) & 1) << (8 * k + t)
    return s


# --- the 31 seeded-state constraints: orthogonal complement of the span of ---
# --- windows produced by real seeded generators.                          ---
basis = {}
for _ in range(21000):
    w = int.from_bytes(random.Random(os.urandom(32)).randbytes(WIN), "big")
    v = w
    while v:
        b = v.bit_length() - 1
        if b in basis:
            v ^= basis[b]
        else:
            basis[b] = v
            break
complement = []
for f in sorted(set(range(NW)) - set(basis)):
    c = 1 << f
    for b in sorted(basis):
        if bin(basis[b] & c).count("1") & 1:
            c |= 1 << b
    complement.append(c)


def syndrome(key):
    pt = bytes(CT[i] ^ key[i % len(key)] for i in range(NB))
    s = overhang(pt)
    w = int.from_bytes(pt[:WIN], "big")
    for j, c in enumerate(complement):
        s |= (bin(w & c).count("1") & 1) << (8 * OVER + j)
    return s


def make_key(L, bits):
    kb = bytearray(8 * L)
    for t in range(40):
        kb[t] = (b"gctf{"[t // 8] >> (t % 8)) & 1
    p = 0
    for i in range(5, L):
        for t in range(8):
            kb[8 * i + t] = bits[p]
            p += 1
    out = bytearray(L)
    for i in range(L):
        for t in range(8):
            out[i] |= kb[8 * i + t] << t
    return bytes(out)


def solve(L):
    n = 8 * (L - 5)
    base = syndrome(make_key(L, [0] * n))
    cols = []
    for i in range(n):
        v = [0] * n
        v[i] = 1
        cols.append(syndrome(make_key(L, v)) ^ base)
    nrows = 8 * OVER + len(complement)
    rows = [0] * nrows
    rhs = [0] * nrows
    for r in range(nrows):
        for i in range(n):
            if (cols[i] >> r) & 1:
                rows[r] |= 1 << i
        rhs[r] = (base >> r) & 1
    rr = list(zip(rows, rhs))
    piv, ri = [], 0
    for col in range(n):
        sel = next((i for i in range(ri, len(rr)) if (rr[i][0] >> col) & 1), -1)
        if sel < 0:
            continue
        rr[ri], rr[sel] = rr[sel], rr[ri]
        for i in range(len(rr)):
            if i != ri and (rr[i][0] >> col) & 1:
                rr[i] = (rr[i][0] ^ rr[ri][0], rr[i][1] ^ rr[ri][1])
        piv.append((col, ri))
        ri += 1
        if ri == len(rr):
            break
    for i in range(ri, len(rr)):
        if rr[i][0] == 0 and rr[i][1]:
            return None
    sol = [0] * n
    for col, r2 in piv:
        sol[col] = rr[r2][1]
    pset = {c for c, _ in piv}
    free = [c for c in range(n) if c not in pset]
    return sol, piv, rr, free, n


for L in range(5, 64):
    res = solve(L)
    if res is None:
        continue
    sol, piv, rr, free, n = res
    # expand the small kernel and keep printable flag-shaped keys
    basis_v = []
    for cf in free:
        v = [0] * n
        v[cf] = 1
        for col, r2 in reversed(piv):
            acc = 0
            for j in range(n):
                if j != col and (rr[r2][0] >> j) & 1:
                    acc ^= v[j]
            v[col] = acc
        basis_v.append(v)
    if len(free) > 20:
        continue
    for combo in range(1 << len(free)):
        bits = sol[:]
        for j in range(len(free)):
            if (combo >> j) & 1:
                bits = [a ^ b for a, b in zip(bits, basis_v[j])]
        key = make_key(L, bits)
        if key.startswith(b"gctf{") and key.endswith(b"}") and \
           all(32 <= c < 127 for c in key) and syndrome(key) == 0:
            print(key.decode())
