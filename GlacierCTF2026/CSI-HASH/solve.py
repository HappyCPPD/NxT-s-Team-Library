#!/usr/bin/env python3
# CSI-HASH exploit: the digest's block function is a state->state map on a
# canonical Montgomery coefficient. An all-zero block runs zero isogenies and
# hands the state straight to montgomery_coefficient(), which returns the same
# canonical coefficient it was given -- i.e. the zero block is the identity.
# So challenge || (32 zero bytes) hashes to the same value as challenge.
#
# (The 32 zero bytes must be a *whole* block. A shorter tail gets padded with
# 0x80 bytes and is no longer the empty walk.)
import argparse, socket, sys, time

HOST, PORT = "challs.glacierctf.com", 13378
BLOCK = 32


def read_until(s, marker, timeout):
    s.settimeout(timeout)
    buf = b""
    while marker not in buf:
        d = s.recv(4096)
        if not d:
            break
        buf += d
    return buf


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=HOST)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--timeout", type=float, default=300.0)
    args = ap.parse_args()

    s = socket.create_connection((args.host, args.port), timeout=30)
    banner = read_until(s, b"> ", 60).decode(errors="replace")
    print(banner, end="")
    challenge = banner.split("challenge:")[1].strip().splitlines()[0].strip()
    print(f"[*] challenge = {challenge!r} ({len(challenge)} bytes)")

    payload = challenge.encode() + b"\x00" * BLOCK
    print(f"[*] sending {len(payload)} bytes = challenge || 32 NULs")
    s.sendall(payload + b"\n")

    t0 = time.time()
    out = b""
    s.settimeout(args.timeout)
    while True:
        try:
            d = s.recv(4096)
        except socket.timeout:
            print(f"[!] no data after {time.time()-t0:.0f}s", file=sys.stderr)
            break
        if not d:
            break
        out += d
    text = out.decode(errors="replace")
    print(text)
    print(f"[*] round trip {time.time()-t0:.1f}s")
    if "gctf{" in text:
        flag = text[text.index("gctf{"):].split("}")[0] + "}"
        print("[+] FLAG:", flag)
        return 0
    print("[-] no flag in response", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())