#!/usr/bin/env python3
"""GlacierCTF 2026 - mircosoft (rev)

mircosoft.exe is a double-packed PE.  Stage 1 is an obfuscated state machine
that decrypts a stage-2 PE into RWX memory; stage 2 loads license.bin and
refuses to run unless the license is bound to the machine it was issued for.
admin_machine.dmp is a minidump of the machine it *was* issued for.

Stage 2 builds a 110-byte "machine fingerprint", hashes it and compares against
license[0x08:0x18].  The fingerprint is assembled in three passes, each triggered
by deliberately faulting (a syscall that fires a ProcessInstrumentationCallback,
an int3, and a ud2) so a vectored exception handler does the work:

    [0x00:0x30] CPUID brand string (leaves 0x80000002..4), NUL padded
    [0x30:0x34] volume serial of C: (FILE_FS_VOLUME_INFORMATION)
    [0x34:0x58] HKLM\\SOFTWARE\\Microsoft\\Cryptography\\MachineGuid, ASCII
    [0x58:0x68] SMBIOS type-1 UUID
    [0x68:0x6e] NIC MAC (first adapter with a non-zero address)

That hash doubles as an oracle: if our reconstruction is right it must equal the
value already sitting in the license.  The 16-byte table that actually keys the
flag is derived from the same fingerprint, so a passing oracle also proves the
table.

This script parses admin_machine.dmp itself, rebuilds the fingerprint, checks
both oracles and decrypts the flag.
"""
import struct

DUMP = 'admin_machine.dmp'
LICENSE = 'license.bin'

# ---------------------------------------------------------------- minidump ---
# The dump carries seven memory ranges.  The interesting ones are the buffers
# stage 2 handed to the APIs that collect the machine identity.
RANGE_CPUID = 0x000000007ffe0000   # KUSER_SHARED_DATA (vendor/brand text)
RANGE_HIVE = 0x000001c000000000    # SOFTWARE hive image (MachineGuid)
RANGE_SMBIOS = 0x0000020000000000  # RawSMBIOSData
RANGE_ADAPTERS = 0x0000021000000000  # IP_ADAPTER_INFO
RANGE_VOLUME = 0x0000022000000000  # FILE_FS_VOLUME_INFORMATION


def load_ranges(path):
    data = open(path, 'rb').read()
    nstreams, dir_rva = struct.unpack_from('<II', data, 8)
    out = {}
    for i in range(nstreams):
        stype, size, rva = struct.unpack_from('<III', data, dir_rva + i * 12)
        if stype != 5:                      # MemoryListStream
            continue
        n = struct.unpack_from('<I', data, rva)[0]
        for j in range(n):
            base, sz, off = struct.unpack_from('<QII', data, rva + 4 + j * 16)
            out[base] = data[off:off + sz]
    return out


mem = load_ranges(DUMP)
lic = open(LICENSE, 'rb').read()

brand = mem[RANGE_CPUID][0x274:0x274 + 48]
volser = mem[RANGE_VOLUME][0x40 + 8:0x40 + 12]
hive = mem[RANGE_HIVE]
g = hive.find(b'658c05ff-')
guid = hive[g:g + 36] if g >= 0 else b''
uuid = mem[RANGE_SMBIOS][0x55:0x55 + 16]
mac = mem[RANGE_ADAPTERS][0x198:0x198 + 6]
fp = brand + volser + guid + uuid + mac
assert len(fp) == 110, len(fp)

# ------------------------------------------------------------------ crypto ---
SHA_IV = [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
          0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]
SHA_K = [0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5,
         0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5]
IV1, IV2 = SHA_IV[0:4], SHA_IV[4:8]
K1, K2 = SHA_K[0:4], SHA_K[4:8]


def G(a, b, table):
    """stage2 0x140001bd0 - 32-round ARX mixer."""
    i = 0
    for _ in range(32):
        t1 = (b + (((b << 4) & 0xffffffff) ^ (b >> 5))) & 0xffffffff
        t2 = (i + table[i & 3]) & 0xffffffff
        a = (a + (t2 ^ t1)) & 0xffffffff
        i = (i + 0x9e3779b9) & 0xffffffff
        t3 = (a + (((a << 4) & 0xffffffff) ^ (a >> 5))) & 0xffffffff
        t4 = (i + table[(i >> 11) & 3]) & 0xffffffff
        b = (b + (t4 ^ t3)) & 0xffffffff
    return a, b


def h_update(state, data, table1, table2):
    """stage2 0x140001d00 - MD5-IV seeded, SHA-256-constant ARX sponge."""
    s0, s1, s2, s3 = state
    for i in range(0, len(data), 4):
        chunk = data[i:i + 4] + b'\0' * (4 - min(4, len(data) - i))
        s0 ^= struct.unpack('<I', chunk)[0]
        s0, s1 = G(s0, s1, table1)
        s2, s3 = G(s2, s3, table2)
        s3 ^= s1
        s0 ^= s2
    return [s0, s1, s2, s3]


def rol(v, n):
    return ((v << n) | (v >> (32 - n))) & 0xffffffff


# --------------------------------------------------------------- oracle 1 ----
state = h_update([0x67452301, 0xefcdab89, 0x98badcfe, 0x10325476], fp, K1, K2)
print('fingerprint :', fp.hex())
print('value1      :', struct.pack('<IIII', *state).hex(), '==',
      lic[8:0x18].hex(), '->', 'PASS' if struct.pack('<IIII', *state) == lic[8:0x18]
      else 'FAIL')

# ------------------------------------------------------------------ table ----
st = [0, 0, 0, 0]
st = h_update(st, fp[0x00:0x30], IV1, IV2)
st = h_update(st, fp[0x30:0x58], IV1, IV2)
st = h_update(st, fp[0x58:0x6e], IV1, IV2)
a, b, c, d = st
na = (rol(a, 7) ^ b) + c & 0xffffffff
nb = (rol(b, 7) ^ c) + d & 0xffffffff
nc = (rol(c, 7) ^ d) + na & 0xffffffff
nd = (rol(d, 7) ^ na) + nb & 0xffffffff
table = [na & 0xffffffff, nb & 0xffffffff, nc & 0xffffffff, nd & 0xffffffff]
print('table       :', [hex(x) for x in table])

# --------------------------------------------------------------- oracle 2 ----
A = B = 0
for off in range(0, 0x60, 8):
    lo, hi = struct.unpack('<II', lic[off:off + 8])
    A ^= lo
    B ^= hi
    A, B = G(A, B, table)
A, B = G(A, B, table)
v2 = struct.pack('<II', A, B)
print('value2      :', v2.hex(), '==', lic[0x60:0x68].hex(), '->',
      'PASS' if v2 == lic[0x60:0x68] else 'FAIL')

# ------------------------------------------------------------------- flag ----
seed_lo, seed_hi = struct.unpack('<II', lic[0x18:0x20])
out = bytearray(lic[0x20:0x60])
for j in range(8):
    a, b = G(seed_lo + j, seed_hi, table)
    ks = struct.pack('<II', a, b)
    for k in range(8):
        out[8 * j + k] ^= ks[k]
print('FLAG        :', out.split(b'\0')[0].decode())
