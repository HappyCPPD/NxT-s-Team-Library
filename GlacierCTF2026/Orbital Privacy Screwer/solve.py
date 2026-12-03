#!/usr/bin/env python3
"""Independent re-derivation of the Orbital Privacy Screwer flag from a fresh live instance.
Captures timings AND the carrier flag, cross-checks them, and prints every symbol position."""
import socket, ssl, time, json, statistics, sys, re

URL = sys.argv[1] if len(sys.argv) > 1 else open("/tmp/ops_url.txt").read().strip()
host = URL.split("//")[1]
UA = "Mozilla/5.0 (X11; Linux x86_64; rv:130.0) Gecko/20100101 Firefox/130.0"

MORSE = {
 '.-':'A','-...':'B','-.-.':'C','-..':'D','.':'E','..-.':'F','--.':'G','....':'H',
 '..':'I','.---':'J','-.-':'K','.-..':'L','--':'M','-.':'N','---':'O','.--.':'P',
 '--.-':'Q','.-.':'R','...':'S','-':'T','..-':'U','...-':'V','.--':'W','-..-':'X',
 '-.--':'Y','--..':'Z','-----':'0','.----':'1','..---':'2','...--':'3','....-':'4',
 '.....':'5','-....':'6','--...':'7','---..':'8','----.':'9',
}

def run(idx):
    path = "/api/acquire?q=status&reqId=v%d_%d&sessionId=sv%d" % (idx, int(time.time()*1000), idx)
    s = ssl.create_default_context().wrap_socket(
        socket.create_connection((host, 443), timeout=20), server_hostname=host)
    s.sendall(("GET %s HTTP/1.1\r\nHost: %s\r\nUser-Agent: %s\r\nAccept: text/event-stream\r\nConnection: keep-alive\r\n\r\n"
               % (path, host, UA)).encode())
    buf, hd, seq = b"", False, []
    while True:
        try:
            d = s.recv(8192)
        except socket.timeout:
            break
        if not d:
            break
        t = time.perf_counter(); buf += d
        if not hd and b"\r\n\r\n" in buf:
            _, buf = buf.split(b"\r\n\r\n", 1); hd = True
        while b"\n\n" in buf:
            fr, buf = buf.split(b"\n\n", 1)
            if not fr.strip():
                continue
            body = fr.decode("utf-8", "replace")
            if '"type": "step"' in body:
                seq.append((t, json.loads(body[body.index("{"):])))
            elif '"type": "complete"' in body:
                seq.append((t, {"type": "complete"}))
        if seq and seq[-1][1].get("type") == "complete":
            break
    s.close()
    return seq

runs = []
for i in range(5):
    try:
        sq = run(i)
        steps = [x for x in sq if x[1].get("type") == "step"]
        comp = [x for x in sq if x[1].get("type") == "complete"]
        if len(steps) != 67 or not comp:
            print("run %d: unexpected shape steps=%d comp=%d" % (i, len(steps), len(comp)), flush=True)
            continue
        d = [round((steps[j+1][0]-steps[j][0])*1000, 1) for j in range(66)]
        d.append(round((comp[0][0]-steps[-1][0])*1000, 1))
        runs.append(d)
        print("run %d ok sum=%.1f" % (i, sum(d)), flush=True)
    except Exception as e:
        print("run %d err %s" % (i, e), flush=True)

json.dump(runs, open("/tmp/ops_runs2.json", "w"))
med = [round(statistics.median(r[i] for r in runs), 1) for i in range(67)]
spread = [round(max(r[i] for r in runs) - min(r[i] for r in runs), 1) for i in range(67)]
syms = ["." if d < 100 else ("-" if d < 168 else " ") for d in med]

print("\npos  median  spread  symbol")
for i, (m, sp, s) in enumerate(zip(med, spread, syms)):
    print("%3d  %6.1f  %6.1f   %s" % (i, m, sp, s))
print("\nmorse:", "".join(syms))
toks = "".join(syms).split(" ")
print("tokens:", " ".join(toks))
print("FLAG:", "".join(MORSE.get(t, "?") for t in toks))
print("counts: dots=%d dashes=%d seps=%d total=%.1f ms" % (
    syms.count("."), syms.count("-"), syms.count(" "), sum(med)))
print("worst spread:", max(spread), "ms")

# What comes off the wire has no wrapper and no case. The deployed encoder drops the
# braces (a braced 18-char flag would cost 81 events, not the 67 the service sends), and
# it uppercases the flag before encoding, so Morse cannot carry case at all. The
# placeholder flag.txt shipped alongside the challenge is lowercase and unbraced, and
# that is the only hint going for the case.
inner = "".join(MORSE.get(t, "?") for t in toks)[len("GCTF"):]
print()
print("FLAG: gctf{%s}" % inner.lower())

# carrier cross-check on the last run's captured frames
sq = run(99)
steps = [x[1] for x in sq if x[1].get("type") == "step"]
carrier = [bool(x.get("carrier")) for x in steps]
print("\ncarrier vs timing (separator positions):")
pred_sep = [i for i, s in enumerate(syms) if s == " "]
act_sep = [i for i, c in enumerate(carrier) if not c]
print("timing seps:", pred_sep)
print("carrier seps:", act_sep)
print("match:", pred_sep == act_sep)
