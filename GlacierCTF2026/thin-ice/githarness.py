#!/usr/bin/env python3
"""Minimal git receive-pack / pack harness for offline experiments."""
import subprocess, zlib, hashlib, struct, os, sys, time

REP = '/tmp/rep'

def pkt(d: bytes) -> bytes:
    return b'%04x' % (len(d) + 4) + d

def flush():
    return b'0000'

def read_pktlines(f):
    """Read pkt-lines from a file object until flush. Returns list of payloads."""
    out = []
    while True:
        hdr = f.read(4)
        if len(hdr) < 4:
            break
        try:
            n = int(hdr, 16)
        except ValueError:
            break
        if n == 0:
            out.append(None)  # flush
            break
        data = f.read(n - 4)
        out.append(data)
    return out

def obj_header(typ: int, size: int) -> bytes:
    b = bytearray()
    c = (typ << 4) | (size & 0x0f)
    size >>= 4
    while size:
        b.append(c | 0x80)
        c = size & 0x7f
        size >>= 7
    b.append(c)
    return bytes(b)

def make_obj(typ, data, base=None):
    """typ: 1 commit,2 tree,3 blob,4 tag,7 ref_delta,6 ofs_delta"""
    if typ == 7:
        return obj_header(7, len(data)) + base + zlib.compress(data)
    return obj_header(typ, len(data)) + zlib.compress(data)

def make_pack(objs):
    body = b'PACK' + struct.pack('>II', 2, len(objs))
    for o in objs:
        body += o
    body += hashlib.sha1(body).digest()
    return body

def run_receive_pack(payload: bytes, rep=REP, timeout=15, extra_args=None):
    args = ['git', 'receive-pack', rep] + (extra_args or [])
    p = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE)
    try:
        out, err = p.communicate(payload, timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill(); out, err = p.communicate()
        return out, err, 'TIMEOUT'
    return out, err, p.returncode

def build_ref_delta_instructions(base_len, copy_off, copy_len):
    """delta that copies [copy_off, copy_off+copy_len) from base."""
    def enc_size(n):
        b = bytearray(); 
        while True:
            x = n & 0x7f; n >>= 7
            if n: b.append(x | 0x80)
            else: b.append(x); break
        return bytes(b)
    out = enc_size(base_len) + enc_size(copy_len)
    # copy command
    cmd = 0x80
    args = bytearray()
    if copy_off & 0xff: cmd |= 0x01; args.append(copy_off & 0xff)
    if copy_off & 0xff00: cmd |= 0x02; args.append((copy_off >> 8) & 0xff)
    if copy_off & 0xff0000: cmd |= 0x04; args.append((copy_off >> 16) & 0xff)
    if copy_off & 0xff000000: cmd |= 0x08; args.append((copy_off >> 24) & 0xff)
    if copy_len & 0xff: cmd |= 0x10; args.append(copy_len & 0xff)
    if copy_len & 0xff00: cmd |= 0x20; args.append((copy_len >> 8) & 0xff)
    if copy_len & 0xff0000: cmd |= 0x40; args.append((copy_len >> 16) & 0xff)
    if copy_len == 0x10000: cmd = 0x80  # special
    out += bytes([cmd]) + bytes(args)
    return out

if __name__ == '__main__':
    # quick smoke: read the advertisement
    p = subprocess.Popen(['git', 'receive-pack', REP], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    adv = read_pktlines(p.stdout)
    print('ADV:', adv)
    p.stdin.write(flush()); p.stdin.flush()
    p.stdin.close()
    print('rc', p.wait())
