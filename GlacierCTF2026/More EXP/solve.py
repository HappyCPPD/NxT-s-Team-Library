#!/usr/bin/env python3
import socket, json, time
from math import gcd

HOST, PORT = "challs.glacierctf.com", 13374
s = socket.create_connection((HOST, PORT), timeout=15)
buf = b""

def recv_until(tok=b"> ", timeout=15):
    global buf
    s.settimeout(timeout)
    while tok not in buf:
        d = s.recv(4096)
        if not d:
            break
        buf += d
    out, buf = buf, b""
    return out

def ask(obj):
    s.sendall((json.dumps(obj) + "\n").encode())
    time.sleep(0.4)
    text = recv_until().decode(errors="replace")
    lines = [l for l in text.splitlines() if "Your encrypted message" in l]
    return int(lines[-1].split("0x")[1].strip(), 16)

_init = recv_until()
print(_init.decode(errors="replace")[:200].strip())

E = 0x10001
e1, e2 = E, E + 1  # 65537, 65538 : coprime

# 1) N recovery: for base b, c_b = b^E mod N ; b^(2E) mod N == (b^E)^2 mod N
#    so N | (b^E)^2 - (b^2)^E.  gcd over several bases isolates N.
N = 0
for b in (2, 3, 5, 7, 11, 13):
    x = ask({"e": E, "msg": b})
    y = ask({"e": E, "msg": b * b})
    N = gcd(N, x * x - y) if N else (x * x - y)
print("N bits:", N.bit_length())

# 2) encrypt the flag with two coprime exponents
c1 = ask({"e": e1})
c2 = ask({"e": e2})
print("c1,c2 captured")

# 3) bezout: u*e1 + v*e2 = 1  ->  m = c1^u * c2^v mod N
def egcd(a, b):
    if b == 0:
        return a, 1, 0
    g, x, y = egcd(b, a % b)
    return g, y, x - (a // b) * y

g, u, v = egcd(e1, e2)
assert g == 1
assert gcd(c1, N) == 1, "c1 not invertible"

def pe(base, exp) -> int:
    if exp < 0:
        return pow(pow(base, -exp, N), -1, N)
    return pow(base, exp, N)

m = (pe(c1, u) * pe(c2, v)) % N
raw = m.to_bytes((m.bit_length() + 7) // 8, "big")
print("recovered bytes:", raw)
