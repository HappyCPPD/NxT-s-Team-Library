#!/usr/bin/env python3
"""GlacierCTF 2026 -- El Clasico.  End-to-end solve.

The circuit asks for a Groth16 proof of the false statement

    exists Q = [s]P, P in G1(BLS12-381),  Q.x != A.x,  (Q.x-A.x)^3 == (Q.y+A.y)^2

Only two points of G1 sit on the cuspidal cubic (X-a)^3 = (Y+b)^2: the point at
infinity and -A.  -A is rejected by `AssertIsDifferent(Q.x, A.x)`, so there is
no honest witness.  The hole is in gnark v0.16.4's classic-GLV scalar
multiplication: the sub-scalars come from a hint constrained only by
s1 + lambda*s2 == s (mod r), so a bounded dishonest decomposition can park the
accumulator on the table entry at the last loop iteration.  The incomplete
`doubleAndAdd(U, U)` then leaves its chord slope unconstrained, and the forged
slope turns the scalar-mul output into any point we like.  We aim it at the
cubic.

Usage:
    ./solve.py --chall-dir "../../El Clásico/el-clasico" [--no-submit]
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lib"))

URL = "https://el-clasico.web.glacierctf.com"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")

GNARK_VERSION = "v0.16.4"
PATCHED_FILES = ["std/algebra/emulated/sw_emulated/slopes.go",
                 "std/algebra/emulated/sw_emulated/hints.go"]


def http(url, data=None):
    req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
    if data is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read().decode()


# ---------------------------------------------------------------- step 1: forge
def forge(a, b):
    """bounded dishonest GLV decomposition -> exceptional last iteration ->
    forged chord slope -> output on the cubic."""
    import decomp
    import forge as F
    from bls import p, on_curve

    cands = decomp.enumerate_decompositions()
    if not cands:
        raise SystemExit("no bounded exceptional decomposition survived s % 9 != 0")
    F.set_decomposition(cands[0])
    res = F.build(a, b)
    if not res:
        raise SystemExit("no slope lands the forged output on the cubic")
    P, Q, u = res["P"], res["Q"], res["u"]
    assert (Q[0] - a) ** 3 % p == (Q[1] + b) ** 2 % p, "cubic check"
    assert Q[0] % p != a % p, "AssertIsDifferent would reject"
    d = res["dec"]
    return {"a": str(a), "b": str(b), "s": str(d["s"]), "px": str(P[0]), "py": str(P[1]),
            "s1": str(d["s1"]), "s2": str(d["s2"]), "neg1": d["neg1"], "neg2": d["neg2"],
            "slope": str(u), "qx": str(Q[0]), "qy": str(Q[1])}


# ------------------------------------------------------- step 2: build prover
def build_prover(chall_dir, work):
    """copy gnark v0.16.4, patch the two hint bodies, build the prover."""
    src = subprocess.run(["go", "env", "GOMODCACHE"], capture_output=True, text=True,
                         check=True).stdout.strip()
    gnark_src = os.path.join(src, "github.com/consensys/gnark@" + GNARK_VERSION)
    local = os.path.join(work, "gnark-local")
    if not os.path.isdir(local):
        shutil.copytree(gnark_src, local)
        subprocess.run(["chmod", "-R", "u+w", local], check=True)
    slopes = os.path.join(local, "std/algebra/emulated/sw_emulated/slopes.go")
    if "elcEnv" not in open(slopes).read():
        subprocess.run(["patch", "-p1", "-d", local, "-i",
                        os.path.join(HERE, "prover", "hint-patch.diff")], check=True)
    shutil.copy(os.path.join(HERE, "prover", "elc_patch.go"),
                os.path.join(local, "std/algebra/emulated/sw_emulated/elc_patch.go"))
    if not os.path.exists(os.path.join(work, "main.go")):
        shutil.copy(os.path.join(HERE, "prover", "main.go"), work)
    if not os.path.exists(os.path.join(work, "go.mod")):
        with open(os.path.join(work, "go.mod"), "w") as f:
            f.write("module elcprover\n\ngo 1.26.8\n\nrequire (\n"
                    "\tgithub.com/consensys/gnark v0.16.4\n"
                    "\tgithub.com/consensys/gnark-crypto v0.21.1-0.20260913224755-1409fe592052\n"
                    ")\n\nreplace github.com/consensys/gnark => ./gnark-local\n")
        subprocess.run(["go", "mod", "tidy"], cwd=work, check=True)
    subprocess.run(["go", "build", "-o", "elcprover", "."], cwd=work, check=True)
    return os.path.join(work, "elcprover")


def prove(exe, chall_dir, w):
    env = dict(os.environ)
    for k, v in [("ELC_A", w["a"]), ("ELC_B", w["b"]), ("ELC_S", w["s"]),
                 ("ELC_PX", w["px"]), ("ELC_PY", w["py"]),
                 ("ELC_S1", w["s1"]), ("ELC_S2", w["s2"]),
                 ("ELC_NEG1", "1" if w["neg1"] else "0"),
                 ("ELC_NEG2", "1" if w["neg2"] else "0"),
                 ("ELC_SLOPE", w["slope"])]:
        env[k] = v
    out = subprocess.run([exe, chall_dir], capture_output=True, text=True, env=env)
    if out.returncode != 0:
        sys.stderr.write(out.stderr[-4000:])
        raise SystemExit("prover failed")
    sys.stderr.write(out.stderr)
    # gnark's logger writes to stdout, so the proof is the last hex-only line
    hexline = [l.strip() for l in out.stdout.splitlines()
               if l.strip() and all(c in "0123456789abcdef" for c in l.strip())][-1]
    return hexline


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chall-dir", default="../../El Clásico/el-clasico",
                    help="dir with pk.hex and vk.hex")
    ap.add_argument("--work", default="work")
    ap.add_argument("--no-submit", action="store_true")
    args = ap.parse_args()

    print("[*] fetching target")
    chal = json.loads(http(URL + "/challenge"))
    a, b = int(chal["a"]), int(chal["b"])
    print("    a =", a, "\n    b =", b)

    print("[*] forging witness")
    w = forge(a, b)
    print("    s      =", w["s"], "(s %% 9 = %d)" % (int(w["s"]) % 9))
    print("    P      =", (w["px"], w["py"]))
    print("    slope  =", w["slope"])
    print("    Q      =", (w["qx"], w["qy"]))
    json.dump(w, open(os.path.join(HERE, "witness.json"), "w"), indent=1)

    print("[*] building patched prover (one-off, ~1 min)")
    os.makedirs(args.work, exist_ok=True)
    exe = build_prover(os.path.abspath(args.chall_dir), os.path.abspath(args.work))

    print("[*] generating proof")
    proof_hex = prove(exe, os.path.abspath(args.chall_dir), w)

    if args.no_submit:
        print("[*] proof:", proof_hex[:64], "...")
        return
    body = json.dumps({"s": w["s"], "p_x": w["px"], "p_y": w["py"],
                       "proof_hex": proof_hex}).encode()
    print("[*] submitting")
    print(http(URL + "/submit", body))


if __name__ == "__main__":
    main()