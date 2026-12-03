#!/usr/bin/env python3
"""Static unpacker for mircosoft.exe stage-2.

Reconstructed from the obfuscated state machine in main (0x1400014f8):
  0x5cc2 : memcpy(dst=VirtualAlloc(0x9240), src=.rdata+0x0000, 0x4800)
  0x91f6 : 0x140001144(dst, 0x4800, 0x48, seed=0xdead1337cafe4269, scratch=dst+0x4800)   # 256B block permute
  0xa4d  : 0x1400010f0(dst, 0x4800, kA=dec(.rdata+0x4830,32), kB=dec(.rdata+0x4810,32), 32)
  0xb318 : 0x1400010a4(dst, 0x4800, kC=dec(.rdata+0x4800,16), 16)
  0xd7e3 : check MZ / PE
Keys are "decrypted" first by 0x140001068: out[i] = in[i] ^ 0x3c ^ ((i*0x5a + r11b) & 0xff)
with r11b = anti-debug byte (0 on a clean, non-debugged run).
"""
import struct, sys

EXE = sys.argv[1] if len(sys.argv) > 1 else 'mircosoft.exe'
OUT = sys.argv[2] if len(sys.argv) > 2 else 'stage2.bin'
R11B = int(sys.argv[3], 0) if len(sys.argv) > 3 else 0

data = open(EXE, 'rb').read()
# .rdata: file off 0x1800, VMA 0x140003000
RDATA_OFF = 0x1800
rdata = data[RDATA_OFF:RDATA_OFF + 0x4dbc]

M64 = 0x5851f42d4c957f2d
INC64 = 0x14057b7ef767814f


def dec_key(enc, r11b=0):
    # 0x140001068: cl = (i*0x5a + 0x3c)&0xff ; cl ^= src[i] ; cl ^= r11b
    return bytes(((c ^ r11b ^ ((i * 0x5a + 0x3c) & 0xff)) & 0xff) for i, c in enumerate(enc))


def permute(buf, nblocks, seed):
    """0x140001144: Fisher-Yates over nblocks with PCG(seed), then
    new_block[inv[i]] = old_block[i]."""
    table = list(range(nblocks))
    state = seed & 0xffffffffffffffff
    for i in range(nblocks - 1, 0, -1):
        state = (state * M64 + INC64) & 0xffffffffffffffff
        j = state % (i + 1)
        table[i], table[j] = table[j], table[i]
    inv = [0] * nblocks
    for i in range(nblocks):
        inv[table[i]] = i
    out = bytearray(len(buf))
    for i in range(nblocks):
        out[inv[i] * 256:(inv[i] + 1) * 256] = buf[i * 256:(i + 1) * 256]
    return out


def rotl8(v, n):
    """0x1400010f0 actually computes (c << (8-s)) | (c >> s) on an 8-bit reg,
    which is a ROTR, not a ROTL."""
    n &= 7
    return ((v >> n) | (v << (8 - n))) & 0xff if n else v & 0xff


def rotlsub(buf, kA, kB):
    """0x1400010f0: buf[i] = rotl8(buf[i], kA[i%m]&7) - kB[i%m]"""
    m = len(kA)
    assert len(kB) == m
    for i in range(len(buf)):
        buf[i] = (rotl8(buf[i], kA[i % m] & 7) - kB[i % m]) & 0xff


def xorchain(buf, key):
    """0x1400010a4: out[i] = c ^ key[i%16] ^ prev ; prev = (c + key[(i+3)%16]) & 0xff"""
    m = len(key)
    prev = 0
    for i in range(len(buf)):
        c = buf[i]
        buf[i] = c ^ key[i % m] ^ prev
        prev = (c + key[(i + 3) % m]) & 0xff


kC_enc = rdata[0x4800:0x4810]   # 16B
kB_enc = rdata[0x4810:0x4830]   # 32B
kA_enc = rdata[0x4830:0x4850]   # 32B
extra = rdata[0x4850:0x4890]    # 0x40B, NOT'd, passed to stage entry in RCX

kC = dec_key(kC_enc, R11B)
kB = dec_key(kB_enc, R11B)
kA = dec_key(kA_enc, R11B)
print('kC(16) =', kC.hex())
print('kB(32) =', kB.hex())
print('kA(32) =', kA.hex())
print('extra(0x40) =', extra.hex())

buf = bytearray(rdata[0x0000:0x4800])
buf = permute(buf, 0x48, 0xdead1337cafe4269)
rotlsub(buf, kA, kB)
xorchain(buf, kC)

open(OUT, 'wb').write(bytes(buf))
print('wrote', OUT, len(buf), 'MZ' if buf[:2] == b'MZ' else 'NOT-MZ', buf[:16].hex())
open('extra_not.bin', 'wb').write(bytes((~b) & 0xff for b in extra))
